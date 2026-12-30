"""How the main machine's sshd lets other machines in: its two files, whether sshd takes them as they are meant, and ending connections. Runs as root.

Design: docs/intent/machines/machines-design.md, "The door"
"""
import contextlib
import glob
import os
import re
import shutil
import signal
import sys
import time
from pathlib import Path

from . import config
from .system import BOOTED, PROGRAM, Failed, Refused, account, put, run

PROC = Path("/proc")
PLACES = "/usr/sbin:/usr/bin:/sbin:/usr/local/sbin"
ETC = "/etc/ssh"
MAIN = ETC + "/sshd_config"
CONF = "/etc/ssh/sshd_config.d/00-lid-homelab.conf"
KEYS = config.FOLDER + "/machines.keys"
FILES = (KEYS, CONF)  # in the order in which they are written: a key that goes is shut out by the first of them
SETTINGS = {
    "AuthorizedKeysFile": KEYS,
    "AuthenticationMethods": "publickey",
    "PubkeyAuthentication": "yes",
    "PubkeyAcceptedAlgorithms": "ssh-ed25519",
    "AuthorizedKeysCommand": "none",
    "AuthorizedPrincipalsFile": "none",
    "AuthorizedPrincipalsCommand": "none",
    "TrustedUserCAKeys": "none",
    "ForceCommand": "none",
    "ChrootDirectory": "none",
    "DisableForwarding": "yes",
    "PermitTTY": "no",
    "PermitTunnel": "no",
    "PermitUserRC": "no",
    "SetEnv": "SHLVL=1",
    "MaxSessions": "30",
    "ClientAliveInterval": "15",  # @spec MACHINES-028
    "ClientAliveCountMax": "4",
}
KEYWORD = re.compile(r'\s*"?([A-Za-z0-9]+)"?\s*=?\s*(.*)', re.S)
# What a Match may ask that is the same for every connection of an account. Whatever else it asks, known here or not, may hold for some of them only.
ALWAYS = {"all", "user", "group", "invalid-user", "version"}
HARMLESS = re.compile(r"LANG|LANGUAGE|LC_[A-Z*?]+|COLORTERM|NO_COLOR|TERM|TZ|GIT_PROTOCOL")  # what the other side may put into the environment


def texts(agent, machines):
    """{file: what it has to hold, or None where it is not to be there}"""
    if not machines:
        return dict.fromkeys(FILES)
    keys = "".join(f"restrict,command=\"{PROGRAM} door '{key}'\" {key} {name}\n" for name, key in machines.items())
    conf = "".join(f"    {key} {value}\n" for key, value in SETTINGS.items()) + "    AcceptEnv TZ\n"  # one that does no harm, in place of all that hold for everybody
    return {KEYS: "# Written by lid-homelab from its config: sudo lid-homelab machine add, and machine remove\n" + keys,
            CONF: "# Written by lid-homelab. Other machines ask this one for work, and may do nothing else here.\n"
                  f"Match User {agent}\n{conf}Match all\n"}


def now(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="surrogateescape")
    except FileNotFoundError:
        return None


# @spec MACHINES-020, MACHINES-021, MACHINES-022, MACHINES-013, MACHINES-050, INSTALL-088
def let_in(made, agent, machines, again=False):
    """Have sshd let in these machines, {name: key}, and no other. A key that is not among them goes first, with every connection. Where sshd does not take
    the rest as it is meant, all else is as before.
    again: end the connections and have it read its files also where these are right already, since whoever wrote them may have been stopped before that."""
    want, before, late = texts(agent, machines), {path: now(path) for path in FILES}, ()
    if foreign := [path for path in FILES if before[path] is not None and path not in made.paths]:
        raise Refused(f"{foreign[0]} is there already, and this did not make it")
    lines = (before[KEYS] or "").splitlines(keepends=True)
    if gone := [line for line in lines if not line.startswith("#") and line not in (want[KEYS] or "")]:
        before[KEYS] = "".join(line for line in lines if line not in gone)
        write(made, before)
    if gone or again:
        try:
            end_connections(agent)
        except Failed as e:
            late = e.args
    try:
        write(made, want)
        if machines and (problems := wrong(agent)):
            raise Refused(*problems)
        if want != before or gone or again or machines:
            read_again()
    except BaseException as e:
        write(made, before)
        with contextlib.suppress(Failed):
            read_again()
        if late and isinstance(e, (Refused, Failed)):
            raise Failed(*late, *e.args) from None
        raise
    if late:
        raise Failed(*late)


def lets_in(key):
    return bool(key) and key in (now(KEYS) or "")


