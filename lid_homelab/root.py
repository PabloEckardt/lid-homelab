"""The root helper: carries out changes the owner has signed, and takes them back when they fail. Runs as root.

It believes a signature and nobody's word. Design: docs/intent/apply/apply-design.md, "The root helper"
"""
import contextlib
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import wire
from .approval import Approval
from .record import Refused, is_name, now, strict_json

STATE, SOCKET = "/var/lib/lid-homelab-root", "/run/lid-homelab-root/root.sock"
PROGRAM = ("/usr/bin/python3", "-I", "/usr/local/bin/lid-homelab")
FRESH = 600
LIMITS = {"do": 1800, "check": 600, "undo": 1800}
MOST_BYTES, MOST_FILES = 200 * 1024 * 1024, 20000
KEPT = 128 * 1024
MOST_ASKED = 4 * 1024 * 1024
ID = re.compile("[0-9a-f]{32}")
ENVIRONMENT = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "USER": "root", "LOGNAME": "root",
               "SHELL": "/bin/bash", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}
OVER = ("applied", "rolled-back", "undone", "broken", "not-begun")
PACKAGE = {"format", "epic", "walk", "commit", "do", "check", "undo", "touches", "files"}


class NotDone(Exception):
    """A step failed; the message says how."""


# ---- Files, saved and put back ----

def looks(path):
    """What a path holds, as one checksum: kinds, names, owners, modes, contents and extended attributes. None: nothing. Times are left out,
    and SELinux's labels, which are copied where the system lets them be."""
    if not os.path.lexists(path):
        return None
    total = hashlib.sha256()
    for name, info in every(path):
        what = os.readlink(name).encode(errors="surrogateescape") if stat.S_ISLNK(info.st_mode) else b""
        more = [(a, os.getxattr(name, a, follow_symlinks=False).hex()) for a in sorted(os.listxattr(name, follow_symlinks=False)) if a != "security.selinux"]
        total.update(repr((os.path.relpath(name, path), info.st_mode, info.st_uid, info.st_gid, what, more)).encode(errors="surrogateescape"))
        if stat.S_ISREG(info.st_mode):
            with open(name, "rb") as f:
                total.update(hashlib.file_digest(f, "sha256").digest())
    return total.hexdigest()


def every(path):
    """(path, lstat) of a path and all below it, in a fixed order."""
    info = os.lstat(path)
    yield path, info
    if stat.S_ISDIR(info.st_mode):
        for name in sorted(os.listdir(path)):
            yield from every(os.path.join(path, name))


# @spec APPLY-031
def check_size(paths):
    size = files = 0
    for top in paths:
        if not os.path.lexists(top):
            continue
        device = os.lstat(top).st_dev
        for name, info in every(top):
            files += 1
            size += info.st_size if stat.S_ISREG(info.st_mode) else 0
            if info.st_dev != device or os.path.ismount(name):
                raise NotDone(f"{name} is a mounted filesystem, which is not saved")
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)):
                raise NotDone(f"{name} is a device, a socket or a pipe, which is not saved")
            if size > MOST_BYTES or files > MOST_FILES:
                raise NotDone(f"what it touches is more than {MOST_BYTES // 2 ** 20} MiB or {MOST_FILES} files; name single files, and leave data out")


