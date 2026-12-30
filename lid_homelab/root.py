"""The root helper: carries out changes the owner has signed, and takes them back when they fail. Runs as root.

It believes a signature and nobody's word. Design: docs/intent/apply/apply-design.md, "The root helper"
"""
import base64
import contextlib
import getpass
import hashlib
import json
import os
import pwd
import re
import secrets
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import wire
from .approval import NAMESPACE, Approval, WrongPassword, check_password, keygen, must
from .record import MAIN, Refused, is_name, now, strict_json

STATE, SOCKET = "/var/lib/lid-homelab-root", "/run/lid-homelab-root/root.sock"
PROGRAM = ("/usr/bin/python3", "-I", "/usr/local/bin/lid-homelab")
FRESH = 600
LIMITS = {"do": 1800, "check": 600, "undo": 1800}
MOST_BYTES, MOST_FILES = 200 * 1024 * 1024, 20000
MOST_MARKED = 200000  # files that are looked at to tell whether something has changed since
KEPT = 128 * 1024
SPARE = 64 * 1024
TOO_MUCH = "more than is saved"
GRACE = 10
COPYING = 300
MOST_UNDOS = 2
TRUSTED = {0}  # whose folders nobody else can make lead elsewhere
CGROUPS = "/sys/fs/cgroup"
MOST_ASKED = 4 * 1024 * 1024
ID = re.compile("[0-9a-f]{32}")
ENVIRONMENT = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "USER": "root", "LOGNAME": "root",
               "SHELL": "/bin/bash", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"}
UNDOES = "LID_HOMELAB_UNDOES"  # tells put-back that an undo script calls it, which the folder may not say when the disk is full
OVER = ("applied", "rolled-back", "undone", "broken", "not-begun")
PACKAGE = {"format", "epic", "walk", "repo", "machine", "commit", "do", "check", "undo", "touches", "files"}


class NotDone(Exception):
    """A step failed; the message says how."""


class NoRoom(NotDone):
    """The disk is full."""


# ---- Files, saved and put back ----

def mount_places(mountinfo):
    """Where filesystems are mounted, from /proc/self/mountinfo, which writes some characters as octal."""
    places = [line.split(b" ")[4] for line in mountinfo.split(b"\n") if line]
    return [os.fsdecode(re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), place)) for place in places]


def mounted_in(path):
    """Where a filesystem is mounted at this path or below it, or None. The same filesystem mounted twice counts, which no device number tells."""
    return next((place for place in mount_places(Path("/proc/self/mountinfo").read_bytes()) if (place + "/").startswith(path + "/")), None)


# @spec APPLY-005
def place_of(path):
    """The path that is saved and put back for a touched one: itself, or the topmost folder on its way that is not there yet. NotDone when somebody
    else than root could make it lead elsewhere."""
    at, parts = "/", path.split("/")[1:]
    for n, part in enumerate(parts):
        info = os.lstat(at)
        if stat.S_ISLNK(info.st_mode):
            raise NotDone(f"{path}: {at} is a link; name the path it leads to, {os.path.realpath(path)}")
        if not stat.S_ISDIR(info.st_mode):
            raise NotDone(f"{path}: {at} is not a folder")
        below = os.path.join(at, part)
        last = n == len(parts) - 1 or not os.path.lexists(below)
        if info.st_uid not in TRUSTED:
            raise NotDone(f"{path}: {at} belongs to another account than root, which could put a link there; touch {at} as a whole, or leave this file out")
        if info.st_mode & 0o002 or info.st_mode & 0o020 and info.st_gid != 0:
            # In a folder like /tmp others can add names, and not replace those of root's.
            if last or not info.st_mode & stat.S_ISVTX or os.lstat(below).st_uid not in TRUSTED:
                raise NotDone(f"{path}: others than root can write in {at}, and could put a link there")
        if last:
            return below
        at = below