def write(made, files):
    for path in FILES:
        if files[path] is None:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)
            if made.paths.pop(path, None):
                made.write()
        elif files[path] != now(path):
            if not os.path.isdir(os.path.dirname(path)):
                raise Refused(f"there is no folder {os.path.dirname(path)}. Is an ssh server installed here? It is needed, and has to read the files of that folder")
            made.add(path, "program")
            put(path, files[path])


def wrong(agent):
    """What keeps sshd from letting in the machines as the agent account, and nobody and nothing else."""
    program = shutil.which("sshd", path=PLACES)
    if not program:
        return ["there is no ssh server here, and other machines come in through one; install openssh-server"]
    if said := mistake():
        return [f"sshd does not take its configuration: {said}"]
    shown = run(program, "-T", "-C", f"user={agent},host=machine.invalid,addr=192.0.2.1,laddr=192.0.2.2,lport=22,rdomain=").stdout
    return judged(shown, agent, run("id", "-Gn", agent).stdout.split()) or from_some_places(agent)


# @spec MACHINES-049
def from_some_places(agent):
    """What is wrong with what may hold for some connections of the agent account, and not for the one that sshd was asked about."""
    early = True  # the first value that sshd reads holds, except that AcceptEnv adds to what is there
    for path, keyword, words, asks in read_by_sshd(MAIN):
        if os.path.realpath(path) == os.path.realpath(CONF):
            early = False
        elif {name for name, _ in asks} <= ALWAYS or not all(among(value, agent) for name, value in asks if name == "user"):
            pass
        elif early:
            return [f"{path} has a Match on where a connection comes from or goes to, and sshd reads it before {CONF}, so other settings may hold for {agent} from some places. "
                    f"Move the Match into a file of {os.path.dirname(CONF)} whose name comes after {os.path.basename(CONF)}"]
        elif keyword == "acceptenv" and (other := [word for word in words if not HARMLESS.fullmatch(word)]):
            return [f"{path} has AcceptEnv {' '.join(other)} in a Match on where a connection comes from or goes to. With that another machine could have the shell here run its own commands, "
                    f"where the Match holds for {agent}. Take it out, or have the Match leave {agent} out: User *,!{agent}"]
    return []


def read_by_sshd(path, around=(), depth=0):
    """(file, keyword, the words behind it, what has to hold for it: [(name, value)]) of each line, in the order in which sshd reads them.
    around: what has to hold for all of this file, which was included."""
    asks = around
    for line in Path(path).read_text(encoding="utf-8", errors="surrogateescape").split("\n"):
        if not (m := KEYWORD.match(line)):
            continue
        keyword, words = m[1].lower(), words_of(m[2])
        if keyword == "match":
            asks = (*around, *asked(words))
        yield path, keyword, words, asks
        if keyword == "include" and depth < 16:  # as deep as sshd goes
            for pattern in words:
                for name in sorted(glob.glob(os.path.join(ETC, pattern))):
                    yield from read_by_sshd(name, asks, depth + 1)


def words_of(text):
    """The words of a line, as sshd tells them apart: quotes of both kinds, a backslash before a quote or a blank, and a comment where a word could begin."""
    words, word, quote, i = [], None, "", 0
    while i < len(text):
        c, after = text[i], text[i + 1:i + 2]
        if c == "\\" and after and (after in "\"'\\" or after == " " and not quote):
            word, i = (word or "") + after, i + 1
        elif quote or c in "\"'":
            if c == (quote or c):
                word, quote = word or "", "" if quote else c
            else:
                word += c
        elif c in " \t\r\f":
            words, word = words + [word] * (word is not None), None
        elif c == "#" and word is None:
            break
        else:
            word = (word or "") + c
        i += 1
    return words + [word] * (word is not None)


def asked(words):
    """[(name, value)] of the words behind Match, with or without = between them."""
    asks, words = [], list(words)
    while words:
        name, _, value = words.pop(0).partition("=")
        while not value and words and name.lower() not in ("all", "invalid-user"):
            value = words.pop(0).removeprefix("=")
        asks.append((name.lower(), value))
    return asks


def among(patterns, name):
    """Whether a list of patterns, some of them with ! for whom it leaves out, has a name."""
    out, in_ = ([p.removeprefix("!") for p in patterns.split(",") if p.startswith("!") == no] for no in (True, False))
    return any(fits(p, [name]) for p in in_) and not any(fits(p, [name]) for p in out)