def copy(one, other):
    r = subprocess.run(["cp", "-a", "--reflink=auto", "-T", "--", one, other], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise NotDone(f"{one} could not be copied: {(r.stderr.strip().splitlines() or ['cp failed'])[-1][:300]}")


def clear(path):
    if os.path.isdir(path) and not os.path.islink(path):
        subprocess.run(["rm", "-rf", "--one-file-system", "--", path], check=False, stdin=subprocess.DEVNULL)
    with contextlib.suppress(FileNotFoundError, IsADirectoryError):
        os.unlink(path)


def flush(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Run:
    """One statement being carried out, and all that is kept of it. What it knows is in its folder, so it can be taken up after a stop."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.id = self.folder.name
        self.about = json.loads((self.folder / "state.json").read_text(encoding="utf-8"))

    @classmethod
    def make(cls, folder, about, package):
        """A run's folder, whole or not at all."""
        new = folder.with_name(".new-" + folder.name)
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(mode=0o700)
        if package:
            (new / "package.json").write_text(json.dumps(package), encoding="utf-8")
        (new / "state.json").write_text(json.dumps(about), encoding="utf-8")
        for name in os.listdir(new):
            flush(new / name)
        flush(new)
        os.rename(new, folder)
        flush(folder.parent)
        return cls(folder)

    def now(self, state, **more):
        """Write down where the run stands, before anything is done about it."""
        self.about |= {"state": state, "changed": now(), **more}
        new = self.folder / "state.new"
        new.write_text(json.dumps(self.about), encoding="utf-8")
        flush(new)
        os.replace(new, self.folder / "state.json")
        flush(self.folder)
        if state in ("not-begun", "rolled-back", "undone"):  # the copies have served
            for left in ("saved", "tree"):
                shutil.rmtree(self.folder / left, ignore_errors=True)

    @property
    def package(self):
        return json.loads((self.folder / "package.json").read_text(encoding="utf-8"))

    def say(self, text):
        with open(self.folder / "output", "ab") as f:
            f.write(text.encode(errors="replace"))

    # @spec APPLY-030
    def save(self):
        """Copy what the change touches, and lay out what its scripts read."""
        touches = self.package["touches"]
        check_size(touches)
        saved = self.folder / "saved"
        saved.mkdir()
        before = {}
        for n, path in enumerate(touches):
            before[path] = looks(path)
            if before[path] is not None:
                copy(path, str(saved / str(n)))
                if looks(str(saved / str(n))) != before[path]:
                    raise NotDone(f"{path} changed while it was being saved")
        tree = self.folder / "tree"
        tree.mkdir()
        for name, file in self.package["files"].items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_text(file["text"], encoding="utf-8", newline="")
            (tree / name).chmod(0o755 if file["program"] else 0o644)
        for name in ("do", "check", "undo"):
            (self.folder / name).write_text(self.package[name], encoding="utf-8", newline="")
        subprocess.run(["sync", "-f", str(saved)], check=False, stdin=subprocess.DEVNULL)
        return before

    # @spec APPLY-035, APPLY-036
    def put_back(self):
        """Bring every touched path that differs back to what was saved. Returns what could not be."""
        problems = []
        for n, (path, before) in enumerate(self.about["before"].items()):
            try:
                if looks(path) == before:
                    continue
                if before is None:
                    clear(path)
                else:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    beside = f"{os.path.dirname(path).rstrip('/')}/.lid-homelab-{self.id[:8]}-{n}"
                    clear(beside)
                    copy(str(self.folder / "saved" / str(n)), beside)
                    if os.path.isdir(path) and not os.path.islink(path) or os.path.isdir(beside) and not os.path.islink(beside):
                        clear(path)  # a folder cannot be replaced in one step
                    os.rename(beside, path)
                if looks(path) != before:
                    problems.append(f"{path} is not as it was")
            except (NotDone, OSError) as e:
                problems.append(f"{path} could not be put back: {e}")
        return problems

    # @spec APPLY-032, APPLY-034, APPLY-039
    def script(self, name, limit, program=PROGRAM):
        """Run one script. NotDone when it fails or takes too long."""
        self.say(f"\n== {name}, {now()} ==\n")
        ours = " ".join(f"'{p}'" for p in (*program, "put-back", self.id)) if name == "undo" else "false"
        line = f'put-back() {{ {ours}; }}; source "$1"' if name == "undo" else 'source "$1"'
        p = subprocess.Popen(["/bin/bash", "-eu", "-o", "pipefail", "-c", line, name, str(self.folder / name)], cwd=self.folder / "tree", env=ENVIRONMENT,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        reader = threading.Thread(target=self.listen, args=(p.stdout,), daemon=True)
        reader.start()
        late = False
        try:
            p.wait(limit)
        except subprocess.TimeoutExpired:
            late = True
        # What it left running ends with it, and is given a moment to do so.
        for what, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, what)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(wait)
            reader.join(wait)
            if p.returncode is not None and not reader.is_alive():
                break
        if late:
            self.say(f"\n== {name} was ended after {limit} seconds ==\n")
            raise NotDone(f"{name} took longer than {limit // 60} minutes")
        self.say(f"\n== {name} ended with status {p.returncode} ==\n")
        if p.returncode:
            raise NotDone(f"{name} ended with status {p.returncode}")

    def listen(self, pipe):
        """Keep the beginning and the end of what a script says."""
        first, last, lost = 0, bytearray(), 0
        with contextlib.suppress(OSError, ValueError), pipe, open(self.folder / "output", "ab", buffering=0) as f:
            while got := pipe.read1(65536):
                if first < KEPT:
                    f.write(got[:KEPT - first])
                    first, got = first + len(got), got[KEPT - first:]
                last += got
                if len(last) > 2 * KEPT:
                    lost += len(last) - KEPT
                    del last[:-KEPT]
            if len(last) > KEPT:
                lost += len(last) - KEPT
                del last[:-KEPT]
            if lost:
                f.write(f"\n== {lost} bytes left out here ==\n".encode())
            f.write(last)

    # ---- From start to end ----

    # @spec APPLY-033, APPLY-034
    def apply(self):
        try:
            before = self.save()
        except (NotDone, OSError) as e:
            return self.now("not-begun", reason=str(e))
        self.now("doing", before=before)
        try:
            self.script("do", LIMITS["do"])
            self.now("checking")
            self.script("check", LIMITS["check"])
            after = {path: looks(path) for path in before}
        except (NotDone, OSError) as e:
            return self.take_back(str(e))
        self.now("applied", after=after)

    # @spec APPLY-037
    def take_back(self, why=None):
        """Undo it. why: what went wrong, or None when the owner wants it undone."""
        self.now("undoing", why=why)
        problems = []
        try:
            self.script("undo", LIMITS["undo"])
        except (NotDone, OSError) as e:
            problems.append(str(e))
        problems += self.put_back()
        if problems:
            said = "; ".join(problems)
            self.now("broken", reason=f"{why}. Then it could not be taken back: {said}" if why else f"It could not be taken back: {said}")
        elif why:
            self.now("rolled-back", reason=why)
        else:
            self.now("undone")

    # @spec APPLY-038
    def take_up(self):
        """After a stop: nothing had been done, or nobody knows how much, and then it is taken back."""
        if self.about["state"] == "saving":
            self.now("not-begun", reason="the machine or the root helper was stopped before it began")
        elif self.about["state"] not in OVER:
            self.say(f"\n== the machine or the root helper was stopped here; found at {now()} ==\n")
            self.take_back(self.about.get("why") if self.about["state"] == "undoing" else "the machine or the root helper was stopped while it was being applied")


# ---- The helper ----

class Helper:
    def __init__(self, state, owner):
        self.state, self.owner = Path(state), owner
        self.lock = threading.Lock()
        self.busy = None  # the run being carried out
        self.ending = False

    def runs(self):
        found = []
        for path in self.state.iterdir():
            if ID.fullmatch(path.name):
                with contextlib.suppress(OSError, ValueError):
                    found.append(Run(path))
        return sorted(found, key=lambda r: (r.about["at"], r.id))

    def run(self, number):
        if not isinstance(number, str) or not ID.fullmatch(number) or not (self.state / number).is_dir():
            return None
        return Run(self.state / number)

    # @spec APPLY-025
    def key(self, given):
        """The owner's public key as the helper keeps it."""
        path = self.state / "approval.pub"
        given = " ".join(given.split()[:2])
        if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]{20,200}", given):
            raise Refused("that is not a public key of the kind that approvals are signed with")
        try:
            kept = path.read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return given, True
        if kept != given:
            raise Refused("the password's key is not the one the root helper knows. If you set a new password after losing the old one, run this and try again: "
                          "sudo lid-homelab trust")
        return kept, False

    # @spec APPLY-021, APPLY-022, APPLY-023, APPLY-024
    def begin(self, said, signature, key, package):
        """Check a signed statement and start carrying it out."""
        with self.lock:
            if self.ending:
                raise Refused("the root helper is ending; try again shortly")
            if self.busy:
                raise Refused(f"another change is being carried out, {self.busy.about['epic']}/{self.busy.about['walk']}; wait for it to end")
            kept, first = self.key(key)
            try:
                proof = bytes.fromhex(signature)
            except ValueError:
                raise Refused("the signature is not in the right form") from None
            if not Approval.ask_keygen(kept.split(), said.encode(errors="replace"), proof):
                raise Refused("the signature does not hold")
            kind, number, epic, walk, terms = self.read_statement(said)
            about = {"format": 1, "at": now(), "kind": kind, "epic": epic, "walk": walk, "state": "saving"}
            if kind == "apply":
                doc = self.read_package(package, epic, walk, terms)
                run, act = (about, doc), Run.apply
            else:
                before = self.undoes(epic, walk, terms)
                run, act = ({**about, "state": "undoing", "of": before.id}, None), None
            if first:
                put_key(self.state, kept)
            made = Run.make(self.state / number, *run)
            self.busy = before if kind == "undo" else made
            threading.Thread(target=self.carry_out, args=(made, before if kind == "undo" else None), daemon=True).start()
        return {}

    def read_statement(self, said):
        try:
            doc = strict_json(said.encode())
            kind, number, at = doc["kind"], doc["id"], datetime.strptime(doc["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            (walk, terms), = doc["walks"].items()
            right = (set(doc) == {"at", "epic", "format", "id", "kind", "walks"} and doc["format"] == 1 and kind in ("apply", "undo")
                     and ID.fullmatch(number) and is_name(doc["epic"]) and is_name(walk)
                     and set(terms) == ({"package"} if kind == "apply" else {"apply", "changed"}))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            right = False
        if not right:
            raise Refused("what was signed is not an apply or an undo of one walk")
        if abs(datetime.now(timezone.utc) - at).total_seconds() > FRESH:
            raise Refused("this was signed more than ten minutes ago; sign it again")
        if (self.state / number).exists():
            raise Refused("this statement has been used")
        return kind, number, doc["epic"], walk, terms

    def read_package(self, package, epic, walk, terms):
        if hashlib.sha256(package.encode(errors="replace")).hexdigest() != terms["package"]:
            raise Refused("the package is not the one that was signed")
        doc = strict_json(package.encode())
        if not isinstance(doc, dict) or set(doc) != PACKAGE or (doc["format"], doc["epic"], doc["walk"]) != (1, epic, walk):
            raise Refused("the package is of another walk, or not in a form this knows")
        for path in (*doc["touches"], *("/" + name for name in doc["files"])):  # signed, and still not to be taken outside its folder
            if not path.startswith("/") or path != os.path.normpath(path) or path == "/":
                raise Refused(f"{path[:200]} is not a plain path")
        return doc

    def undoes(self, epic, walk, terms):
        """The applied run that an undo is about."""
        run = self.run(terms["apply"])
        if run is None or run.about["state"] != "applied" or (run.about["epic"], run.about["walk"]) != (epic, walk):
            raise Refused(f"{epic}/{walk} is not applied")
        if not isinstance(terms["changed"], list) or not set(self.changed(run)) <= set(map(str, terms["changed"])):
            raise Refused("something has changed the same files since your page showed this; look again")
        return run

    # @spec APPLY-041
    @staticmethod
    def changed(run):
        """The touched paths that are not as the change left them."""
        return [path for path, after in run.about["after"].items() if looks(path) != after]

    # @spec APPLY-040
    def carry_out(self, run, of=None):
        """of: the applied run, when this is the owner's undo of it."""
        try:
            if of is None:
                run.apply()
            else:
                of.take_back()
                run.now(of.about["state"], **({"reason": of.about["reason"]} if of.about["state"] == "broken" else {}))
        except Exception as e:  # the disk is full, perhaps, and nothing can be written down
            traceback.print_exc(file=sys.stderr)
            with contextlib.suppress(Exception):
                run.now("broken", reason=f"the root helper failed: {type(e).__name__}; its log says how: journalctl -u lid-homelab-root")
        finally:
            with self.lock:
                self.busy = None

    def take_up(self):
        """Take back what a stop cut short. The helper answers meanwhile, and begins nothing else."""
        try:
            for run in self.runs():
                if run.about["state"] in OVER:
                    continue
                if run.about["kind"] == "undo":
                    of = self.run(run.about["of"])
                    if of.about["state"] not in OVER or of.about["state"] == "applied":
                        of.take_back()
                    run.now(of.about["state"], **({"reason": of.about["reason"]} if of.about["state"] == "broken" else {}))
                elif not any(r.about.get("of") == run.id and r.about["state"] not in OVER for r in self.runs()):
                    run.take_up()
        except Exception:
            traceback.print_exc(file=sys.stderr)
        finally:
            with self.lock:
                self.busy = None

    # ---- Requests ----

    def state_of(self, number):
        """How a run stands, and for an applied one what has been changed since."""
        run = self.run(number)
        if run is None:
            return {"state": None}
        got = {"state": run.about["state"], "reason": run.about.get("reason")}
        return got | ({"changed": self.changed(run)} if run.about["state"] == "applied" else {})

    # @spec APPLY-039
    def output(self, number):
        run = self.run(number)
        run = run and (self.run(run.about["of"]) if "of" in run.about else run)
        try:
            return {"text": (run.folder / "output").read_bytes().decode(errors="replace") if run else ""}
        except FileNotFoundError:
            return {"text": ""}

    VERBS = {"begin": ("said", "signature", "key", "package"), "state": ("id",), "output": ("id",)}

    # @spec APPLY-020
    def serve(self, conn):
        with conn, contextlib.suppress(wire.Broken):
            uid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1]
            if uid != self.owner:
                return
            try:
                doc, _ = wire.read_line(conn, 30, MOST_ASKED)
                verb = doc.pop("verb", None)
                if not isinstance(verb, str) or verb not in self.VERBS or set(doc) != set(self.VERBS[verb]) or not all(isinstance(v, str) for v in doc.values()):
                    raise Refused("the root helper does not know that request")
                got = {"begin": self.begin, "state": lambda id: self.state_of(id), "output": lambda id: self.output(id)}[verb](**doc)
                wire.send(conn, {"ok": got}, limit=30)
            except Refused as e:
                wire.send(conn, {"refused": e.problems}, limit=5)
            except wire.Broken:
                raise
            except Exception:
                traceback.print_exc(file=sys.stderr)
                wire.send(conn, {"refused": ["the root helper failed; its log says how: journalctl -u lid-homelab-root"]}, limit=5)

    def listen(self, path):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        self.listener = socket.socket(socket.AF_UNIX)
        old = os.umask(0o177)
        try:
            self.listener.bind(str(path))
        finally:
            os.umask(old)
        os.chown(path, self.owner, -1)
        self.listener.listen(16)

    def serve_all(self):
        while True:
            try:
                conn = self.listener.accept()[0]
                threading.Thread(target=self.serve, args=(conn,), daemon=True).start()
            except (OSError, RuntimeError) as e:
                if self.ending:
                    return
                print(f"a connection could not be taken: {e}", file=sys.stderr)
                time.sleep(0.1)


def put_key(state, key):
    new = Path(state) / ".approval.new"
    new.write_text(key + "\n", encoding="ascii")
    new.chmod(0o600)
    flush(new)
    os.replace(new, Path(state) / "approval.pub")
    flush(state)


def need_root(what):
    if os.geteuid() != 0:
        raise Refused(f"this needs root: sudo lid-homelab {what}")


# @spec APPLY-026
def trust(config, state=STATE):
    """Make the owner's present public key the one the helper believes."""
    need_root("trust")
    if not os.path.isdir(state):
        raise Refused("the root helper is not installed here")
    try:
        with open(Path(config["paths.state"]) / "key" / "approval.pub", encoding="ascii", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW)) as f:
            key = " ".join(f.read(1000).split()[:2])
    except (OSError, ValueError):
        raise Refused("no password is set on the page yet") from None
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]{20,200}", key):
        raise Refused("the owner's public key is not in the right form")
    put_key(state, key)
    return "The root helper now carries out what is signed with your present password."


