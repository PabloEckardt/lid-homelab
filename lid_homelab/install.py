"""Set a machine up as a lid-homelab, and take that off again. Runs as root.

Design: docs/intent/install/install-design.md
"""
import json
import os
import platform
import pwd
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from . import config

LIB = "/usr/local/lib/lid-homelab"
APP, LID = LIB + "/app", LIB + "/lid"
PROGRAM = "/usr/local/bin/lid-homelab"
SETTINGS = "/etc/claude-code/managed-settings.d/50-lid-homelab.json"
LIST = config.FOLDER + "/installed.json"

LID_REPO = "https://github.com/jszmajda/lid"
LID_VERSION = "1.5.0"
LID_COMMIT = "2d9bd211bfa2e768cb397587083adf74c609917c"
LID_MARKETPLACE = "jszmajda-lid"
LID_PLUGINS = ("linked-intent-dev", "arrow-maintenance")

SUPPORTED = "this supports Debian 12 or later and Fedora 43 or later, on x86-64 or ARM64"
OLDEST = {"debian": 12, "fedora": 43}
PACKAGES = ("git", "tmux", "sudo", "util-linux", "claude-code")
PROCPS = {"debian": "procps", "fedora": "procps-ng"}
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


class Refused(Exception):
    """Found before anything was changed. One line per argument."""


class Failed(Exception):
    """A step that did not work."""


def run(*command, ok=(0,)):
    # A session of its own, so that a command run as the agent account has no hold on root's terminal.
    r = subprocess.run(command, env=ENV, cwd="/", stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                       start_new_session=True)
    if r.returncode not in ok:
        said = (r.stderr.strip() or r.stdout.strip()).splitlines()[-8:]
        raise Failed("\n".join([f"{shlex.join(command)} ended with status {r.returncode}", *said]))
    return r


# ---- The list of what was made ----

class Made:
    """accounts: names. paths: {path: kind}, in the order they were made. A `program` goes with uninstall, `data` only
    with --with-data, and a `folder` that merely holds them when nothing is left in it."""

    def __init__(self):
        self.accounts, self.paths = [], {}

    @classmethod
    def read(cls):
        made = cls()
        try:
            doc = json.loads(Path(LIST).read_text(encoding="utf-8"))
            made.accounts, made.paths = list(doc["accounts"]), dict(doc["paths"])
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError):
            raise Refused(f"{LIST}, the list of what was installed, cannot be read") from None
        return made

    # @spec INSTALL-027
    def add(self, path, kind):
        if str(path) not in self.paths:
            self.paths[str(path)] = kind
            self.write()

    def add_account(self, name):
        if name not in self.accounts:
            self.accounts.append(name)
            self.write()

    def write(self):
        put(LIST, json.dumps({"accounts": self.accounts, "paths": self.paths}, indent=1) + "\n")


def put(path, text, mode=0o644):
    """Write a file of root's in one move."""
    new = f"{path}.new"
    with open(new, "w" if isinstance(text, str) else "wb") as f:
        f.write(text)
    os.chmod(new, mode)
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


def config_text(account, name):
    return (f"# lid-homelab's config. Every key: {APP}/config.example.toml\n"
            f"format = 1\n\n[owner]\nname = {json.dumps(name, ensure_ascii=False)}\naccount = {json.dumps(account)}\n")


def settings_text():
    return json.dumps({
        "extraKnownMarketplaces": {LID_MARKETPLACE: {"source": {"source": "directory", "path": LID}}},
        "enabledPlugins": {f"{plugin}@{LID_MARKETPLACE}": True for plugin in LID_PLUGINS},
    }, indent=2) + "\n"


