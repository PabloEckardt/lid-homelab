"""Set a machine up as a lid-homelab, and take that off again. Runs as root.

Design: docs/intent/install/install-design.md
"""
import contextlib
import grp
import json
import os
import platform
import pwd
import re
import shlex
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from . import config, root

LIB = "/usr/local/lib/lid-homelab"
APP, LID = LIB + "/app", LIB + "/lid"
PROGRAM = "/usr/local/bin/lid-homelab"
CLAUDE = "/usr/bin/claude"
CLAUDE_FOLDER = "/etc/claude-code"
SETTINGS = CLAUDE_FOLDER + "/managed-settings.d/50-lid-homelab.json"
LIST = config.FOLDER + "/installed.json"
DESK, HANDS = "/etc/systemd/system/lid-homelab-desk.service", "/etc/systemd/system/lid-homelab-hands.service"
ROOT, READER = "/etc/systemd/system/lid-homelab-root.service", "/etc/systemd/system/lid-homelab-reader.service"
SUDOERS = "/etc/sudoers.d/lid-homelab"
BOOTED = "/run/systemd/system"  # there while systemd runs the machine

LID_REPO = "https://github.com/jszmajda/lid"
LID_VERSION = "1.5.0"
LID_COMMIT = "2d9bd211bfa2e768cb397587083adf74c609917c"
MARKETPLACE = "lid-homelab"  # the name root's copy of LID goes by, apart from the public jszmajda-lid
LID_PLUGINS = ("linked-intent-dev", "arrow-maintenance")
OWN_PLUGIN = "lid-homelab"  # this package's skills, put beside LID

SUPPORTED = "this supports Debian 12 or later and Fedora 43 or later, on x86-64 or ARM64"
OLDEST = {"debian": 12, "fedora": 43}
PACKAGES = ("git", "tmux", "sudo", "util-linux", "bubblewrap", "claude-code")
PROCPS = {"debian": "procps", "fedora": "procps-ng"}
OPENSSH = {"debian": "openssh-client", "fedora": "openssh"}  # ssh-keygen
APT_KEY, APT_LIST = "/etc/apt/keyrings/claude-code.asc", "/etc/apt/sources.list.d/claude-code.list"
APT_SOURCE = f"deb [signed-by={APT_KEY}] https://downloads.claude.ai/claude-code/apt/stable stable main\n"
DNF_KEY, DNF_LIST = "/etc/pki/rpm-gpg/RPM-GPG-KEY-claude-code", "/etc/yum.repos.d/claude-code.repo"
DNF_REPO = f"""[claude-code]
name=Claude Code
baseurl=https://downloads.claude.ai/claude-code/rpm/stable
enabled=1
gpgcheck=1
gpgkey=file://{DNF_KEY}
"""

SOURCE = Path(__file__).resolve().parent.parent
ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C",
       "DEBIAN_FRONTEND": "noninteractive", "GIT_TERMINAL_PROMPT": "0"}
COMMENT = "made by lid-homelab"  # by which an account is known whose number was not written down yet
OURS = ("agent.account", "reader.account")  # the accounts that the installer makes
SETTLED = ("owner.account", *OURS, "paths.lab", "paths.state", "paths.work")
SHARED_FOLDERS = ("/tmp", "/var/tmp", "/dev/shm", "/var/mail", "/var/spool/mail", "/var/spool/cron", "/var/spool/at",
                  "/var/spool/atjobs")


class Refused(Exception):
    """Found before anything was changed. One line per argument."""


class Failed(Exception):
    """A step that did not work."""