def looks(path):
    """What a path holds, as one checksum: kinds, names, owners, modes, contents and extended attributes. None: nothing. Times are left out,
    and SELinux's labels, which are copied where the system lets them be. More than is ever saved is not read, and equals nothing that was."""
    if not os.path.lexists(path):
        return None
    total, size, files = hashlib.sha256(), 0, 0
    for name, info in every(path):
        files += 1
        size += info.st_size if stat.S_ISREG(info.st_mode) else 0
        if size > MOST_BYTES or files > MOST_FILES:
            return TOO_MUCH
        what = os.readlink(name).encode(errors="surrogateescape") if stat.S_ISLNK(info.st_mode) else b""
        more = [(a, os.getxattr(name, a, follow_symlinks=False).hex()) for a in sorted(os.listxattr(name, follow_symlinks=False)) if a != "security.selinux"]
        total.update(repr((os.path.relpath(name, path), info.st_mode, info.st_uid, info.st_gid, what, more)).encode(errors="surrogateescape"))
        if stat.S_ISREG(info.st_mode):
            # Another account may put a pipe in its place, on which a plain open would wait for ever.
            with open(name, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    raise NotDone(f"{name} changed while it was being read")
                total.update(hashlib.file_digest(f, "sha256").digest())
    return total.hexdigest()


def mark(path):
    """A quick sign of what a path holds: as long as it is the same, nothing has changed. It reads no contents and never fails: "" when it cannot
    be told. The time that counts is the one that the system sets at every change, of contents, rights or attributes, and that nobody can set back."""
    try:
        if mounted_in(path):
            return ""
        total = hashlib.sha256()
        if os.path.lexists(path):
            for n, (name, info) in enumerate(every(path)):
                if n >= MOST_MARKED:
                    return ""
                total.update(repr((os.path.relpath(name, path), info.st_mode, info.st_uid, info.st_gid, info.st_size, info.st_ctime_ns)).encode(errors="surrogateescape"))
        return total.hexdigest()
    except OSError:
        return ""


def left_as(path):
    """What `changed` compares with later: the quick sign, and the contents where they are no more than is ever saved."""
    try:
        return [mark(path), looks(path) if not mounted_in(path) else ""]
    except (NotDone, OSError):
        return ["", ""]


# @spec APPLY-041
def is_as(path, after):
    quick, full = after
    if quick and mark(path) == quick:
        return True
    # A service may have set the same owner or label once more. Only then are contents read.
    return full not in ("", TOO_MUCH) and left_as(path)[1] == full


def every(path):
    """(path, lstat) of a path and all below it, in a fixed order, however deep."""
    left = [path]
    while left:
        name = left.pop()
        info = os.lstat(name)
        yield name, info
        if stat.S_ISDIR(info.st_mode):
            left += [os.path.join(name, n) for n in sorted(os.listdir(name), reverse=True)]


# @spec APPLY-031
def check_size(paths):
    size = files = 0
    names, elsewhere = {}, {}
    for top in paths:
        place = mounted_in(top)
        if place:
            raise NotDone(f"{place} is a mounted filesystem, which is not saved")
        if not os.path.lexists(top):
            continue
        for name, info in every(top):
            files += 1
            size += info.st_size if stat.S_ISREG(info.st_mode) else 0
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)):
                raise NotDone(f"{name} is a device, a socket or a pipe, which is not saved")
            if size > MOST_BYTES or files > MOST_FILES:
                raise NotDone(f"what it touches is more than {MOST_BYTES // 2 ** 20} MiB or {MOST_FILES} files; name single files, and leave data out")
            if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                one = info.st_dev, info.st_ino
                names[one] = names.get(one, 0) + 1
                elsewhere[one] = (name, info.st_nlink)
    for one, (name, all_of_them) in elsewhere.items():
        if names[one] < all_of_them:
            raise NotDone(f"{name} is a file with a second name outside what is touched, which would change with it")


