"""The config file: everything that differs between labs, read by every program of the package.

Design: docs/intent/config/config-design.md
"""
import os
import re
import stat
import tomllib
import unicodedata

from .record import LAB, MAIN, is_name, is_scope, is_skill, text_problem

FOLDER = "/etc/lid-homelab"
SYSTEM_PATH = FOLDER + "/config.toml"
ROOT_UID = 0
MAX_BYTES = 64 * 1024
EXAMPLE = "config.example.toml"

REQUIRED = object()
KEYS = {
    "format": REQUIRED,
    "owner.name": REQUIRED,
    "owner.account": REQUIRED,
    "agent.account": "lidagent",
    "reader.account": "lidreader",
    "reader.model": "claude-sonnet-5-6",
    "paths.lab": "/srv/lid-homelab/lab",
    "paths.work": "/srv/lid-homelab/work",
    "paths.state": "/var/lib/lid-homelab",
    "page.port": 8765,
    "models.driver": "opus",
    "models.reviewer": "opus",
    "models.worker": "sonnet",
    "models.final": "opus",
    "models.offered": ["opus", "sonnet", "haiku"],
}
FAR = {  # the table `main`, which another machine's file has; with it go only those of KEYS that are in THERE
    "main.address": REQUIRED,
    "main.host_key": REQUIRED,
    "main.calls_this": REQUIRED,
    "main.port": 22,
    "main.account": "lidagent",
}
THERE = ("format", "owner.name", "owner.account", "agent.account", "paths.work")
ROLES = ("driver", "reviewer", "worker", "final")
LISTS = ("security", "precise", "light")
OWN_WAY = ("skill", "prepare", "landing")  # a repo's own way, each None where it has none
PATHS = [key for key in KEYS if key.startswith("paths.")]
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,99}")
ACCOUNT = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
MOST_WORDS = 300
SSH_KEY = re.compile(r"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43}")  # always begins so: the kind of key and its length
ADDRESS = re.compile(r"[A-Za-z0-9.:][A-Za-z0-9.:-]{0,252}")


class Invalid(Exception):
    """The file is refused; `problems` says why, one string each."""

    def __init__(self, *problems):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


class Config:
    """`values` maps every key to its value; `given` holds the keys the file set. `repos` maps the name of each repo to its path and its lists of paths, and
    `machines` that of each other machine to its key. `main` is the address of the main machine, or None on that machine itself."""

    def __init__(self, values, given, repos, machines=None):
        self.values, self.given, self.repos, self.machines = values, given, repos, machines or {}
        self.main = values.get("main.address")

    def __getitem__(self, key):
        return self.values[key]


