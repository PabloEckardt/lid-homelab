"""What the parts that run as root have in common: running a command, writing a file, and how they say that something is not to be done or went wrong."""
import contextlib
import fcntl
import os
import pwd
import shlex
import signal
import subprocess

ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LC_ALL": "C",
       "DEBIAN_FRONTEND": "noninteractive", "GIT_TERMINAL_PROMPT": "0"}
PROGRAM = "/usr/local/bin/lid-homelab"
BOOTED = "/run/systemd/system"  # there while systemd runs the machine
LOCK = "/run/lid-homelab.lock"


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


def account(name):
    try:
        return pwd.getpwnam(name)
    except KeyError:
        return None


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


# @spec MACHINES-012
@contextlib.contextmanager
def only_one():
    """No other command that changes this machine runs while this lasts. Whoever can open the file can hold the lock, so only root can."""
    with open(os.open(LOCK, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "wb") as f:
        os.fchmod(f.fileno(), 0o600)
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another command is changing this machine; wait for it to end") from None
        yield
