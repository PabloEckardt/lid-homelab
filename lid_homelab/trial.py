"""Try the checks of cards that are still drafts, in a room that holds nothing they could harm. Runs as the agent account, beside the sessions.

Design: docs/intent/work/preflight/preflight-design.md, "The closed room"
"""
import contextlib
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import wire
from .hands import AGAIN, Trouble, log, run
from .merge import keep_end

EACH, WHOLE = 300, 900  # seconds for one command, and for all of a card
GIB = 2 ** 30
CLONE, TEMPORARY, SHARED = 2 * GIB, GIB, GIB // 16  # bytes that the clone, /tmp and /dev/shm of a room can hold, all of it in memory
PROCESSES = 1024
KEPT = 8000             # characters of what a command said that are handed on
PATH = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
# The clone reads its history from the folder outside, and only its files take room.
CLONED = 'git clone -q --shared --no-tags --single-branch -o desk -b "$0" /repo . && exec sh -c "$1"'


class Trials:
    def __init__(self, work, path=wire.SOCKET, bwrap="/usr/bin/bwrap"):
        self.work, self.path, self.bwrap = Path(work), path, bwrap
        self.folder = self.work / ".trial"
        self.stop = threading.Event()

    # @spec WORK-PREFLIGHT-030, WORK-PREFLIGHT-031, WORK-PREFLIGHT-036
    def room(self, repo, at):
        """The start of a command, its branch and itself to follow, that runs in a room of its own: in a fresh clone of this repo at the place `at`.
        What is not named here is not there, also when it is mounted later."""
        links = [arg for path in ("/bin", "/sbin", "/lib", "/lib32", "/lib64") if os.path.lexists(path)
                 for arg in (("--symlink", os.readlink(path), path) if os.path.islink(path) else ("--ro-bind", path, path))]
        return ["choom", "-n", "1000", "--", "nice", "-n", "19", "prlimit", f"--fsize={GIB}", "--core=0", "--",
                self.bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", *links,
                "--proc", "/proc", "--dev", "/dev", "--size", str(SHARED), "--tmpfs", "/dev/shm", "--remount-ro", "/dev",
                "--size", str(TEMPORARY), "--tmpfs", "/tmp", "--dir", "/var", "--symlink", "/tmp", "/var/tmp",
                "--ro-bind", str(repo), "/repo", "--size", str(CLONE), "--tmpfs", str(at), "--remount-ro", "/", "--chdir", str(at),
                "--clearenv", "--setenv", "PATH", PATH, "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8",
                "prlimit", f"--nproc={PROCESSES}", "sh", "-c", CLONED]

    # @spec WORK-PREFLIGHT-032
    @staticmethod
    def end_of(command, limit):
        """How a command ended, {ended, said}; ended is None when it had to be ended."""
        said = bytearray()  # the first process in the room is bwrap, and what it was given can be read there: so it gets nothing of the hands' environment
        p = subprocess.Popen(command, env={"PATH": PATH}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        reader = threading.Thread(target=keep_end, args=(p.stdout, said), daemon=True)
        reader.start()
        try:
            status = p.wait(limit)
        except subprocess.TimeoutExpired:
            status = None
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)  # all that is in the room ends with the program that made it
            p.wait()
            reader.join(5)
        return {"ended": status if status is None or status >= 0 else 128 - status, "said": bytes(said).decode(errors="replace")[-KEPT:]}

    # @spec WORK-PREFLIGHT-033
    def clear(self):
        if self.folder.exists():
            run("rm", "-rf", "--", self.folder)

    # @spec WORK-PREFLIGHT-034
    def attempt(self, trial, bundle):
        """How each command ended."""
        repo, branch = self.folder / "repo", trial["branch"]
        run("git", "init", "-q", "--bare", "-b", branch, repo)
        run("git", "fetch", "-q", "--no-tags", bundle, f"refs/heads/{branch}:refs/heads/{branch}", cwd=repo)
        room = [*self.room(repo, self.work / trial["epic"] / trial["walk"]), branch]
        try:
            can = self.end_of([*room, "true"], EACH)
        except OSError as e:
            raise Trouble(f"{e.filename or 'a program'} cannot be started: {e.strerror}") from None
        if can["ended"] != 0:
            raise Trouble(f"no closed room can be made here: {can['said'].strip() or 'bwrap failed'}")
        ends, until = [], time.monotonic() + WHOLE
        for command in trial["commands"]:
            left = min(EACH, until - time.monotonic())
            ends.append(self.end_of([*room, command], left) if left > 0 else {"ended": None, "said": ""})
        return ends

    def turn(self):
        """Wait once for a card to try, and try it."""
        self.clear()
        self.folder.mkdir(mode=0o700)
        try:
            bundle = self.folder / "bundle"
            with open(bundle, "w+b") as f:
                trial = wire.ask("to-try", path=self.path, into=f)["trial"]
            if not trial:
                return
            try:
                ends = self.attempt(trial, bundle)
            except (Trouble, OSError) as e:
                log(f"the checks of {trial['epic']}/{trial['walk']} were not tried: {e}")
                wire.ask("untried", path=self.path, id=trial["id"], problem=str(e))
            else:
                wire.ask("tried", path=self.path, id=trial["id"], ends=ends)
        finally:
            self.clear()

    # @spec WORK-PREFLIGHT-035
    def serve(self):
        while not self.stop.is_set():
            try:
                self.turn()
            except wire.Away:  # which is said by what keeps the connection to the main machine
                self.stop.wait(AGAIN)
            except Exception as e:  # one card must not end the thread that tries them all
                log(f"{type(e).__name__}: {e}")
                self.stop.wait(AGAIN)