# @spec INSTALL-034
def run(*command, ok=(0,), timeout=None):
    # A session of its own, so that a command run as the agent account has no hold on root's terminal.
    p = subprocess.Popen(command, env=ENV, cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, errors="replace", start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except BaseException as e:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        p.stdout.close()
        p.stderr.close()
        if isinstance(e, subprocess.TimeoutExpired):
            raise Failed(f"{shlex.join(command)} did not end within {timeout:g} seconds") from None
        raise
    if p.returncode not in ok:
        said = (err.strip() or out.strip()).splitlines()[-8:]
        raise Failed("\n".join([f"{shlex.join(command)} ended with status {p.returncode}", *said]))
    return subprocess.CompletedProcess(command, p.returncode, out, err)


def home_of(agent):
    return f"/home/{agent}"


def account(name):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


# ---- The list of what was made ----

def makings(settings):
    """{path: kind} of everything the installer can make for these settings. A `program` goes with uninstall, `data` only
    with --with-data, and a `folder`, which merely holds them, when nothing is left in it."""
    things = {config.SYSTEM_PATH: "data", settings["paths.state"]: "data", settings["paths.work"]: "data",
              **{home_of(settings[key]): "data" for key in OURS}, LIB: "program", PROGRAM: "program", SETTINGS: "program",
              DESK: "program", HANDS: "program", READER: "program", ROOT: "program", root.STATE: "data", SUDOERS: "program"}
    folders = {str(above): "folder" for path in things for above in Path(path).parents}
    return folders | things


class Made:
    """settings: the accounts and folders the first install settled. accounts: {name: number, or None until it is made}.
    paths: {path: kind}, in the order they were made."""

    def __init__(self, settings=None):
        self.settings, self.accounts, self.paths = settings, {}, {}

    # @spec INSTALL-016
    @classmethod
    def read(cls):
        """The list, or None when there is none. It is trusted only as far as it holds what the installer makes."""
        try:
            doc = json.loads(Path(LIST).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, RecursionError):
            doc = None
        try:
            made = cls({key: doc["settings"][key] for key in SETTLED})
            made.accounts, made.paths = doc["accounts"], doc["paths"]
            settings = made.settings
            config.parse(config_text(settings["owner.account"], "x", settings).encode())
            possible = makings(settings)
            sound = (len(doc["settings"]) == len(SETTLED) and made.paths
                     and all(possible.get(path) == kind for path, kind in made.paths.items())
                     and set(made.accounts) <= {settings[key] for key in OURS}
                     and all(uid is None or type(uid) is int and uid > 0 for uid in made.accounts.values()))
        except (KeyError, TypeError, AttributeError, config.Invalid):
            sound = False
        if not sound:
            raise Refused(f"{LIST}, the list of what was installed, is damaged or was changed by hand, so nothing here can be "
                          "changed safely. Put back a copy of it, or take the parts off by hand: "
                          "docs/intent/install/install-design.md names them")
        return made

    # @spec INSTALL-027
    def add(self, path, kind):
        if str(path) not in self.paths:
            self.paths[str(path)] = kind
            self.write()

    def write(self):
        put(LIST, json.dumps({"settings": self.settings, "accounts": self.accounts, "paths": self.paths}, indent=1) + "\n")

    def has_account(self, name):
        """Whether the account of this name is the one that was made here."""
        who = account(name)
        if who is None or name not in self.accounts:
            return False
        uid = self.accounts[name]
        return who.pw_uid == uid if uid is not None else who.pw_gecos == COMMENT  # None: stopped just after making it


def put(path, text, mode=0o644):
    """Write a file of root's in one move."""
    new = f"{path}.new"
    with contextlib.suppress(FileNotFoundError):
        os.unlink(new)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)
        os.fchmod(fd, mode)
        f.flush()
        os.fsync(fd)
    os.replace(new, path)


# ---- Before anything changes ----

# @spec INSTALL-002
def system_family(os_release, machine):
    fields = dict(line.split("=", 1) for line in os_release.splitlines() if "=" in line)
    name, version = (fields.get(key, "").strip("\"'") for key in ("ID", "VERSION_ID"))
    major = version.split(".")[0]
    if name not in OLDEST or not major.isdecimal() or int(major) < OLDEST[name] or machine not in ("x86_64", "aarch64"):
        raise Refused(SUPPORTED)
    return name


def config_text(owner, name, settings=None):
    """A config file for a new lab; with settings, one that spells out the other accounts and the folders as well."""
    text = (f"# lid-homelab's config. Every key: {APP}/config.example.toml\n"
            f"format = 1\n\n[owner]\nname = {json.dumps(name, ensure_ascii=False)}\naccount = {json.dumps(owner)}\n")
    if settings:
        text += "".join(f"[{key.split('.')[0]}]\naccount = {json.dumps(settings[key])}\n" for key in OURS) + "[paths]\n"
        text += "".join(f"{key} = {json.dumps(settings['paths.' + key])}\n" for key in ("lab", "state", "work"))
    return text


def settings_text():
    return json.dumps({
        "extraKnownMarketplaces": {MARKETPLACE: {"source": {"source": "directory", "path": LID}}},
        "enabledPlugins": {f"{plugin}@{MARKETPLACE}": True for plugin in (*LID_PLUGINS, OWN_PLUGIN)},
    }, indent=2) + "\n"


# @spec INSTALL-004, INSTALL-006, INSTALL-013
def settle_config(args):
    """(config, the text to write or None)"""
    if os.path.lexists(config.FOLDER) and not only_roots(config.FOLDER):
        raise Refused(f"{config.FOLDER} has to be a real folder that belongs to root and that only root can write")
    if os.path.lexists(config.SYSTEM_PATH):
        given = [option for option, value in (("--owner", args.owner), ("--name", args.name)) if value is not None]
        if given:
            raise Refused(f"{config.SYSTEM_PATH} is there and says who the owner is; leave out {' and '.join(given)}")
        try:
            return config.load(), None
        except config.Invalid as e:
            raise Refused(*e.problems) from None
    name = args.owner or os.environ.get("SUDO_USER")
    if not name:
        raise Refused("whose lab is this? Name their login account with --owner")
    called = args.name
    if called is None:
        full = owner_account(name).pw_gecos.split(",")[0].strip()
        called = full if full and full.isprintable() else name
    text = config_text(name, called)
    try:
        return config.parse(text.encode()), text
    except config.Invalid as e:
        raise Refused(*e.problems) from None


def only_roots(folder):
    info = os.lstat(folder)
    return stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022


# @spec INSTALL-005
def owner_account(name):
    who = account(name)
    if who is None:
        raise Refused(f"there is no account {name}")
    if who.pw_uid == 0:
        raise Refused("the owner may not be root; use your own login account")
    return who