# @spec INSTALL-004, INSTALL-006
def settle_config(args):
    """(config, the text to write or None)"""
    if os.path.lexists(config.SYSTEM_PATH):
        given = [option for option, value in (("--owner", args.owner), ("--name", args.name)) if value is not None]
        if given:
            raise Refused(f"{config.SYSTEM_PATH} is there and says who the owner is; leave out {' and '.join(given)}")
        try:
            return config.load(), None
        except config.Invalid as e:
            raise Refused(*e.problems) from None
    account = args.owner or os.environ.get("SUDO_USER")
    if not account:
        raise Refused("whose lab is this? Name their login account with --owner")
    who = account_of(account)
    name = args.name
    if name is None:
        full = who.pw_gecos.split(",")[0].strip()
        name = full if full and full.isprintable() else account
    text = config_text(account, name)
    try:
        return config.parse(text.encode()), text
    except config.Invalid as e:
        raise Refused(*e.problems) from None


# @spec INSTALL-005
def account_of(name):
    try:
        who = pwd.getpwnam(name)
    except KeyError:
        raise Refused(f"there is no account {name}") from None
    if who.pw_uid == 0:
        raise Refused("the owner may not be root; use your own login account")
    return who


# @spec INSTALL-007, INSTALL-008
def check_the_way(cfg, made):
    agent = cfg["agent.account"]
    problems = []
    if agent not in made.accounts:
        try:
            pwd.getpwnam(agent)
            problems.append(f"the account {agent} is there already, and this did not make it")
        except KeyError:
            pass
    for path in (home_of(agent), cfg["paths.state"], cfg["paths.work"], LIB, PROGRAM, SETTINGS):
        if os.path.lexists(path) and path not in made.paths:
            problems.append(f"{path} is there already, and this did not make it")
    for key in ("paths.state", "paths.work"):
        for above in reversed(Path(cfg[key]).parents):
            if not os.path.lexists(above):
                break
            info = os.lstat(above)
            if not stat.S_ISDIR(info.st_mode):
                problems.append(f"{above}, above {key}, is a link or a file; name the real folder")
            elif info.st_uid != 0 or info.st_mode & 0o022:
                problems.append(f"{above}, above {key}, can be changed by accounts other than root")
            else:
                continue
            break
    if problems:
        raise Refused(*problems)


def home_of(agent):
    return f"/home/{agent}"


# @spec INSTALL-009, INSTALL-054
def agree(yes):
    if yes:
        return
    if not sys.stdin.isatty():
        raise Refused("there is no terminal to ask on; add --yes to go ahead")
    if input("Go ahead? [y/N] ").strip().lower() not in ("y", "yes"):
        raise Refused("stopped; nothing was changed")


# ---- The steps ----

def folder(made, path, kind="folder", uid=0, gid=0, mode=0o755):
    """Make a folder and those above it, and set its owner and mode."""
    missing = [p for p in reversed(Path(path).parents) if not os.path.lexists(p)]
    for p in missing:
        made.add(p, "folder")
        os.mkdir(p, 0o755)
    if not os.path.lexists(path):
        made.add(path, kind)
        os.mkdir(path, 0o700)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def write_config(made, text):
    new = not os.path.isdir(config.FOLDER)
    if new:
        os.mkdir(config.FOLDER, 0o755)
        made.add(config.FOLDER, "folder")
    if text is not None:
        made.add(config.SYSTEM_PATH, "data")
        put(config.SYSTEM_PATH, text)


# @spec INSTALL-022
def install_packages(family):
    wanted = (*PACKAGES, PROCPS[family])
    if family == "debian":
        have = run("dpkg-query", "-W", "-f", "${Package} ${db:Status-Status}\n", *wanted, ok=(0, 1)).stdout.splitlines()
        if all(f"{p} installed" in have for p in wanted):
            return
        run("apt-get", "-qq", "update")
        run("apt-get", "-qq", "install", "-y", "ca-certificates")
        os.makedirs(os.path.dirname(APT_KEY), exist_ok=True)
        put(APT_KEY, key())
        put(APT_LIST, APT_SOURCE)
        run("apt-get", "-qq", "update")
        run("apt-get", "-qq", "install", "-y", *wanted)
    else:
        if run("rpm", "-q", *wanted, ok=range(len(wanted) + 1)).returncode == 0:
            return
        put(DNF_KEY, key())
        put(DNF_LIST, DNF_REPO)
        run("dnf", "-qy", "install", *wanted)


