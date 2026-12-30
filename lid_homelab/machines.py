"""Other machines that run agents' sessions for the main one: the door that lets their requests in, the connection that they keep, and the commands
that add and remove one.

Design: docs/intent/machines/machines-design.md
"""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import select
import shlex
import socket
import stat
import subprocess
import tempfile
import threading
import time
import tomllib
from pathlib import Path

from . import config, install, sshd, wire
from .desk import DOORS
from .record import MAIN
from .system import BOOTED, Failed, Refused, only_one, put, run

HOST_KEY = "/etc/ssh/ssh_host_ed25519_key.pub"
FIRST_LINE = 30                      # seconds a request has to come in
SOON, LATER, REFUSED = 2, 30, 60     # seconds before the main machine is tried again: at first, at most, and while it refuses the key
SILENT = ("-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4")  # sshd's file says the same for the other end
KEY = ".ssh/lid-homelab"             # in the agent account's home


# ---- The door, on the main machine ----

class Ends:
    """The two ends that sshd gives a command, used as one connection."""

    def __init__(self, source, to):
        self.source, self.to, self.limit = source, to, None

    def settimeout(self, limit):
        self.limit = limit

    def recv(self, size):
        if not select.select([self.source], [], [], self.limit)[0]:
            raise TimeoutError
        return os.read(self.source, size)

    def sendall(self, data):
        left = memoryview(data)
        while left:
            left = left[os.write(self.to, left):]