# @spec APPLY-036
def put_back(number, state=STATE):
    """What an undo script calls. It works for a run that is being undone, and for no other."""
    need_root("put-back")
    path = Path(state) / number if ID.fullmatch(number) else None
    run = Run(path) if path and path.is_dir() else None
    if run is None or run.about["state"] != "undoing":
        raise Refused("put-back is for an undo script, while it runs")
    problems = run.put_back()
    if problems:
        raise Refused(*problems)


# @spec APPLY-062
def under_way(state=STATE):
    """The run that has not ended, as epic/walk, or None."""
    for path in Path(state).glob("*/state.json"):
        with contextlib.suppress(OSError, ValueError):
            about = json.loads(path.read_text(encoding="utf-8"))
            if ID.fullmatch(path.parent.name) and about["state"] not in OVER:
                return f"{about['epic']}/{about['walk']}"
    return None


def main(config, state=STATE, path=SOCKET):
    """Run the helper until it is told to stop."""
    need_root("root")
    from .desk import tell_systemd
    os.umask(0o022)  # for what scripts make; the helper's own folder is closed to others
    helper = Helper(state, pwd.getpwnam(config["owner.account"]).pw_uid)
    helper.busy = next((r for r in helper.runs() if r.about["state"] not in OVER), None)
    helper.listen(path)
    tell_systemd("READY=1")

    def end(*_):
        helper.ending = True
        with contextlib.suppress(OSError):
            helper.listener.shutdown(socket.SHUT_RDWR)
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, end)
    if helper.busy:
        threading.Thread(target=helper.take_up, daemon=True).start()
    helper.serve_all()