def key():
    return (SOURCE / "lid_homelab" / "claude-code.asc").read_bytes()


# @spec INSTALL-020
def make_account(made, agent):
    home = home_of(agent)
    try:
        pwd.getpwnam(agent)
    except KeyError:
        made.add_account(agent)
        made.add(home, "data")
        run("useradd", "--create-home", "--home-dir", home, "--user-group", "--shell", "/bin/bash",
            "--comment", "lid-homelab agent", agent)
    os.chmod(home, 0o700)


# @spec INSTALL-021
def make_folders(made, cfg):
    owner, agent = pwd.getpwnam(cfg["owner.account"]), pwd.getpwnam(cfg["agent.account"])
    folder(made, cfg["paths.state"], "data", owner.pw_uid, owner.pw_gid, 0o700)
    folder(made, cfg["paths.work"], "data", agent.pw_uid, owner.pw_gid, 0o2750)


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
        swap(new, LID)
    finally:
        remove(new)


def install_programs(made):
    folder(made, LIB, "program")
    new = Path(APP + ".new")
    remove(new)
    files = ["bin/lid-homelab", "config.example.toml", "LICENSE", "lid_homelab/claude-code.asc"]
    files += [f"lid_homelab/{p.name}" for p in sorted((SOURCE / "lid_homelab").glob("*.py"))]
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


# @spec INSTALL-024
def register_lid(agent):
    def claude(*args):
        run("runuser", "-u", agent, "--", "env", f"HOME={home_of(agent)}", f"USER={agent}", "timeout", "120", "claude", *args)
    claude("plugin", "marketplace", "add", LID)
    for plugin in LID_PLUGINS:
        claude("plugin", "install", f"{plugin}@{LID_MARKETPLACE}")
        claude("plugin", "update", f"{plugin}@{LID_MARKETPLACE}")


def swap(new, path):
    old = f"{path}.old"
    remove(old)
    if os.path.lexists(path):
        os.rename(path, old)
    os.rename(new, path)
    remove(old)


