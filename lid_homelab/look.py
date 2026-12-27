"""What runs on this machine, as far as the owner's account can see. Reads only, and never uses sudo.

Design: docs/intent/onboarding/onboarding-design.md, "The look"
"""
import os
import pwd
import re
import shutil
import subprocess
from pathlib import Path

LIMIT = 10
SYSTEM_UNITS = ("/etc/systemd/system/", "/etc/containers/systemd/")
OWN_UNITS = (".config/systemd/user/", ".config/containers/systemd/")
# Units that came with a package and that nobody chose for this lab. A unit that somebody wrote is never taken for one of these.
PLUMBING = re.compile(r"(sshd?|sshd@.*|sshd-.*|systemd-.*|chronyd?|ntp|ntpd|ntpsec|avahi-daemon|rpcbind|rpc-statd.*|NetworkManager.*|dhcpcd.*|dhclient.*|"
                      r"networking|wpa_supplicant.*|docker|containerd|podman|cloud-(init|config|final).*|polkit|dbus.*|(serial-|console-)?getty@.*|user@.*)$")
OURS = "lid-homelab-"
SHARES = ("nfs", "nfs4", "cifs", "smb3", "9p", "virtiofs", "ceph", "fuse.sshfs", "fuse.rclone", "fuse.glusterfs")
POOLS = ("fuse.mergerfs",)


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
        said = r.stderr.strip().split("\n") if r.stderr.strip() else []
        raise Unseen(f"{command[0]} failed: {clean(said[-1]) if said else f'status {r.returncode}'}")
    return r.stdout


# @spec ONBOARD-015
def clean(name):
    """A name found on the machine, which any account may have chosen, with nothing in it that means something elsewhere."""
    return re.sub(r"[^A-Za-z0-9._@:/+,()\\ -]", "?", name)[:100]


def system():
    try:
        pairs = (line.split("=", 1) for line in Path("/etc/os-release").read_text().split("\n") if "=" in line)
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


# @spec ONBOARD-013, ONBOARD-016
def disks(uid, mounts=None):
    lines, seen = [], set()
    text = Path("/proc/self/mounts").read_text(errors="replace") if mounts is None else mounts
    for fields in (line.split(" ") for line in text.split("\n")):  # and at no other blank: an account may name a folder with one
        if len(fields) < 4:
            continue
        source, place, kind = [re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), field) for field in fields[:3]]
        by = re.search(r"(?:^|,)user_id=(\d+)", fields[3])
        if source in seen or by and int(by[1]) not in (0, uid):  # another account's mount says what that account likes
            continue
        if kind in SHARES:
            lines.append(f"{clean(place)}: a network share, {clean(source)}")
        elif kind in POOLS:
            lines.append(f"{clean(place)}: a pool of other disks, {clean(source)}")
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
    """[(name, where its file is, what it says it is, the ports it listens on)] of the services, timers and sockets that are up
    or have failed; which is () or ("--user",)."""
    listed = run("systemctl", *which, "list-units", "--type=service,timer,socket", "--state=active,activating,reloading,failed", "--no-legend", "--plain", "--no-pager")
    names = [line.split()[0] for line in listed.split("\n") if line.strip()]
    if not names:
        return []
    found = []
    for block in run("systemctl", *which, "show", "--no-pager", "-p", "Id,FragmentPath,SourcePath,Description,ActiveState,Listen", "--", *names).split("\n\n"):
        pairs = [line.split("=", 1) for line in block.split("\n") if "=" in line]
        about = dict(pairs)
        listens = [re.fullmatch(r"(.*):(\d+) \((Stream|Datagram)\)", value) for key, value in pairs if key == "Listen"]
        if about.get("Id"):
            found.append((about["Id"], about.get("SourcePath") or about.get("FragmentPath", ""),
                          about.get("Description", "") + (", has failed" if about.get("ActiveState") == "failed" else ""),
                          {f"{'tcp' if m[3] == 'Stream' else 'udp'} {m[2]}" for m in listens if m}))
    return found


def is_outside(address):
    return not (address.startswith(("127.", "[::1]", "[::ffff:127.")) or address.endswith("%lo"))