def copy(one, other):
    try:
        r = subprocess.run(["cp", "-a", "--reflink=auto", "-T", "--", one, other], env=ENVIRONMENT, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           timeout=COPYING)
    except subprocess.TimeoutExpired:  # it waits for a pipe, perhaps, that was put in a file's place
        raise NotDone(f"{one} could not be copied within {COPYING} seconds") from None
    if r.returncode:
        said = (r.stderr.strip().splitlines() or ["cp failed"])[-1][:300]
        raise (NoRoom if "No space left" in r.stderr or "quota exceeded" in r.stderr else NotDone)(f"{one} could not be copied: {said}")


# @spec APPLY-043
def clear(path):
    """Remove a path, and never what is on a filesystem that is mounted there."""
    place = mounted_in(path)
    if place:
        raise NotDone(f"a filesystem is mounted at {place}, and what is on it is left alone")
    if os.path.lexists(path):
        subprocess.run(["rm", "-rf", "--one-file-system", "--preserve-root=all", "--", path], env=ENVIRONMENT, check=False, stdin=subprocess.DEVNULL, capture_output=True)


def restore(saved, path, beside):
    """Put a saved copy in a path's place. It is made in a folder that nobody else can enter, and gets there in one step."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    clear(beside)
    os.mkdir(beside, 0o700)
    new = beside + "/new"
    try:
        try:
            copy(saved, new)
        except NoRoom:  # what stands there now is not wanted, and may be what has filled the disk
            clear(path)
            clear(new)
            copy(saved, new)
        if os.path.isdir(path) and not os.path.islink(path) or os.path.isdir(new) and not os.path.islink(new):
            clear(path)  # a folder cannot be replaced in one step
        os.rename(new, path)
    finally:
        clear(beside)


# ---- What a script starts ----

def own_cgroup():
    """The folder of the helper's control group, which systemd lets it divide, or None where there is none."""
    with contextlib.suppress(OSError, StopIteration):
        name = next(line for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))[3:]
        folder = Path(CGROUPS + name)
        if (folder / "cgroup.kill").exists() and os.access(folder, os.W_OK):
            return folder
    return None


# @spec APPLY-042
class Group:
    """All that a script starts, in whatever session it runs. Without control groups it is the script's own session, and no more."""

    def __init__(self, parent, name):
        self.folder, self.leader = parent and parent / name, None
        if self.folder:
            self.folder.mkdir(exist_ok=True)

    def start(self, command, **more):
        if self.folder:
            command = ["/bin/sh", "-c", 'echo $$ > "$0" && exec "$@"', str(self.folder / "cgroup.procs"), *command]
        self.leader = subprocess.Popen(command, start_new_session=True, **more)
        return self.leader

    def alive(self):
        if self.leader.poll() is None:
            return True
        if self.folder:
            return "populated 1" in (self.folder / "cgroup.events").read_text()
        try:
            os.killpg(self.leader.pid, 0)
        except ProcessLookupError:
            return False
        return True

    def folders(self):
        """The group and those that the script has made in it, the inner ones last."""
        return [Path(at) for at, _, _ in os.walk(self.folder)]

    def signal(self, what):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self.leader.pid, what)
        if self.folder and what == signal.SIGKILL:
            (self.folder / "cgroup.kill").write_text("1")
        elif self.folder:
            for folder in self.folders():
                with contextlib.suppress(OSError):  # it is gone, or the process is
                    for pid in (folder / "cgroup.procs").read_text().split():
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(int(pid), what)

    def end(self):
        """End what is left, and give it a moment to end by itself first."""
        for what in (signal.SIGTERM, signal.SIGKILL):
            until = time.monotonic() + GRACE
            while self.alive():
                if what is not None:
                    self.signal(what)
                    what = None
                if time.monotonic() > until:
                    break
                time.sleep(0.02)
        left = self.alive()
        if self.folder:
            for folder in reversed(self.folders()):
                with contextlib.suppress(OSError):
                    folder.rmdir()
        if left:
            raise NotDone("something that the script started cannot be ended")