def remove(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.unlink(path)
    elif os.path.lexists(path):
        shutil.rmtree(path)


# @spec INSTALL-026
def check_result(cfg):
    agent = cfg["agent.account"]
    decisive = [config.FOLDER, config.SYSTEM_PATH, LIST, cfg["paths.state"], PROGRAM, SETTINGS, LIB]
    decisive += [os.path.join(top, name) for top, folders, files in os.walk(LIB) for name in folders + files]
    paths = sorted({p for path in decisive for p in (path, os.path.dirname(path))})
    # One shell for all of them: it prints each path the account can write.
    script = 'for p; do [ -w "$p" ] && printf "%s\\n" "$p"; done; exit 0'
    writable = run("runuser", "-u", agent, "--", "sh", "-c", script, "sh", *paths).stdout.splitlines()
    problems = [f"{agent} can write {path}" for path in writable]
    if "is not allowed to run sudo" not in "".join(run("sudo", "-n", "-l", "-U", agent, ok=(0, 1)).stdout):
        problems.append(f"sudo lets {agent} run commands as another account")
    groups = run("id", "-Gn", agent).stdout.split()
    if len(groups) != 1:
        problems.append(f"{agent} is in more groups than its own: {' '.join(groups)}")
    if problems:
        raise Failed("\n".join(problems))


# ---- The two commands ----

def install(args):
    if os.geteuid() != 0:
        raise Refused("this needs root: sudo ./install.sh")
    try:
        os_release = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        os_release = ""
    family = system_family(os_release, platform.machine())
    cfg, text = settle_config(args)
    owner, agent = account_of(cfg["owner.account"]), cfg["agent.account"]
    made = Made.read()
    check_the_way(cfg, made)

    print(f"""This sets the machine up as {cfg['owner.name']}'s lab.
  config file      {config.SYSTEM_PATH}{'' if text else ' (there already; kept as it is)'}
  packages         {', '.join((*PACKAGES, PROCPS[family]))} (Claude Code from Anthropic's repository)
  agent account    {agent}, with its home in {home_of(agent)}
  the record       {cfg['paths.state']}, for {owner.pw_name} only
  agents' work     {cfg['paths.work']}
  programs         {PROGRAM}, {APP}
  LID {LID_VERSION}        {LID}
  Claude Code      {SETTINGS}, which turns LID on for every account here""")
    # @spec INSTALL-010
    if os.path.isdir(owner.pw_dir) and os.stat(owner.pw_dir).st_mode & 0o001:
        print(f"Warning: other accounts can enter {owner.pw_dir}, {agent} among them. To close it: chmod o-rwx {owner.pw_dir}")
    sys.stdout.flush()
    agree(args.yes)

    os.umask(0o022)
    steps = (("the config file", lambda: write_config(made, text)), ("packages", lambda: install_packages(family)),
             ("the agent account", lambda: make_account(made, agent)), ("folders", lambda: make_folders(made, cfg)),
             ("LID", lambda: fetch_lid(made)), ("programs", lambda: install_programs(made)),
             ("Claude Code's settings", lambda: write_settings(made)), ("LID for the agent account", lambda: register_lid(agent)),
             ("checking the result", lambda: check_result(cfg)))
    # @spec INSTALL-029
    done = []
    for name, step in steps:
        print(f"- {name}", flush=True)
        try:
            step()
        except (Failed, OSError) as e:
            before = f"Done before it: {', '.join(done)}." if done else "Nothing was done before it."
            raise Failed(f"{name}: {e}\n{before} Once that is put right, run this again and it carries on.") from None
        done.append(name)
    # @spec INSTALL-028
    print(f"""
Done. One thing is left for you: log the agent account in to Claude Code.
  sudo -iu {agent} claude
Then follow /login. It needs a browser, on any machine, and your own plan or API key.""")


# @spec INSTALL-050, INSTALL-051, INSTALL-052, INSTALL-053
def uninstall(args):
    if os.geteuid() != 0:
        raise Refused("this needs root: sudo lid-homelab uninstall")
    made = Made.read()
    if not made.paths:
        raise Refused("nothing is installed here")
    going = [p for p, kind in made.paths.items() if kind == "program" or (kind == "data" and args.with_data)]
    staying = [p for p, kind in made.paths.items() if kind == "data" and not args.with_data]
    accounts = [a for a in made.accounts if account_exists(a)]
    for account in accounts:
        if run("pgrep", "-u", account, ok=(0, 1)).returncode == 0:
            raise Refused(f"{account} still has a process running; end its sessions first")

    print("This removes:")
    for line in going + [f"the account {a}" for a in accounts if args.with_data]:
        print(f"  {line}")
    print("This stays:")
    for line in staying + [f"the account {a}" for a in accounts if not args.with_data]:
        print(f"  {line}")
    print("  your lab repo, every package, and Claude Code's package repository", flush=True)
    agree(args.yes)

    try:
        for path in reversed(going):
            remove(path)
            del made.paths[path]
            made.write()
        if args.with_data:
            for account in accounts:
                run("userdel", account)
            made.accounts = []
        for path in [p for p, kind in reversed(made.paths.items()) if kind == "folder" and p != config.FOLDER]:
            if not os.path.isdir(path) or not os.listdir(path):
                if os.path.isdir(path):
                    os.rmdir(path)
                del made.paths[path]
        if args.with_data:
            os.unlink(LIST)
            if config.FOLDER in made.paths and not os.listdir(config.FOLDER):
                os.rmdir(config.FOLDER)
        else:
            made.write()
    except (Failed, OSError) as e:
        raise Failed(f"{e}\nRun this again to carry on.") from None
    print("Done." if args.with_data else "Done. Installing again picks up what stayed.")


def account_exists(name):
    try:
        pwd.getpwnam(name)
        return True
    except KeyError:
        return False