def listening(uid):
    """(whose, name, address, port as in "tcp 8096") of each socket that listens. whose is "system" or "own" where systemd vouches for the name, "init"
    for what systemd itself holds for a socket unit, and else "account", with the account's name. No other name is to be trusted: any account can
    have a service of any name in its own part of the tree."""
    for line in run("ss", "-H", "-t", "-u", "-l", "-n", "-e").split("\n"):
        fields = re.split(" +", line)
        address, _, port = fields[4].rpartition(":") if len(fields) > 5 else ("", "", "")
        if not (port.isascii() and port.isdigit()):
            continue
        group = re.search(r" cgroup:(/[^ ]*)", line)
        path = group[1] if group else ""
        own = f"/user.slice/user-{uid}.slice/user@{uid}.service/"
        names = [p for p in path.removeprefix(own).split("/") if p.endswith(".service")]
        if path == "/init.scope":
            holder = ("init", "")
        elif names and (path.startswith(own) or not path.startswith("/user.slice/")):
            # The first: below it, a container that runs its own systemd names its services as it likes.
            holder = ("own" if path.startswith(own) else "system", names[0].removesuffix(".service"))
        else:
            holder = ("account", account_of(line))
        yield *holder, address, f"{fields[0]} {port}"


# @spec ONBOARD-016
def ports(uid):
    """{(whose, name): its ports} of what listens for other machines."""
    found = {}
    for whose, name, address, port in listening(uid):
        if is_outside(address):
            found.setdefault((whose, name), set()).add(port)
    return found


def account_of(line):
    number = re.search(r" uid:(\d+) ", line)
    try:
        return pwd.getpwuid(int(number[1]) if number else 0).pw_name  # ss leaves root's out
    except KeyError:
        return number[1]


def in_order(which):
    return sorted(which, key=lambda p: (int(p.split()[1]), p))


def containers(tool):
    out = run(tool, "ps", "-a", "--format", "{{.Names}}\t{{.Image}}\t{{.Ports}}\t{{.Status}}")
    found = [(line.split("\t") + ["", "", ""])[:4] for line in out.split("\n") if line.strip()]
    return [(name, image, published, "" if status.startswith("Up") else status) for name, image, published, status in found
            if not status.startswith(("Exited (0)", "Created"))]


def container_tools(home):
    """The programs to ask for containers. podman makes its folders in the owner's home when it is asked for the first time, by whichever name."""
    tools = [tool for tool in ("docker", "podman") if shutil.which(tool)]
    if "docker" in tools:
        try:
            if "podman" in run("docker", "--version").lower():
                tools = ["podman"]
        except Unseen:
            pass  # asking it for containers will say why
    return [tool for tool in tools if tool != "podman" or os.path.isdir(f"{home}/.local/share/containers/storage")]


# @spec ONBOARD-012, ONBOARD-014
def look(home, uid):
    """{"system", "disks", "ports": lines; "services": [{"name", "about"}] to ask about; "unseen": what could not be looked at}"""
    unseen = []

    def attempt(what, act, *args, instead):
        try:
            return act(*args)
        except Unseen as e:
            unseen.append(f"{what}: {e}")
        except (OSError, ValueError, LookupError, TypeError) as e:
            unseen.append(f"{what}: not understood ({type(e).__name__})")
        return instead
    system_lines = attempt("the system", system, instead=[])
    disk_lines = attempt("disks", disks, uid, instead=[])
    held = attempt("open ports", ports, uid, instead={})
    services = {}
    for what, which, whose, places in (("services", (), "system", SYSTEM_UNITS),
                                       ("services of your own account", ("--user",), "own", tuple(f"{home}/{p}" for p in OWN_UNITS))):
        found = {}
        for unit, place, about, listens in sorted(attempt(what, units, *which, instead=[]), key=lambda u: not u[0].endswith(".service")):
            name, _, kind = unit.rpartition(".")
            chosen = place.startswith(places)
            if name.startswith(OURS):
                continue
            waiting = listens & held.get(("init", ""), set())  # systemd holds these until the service is wanted
            if waiting:
                held[("init", "")] -= waiting
                held.setdefault((whose, name), set()).update(waiting)
            if chosen or kind != "timer" and (whose, name) in held and not PLUMBING.match(name):
                found.setdefault(name, [kind, about, *in_order(held.get((whose, name), ()))])
        for name, about in found.items():
            services[f"{name} (your account)" if name in services else name] = about
    for tool in container_tools(home):
        for name, image, published, status in attempt(f"containers of {tool}", containers, tool, instead=[]):
            if name.removeprefix("systemd-") not in services:
                services[name] = ["container", image, *(x for x in (published, status) if x)]

    def by(whose, name):
        return {"system": clean(name), "own": f"{clean(name)}, of your own account", "init": "systemd"}.get(whose, f"a program of the account {clean(name)}")
    return {"system": system_lines, "disks": disk_lines,
            "ports": [f"{', '.join(in_order(which))}: {by(*who)}" for who, which in sorted(held.items(), key=lambda p: (p[0][0] == "account", p[0][1])) if which],
            "services": [{"name": clean(name), "about": ", ".join(clean(a) for a in about if a)} for name, about in sorted(services.items())],
            "unseen": unseen}