# @spec INSTALL-007, INSTALL-008, INSTALL-011, INSTALL-012, INSTALL-015
def check_the_way(cfg, owner, made):
    if made:
        changed = [f"{key} was {made.settings[key]} when this was installed and is {cfg[key]} in the config file now"
                   for key in SETTLED if cfg[key] != made.settings[key]]
        if changed:
            raise Refused(*changed, "Accounts and folders stay as they were installed. Put the old value back, or uninstall "
                                    "with --with-data and install again")
    homes = [home_of(cfg[key]) for key in OURS]
    listed = made.paths if made else {}
    problems = []
    for name in (cfg[key] for key in OURS):
        if account(name) and not (made and made.has_account(name)):
            problems.append(f"the account {name} is there already, and this did not make it")
        elif not account(name):
            with contextlib.suppress(KeyError):
                grp.getgrnam(name)
                problems.append(f"there is a group {name} already, which the account of that name needs for itself")
    for path in (*homes, cfg["paths.state"], cfg["paths.work"], LIB, PROGRAM, SETTINGS, DESK, HANDS, READER, ROOT, root.STATE, SUDOERS):
        if os.path.lexists(path) and path not in listed:
            problems.append(f"{path} is there already, and this did not make it")
    for key in ("paths.state", "paths.work"):
        for what, place in (*(("the home of an account this makes", home) for home in homes), ("the programs", LIB), ("the program", PROGRAM),
                            ("Claude Code's settings", CLAUDE_FOLDER), ("the root helper's folder", root.STATE), ("the owner's home", owner.pw_dir)):
            if overlap(cfg[key], place):
                problems.append(f"{key}, {cfg[key]}, overlaps {what}, {place}")
        for above in reversed(Path(cfg[key]).parents):
            if not os.path.lexists(above):
                break
            if not only_roots(above):
                problems.append(f"{above}, above {key}, has to be a real folder that belongs to root and that only root can write")
                break
    for what, place in (*(("the home of an account this makes", home) for home in homes), ("the programs", LIB), ("the program", PROGRAM),
                        ("Claude Code's settings", CLAUDE_FOLDER), ("the root helper's folder", root.STATE)):
        if overlap(cfg["paths.lab"], place):
            problems.append(f"paths.lab, {cfg['paths.lab']}, overlaps {what}, {place}")
    for path in (*homes, LIB, PROGRAM, SETTINGS, DESK, HANDS, READER, ROOT, root.STATE, SUDOERS):  # @spec INSTALL-017
        above = bad_place(path)
        if above:
            problems.append(f"{above}, above {path}, has to be a real folder of root's that not everyone can write")
    problems += other_policies()
    if problems:
        raise Refused(*problems)


def overlap(a, b):
    a, b = a.rstrip("/") + "/", b.rstrip("/") + "/"
    return a.startswith(b) or b.startswith(a)


def other_policies():
    """Problems with the machine-wide Claude Code settings that somebody else has put here."""
    problems = []
    files = [Path(CLAUDE_FOLDER, "managed-settings.json"), *sorted(Path(SETTINGS).parent.glob("*.json"))]
    for path in files:
        if str(path) == SETTINGS or not path.exists():
            continue
        try:
            rules = json.loads(path.read_text(encoding="utf-8"))
            limits = [key for key in ("strictKnownMarketplaces", "blockedMarketplaces") if key in rules]
        except (OSError, ValueError, TypeError):
            problems.append(f"{path} cannot be read as JSON, and Claude Code does not start with it")
            continue
        problems += [f"{path} sets {key}, which may keep Claude Code from loading LID" for key in limits]
    return problems


# @spec INSTALL-014
def missing_packages(family):
    """The packages to install. Refuses when Claude Code is one and its repository is set up in another way."""
    wanted = (*PACKAGES, PROCPS[family], OPENSSH[family])
    if family == "debian":
        have = run("dpkg-query", "-W", "-f", "${Package} ${db:Status-Status}\n", *wanted, ok=(0, 1)).stdout.splitlines()
        missing = [p for p in wanted if f"{p} installed" not in have]
        sources = [Path("/etc/apt/sources.list"), *sorted(Path(APT_LIST).parent.glob("*"))]
        ours = {APT_LIST: APT_SOURCE.encode(), APT_KEY: key()}
    else:
        missing = [p for p in wanted if run("rpm", "-q", p, ok=(0, 1)).returncode]
        sources = sorted(Path(DNF_LIST).parent.glob("*"))
        ours = {DNF_LIST: DNF_REPO.encode(), DNF_KEY: key()}
    if "claude-code" in missing:
        there = [p for p in sources if p.is_file() and b"downloads.claude.ai/claude-code" in p.read_bytes()]
        there += [Path(p) for p in ours if os.path.lexists(p)]
        other = [str(p) for p in dict.fromkeys(there) if not p.is_file() or p.read_bytes() != ours.get(str(p))]
        if other:
            raise Refused(*(f"{path} already sets up Claude Code's packages, in another way than this would" for path in other),
                          "Install claude-code from there yourself, or take that away, and run this again")
    return missing