# @spec MACHINES-022
def judged(shown, agent, groups):
    """What is wrong with the settings that sshd shows for the agent account."""
    holds = {}
    for line in shown.splitlines():
        key, _, value = line.partition(" ")
        holds.setdefault(key.lower(), []).append(value.strip())
    problems = [f"sshd takes {key} for {agent} to be {' '.join(holds.get(key.lower(), ['unset']))} and not {value}. Something that it reads before {CONF} says so, or it does not read that file: "
                f"/etc/ssh/sshd_config has to say Include {os.path.dirname(CONF)}/*.conf above everything else"
                for key, value in SETTINGS.items() if holds.get(key.lower()) != [value]][:1]
    if holds.get("usepam") != ["yes"]:
        problems.append(f"sshd has UsePAM {' '.join(holds.get('usepam', ['no']))}, and without PAM it lets no account in that has no password, as {agent}")
    if other := [name for line in holds.get("acceptenv", []) for name in line.split() if not HARMLESS.fullmatch(name)]:
        problems.append(f"sshd takes AcceptEnv {' '.join(other)} from {agent}, with which another machine could have the shell here run its own commands. The Match that says so has to leave {agent} out")
    if holds.get("refuseconnection", ["no"]) != ["no"]:
        problems.append(f"sshd refuses every connection of {agent}: RefuseConnection")
    listed = {key: [pattern for line in holds.get(key, []) for pattern in line.split()] for key in ("allowusers", "denyusers", "allowgroups", "denygroups")}
    if listed["allowusers"] and not any(fits(pattern.partition("@")[0], [agent]) for pattern in listed["allowusers"]):
        problems.append(f"sshd's AllowUsers leaves out {agent}, as which other machines come in; add it there")
    if any("@" not in pattern and fits(pattern, [agent]) for pattern in listed["denyusers"]):
        problems.append(f"sshd's DenyUsers shuts out {agent}, as which other machines come in")
    if listed["allowgroups"] and not any(fits(pattern, groups) for pattern in listed["allowgroups"]):
        problems.append(f"sshd's AllowGroups leaves out {agent}, as which other machines come in; add the group {agent} there")
    if any(fits(pattern, groups) for pattern in listed["denygroups"]):
        problems.append(f"sshd's DenyGroups shuts out {agent}, as which other machines come in")
    return problems


def fits(pattern, names):
    """Whether a pattern of sshd's, in which * and ? stand for others, is one of these names."""
    form = "".join({"*": ".*", "?": "."}.get(c, re.escape(c)) for c in pattern)
    return any(re.fullmatch(form, name, re.S) for name in names)


# @spec MACHINES-014
def read_again():
    """Have sshd read its files. One that is started anew for each connection does so by itself. On some systems one that finds a mistake in them ends."""
    if os.path.isdir(BOOTED):
        for unit in ("ssh.service", "sshd.service"):
            if run("systemctl", "is-active", "--quiet", unit, ok=range(256)).returncode == 0:
                if said := mistake():
                    print(f"sshd goes on with the settings that it has, since it does not take what its files say now: {said}", file=sys.stderr)
                else:
                    run("systemctl", "reload", unit, timeout=60)
                return


def mistake():
    """What sshd says against its configuration, or nothing."""
    p = run(shutil.which("sshd", path=PLACES) or "false", "-t", ok=range(256))
    return p.returncode and (" ".join(p.stderr.split())[-600:] or f"sshd -t ended with status {p.returncode}")


def connections(uid):
    """{process of the system's sshd that serves this account: when it began}"""
    def look(folder):
        """When this process began, if it is one, or None."""
        for last in (False, True):
            try:
                about = dict(line.partition(":\t")[::2] for line in (folder / "status").read_text(errors="replace").splitlines())
                if str(uid) not in about["Uid"].split() or about["State"][0] in "ZX":
                    return None
                name = os.path.basename(os.readlink(folder / "exe").removesuffix(" (deleted)"))
                return (folder / "stat").read_text(errors="replace").rpartition(")")[2].split()[19] if name in ("sshd", "sshd-session") and os.stat(folder / "exe").st_uid == 0 else None
            except PermissionError:  # as of one that ends just now, in a container
                if last:
                    raise Failed(f"the processes of the account with the number {uid} cannot be looked at, so its ssh connections cannot be told") from None
                time.sleep(0.1)
            except (OSError, KeyError, IndexError):  # it has ended
                return None
    return {int(folder.name): began for folder in PROC.glob("[0-9]*") if (began := look(folder))}


# @spec MACHINES-005
def end_connections(agent):
    """End those that are there. The key that they came with is out already, so nobody comes in that way again, and what a session starts meanwhile is let be."""
    if (who := account(agent)) is None:
        return
    for again in (False, True):  # the key of one may have been looked at just before it went
        if again:
            time.sleep(1)
        there = connections(who.pw_uid)
        for how in (signal.SIGTERM, signal.SIGKILL):
            for pid in there:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, how)
            for _ in range(50):
                if not (there := {pid: began for pid, began in connections(who.pw_uid).items() if there.get(pid) == began}):
                    break
                time.sleep(0.1)
        if there:
            raise Failed(f"ssh connections of {agent} could not be ended: {' '.join(map(str, there))}")
