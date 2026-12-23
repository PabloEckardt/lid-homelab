"""What runs on this machine, as far as the owner's account can see. Reads only, and never uses sudo.

Design: docs/intent/onboarding/onboarding-design.md, "The look"
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

LIMIT = 10
SYSTEM_UNITS = ("/etc/systemd/system/", "/etc/containers/systemd/")
OWN_UNITS = (".config/systemd/user/", ".config/containers/systemd/")
PLUMBING = re.compile(r"(sshd?|sshd@.*|systemd-.*|chronyd?|ntp.*|avahi-daemon|rpcbind|rpc-.*|NetworkManager.*|dhcpcd.*|dhclient.*|networking|"
                      r"wpa_supplicant.*|docker|containerd|podman|cloud-.*|polkit|dbus.*|(serial-|console-)?getty@.*|user@.*)$")
OURS = "lid-homelab-"
SHARES = ("nfs", "nfs4", "cifs", "smb3", "9p", "virtiofs", "ceph", "fuse.sshfs", "fuse.rclone", "fuse.glusterfs")


class Unseen(Exception):
    """Something could not be looked at; the message says why."""


def run(*command):
    try:
        r = subprocess.run(command, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=LIMIT,
                           env={**os.environ, "LC_ALL": "C"})
    except FileNotFoundError:
        raise Unseen(f"{command[0]} is not installed") from None
    except subprocess.TimeoutExpired:
        raise Unseen(f"{command[0]} did not answer within {LIMIT} seconds") from None
    except OSError as e:
        raise Unseen(f"{command[0]} could not be run: {e.strerror}") from None
    if r.returncode:
        said = r.stderr.strip().splitlines()
        raise Unseen(f"{command[0]} failed: {clean(said[-1]) if said else f'status {r.returncode}'}")
    return r.stdout


# @spec ONBOARD-015
def clean(name):
    """A name found on the machine, which any account may have chosen, with nothing in it that means something elsewhere."""
    return re.sub(r"[^A-Za-z0-9._@:/+,() -]", "?", name)[:100]


def system():
    try:
        pairs = (line.split("=", 1) for line in Path("/etc/os-release").read_text().splitlines() if "=" in line)
        name = {key: value.strip("\"'") for key, value in pairs}.get("PRETTY_NAME", "Linux")
        memory = int(re.search(r"MemTotal:\s+(\d+) kB", Path("/proc/meminfo").read_text())[1]) / 2 ** 20
    except (OSError, ValueError, TypeError):
        raise Unseen("/etc/os-release or /proc/meminfo cannot be read") from None
    lines = [clean(name), f"{os.cpu_count()} processors, {memory:.1f} GiB of memory"]
    try:
        lines.append(f"a virtual machine or container ({clean(run('systemd-detect-virt').strip())})")
    except Unseen:
        pass  # it also fails on a real machine, which is no news
    return lines


# @spec ONBOARD-013
def disks(mounts=None):
    lines, seen = [], set()
    for line in (Path("/proc/self/mounts").read_text(errors="replace") if mounts is None else mounts).splitlines():
        source, place, kind = [re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), field) for field in line.split()[:3]]
        if source in seen:
            continue
        if kind in SHARES:
            lines.append(f"{clean(place)}: a network share, {clean(source)}")
        elif (source.startswith("/dev/") and not source.startswith("/dev/loop") or kind == "zfs") and kind != "squashfs":
            try:
                s = os.statvfs(place)
            except OSError:
                continue
            if not s.f_blocks:
                continue
            lines.append(f"{clean(place)}: {s.f_blocks * s.f_frsize / 2 ** 30:.0f} GiB, {100 - 100 * s.f_bavail // s.f_blocks}% used")
        else:
            continue
        seen.add(source)
    return lines


def units(*which):
    """[(name, where its file is, what it says it is)] of the services and timers that are up or have failed; which is () or ("--user",)."""
    listed = run("systemctl", *which, "list-units", "--type=service,timer", "--state=active,activating,reloading,failed", "--no-legend", "--plain", "--no-pager")
    names = [line.split()[0] for line in listed.splitlines() if line.strip()]
    if not names:
        return []
    found = []
    for block in run("systemctl", *which, "show", "--no-pager", "-p", "Id,FragmentPath,SourcePath,Description,ActiveState", "--", *names).split("\n\n"):
        about = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if about.get("Id"):
            found.append((about["Id"], about.get("SourcePath") or about.get("FragmentPath", ""), about.get("Description", "") + (", has failed" if about.get("ActiveState") == "failed" else "")))
    return found


def ports():
    """{service, or None: its ports} of what listens for other machines."""
    found = {}
    for line in run("ss", "-H", "-t", "-u", "-l", "-n", "-e").splitlines():
        fields = line.split()
        if len(fields) < 6:
            continue
        address, _, port = fields[4].rpartition(":")
        if address.startswith(("127.", "[::1]", "[::ffff:127.")) or address.endswith("%lo"):
            continue
        group = re.search(r"cgroup:(\S+)", line)
        holders = [p for p in (group[1].split("/") if group else []) if p.endswith(".service") and not p.startswith("user@")]
        found.setdefault(holders[-1].removesuffix(".service") if holders else None, set()).add(f"{fields[0]} {port}")
    return {who: sorted(which, key=lambda p: (int(p.split()[1]) if p.split()[1].isdigit() else 0, p)) for who, which in found.items()}


def containers(tool):
    out = run(tool, "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Ports}}")
    return [(line.split("\t") + ["", ""])[:3] for line in out.splitlines() if line.strip()]


# @spec ONBOARD-012, ONBOARD-014
def look(home):
    """{"system", "disks", "ports": lines; "services": [{"name", "about"}] to ask about; "unseen": what could not be looked at}"""
    unseen = []

    def attempt(what, act, *args, instead):
        try:
            return act(*args)
        except Unseen as e:
            unseen.append(f"{what}: {e}")
            return instead
    system_lines = attempt("the system", system, instead=[])
    disk_lines = attempt("disks", disks, instead=[])
    open_ports = attempt("open ports", ports, instead={})
    services = {}
    for what, which, places in (("services", (), SYSTEM_UNITS), ("services of your own account", ("--user",), tuple(f"{home}/{p}" for p in OWN_UNITS))):
        for unit, place, about in attempt(what, units, *which, instead=[]):
            name, _, kind = unit.rpartition(".")
            if PLUMBING.match(name) or name.startswith(OURS) or not (place.startswith(places) or kind == "service" and name in open_ports):
                continue
            if kind == "service" or name not in services:
                services[name] = [kind, about, *open_ports.get(name, [])]
    asked = [tool for tool in ("docker", "podman") if shutil.which(tool)]
    if "podman" in asked and not os.path.isdir(f"{home}/.local/share/containers/storage"):
        asked.remove("podman")  # the owner has none, and to ask would make its folders
    for tool in asked:
        for name, image, published in attempt(f"containers of {tool}", containers, tool, instead=[]):
            if name.removeprefix("systemd-") not in services:
                services[name] = ["container", image, *([published] if published else [])]
    return {"system": system_lines, "disks": disk_lines,
            "ports": [f"{', '.join(which)}: {clean(who) if who else 'by something that could not be named'}" for who, which in sorted(open_ports.items(), key=lambda p: p[0] or "~")],
            "services": [{"name": clean(name), "about": ", ".join(clean(a) for a in about if a)} for name, about in sorted(services.items())],
            "unseen": unseen}