# @spec INSTALL-009, INSTALL-054
def agree(yes):
    if yes:
        return
    if not sys.stdin.isatty():
        raise Refused("there is no terminal to ask on; add --yes to go ahead")
    try:
        answer = input("Go ahead? [y/N] ")
    except EOFError:
        answer = ""
        print()
    if answer.strip().lower() not in ("y", "yes"):
        raise Refused("stopped; nothing was changed")


# ---- The steps ----

# @spec INSTALL-032
def folder(made, path, kind="folder", uid=0, gid=0, mode=0o755):
    """Make a folder and those above it. Owner and mode are set only on one that is in the list."""
    for p in [*reversed(Path(path).parents), Path(path)]:
        if not os.path.lexists(p):
            made.add(p, kind if str(p) == str(path) else "folder")
            os.mkdir(p, 0o755 if str(p) != str(path) else 0o700)
    if str(path) in made.paths:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fchown(fd, uid, gid)
            os.fchmod(fd, mode)
        finally:
            os.close(fd)


def write_config(made, text):
    if not os.path.isdir(config.FOLDER):
        os.mkdir(config.FOLDER, 0o755)
        made.add(config.FOLDER, "folder")
    if text is not None:
        made.add(config.SYSTEM_PATH, "data")
        put(config.SYSTEM_PATH, text)
    if not made.paths:  # an owner's own folder and file: the list still has to say what was settled
        made.add(LIB, "program")


# @spec INSTALL-022, INSTALL-031
def install_packages(family, missing):
    if not missing:
        return
    # A package manager killed half-way leaves every package on the system stuck, so nothing here may end it or this program.
    before = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGINT, signal.SIGHUP)}
    written = []
    try:
        if family == "debian":
            run("apt-get", "-qq", "update")
            run("apt-get", "-qq", "install", "-y", "ca-certificates")
        if "claude-code" in missing:
            files = ((APT_KEY, key()), (APT_LIST, APT_SOURCE)) if family == "debian" else ((DNF_KEY, key()), (DNF_LIST, DNF_REPO))
            for path, text in files:
                if not os.path.lexists(path):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    written.append(path)
                    put(path, text)
        if family == "debian":
            run("apt-get", "-qq", "update")
            run("apt-get", "-qq", "install", "-y", *missing)
        else:
            run("dnf", "-qy", "install", *missing)
    except (Failed, OSError):
        for path in written:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)
        raise
    finally:
        for s, handler in before.items():
            signal.signal(s, handler)


def key():
    return (SOURCE / "lid_homelab" / "claude-code.asc").read_bytes()


# @spec INSTALL-020, INSTALL-070
def make_account(made, name):
    home = home_of(name)
    if account(name) is None:
        number = made.accounts.get(name)  # of an earlier account, whose files are in the folders still
        if number is not None:
            with contextlib.suppress(KeyError):
                raise Failed(f"{name} was account number {number}, which {pwd.getpwuid(number).pw_name} has now")
        made.accounts.setdefault(name, None)
        made.add(home, "data")
        made.write()
        try:
            run("useradd", *(() if number is None else ("--uid", str(number))), "--create-home", "--home-dir", home,
                "--user-group", "--shell", "/bin/bash", "--comment", COMMENT, name)
        finally:
            if account(name) is None and number is None:
                del made.accounts[name]
                if not os.path.lexists(home):
                    del made.paths[home]
                made.write()
    who = account(name)
    made.accounts[name] = who.pw_uid
    made.write()
    folder(made, home, "data", who.pw_uid, who.pw_gid, 0o700)


# @spec INSTALL-021
def make_folders(made, cfg, owner):
    agent = account(cfg["agent.account"])
    folder(made, cfg["paths.state"], "data", owner.pw_uid, owner.pw_gid, 0o700)
    folder(made, cfg["paths.work"], "data", agent.pw_uid, owner.pw_gid, 0o2750)
    folder(made, root.STATE, "data", 0, 0, 0o700)
    make_lab_folder(cfg["paths.lab"], owner)


# @spec INSTALL-066
def make_lab_folder(lab, owner):
    """An empty lab folder where the owner could not make one. It is not in the list: what is in it is never this program's to remove."""
    if not all(os.path.lexists(above) and only_roots(above) for above in Path(lab).parents):
        return
    if not os.path.lexists(lab):
        os.mkdir(lab, 0o755)
    info = os.lstat(lab)
    if stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not os.listdir(lab):
        os.chown(lab, owner.pw_uid, owner.pw_gid, follow_symlinks=False)


# @spec APPLY-062
def check_nothing_runs():
    under_way = root.under_way()
    if under_way:
        raise Refused(f"the change of {under_way} is being carried out on this machine; wait for it to end")


def is_empty(folder):
    try:
        return os.path.isdir(folder) and not os.path.islink(folder) and not os.listdir(folder)
    except OSError:
        return False  # root may be kept out of a network share