# @spec CONFIG-020, CONFIG-021, CONFIG-022, CONFIG-023, CONFIG-024
def load():
    """The system config, or Invalid. Takes no path: nothing a session controls may move it."""
    folder = os.path.dirname(SYSTEM_PATH)
    try:
        # O_NONBLOCK so that a pipe in the file's place is refused below and does not hang the open.
        fd = os.open(SYSTEM_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        raise Invalid(f"{SYSTEM_PATH} does not exist; {EXAMPLE} in the lid-homelab repo shows what it holds") from None
    except OSError as e:
        if os.path.islink(SYSTEM_PATH):
            raise Invalid(f"{SYSTEM_PATH} is a link; it must be the file itself") from None
        raise Invalid(f"{SYSTEM_PATH} cannot be read: {e.strerror}") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise Invalid(f"{SYSTEM_PATH} is not a regular file")
        problems = _not_roots(SYSTEM_PATH, info) + _not_roots(folder, os.stat(folder))
        if problems:
            raise Invalid(*problems)
        with os.fdopen(os.dup(fd), "rb") as f:
            data = f.read(MAX_BYTES + 1)
    finally:
        os.close(fd)
    return parse(data)


def _not_roots(path, info):
    problems = []
    if info.st_uid != ROOT_UID:
        problems.append(f"{path} does not belong to root")
    if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        problems.append(f"{path} can be written by accounts other than root")
    return problems


# @spec CONFIG-033
def read(path):
    """A config file under another path, judged by its contents alone."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        raise Invalid(f"{path} cannot be read: {e.strerror}") from None
    return parse(data)


# @spec CONFIG-001, CONFIG-002, CONFIG-003, CONFIG-004, CONFIG-011, CONFIG-012, CONFIG-053, CONFIG-054, CONFIG-055
def parse(data):
    if len(data) > MAX_BYTES:
        raise Invalid("the file is larger than 64 KiB")
    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        raise Invalid("the file is not valid UTF-8") from None
    except (ValueError, RecursionError) as e:  # ValueError: TOML's own error, and a number too long to read
        raise Invalid(f"the file is not valid TOML: {e}") from None

    if "format" in doc and not (type(doc["format"]) is int and doc["format"] == 1):
        raise Invalid("format is not 1, the only layout this version reads")

    given, problems, far = {}, [], MAIN in doc
    known = {key: KEYS[key] for key in THERE} | FAR if far else KEYS
    tables = {key.split(".")[0] for key in {**KEYS, **known} if "." in key}
    elsewhere = [f"{name} belongs in the main machine's file; this one has a table main" for name in ("repos", "machines") if far and doc.pop(name, None) is not None]
    listed, machines = doc.pop("repos", {}), doc.pop("machines", {})
    for name, value in doc.items():
        if name in tables:
            if isinstance(value, dict):
                given.update({f"{name}.{key}": v for key, v in value.items()})
            else:
                problems.append(f"{name} must be a table, written [{name}]")
        elif name in known and "." not in name:
            given[name] = value
        else:
            problems.append(f"{_shown(name)} is not a key this version knows")
    problems += [f"{key} belongs in the main machine's file; this one has a table main" if key in KEYS else f"{_shown(key)} is not a key this version knows" for key in given if key not in known]
    problems += elsewhere + [f"{key} is missing" for key, default in known.items() if default is REQUIRED and key not in given]
    values = {key: given.get(key, default) for key, default in known.items()}
    problems += _judge({key: v for key, v in values.items() if v is not REQUIRED})
    repos, wrong = ({}, []) if far else _repos(listed, values["paths.lab"])
    keys, bad = _machines(machines)
    problems += wrong + bad + _overlaps(values, repos)
    if problems:
        raise Invalid(*problems)
    return Config(values, {*given, *(f"repos.{name}.{key}" for name, repo in listed.items() for key in repo)}, repos, keys)


# @spec CONFIG-050, CONFIG-051, CONFIG-052
def _machines(listed):
    """({name: its key}, what is wrong with them)"""
    if not isinstance(listed, dict):
        return {}, ["machines must be a table for each other machine, written [machines.<name>]"]
    keys, problems = {}, []
    for name, machine in listed.items():
        where = f"machines.{_shown(name)}"
        if not is_name(name) or name == MAIN:
            problems.append(f"{where}: a machine's name is 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit, and not {MAIN}, which is this one")
        if not isinstance(machine, dict):
            problems.append(f"{where} must be a table, written [{where}]")
            continue
        problems += [f"{where}.{_shown(key)} is not a key this version knows" for key in machine if key != "key"]
        if not is_ssh_key(machine.get("key")):
            problems.append(f"{where}.key must be the machine's public key as it was printed there: ssh-ed25519 and the 68 characters after it")
        elif same := next((other for other, key in keys.items() if key == machine["key"]), None):
            problems.append(f"machines.{same} and {where} have the same key")
        else:
            keys[name] = machine["key"]
    return keys, problems


def is_ssh_key(text):
    return isinstance(text, str) and SSH_KEY.fullmatch(text) is not None


def is_address(text):
    return isinstance(text, str) and ADDRESS.fullmatch(text) is not None


def is_port(number, least=1):
    return type(number) is int and least <= number <= 65535


# @spec CONFIG-040, CONFIG-041, CONFIG-042, CONFIG-043
def _repos(listed, lab):
    """({name: its path and its lists}, what is wrong with them)"""
    if not isinstance(listed, dict):
        return {}, ["repos must be a table for each repo, written [repos.<name>]"]
    repos, problems = {LAB: {"path": lab, **{key: [] for key in LISTS}, **dict.fromkeys(OWN_WAY)}}, []
    for name, repo in listed.items():
        where = f"repos.{_shown(name)}"
        if not is_name(name):
            problems.append(f"{where}: a repo's name is 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit")
        if not isinstance(repo, dict):
            problems.append(f"{where} must be a table, written [{where}]")
            continue
        problems += [f"{where}.{_shown(key)} is not a key this version knows" for key in repo if key not in ("path", *LISTS, *OWN_WAY)]
        if name == LAB and "path" in repo:
            problems.append(f"{where} is the lab repo, whose folder is paths.lab; it takes no path here")
        elif name != LAB and "path" not in repo:
            problems.append(f"{where}.path is missing")
        elif name != LAB and not _plain_path(repo["path"]):
            problems.append(f"{where}.path must be a plain absolute path at least two folders deep, such as /home/alex/src/{name if is_name(name) else 'shop'}")
        problems += [f"{where}.{key} must be a list of paths in the repo; each may end in /**" for key in LISTS
                     if not (isinstance(repo.get(key, []), list) and all(map(is_scope, repo.get(key, []))))]
        # @spec CONFIG-057, CONFIG-058
        if "skill" in repo and not is_skill(repo["skill"]):
            problems.append(f"{where}.skill must be the name of a skill in the repo: up to 64 lower-case letters, digits and single hyphens between them")
        problems += [f"{where}.{key} must be one line of at most {MOST_WORDS} characters that can be seen" for key in ("prepare", "landing") if key in repo and not _one_line(repo[key])]
        repos[name] = {"path": lab if name == LAB else repo.get("path"), **{key: repo.get(key, []) for key in LISTS}, **{key: repo.get(key) for key in OWN_WAY}}
    return repos, problems


# @spec CONFIG-005, CONFIG-006, CONFIG-007, CONFIG-009, CONFIG-010
def _judge(values):
    problems = []

    accounts = {key: values[key] for key in ("owner.account", "agent.account", "reader.account", "main.account") if key in values}
    for key, account in accounts.items():
        if not (isinstance(account, str) and ACCOUNT.fullmatch(account)):
            problems.append(f"{key} is not a Linux account name")
        elif account == "root":
            problems.append(f"{key} may not be root")
    for one, two, why in (("owner.account", "agent.account", "an agent with your account could approve its own work"),
                          ("owner.account", "reader.account", "what agents write would be read by a program with all your rights"),
                          ("agent.account", "reader.account", "an agent could judge its own work")):
        if one in accounts and two in accounts and accounts[one] == accounts[two]:
            problems.append(f"{one} and {two} are the same; {why}")

    problems += [f"{key} must be a model's name as Claude Code takes it, such as {KEYS[key]}" for key in ("reader.model", *(f"models.{role}" for role in ROLES))
                 if key in values and not _model(values[key])]  # @spec CONFIG-013, CONFIG-044
    offered = values.get("models.offered", [])
    if not isinstance(offered, list) or not all(map(_model, offered)):
        problems.append("models.offered must be a list of models' names as Claude Code takes them")

    problems += [f"{key} must be a plain absolute path at least two folders deep, such as {KEYS[key]}" for key in PATHS if key in values and not _plain_path(values[key])]

    if "page.port" in values and not is_port(values["page.port"], 1024):
        problems.append("page.port must be a whole number from 1024 to 65535")

    # @spec CONFIG-056
    for key, says, good in (("main.address", "the main machine's name or address, without an account or a port", is_address),
                            ("main.host_key", "the main machine's public host key: ssh-ed25519 and the 68 characters after it", is_ssh_key),
                            ("main.calls_this", f"the name that the main machine has for this one, 1 to 50 lower-case letters, digits and hyphens, and not {MAIN}", lambda v: is_name(v) and v != MAIN),
                            ("main.port", "a whole number from 1 to 65535", is_port)):
        if key in values and not good(values[key]):
            problems.append(f"{key} must be {says}")

    if "owner.name" in values:
        name = values["owner.name"]
        if not (isinstance(name, str) and name.strip() and len(name) <= 100 and not _has_control(name)):
            problems.append("owner.name must be 1 to 100 characters, not blank, with no control characters")
    return problems


# @spec CONFIG-008, CONFIG-042
def _overlaps(values, repos):
    places = [(f"the config file's own folder, {FOLDER},", FOLDER), *((key, values[key]) for key in PATHS if key in values),
              *((f"repos.{name}.path", repo["path"]) for name, repo in repos.items() if name != LAB)]
    places = [(name, path) for name, path in places if _plain_path(path)]
    return [f"{one} and {two} overlap; each needs a folder of its own" for i, (one, a) in enumerate(places) for two, b in places[i + 1:]
            if (a + "/").startswith(b + "/") or (b + "/").startswith(a + "/")]


def _model(name):
    return isinstance(name, str) and MODEL.fullmatch(name) is not None


def _plain_path(path):
    if not isinstance(path, str) or not path.startswith("/") or _has_control(path):
        return False
    parts = path[1:].split("/")
    return len(parts) >= 2 and not any(part in ("", ".", "..") for part in parts)


def _has_control(text):
    return any(unicodedata.category(c) == "Cc" for c in text)


def _one_line(value):
    return isinstance(value, str) and 0 < len(value) <= MOST_WORDS and "\n" not in value and not text_problem(value)


def _shown(key):
    """A key from the file, safe to print."""
    return "".join(c if c.isprintable() else "?" for c in key)