def remove(path):
    """One of the helper's own. rm goes as deep as it has to."""
    subprocess.run(["rm", "-rf", "--", str(path)], check=False, stdin=subprocess.DEVNULL, capture_output=True)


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
        self.writing, self.unwritten = threading.Lock(), False

    @classmethod
    def make(cls, folder, about, package=None):
        """A run's folder, whole or not at all."""
        new = folder.with_name(".new-" + folder.name)
        try:
            new.mkdir(mode=0o700, exist_ok=True)
            if package:
                (new / "package.json").write_text(json.dumps(package), encoding="utf-8")
            if about["state"] not in OVER:
                (new / "spare").write_bytes(os.urandom(SPARE))  # room to write down how it goes; not zeros, which some disks do not store
            (new / "state.json").write_text(json.dumps(about), encoding="utf-8")
            for name in os.listdir(new):
                flush(new / name)
            flush(new)
            os.rename(new, folder)
        except OSError as e:
            remove(new)
            raise Refused(f"the root helper cannot write in its folder: {e.strerror}") from None
        flush(folder.parent)
        return cls(folder)

    def now(self, state, **more):
        """Write down where the run stands, before anything is done about it. False when that could not be written."""
        self.about = {**self.about, "state": state, "changed": now(), **more}
        written = self.write()
        if state in ("not-begun", "rolled-back", "undone"):  # the copies have served, and make room when they go
            self.drop()
        return written

    # @spec APPLY-044
    def write(self):
        with self.writing:
            for spare in (True, False):
                try:
                    new = self.folder / "state.new"
                    new.write_text(json.dumps(self.about), encoding="utf-8")
                    flush(new)
                    os.replace(new, self.folder / "state.json")
                    flush(self.folder)
                    self.unwritten = False
                    return True
                except OSError as e:
                    why = e
                    if spare:
                        with contextlib.suppress(OSError):
                            (self.folder / "spare").unlink()
            print(f"{self.id}: {self.about['state']} cannot be written down: {why}", file=sys.stderr)
            self.unwritten = True
            return False

    def drop(self):
        for left in ("saved", "tree", "spare"):
            remove(self.folder / left)

    @property
    def package(self):
        return json.loads((self.folder / "package.json").read_text(encoding="utf-8"))

    def say(self, text):
        with contextlib.suppress(OSError), open(self.folder / "output", "ab") as f:
            f.write(text.encode(errors="replace"))

    # @spec APPLY-030
    def save(self):
        """Copy what the change touches, and lay out what its scripts read. Returns {path: what it looks like}, and the same for files that touched
        links lead to and that nobody listed."""
        places = list(dict.fromkeys(map(place_of, self.package["touches"])))
        check_size(places)
        saved = self.folder / "saved"
        saved.mkdir()
        before, linked = {}, {}
        for n, path in enumerate(places):
            before[path] = looks(path)
            if before[path] is not None:
                copy(path, str(saved / str(n)))
                if looks(str(saved / str(n))) != before[path]:
                    raise NotDone(f"{path} changed while it was being saved")
            real = os.path.realpath(path)
            if os.path.islink(path) and not os.path.isdir(real) and not any((real + "/").startswith(p + "/") for p in places):
                linked[real] = looks(real)
        tree = self.folder / "tree"
        tree.mkdir()
        for name, file in self.package["files"].items():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_text(file["text"], encoding="utf-8", newline="")
            (tree / name).chmod(0o755 if file["program"] else 0o644)
        for name in ("do", "check", "undo"):
            (self.folder / name).write_text(self.package[name], encoding="utf-8", newline="")
        subprocess.run(["sync", "-f", str(saved)], check=False, stdin=subprocess.DEVNULL)
        return before, linked

    # @spec APPLY-035, APPLY-036, APPLY-043
    def put_back(self):
        """Bring every touched path that differs back to what was saved. Returns what could not be."""
        problems = []
        places = list(enumerate(self.about["before"].items()))
        for n, (path, before) in sorted(places, key=lambda p: p[1][1] is not None):  # what is to go, first: that makes room
            try:
                place_of(path)
                place = mounted_in(path)
                if place:
                    raise NotDone(f"a filesystem is mounted at {place}, and what is on it is left alone")
                if looks(path) == before:
                    continue
                if before is None:
                    clear(path)
                else:
                    restore(str(self.folder / "saved" / str(n)), path, f"{os.path.dirname(path).rstrip('/')}/.lid-homelab-{self.id[:8]}-{n}")
                if looks(path) != before:
                    problems.append(f"{path} is not as it was")
            except (NotDone, OSError) as e:
                kept = "" if before is None else f"; its copy is {self.folder / 'saved' / str(n)}"
                problems.append(f"{path} could not be put back: {e}{kept}")
        return problems

    # @spec APPLY-046
    def linked(self):
        """Files that a touched link leads to, that nobody listed, and that are not as they were."""
        problems = []
        for path, before in self.about.get("linked", {}).items():
            with contextlib.suppress(OSError):
                if looks(path) == before:
                    continue
            problems.append(f"{path}, which a touched link leads to, is not as it was, and no copy was made because it was not listed")
        return problems

    # @spec APPLY-032, APPLY-034, APPLY-039
    def script(self, name, limit, program=PROGRAM):
        """Run one script. NotDone when it fails or takes too long."""
        self.say(f"\n== {name}, {now()} ==\n")
        ours = " ".join(f"'{p}'" for p in (*program, "put-back", self.id)) if name == "undo" else "false"
        line = f'put-back() {{ {ours}; }}; source "$1"' if name == "undo" else 'source "$1"'
        group = Group(own_cgroup(), f"script-{self.id}")
        p = group.start(["/bin/bash", "-eu", "-o", "pipefail", "-c", line, name, str(self.folder / name)], cwd=self.folder / "tree",
                        env=ENVIRONMENT | ({UNDOES: self.id} if name == "undo" else {}),
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        reader = threading.Thread(target=self.listen, args=(p.stdout,), daemon=True)
        reader.start()
        late = False
        try:
            p.wait(limit)
        except subprocess.TimeoutExpired:
            late = True
        try:
            group.end()
        finally:
            reader.join(5)
        if late:
            self.say(f"\n== {name} was ended after {limit} seconds ==\n")
            raise NotDone(f"{name} took longer than {limit // 60} minutes")
        self.say(f"\n== {name} ended with status {p.returncode} ==\n")
        if p.returncode:
            raise NotDone(f"{name} ended with status {p.returncode}")

    def listen(self, pipe):
        """Keep the beginning and the end of what a script says. It is read to its end though there may be no room for it."""
        first, last, lost = 0, bytearray(), 0
        with contextlib.suppress(OSError, ValueError), pipe:
            while got := pipe.read1(65536):
                if first < KEPT:
                    self.keep(got[:KEPT - first])
                    first, got = first + len(got), got[KEPT - first:]
                last += got
                if len(last) > 2 * KEPT:
                    lost += len(last) - KEPT
                    del last[:-KEPT]
        if len(last) > KEPT:
            lost += len(last) - KEPT
            del last[:-KEPT]
        self.keep((f"\n== {lost} bytes left out here ==\n".encode() if lost else b"") + last)

    def keep(self, said):
        with contextlib.suppress(OSError), open(self.folder / "output", "ab", buffering=0) as f:
            f.write(said)

    # ---- From start to end ----

    # @spec APPLY-033, APPLY-034
    def apply(self):
        try:
            before, linked = self.save()
        except (NotDone, OSError) as e:
            return self.now("not-begun", reason=str(e))
        if not self.now("doing", before=before, linked=linked):
            return self.now("not-begun", reason="the disk is full: the root helper cannot write down what it does")
        try:
            self.script("do", LIMITS["do"])
            self.now("checking")
            self.script("check", LIMITS["check"])
        except (NotDone, OSError) as e:
            return self.take_back(str(e))
        if not self.now("applied", after={path: left_as(path) for path in before}):
            self.take_back("the disk is full: the root helper cannot write down that it is applied")

    # @spec APPLY-037, APPLY-045
    def take_back(self, why=None):
        """Undo it. why: what went wrong, or None when the owner wants it undone."""
        begun = self.about.get("undos", 0)
        self.now("undoing", why=why, undos=begun + 1)
        problems = []
        if begun >= MOST_UNDOS:
            problems.append(f"undo was cut off {begun} times, by the change itself perhaps, and was not run again")
        else:
            try:
                self.script("undo", LIMITS["undo"])
            except (NotDone, OSError) as e:
                problems.append(str(e))
        problems += self.put_back()
        problems += self.linked()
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
        self.live = {}  # runs that this process has at hand, whose folders may be behind when the disk is full
        self.ending = False

    def runs(self):
        found = []
        for path in self.state.iterdir():
            if ID.fullmatch(path.name):
                with contextlib.suppress(OSError, ValueError):
                    found.append(self.live.get(path.name) or Run(path))
        return sorted(found, key=lambda r: (r.about.get("n", 0), r.about["at"], r.id))

    def run(self, number):
        if not isinstance(number, str) or not ID.fullmatch(number) or not (self.state / number).is_dir():
            return None
        return self.live.get(number) or Run(self.state / number)

    # @spec APPLY-025
    def key(self, given):
        """The owner's public key as root was told it, when it is the one given."""
        try:
            kept = (self.state / "approval.pub").read_text(encoding="ascii").strip()
        except FileNotFoundError:
            raise Refused("the root helper does not know your password yet. Run this once on the machine, and then try again: sudo lid-homelab trust") from None
        if kept != " ".join(given.split()[:2]):
            raise Refused("the password's key is not the one the root helper knows. If you set a new password after losing the old one, run this and try again: "
                          "sudo lid-homelab trust")
        return kept

    # @spec APPLY-028
    def knows(self, key):
        try:
            self.key(key)
        except Refused as e:
            return {"problem": str(e)}
        return {"problem": None}

    # @spec APPLY-029
    def void(self, number):
        """Mark a statement as used, unless it has been. Returns how it stands."""
        if not ID.fullmatch(number):
            raise Refused("that is not the id of a statement")
        with self.lock:
            if not (self.state / number).exists():
                Run.make(self.state / number, {"format": 1, "at": now(), "kind": "void", "epic": "", "walk": "", "state": "not-begun", "reason": "it was given up before it began"})
        return self.state_of(number)

    # @spec APPLY-021, APPLY-022, APPLY-023, APPLY-024
    def begin(self, said, signature, key, package):
        """Check a signed statement and start carrying it out."""
        with self.lock:
            if self.ending:
                raise Refused("the root helper is ending; try again shortly")
            if self.busy:
                raise Refused(f"another change is being carried out, {self.busy.about['epic']}/{self.busy.about['walk']}; wait for it to end")
            kept = self.key(key)
            try:
                proof = bytes.fromhex(signature)
            except ValueError:
                raise Refused("the signature is not in the right form") from None
            if not Approval.ask_keygen(kept.split(), said.encode(errors="replace"), proof):
                raise Refused("the signature does not hold")
            kind, number, epic, walk, terms = self.read_statement(said)
            about = {"format": 1, "at": now(), "kind": kind, "epic": epic, "walk": walk, "state": "saving", "n": max((r.about.get("n", 0) for r in self.runs()), default=0) + 1}
            if kind == "apply":
                before, run = None, (about, self.read_package(package, epic, walk, terms))
            else:
                before = self.undoes(epic, walk, terms)
                run = {**about, "state": "undoing", "of": before.id}, None
            made = Run.make(self.state / number, *run)
            self.live[made.id] = made
            if before:
                self.live[before.id] = before
            self.busy = made
            threading.Thread(target=self.carry_out, args=(made, before), daemon=True).start()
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
        if not isinstance(doc, dict) or set(doc) != PACKAGE or (doc["format"], doc["epic"], doc["walk"], doc["machine"]) != (2, epic, walk, MAIN) or not is_name(doc["repo"]):
            raise Refused("the package is for another walk or machine, or not in a form this knows")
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
        above = self.above(run)
        if above:
            raise Refused(f"{above} was applied later and touches the same files; undo that one first")
        return run

    # @spec APPLY-048
    def above(self, run):
        """An applied change that came after this one and touches the same paths, as epic/walk, or None."""
        for other in self.runs():
            if other.about["kind"] == "apply" and other.about["state"] == "applied" and other.about.get("n", 0) > run.about.get("n", 0):
                if any((a + "/").startswith(b + "/") or (b + "/").startswith(a + "/") for a in run.about["before"] for b in other.about["before"]):
                    return f"{other.about['epic']}/{other.about['walk']}"
        return None

    # @spec APPLY-041
    @staticmethod
    def changed(run):
        """The touched paths that are not as the change left them."""
        return [path for path, after in run.about["after"].items() if not is_as(path, after)]

    # @spec APPLY-040, APPLY-047
    def carry_out(self, run, of=None):
        """of: the applied run, when this is the owner's undo of it."""
        try:
            if of is None:
                run.apply()
            else:
                of.take_back()
                self.follow(run, of)
        except Exception as e:
            self.give_up(e, run, of)
        finally:
            with self.lock:
                self.busy = None
        self.write_down(run, of)

    @staticmethod
    def follow(run, of):
        """An undo ends as the run it undoes does."""
        run.now(of.about["state"], **({"reason": of.about["reason"]} if of.about["state"] == "broken" else {}))

    @staticmethod
    def give_up(error, *runs):
        """After an error that nobody foresaw. Nothing of it is taken up again: nobody knows how things stand, and the owner is told so."""
        traceback.print_exception(error, file=sys.stderr)
        for run in filter(None, runs):
            run.now("broken", reason=f"the root helper failed: {type(error).__name__}; its log says how: journalctl -u lid-homelab-root")

    # @spec APPLY-044
    def write_down(self, *runs):
        """Try until it is written how they ended, for the disk may have been full."""
        for run in filter(None, runs):
            while run.unwritten and not run.write():
                time.sleep(5)
            self.live.pop(run.id, None)

    def take_up(self):
        """Take back what a stop cut short. The helper answers meanwhile, and begins nothing else."""
        done = []
        try:
            left = [r for r in self.runs() if r.about["state"] not in OVER]
            self.live |= {r.id: r for r in left}
            for run in sorted(left, key=lambda r: r.about["kind"] != "undo"):  # which take the run they undo along
                of = self.run(run.about["of"]) if run.about["kind"] == "undo" else None
                try:
                    if of:
                        self.live[of.id] = of
                        if of.about["state"] not in OVER or of.about["state"] == "applied":
                            of.take_back()
                        self.follow(run, of)
                    elif run.about["state"] not in OVER:
                        run.take_up()
                except Exception as e:
                    self.give_up(e, run, of)
                done += [run, of]
        except Exception:
            traceback.print_exc(file=sys.stderr)
        finally:
            with self.lock:
                self.busy = None
        self.write_down(*done)

    # ---- Requests ----

    def state_of(self, number):
        """How a run stands, and for an applied one what has been changed since."""
        run = self.run(number)
        if run is None:
            return {"state": None}
        got = {"state": run.about["state"], "reason": run.about.get("reason")}
        return got | ({"changed": self.changed(run), "above": self.above(run), "touches": list(run.about["before"])} if run.about["state"] == "applied" else {})

    # @spec APPLY-039
    def output(self, number):
        run = self.run(number)
        run = run and (self.run(run.about["of"]) if "of" in run.about else run)
        try:
            return {"text": (run.folder / "output").read_bytes().decode(errors="replace") if run else ""}
        except FileNotFoundError:
            return {"text": ""}

    VERBS = {"begin": ("said", "signature", "key", "package"), "state": ("id",), "output": ("id",), "knows": ("key",), "void": ("id",)}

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
                got = {"begin": self.begin, "state": lambda id: self.state_of(id), "output": lambda id: self.output(id), "knows": self.knows, "void": lambda id: self.void(id)}[verb](**doc)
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


def ask_password():
    if sys.stdin.isatty():
        return getpass.getpass("The password you set on the page: ")
    return sys.stdin.readline().rstrip("\n")


def is_locked(key):
    """Whether a private key's file says that it is encrypted, in the one way that the page makes them. A file can name a password's slow hash
    and no cipher: then ssh-keygen asks for a password, and takes any."""
    try:
        lines = key.decode("ascii").strip().splitlines()
        if [lines[0], lines[-1]] != [f"-----{end} OPENSSH PRIVATE KEY-----" for end in ("BEGIN", "END")]:
            return False
        data = base64.b64decode("".join(lines[1:-1]), validate=True)
    except (ValueError, IndexError):
        return False

    def word(text):
        return struct.pack(">I", len(text)) + text
    return data.startswith(b"openssh-key-v1\0" + word(b"aes256-ctr") + word(b"bcrypt"))


# @spec APPLY-026, APPLY-027
def trust(config, state=STATE, ask=ask_password):
    """Make the owner's present public key the one the helper believes. The files are in the owner's folder, where any program of the owner's can
    put others. So the key has to be one that the owner's password opens, and that does not open without it."""
    need_root("trust")
    if not os.path.isdir(state):
        raise Refused("the root helper is not installed here")
    kept = {}
    try:
        for name in ("approval", "approval.pub"):
            with open(Path(config["paths.state"]) / "key" / name, "rb", opener=lambda p, f: os.open(p, f | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
                kept[name] = f.read(10000)
        public = " ".join(kept["approval.pub"].decode("ascii").split()[:2])
    except FileNotFoundError:
        raise Refused("no password is set on the page yet") from None
    except (OSError, ValueError):
        raise Refused("the owner's key cannot be read") from None
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]{20,200}", public):
        raise Refused("the owner's public key is not in the right form")
    password = ask()
    check_password(password)
    with tempfile.TemporaryDirectory(prefix=".trust-", dir=state) as tmp:
        key = Path(tmp) / "approval"
        key.touch(0o600)
        key.write_bytes(kept["approval"])
        said = os.urandom(32).hex().encode()

        def opens(word):
            with contextlib.suppress(WrongPassword):
                return keygen("-Y", "sign", "-n", NAMESPACE, "-f", key, passwords=(word,), data=said)[0] == 0
            return False
        if not is_locked(kept["approval"]) or opens(secrets.token_hex(16)):
            raise Refused("the key in the owner's folder opens without the password, so it is not the one the page made. Something has put it there")
        signature = must(keygen("-Y", "sign", "-n", NAMESPACE, "-f", key, passwords=(password,), data=said), "sign with the owner's key")
    if not Approval.ask_keygen(public.split(), said, signature):
        raise Refused("the owner's public key is not that of the key which the password opens. Something has changed it")
    put_key(state, public)
    return "The root helper now carries out what you sign with this password."


# @spec APPLY-036
def put_back(number, state=STATE):
    """What an undo script calls. It works for a run that is being undone, and for no other."""
    need_root("put-back")
    os.umask(0o022)
    path = Path(state) / number if ID.fullmatch(number) else None
    run = Run(path) if path and path.is_dir() else None
    if run is None or os.environ.get(UNDOES) != number:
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
    if own_cgroup() is None:
        print("there is no control group to divide, so what a script leaves running in a session of its own is not ended", file=sys.stderr)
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