# @spec INSTALL-023
def fetch_lid(made):
    folder(made, LIB, "program")
    new = LID + ".new"
    remove(new)
    try:
        run("git", "clone", "-q", "-c", "advice.detachedHead=false", "--depth", "1", "--branch", f"v{LID_VERSION}", LID_REPO, new)
        got = run("git", "-C", new, "rev-parse", "HEAD").stdout.strip()
        if got != LID_COMMIT:
            raise Failed(f"LID {LID_VERSION} is at commit {got} and not at {LID_COMMIT}; somebody may have moved the tag")
        remove(new + "/.git")
        listing = Path(new, ".claude-plugin", "marketplace.json")
        doc = json.loads(listing.read_text(encoding="utf-8"))
        own = SOURCE / "plugin"  # @spec WORK-SKILLS-001
        about = json.loads((own / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        for path in sorted(p for p in own.rglob("*") if p.is_file()):
            to = Path(new, "plugins", OWN_PLUGIN, path.relative_to(own))
            to.parent.mkdir(parents=True, exist_ok=True)
            put(to, path.read_bytes())
        entry = {"name": OWN_PLUGIN, "description": about["description"], "source": f"./plugins/{OWN_PLUGIN}"}
        put(listing, json.dumps(doc | {"name": MARKETPLACE, "plugins": [*doc["plugins"], entry]}, indent=2) + "\n")
        swap(new, LID)
    finally:
        remove(new)


def install_programs(made):
    folder(made, LIB, "program")
    new = Path(APP + ".new")
    remove(new)
    files = ["bin/lid-homelab", "bin/askpass", "config.example.toml", "LICENSE", "lid_homelab/claude-code.asc"]
    files += [str(p.relative_to(SOURCE)) for kind in ("*.py", "page_files/*") for p in sorted((SOURCE / "lid_homelab").glob(kind))]
    for name in files:
        (new / name).parent.mkdir(parents=True, exist_ok=True)
        put(new / name, (SOURCE / name).read_bytes(), 0o755 if name.startswith("bin/") else 0o644)
    swap(new, APP)
    made.add(PROGRAM, "program")
    link = PROGRAM + ".new"
    remove(link)
    os.symlink(APP + "/bin/lid-homelab", link)
    os.replace(link, PROGRAM)


def write_settings(made):
    folder(made, os.path.dirname(SETTINGS))
    made.add(SETTINGS, "program")
    put(SETTINGS, settings_text())


def as_account(name, *command):
    return run("runuser", "-u", name, "--", "env", f"HOME={home_of(name)}", f"USER={name}", *command, timeout=180)


# @spec INSTALL-024
def register_lid(agent):
    as_account(agent, CLAUDE, "plugin", "marketplace", "add", LID)
    for plugin in (*LID_PLUGINS, OWN_PLUGIN):
        as_account(agent, CLAUDE, "plugin", "install", f"{plugin}@{MARKETPLACE}")
        as_account(agent, CLAUDE, "plugin", "update", f"{plugin}@{MARKETPLACE}")


def swap(new, path):
    old = f"{path}.old"
    remove(old)
    if os.path.lexists(path):
        os.rename(path, old)
    os.rename(new, path)
    remove(old)


# @spec INSTALL-057
def bad_place(path):
    """The first folder above path that somebody other than root could swap for another, or None."""
    for above in reversed(Path(path).parents):
        if not os.path.lexists(above):
            return None
        info = os.lstat(above)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o002:
            return above
    return None


def remove(path):
    if os.path.lexists(path):
        above = bad_place(path)
        if above:
            raise Failed(f"{path} was not removed: {above} has to be a real folder of root's that not everyone can write")
        # rm and not shutil: it copes with folders nested thousands deep, and it stays on one filesystem.
        run("rm", "-rf", "--one-file-system", "--", str(path))


# @spec INSTALL-026, INSTALL-071
def check_result(cfg):
    decisive = [config.FOLDER, config.SYSTEM_PATH, LIST, cfg["paths.state"], PROGRAM, SETTINGS, LIB, DESK, HANDS, READER, ROOT, root.STATE, SUDOERS]
    decisive += [os.path.join(top, name) for top, folders, files in os.walk(LIB) for name in folders + files]
    paths = sorted({p for path in decisive for p in (path, os.path.dirname(path))})
    # One shell for all of them: it prints each path the account can write.
    script = 'for p; do [ -w "$p" ] && printf "%s\\n" "$p"; done; exit 0'
    problems = []
    for key in OURS:
        name = cfg[key]
        others = [home_of(cfg[other]) for other in OURS if other != key] + ([cfg["paths.work"]] if key == "reader.account" else [])
        problems += [f"{name} can write {path}" for path in as_account(name, "sh", "-c", script, "sh", *paths, *others).stdout.splitlines()]
        if "is not allowed to run sudo" not in run("sudo", "-n", "-l", "-U", name, ok=(0, 1)).stdout:
            problems.append(f"sudo lets {name} run commands as another account")
        groups = run("id", "-Gn", name).stdout.split()
        if len(groups) != 1:
            problems.append(f"{name} is in more groups than its own: {' '.join(groups)}")
    problems += services_down()
    if problems:
        raise Failed("\n".join(problems))


# ---- sudo and the services ----

# @spec INSTALL-061
def write_sudoers(made, names):
    folder(made, os.path.dirname(SUDOERS), mode=0o750)
    made.add(SUDOERS, "program")
    new = SUDOERS + ".check"  # sudo passes over a name with a dot in it
    put(new, f"# By lid-homelab: what runs as {' or '.join(names)} gets a terminal of its own, so that it cannot type into yours.\n"
             + "".join(f"Defaults>{name} use_pty\n" for name in names), 0o440)
    run("visudo", "-c", "-q", "-f", new)
    os.replace(new, SUDOERS)


def name_of(unit):
    return os.path.basename(unit)


def unit_text(what, account, command, more, limits="NoNewPrivileges=yes\n"):
    # The desk is told to stop by itself, and git may finish what it is doing to the owner's checkout.
    # Python is named, though the program names it too: SELinux judges a service by the file systemd starts, and for one
    # that is labelled as part of a library it allows neither ssh-keygen nor tmux.
    return f"""[Unit]
Description=lid-homelab: {what}
{more[0]}
[Service]
User={account}
ExecStart=/usr/bin/python3 -I {PROGRAM} {command}
Restart=always
RestartSec=2
{limits}{more[1]}
[Install]
WantedBy=multi-user.target
"""


# @spec INSTALL-062, INSTALL-063, INSTALL-072
def write_services(made, owner, agent, reader):
    folder(made, os.path.dirname(DESK))
    units = {DESK: unit_text("the desk, which keeps the record", owner, "desk", ("", "Type=notify\nKillMode=mixed\nRuntimeDirectory=lid-homelab\nRuntimeDirectoryMode=0755\n")),
             # Sessions outlive a restart of the hands, which find them again. When memory runs out, what they run goes before the owner's services, and
             # one command that is ended for it does not take the hands along.
             HANDS: unit_text("the hands, which run agents' sessions", agent, "hands", (f"After={name_of(DESK)}\n", "KillMode=process\nUMask=0077\nOOMPolicy=continue\nOOMScoreAdjust=500\n")),
             READER: unit_text("the reader, which has a model read for risk", reader, "reader", (f"After={name_of(DESK)}\n", "UMask=0077\nRuntimeDirectory=lid-homelab-reader\nRuntimeDirectoryMode=0700\n")),
             # What it runs is the owner's, so nothing that root may do is taken from it. A change that a stop cuts short is taken back at the next start,
             # when what it may need is up.
             ROOT: unit_text("the root helper, which carries out what the owner signed", "root", "root",
                             ("After=network.target docker.service\n", "Type=notify\nKillMode=mixed\nDelegate=yes\nRuntimeDirectory=lid-homelab-root\nRuntimeDirectoryMode=0755\n"), "")}
    for path, text in units.items():
        made.add(path, "program")
        put(path, text)
    if os.path.isdir(BOOTED):
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", "--quiet", *map(name_of, units))
        run("systemctl", "restart", *map(name_of, units), ok=(0, 1), timeout=120)  # check_result says what went wrong
    else:
        print("  systemd does not run this machine now. Once it does: systemctl enable --now " + " ".join(map(name_of, units)))


def services_down():
    """What is wrong with the services, once they have had time to start or to fail."""
    if not os.path.isdir(BOOTED):
        return []
    time.sleep(3)
    problems = []
    for unit in map(name_of, (DESK, HANDS, READER, ROOT)):
        state = run("systemctl", "show", "-p", "ActiveState,NRestarts", "--value", unit).stdout.split()
        if state != ["active", "0"] and state != ["0", "active"]:
            # What the service said itself, and not what systemd says of it, which may be the last five lines by now.
            log = next((said for which in (f"_SYSTEMD_UNIT={unit}", f"--unit={unit}")
                        if (said := run("journalctl", which, "-n", "5", "-o", "cat", "--quiet", "--no-pager", ok=(0, 1)).stdout.strip())), "")
            problems.append(f"{unit} does not stay up. Its log ends with:\n{log}" if log else
                            f"{unit} does not stay up, and the journal has nothing from it; see: systemctl status {unit}")
    return problems


def stop_services(made):
    there = [name_of(p) for p in (HANDS, READER, DESK, ROOT) if p in made.paths and os.path.exists(p)]
    if there and os.path.isdir(BOOTED):
        run("systemctl", "disable", "--quiet", "--now", *there, timeout=120)
        for name in (made.settings[key] for key in OURS):
            if account(name):
                run("systemctl", "stop", manager(name), ok=(0, 5), timeout=120)
    return there if os.path.isdir(BOOTED) else []


def its_own(name):
    """Processes that uninstall ends itself: the hands' service with what it has started, all of the reader's, and the manager systemd starts for an account
    when sudo is used. A session is not below the hands: tmux, which runs it, leaves them at once."""
    if not os.path.isdir(BOOTED):
        return set()
    found = below(run("systemctl", "show", "-p", "MainPID", "--value", name_of(HANDS)).stdout.strip())
    for unit, part in ((manager(name), "/init.scope"), (name_of(READER), "")):
        group = run("systemctl", "show", "-p", "ControlGroup", "--value", unit).stdout.strip()
        with contextlib.suppress(OSError):
            found |= set(Path(f"/sys/fs/cgroup{group}{part}/cgroup.procs").read_text().split()) if group else set()
    return found


def below(pid):
    """A process and all that descend from it, as numbers in text. systemd says 0 of a service that does not run, and from 0 all others descend."""
    if pid in ("", "0"):
        return set()
    parents = {}
    for status in Path("/proc").glob("[0-9]*/stat"):
        with contextlib.suppress(OSError, IndexError):
            parents[status.parent.name] = status.read_text(errors="replace").rpartition(")")[2].split()[1]  # the name before that can hold anything
    found, new = set(), {pid}
    while new:
        found |= new
        new = {child for child, parent in parents.items() if parent in new} - found
    return found


def manager(name):
    return f"user@{account(name).pw_uid}.service"


def running(name, option, hands):
    """Names of the processes of one of the two accounts. While its hands run, which start short ones all the time, those that are there
    on two looks; and after that, any that is there on one of ten."""
    looks = []
    for _ in range(2 if hands else 10):
        looks.append(set(run("pgrep", option, name, ok=(0, 1)).stdout.split()))
        time.sleep(0.3 if hands else 0.05)
    names = set()
    for pid in (set.intersection if hands else set.union)(*looks) - its_own(name):
        try:
            names.add(Path(f"/proc/{pid}/comm").read_text().strip())
        except OSError:
            names.update(() if hands else ("one that ends and starts anew",))
    return names


# ---- The two commands ----

def install(args):
    if os.geteuid() != 0:
        raise Refused("this needs root: sudo ./install.sh")
    if not (SOURCE / "plugin").is_dir():  # @spec INSTALL-075
        raise Refused("this is the installed program, which does not hold all that an install needs; run sudo ./install.sh in the folder that you got from GitHub. "
                      "After a change of the config file, sudo systemctl restart lid-homelab-desk is enough")
    try:
        os_release = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        os_release = ""
    family = system_family(os_release, platform.machine())
    made = Made.read()
    check_nothing_runs()
    cfg, text = settle_config(args)
    owner, agent, reader = owner_account(cfg["owner.account"]), cfg["agent.account"], cfg["reader.account"]
    check_the_way(cfg, owner, made)
    missing = missing_packages(family)
    made = made or Made({key: cfg[key] for key in SETTLED})

    print(f"""This sets the machine up as {cfg['owner.name']}'s lab.
  config file      {config.SYSTEM_PATH}{'' if text else ' (there already; kept as it is)'}
  packages         {', '.join(missing) or 'all there already'}{" (from Anthropic's repository)" if 'claude-code' in missing else ''}
  agent account    {agent}, with its home in {home_of(agent)}
  reader account   {reader}, with its home in {home_of(reader)}: a model judges risk there, and can do nothing else
  the record       {cfg['paths.state']}, for {owner.pw_name} only
  agents' work     {cfg['paths.work']}
  programs         {PROGRAM}, {APP}
  LID {LID_VERSION}        {LID}
  Claude Code      {SETTINGS}, which turns this LID on for every account here,
                   beside any LID an account has of its own
  services         {name_of(DESK)}, as {owner.pw_name}: the record and the page
                   {name_of(HANDS)}, as {agent}: agents' sessions
                   {name_of(READER)}, as {reader}: asks the model
                   {name_of(ROOT)}, as root: carries out what you have signed on the page
  sudo             {SUDOERS}: a terminal of its own for whatever is run as {agent} or {reader}""")
    # @spec INSTALL-010
    if os.path.isdir(owner.pw_dir) and os.stat(owner.pw_dir).st_mode & 0o001:
        print(f"Warning: every account can enter {owner.pw_dir}, {agent} among them. To close it: chmod o-rwx {owner.pw_dir}")
    sys.stdout.flush()
    agree(args.yes)

    os.umask(0o022)
    steps = (("the config file", lambda: write_config(made, text)), ("packages", lambda: install_packages(family, missing)),
             ("the agent account", lambda: make_account(made, agent)), ("the reader's account", lambda: make_account(made, reader)), ("folders", lambda: make_folders(made, cfg, owner)),
             ("LID", lambda: fetch_lid(made)), ("programs", lambda: install_programs(made)),
             ("Claude Code's settings", lambda: write_settings(made)), ("LID for the agent account", lambda: register_lid(agent)),
             ("sudo", lambda: write_sudoers(made, (agent, reader))), ("services", lambda: write_services(made, owner.pw_name, agent, reader)),
             ("checking the result", lambda: check_result(cfg)))
    # @spec INSTALL-029
    done = []
    for name, step in steps:
        print(f"- {name}{' (Ctrl-C waits until this is done)' if name == 'packages' and missing else ''}", flush=True)
        try:
            step()
        except (Failed, OSError, ValueError) as e:
            before = f"Done before it: {', '.join(done)}." if done else "Nothing was done before it."
            raise Failed(f"{name}: {e}\n{before} Once that is put right, run this again and it carries on.") from None
        done.append(name)
    print("\nDone.")
    # @spec INSTALL-028
    # @spec INSTALL-073, INSTALL-074
    logins = [name for name in (agent, reader) if not os.path.lexists(home_of(name) + "/.claude/.credentials.json")]
    if logins:
        print("Log in to Claude Code for " + ("the two accounts that use it, one after the other:" if len(logins) > 1 else "this account:"))
        for name in logins:
            # Not a folder that others can write to: Claude Code obeys what it finds where it is started.
            print(f"  cd {cfg['paths.work'] if name == agent else '/'} && sudo -u {name} -H {CLAUDE}"
                  + ("    (for agents' sessions)" if name == agent else "    (for judging risk; until then every walk counts as risky)"))
        print(f"""Then type /login and follow it. It needs a browser, on any machine, and your own plan or API key.
Never type your own password into a session of {agent}'s.
Once it says that you are logged in, type /exit to leave Claude Code{", and do the same for the other account" if len(logins) > 1 else ""}.
Type every other command in this terminal, and not into Claude Code.""")
    # @spec INSTALL-068
    if not os.path.lexists(cfg["paths.lab"]) or is_empty(cfg["paths.lab"]):
        print(f"""Then describe your lab, as {owner.pw_name} and without sudo:
  lid-homelab interview""")
    # @spec INSTALL-069
    if not os.path.lexists(root.STATE + "/approval.pub"):
        print("""Once you have set your password on the page (lid-homelab page), let the root helper know it:
  sudo lid-homelab trust""")


# @spec INSTALL-050, INSTALL-051, INSTALL-052, INSTALL-053, INSTALL-056
def uninstall(args):
    if os.geteuid() != 0:
        raise Refused("this needs root: sudo lid-homelab uninstall")
    made = Made.read()
    if not made:
        raise Refused("nothing is installed here")
    here = [name for name in (made.settings[key] for key in OURS) if made.has_account(name)]
    for name in (made.settings[key] for key in OURS):
        if args.with_data and account(name) and name not in here:  # @spec INSTALL-058
            raise Refused(f"the account {name} here is not the one that was made by the installer, so its files may be somebody's "
                          "own. Remove that account yourself, or uninstall without --with-data")
    data = [p for p, kind in made.paths.items() if kind == "data"]
    # The data first and the programs last, so that a removal that failed can be run again.
    going = (data if args.with_data else []) + [p for p, kind in made.paths.items() if kind == "program"]
    staying = [] if args.with_data else data
    lab = made.settings["paths.lab"]
    # @spec INSTALL-067
    empty = [lab] if args.with_data and is_empty(lab) and not bad_place(lab) else []
    check_removal(made, going, hands=os.path.isdir(BOOTED) and os.path.exists(HANDS))

    print("This removes:")
    for line in going + [f"{path}, which is empty" for path in empty] + [f"the account {name}" for name in here if args.with_data]:
        print(f"  {line}")
    print("This stays:")
    for line in staying + [f"the account {name}" for name in here if not args.with_data]:
        print(f"  {line}")
    print("  your lab repo, every package, and Claude Code's package repository", flush=True)
    agree(args.yes)
    # @spec INSTALL-064
    stopped = stop_services(made)
    try:
        check_removal(made, going)
    except Refused:
        if stopped:
            run("systemctl", "enable", "--quiet", "--now", *stopped, timeout=120)
        raise

    try:
        if args.with_data:
            for path in data:
                take_off(made, path)
            for name in here:
                shared = [p for p in SHARED_FOLDERS if os.path.isdir(p) and not os.path.islink(p)]
                run("find", *shared, "-xdev", "-depth", "-user", str(account(name).pw_uid), "-delete", ok=(0, 1))
                run("userdel", name)
            made.accounts = {}
            made.write()
            for path in empty:
                with contextlib.suppress(OSError):
                    os.rmdir(path)  # which takes an empty folder and nothing else
        for path in [p for p in going if p not in data]:
            take_off(made, path)
        if stopped:
            run("systemctl", "daemon-reload")
        for path in [p for p, kind in reversed(made.paths.items()) if kind == "folder" and p != config.FOLDER]:
            with contextlib.suppress(FileNotFoundError):
                if os.listdir(path) or os.path.ismount(path):
                    continue
                os.rmdir(path)
            del made.paths[path]
        # @spec INSTALL-059
        if args.with_data or not set(made.paths) - {config.FOLDER}:
            os.unlink(LIST)
            if config.FOLDER in made.paths and not os.listdir(config.FOLDER):
                os.rmdir(config.FOLDER)
        else:
            made.write()
    except (Failed, OSError) as e:
        raise Failed(f"{e}\nOnce that is put right, run this again and it carries on.") from None
    print("Done." if args.with_data else "Done. Installing again picks up what stayed.")


def take_off(made, path):
    remove(path)
    del made.paths[path]
    if made.paths:
        made.write()


def check_removal(made, going, hands=False):
    check_nothing_runs()
    problems = []
    for name in (made.settings[key] for key in OURS):
        if account(name) and (names := running(name, "-u", hands) | running(name, "-U", hands)):  # by effective and by real account
            problems.append(f"{name} still has a process running ({', '.join(sorted(names))}); end its sessions first")
    for path in going:
        if overlap(path, made.settings["paths.lab"]):
            problems.append(f"{path} overlaps your lab folder, {made.settings['paths.lab']}")
        above = bad_place(path)
        if above:
            problems.append(f"{path} cannot be removed safely: {above} has to be a real folder of root's that not everyone can write")
    for place in root.mount_places(Path("/proc/self/mountinfo").read_bytes()):
        if any((place + "/").startswith(path + "/") for path in going):
            shown = place.encode(errors="backslashreplace").decode()
            problems.append(f"another filesystem is mounted at {shown}; unmount it first")
    if problems:
        raise Refused(*problems)