@contextlib.contextmanager
def place(folder, key):
    """Whether one of the places that a key has is free. It is held while this lasts, and freed by the system when the program ends in any way."""
    folder.mkdir(mode=0o700, exist_ok=True)
    name = hashlib.sha256(key.encode(errors="replace")).hexdigest()[:16]
    for n in range(DOORS):
        with open(folder / f"{name}.{n}", "wb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                continue
            yield True
            return
    yield False


# @spec MACHINES-023, MACHINES-024, MACHINES-025, MACHINES-026, MACHINES-027
def door(key, work, path=wire.SOCKET, source=0, to=1):
    """Pass one request on to the desk, with the key that opened this door in it, and the answer back."""
    outside = Ends(source, to)
    with contextlib.suppress(OSError), contextlib.ExitStack() as held:
        def refuse(why):
            wire.send(outside, {"refused": [why]})
        if not held.enter_context(place(Path(work, ".doors"), key)):
            return refuse(f"{DOORS} requests of this machine are open on the main machine; end some first")
        try:
            doc, rest = wire.read_line(outside, FIRST_LINE)
        except wire.Broken as e:
            return refuse(str(e))
        desk = held.enter_context(socket.socket(socket.AF_UNIX))
        try:
            desk.connect(path)
        except OSError as e:
            return refuse(f"the desk cannot be reached on the main machine: {e.strerror}. There: systemctl status lid-homelab-desk")

        def inward():
            with contextlib.suppress(OSError):  # the desk may answer without reading to the end
                desk.sendall((json.dumps({**doc, "machine": key}, ensure_ascii=False) + "\n").encode(errors="replace") + rest)
                while piece := os.read(source, wire.PIECE):
                    desk.sendall(piece)
                desk.shutdown(socket.SHUT_RDWR)  # whoever asked has gone; what the desk has said already can still be read
        threading.Thread(target=inward, daemon=True).start()
        while piece := desk.recv(wire.PIECE):
            outside.sendall(piece)


# ---- The connection, on another machine ----

class Main:
    """The main machine, as `wire.ask` takes it in place of the path of the desk's socket. The hands keep the connection; everybody else's requests go through it."""

    def __init__(self, cfg, home=None, ssh="/usr/bin/ssh"):
        self.address, self.name, self.ssh = cfg.main, cfg["main.calls_this"], ssh
        self.folder, self.host_key = Path(cfg["paths.work"], ".main"), cfg["main.host_key"]
        self.key = Path(home or os.path.expanduser("~"), KEY)
        self.where = ("-p", str(cfg["main.port"]), "-l", cfg["main.account"])
        self.up = False

    # @spec MACHINES-040, MACHINES-041
    def command(self, *more):
        """ssh with all that it is to know: nothing comes from a file of settings, an agent or a question. Run in the folder of the socket, whose whole path
        can be longer than a socket's may be."""
        options = {"IdentityFile": self.key, "IdentitiesOnly": "yes", "IdentityAgent": "none", "PreferredAuthentications": "publickey", "BatchMode": "yes",
                   "KnownHostsCommand": f"/usr/bin/echo main {self.host_key}", "UserKnownHostsFile": "/dev/null", "GlobalKnownHostsFile": "/dev/null",
                   "HostKeyAlias": "main", "HostKeyAlgorithms": "ssh-ed25519", "StrictHostKeyChecking": "yes", "UpdateHostKeys": "no",
                   "CanonicalizeHostname": "no", "ConnectTimeout": "20", "LogLevel": "ERROR"}
        return [self.ssh, "-F", "none", "-T", "-a", "-x", "-e", "none", *(arg for key, value in options.items() for arg in ("-o", f"{key}={value}")), *SILENT, "-S", "ssh", *self.where, *more]

    def begin(self, command, **more):
        return subprocess.Popen(command, cwd=self.folder, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": str(self.key.parent.parent)}, **more)

    def connected(self):
        with contextlib.suppress(OSError):
            fd = os.open(self.folder, os.O_PATH | os.O_DIRECTORY)
            try:
                with socket.socket(socket.AF_UNIX) as s:
                    s.settimeout(5)
                    s.connect(f"/proc/self/fd/{fd}/ssh")
                    return True
            finally:
                os.close(fd)
        return False

    def why(self):
        """Why there is no connection."""
        try:
            return (self.folder / "why").read_text()
        except OSError:
            return f"this machine has no connection to the main one, at {self.address}. Look at what keeps it: systemctl status lid-homelab-hands"

    # @spec MACHINES-042, MACHINES-043
    @contextlib.contextmanager
    def open(self):
        """A connection to the desk, inside the one that the hands keep."""
        if not self.connected():
            raise wire.Away(self.why())
        ours, theirs = socket.socketpair()
        with ours, tempfile.TemporaryFile() as said:
            with theirs:  # no program but the hands connects by itself: without theirs, this one ends at once
                p = self.begin(self.command("-o", "ControlMaster=no", "-o", "ProxyCommand=/bin/false", self.address, "door"), stdin=theirs, stdout=theirs, stderr=said)
            try:
                yield ours
            except wire.Broken as e:
                raise wire.Cut(f"the connection to the main machine broke: {last_line(said) or e}") from None
            finally:
                ours.close()
                end(p, 5)

    # @spec MACHINES-042, MACHINES-044, MACHINES-045, MACHINES-046, MACHINES-048
    def keep(self, stop, log):
        """Keep the connection for as long as the hands run."""
        told, pause = None, SOON
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):  # one that is left of hands that were ended in the middle
            self.begin(self.command("-O", "exit", self.address), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(10)
        while not stop.is_set():
            self.up = False
            try:
                self.folder.mkdir(mode=0o700, exist_ok=True)
                reason, refused = self.hold(stop, lambda: told and log("connected to the main machine"))
            except OSError as e:
                reason, refused = f"this machine cannot keep a connection to the main one: {e}", False
            if self.up:
                told, pause = None, SOON
            if stop.is_set():
                break
            with contextlib.suppress(OSError):
                put_text(self.folder / "why", reason)
            if reason != told:
                log(reason)
                told = reason
            stop.wait(REFUSED if refused else pause)
            pause = min(pause * 2, LATER)
        with contextlib.suppress(OSError):
            put_text(self.folder / "why", "the service that keeps the connection to the main machine does not run: systemctl status lid-homelab-hands")

    def hold(self, stop, connected):
        """Make the connection and wait for its end. Returns what `reason` does."""
        socket_of = self.folder / "ssh"
        socket_of.unlink(missing_ok=True)
        with tempfile.TemporaryFile() as said:
            p = self.begin(self.command("-N", "-M", "-o", "ControlPersist=no", self.address), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said)
            try:
                while p.poll() is None and not stop.wait(1 if self.up else 0.1):
                    if self.up and not socket_of.is_socket():
                        with contextlib.suppress(subprocess.TimeoutExpired):  # ssh takes it away itself before it ends
                            p.wait(2)
                            break
                        return f"the connection to the main machine cannot be used any more: {socket_of} is gone", False
                    if not self.up and self.connected():
                        self.up = True
                        (self.folder / "why").unlink(missing_ok=True)
                        connected()
            finally:
                end(p, 0)
            return self.reason(last_line(said))

    def reason(self, said):
        """(what ssh said when it ended, in words that help, whether the main machine refused the key)"""
        if "Permission denied" in said:
            return (f"the main machine, at {self.address}, does not know this machine's key yet. There: sudo lid-homelab machine add {self.name} {shlex.quote(public_half(self.key))}", True)
        if "Host key verification failed" in said:
            return f"what answers at {self.address} has another ssh host key than main.host_key in {config.SYSTEM_PATH}, so nothing was sent to it", False
        return f"the main machine, at {self.address}, cannot be reached: {said or 'the connection ended'}", False


def public_half(key):
    try:
        return " ".join(Path(f"{key}.pub").read_text(encoding="utf-8").split()[:2])
    except (OSError, ValueError):
        return "<the key in this machine's " + KEY + ".pub>"


def last_line(file):
    file.seek(0)
    lines = [line.strip() for line in file.read().decode(errors="replace").splitlines() if line.strip()]
    return "".join(c for c in lines[-1] if c.isprintable())[:300] if lines else ""


def put_text(path, text):
    new = path.with_name(path.name + ".new")
    new.write_text(text)
    new.replace(path)


def end(p, patience):
    """Wait for a program, and end it when it does not end by itself."""
    for stop in (None, p.terminate, p.kill):
        if stop:
            stop()
            patience = 5
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(patience or 0.01)
            return


def way_to_desk(cfg):
    """What `wire.ask` takes as its path on this machine."""
    return wire.SOCKET if cfg.main is None else Main(cfg)


# ---- The owner's commands, on the main machine ----

def named(name):
    if not config.is_name(name) or name == MAIN:
        raise Refused(f"{name}: a machine's name is 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit, and not {MAIN}, which is this one")


# @spec MACHINES-001, MACHINES-002, MACHINES-003
def invite(cfg, name, address=None, port=None, environ=os.environ, host_key=HOST_KEY):
    """The command to run on another machine."""
    named(name)
    came = environ.get("SSH_CONNECTION", "").split()
    notes = []
    if address is None:
        if len(came) != 4:
            raise Refused("this does not run in an ssh session, which would tell the address of this machine; say which one the other machine can reach, with --address")
        address = came[2]
    if port is None:
        port = int(came[3]) if len(came) == 4 and came[3].isdecimal() else 22
        if len(came) != 4:
            notes.append("It takes this machine's ssh port to be 22; if it is another, say so with --port.")
    try:
        shown = " ".join(Path(host_key).read_text(encoding="utf-8").split()[:2])
    except (OSError, ValueError) as e:
        raise Refused(f"this machine's ssh host key cannot be read, and the other machine has to know it: {e}. Is an ssh server installed here?") from None
    if not config.is_ssh_key(shown):
        raise Refused(f"{host_key} holds no Ed25519 host key; make the usual ones with: sudo ssh-keygen -A")
    if not config.is_address(address) or not config.is_port(port):
        raise Refused(f"{address}, port {port}, is not an address that ssh takes")
    command = ["sudo", "./install.sh", "--main", address, "--host-key", shown, "--as", name]
    command += (["--port", str(port)] if port != 22 else []) + (["--account", cfg["agent.account"]] if cfg["agent.account"] != "lidagent" else [])
    return "\n".join([f"Run this on {name}, in a checkout of the same version as here:", f"  {shlex.join(command)}", *notes,
                      "It prints what to run here after that, to let its key in."])


# @spec MACHINES-006
def with_machine(text, name, key):
    """The config file's text with one machine more."""
    return checked(text, text + ("" if text.endswith("\n") or not text else "\n") + f'\n[machines.{name}]\nkey = "{key}"\n', lambda doc: {**doc, "machines": {**doc.get("machines", {}), name: {"key": key}}},
                   f'add a table [machines.{name}] with key = "{key}"')


# @spec MACHINES-006
def without_machine(text, name):
    """The config file's text with one machine less."""
    lines = text.splitlines(keepends=True)
    head = re.compile(rf"""\s*\[\s*machines\s*\.\s*["']?{re.escape(name)}["']?\s*\]\s*(#.*)?""")
    begin = next((n for n, line in enumerate(lines) if head.fullmatch(line.strip())), len(lines))
    end = next((n for n in range(begin + 1, len(lines)) if lines[n].lstrip().startswith("[")), len(lines))
    while end > begin + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
        end -= 1  # what stands above the next table is about that one
    if 0 < begin < len(lines) and not lines[begin - 1].strip():
        begin -= 1

    def less(doc):
        left = {other: machine for other, machine in doc.get("machines", {}).items() if other != name}
        return {**{key: value for key, value in doc.items() if key != "machines"}, **({"machines": left} if left else {})}
    return checked(text, "".join(lines[:begin] + lines[end:]), less, f"take out what it says of machines.{name}")


def checked(old, new, change, by_hand):
    try:
        if tomllib.loads(new) == change(tomllib.loads(old)):
            return new
    except ValueError:
        pass
    raise Refused(f"{config.SYSTEM_PATH} is written in a way that this cannot change safely. {by_hand[0].upper()}{by_hand[1:]} by hand, and run this again")


class Changing:
    """The config file and sshd's files, changed together or not at all."""

    def __init__(self):
        if os.geteuid() != 0:
            raise Refused("this needs root: use sudo")
        self.made = install.Made.read()
        if not self.made:
            raise Refused("nothing is installed here")
        info = os.lstat(config.SYSTEM_PATH)
        if not stat.S_ISREG(info.st_mode):
            raise Refused(f"{config.SYSTEM_PATH} is not a plain file; edit it by hand, and run sudo ./install.sh again")
        self.info, self.was = info, self.text()
        self.cfg = loaded()
        if self.cfg.main is not None:  # @spec MACHINES-009
            raise Refused(f"machine is for the main machine, at {self.cfg.main}")

    @staticmethod
    def text():
        return Path(config.SYSTEM_PATH).read_bytes().decode()  # with its line ends as they are

    def write(self, text):
        if text != self.text():
            put(config.SYSTEM_PATH, text, stat.S_IMODE(self.info.st_mode))
            os.chown(config.SYSTEM_PATH, self.info.st_uid, self.info.st_gid)

    def let_in(self, machines):
        return sshd.let_in(self.made, self.cfg["agent.account"], machines, again=True)

    @staticmethod
    def restart():
        if os.path.isdir(BOOTED):
            run("systemctl", "restart", install.name_of(install.DESK), timeout=120)

    # @spec MACHINES-007
    @contextlib.contextmanager
    def or_back(self):
        """Do all of this, or have everything as it was."""
        try:
            yield
        except BaseException as e:
            wrong = []
            for step in (lambda: self.write(self.was), lambda: self.let_in(self.cfg.machines), self.restart):
                try:
                    step()
                except (Refused, Failed, OSError) as more:
                    wrong += [str(line) for line in more.args if line not in e.args]  # what was so before this began is no news
            if isinstance(e, (Refused, Failed)):
                raise Failed(*e.args, "Everything is as it was before." if not wrong else f"And not all of it could be put back: {'; '.join(wrong)}") from None
            raise


def loaded():
    try:
        return config.load()
    except config.Invalid as e:
        raise Refused(*e.problems) from None


# @spec MACHINES-003, MACHINES-004, MACHINES-010, MACHINES-012
def add(name, key):
    named(name)
    key = " ".join(key.split()[:2])
    if not config.is_ssh_key(key):
        raise Refused("this is not the key that the other machine printed: ssh-ed25519 and the 68 characters after it, in quotes")
    with only_one():
        it = Changing()
        there = it.cfg.machines
        if there.get(name, key) != key:
            raise Refused(f"{name} is there with another key; if it was set up anew, first: sudo lid-homelab machine remove {name}")
        if same := next((other for other, its in there.items() if its == key and other != name), None):
            raise Refused(f"this is the key of {same}")
        text = it.was if name in there else with_machine(it.was, name, key)
        print(f"{name} will be let in as {it.cfg['agent.account']}, to ask for work and hand it in, and for nothing else.\n"
              "An agent can name any repo of the config in a draft, and the branch that it names is then given to that machine, with its history.", flush=True)
        with it.or_back():
            it.write(text)
            loaded()
            it.let_in({**there, name: key})
            it.restart()
    print(f"Done. {name} is there within a minute, once its agent account has done its part. To see whether it is: lid-homelab machine list")


# @spec MACHINES-005, MACHINES-010, MACHINES-011, MACHINES-012, MACHINES-013
def remove(name):
    named(name)
    with only_one():
        it = Changing()
        text = without_machine(it.was, name) if name in it.cfg.machines else it.was
        left, wrong = {other: key for other, key in it.cfg.machines.items() if other != name}, []
        for step in (lambda: it.let_in(left), lambda: it.write(text), it.restart):  # sshd first, so that a stop after it leaves nobody in
            try:
                step()
            except (Refused, Failed) as e:
                wrong += e.args
            except OSError as e:
                wrong.append(str(e))
        if wrong:
            raise Failed(*wrong, f"{name} is {'still' if sshd.lets_in(it.cfg.machines.get(name)) else 'not'} let in. Run this again once that is mended")
    print(f"Done. {name} is not let in any more. A walk that is under way there stands still; the page says which.")


# @spec MACHINES-008
def listed():
    lines = []
    for name, told in wire.ask("machines")["machines"].items():
        since = told["heard"]
        when = "not heard from since the desk was started" if since is None else f"heard from {since} second{'' if since == 1 else 's'} ago" if since < 120 else f"heard from {since // 60} minutes ago"
        lines.append((name, when + ("; it has another version of lid-homelab, so run install.sh there from the version that is here" if told["older"] else "")))
    width = max(len(name) for name, _ in lines)
    return "\n".join(f"{name:{width}}  {when}" for name, when in lines)
