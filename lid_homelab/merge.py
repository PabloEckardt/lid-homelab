"""Take a walk's work into the repo it is for: judge it in quarantine, fetch it, merge it. Runs as the owner.

Nothing here checks out or runs what the work brings, and git's hooks are off throughout.
Design: docs/intent/work/runner/runner-design.md, "Taking work back" and "Merging"
"""
import contextlib
import functools
import itertools
import os
import posixpath
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

from .record import MARKS, is_commit, marks, text_problem

SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "transfer.fsckObjects=true", "-c", "fetch.fsckObjects=true",
        "-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "submodule.recurse=false", "-c", "gc.auto=0",
        "-c", "maintenance.auto=false", "-c", "commit.gpgSign=false", "-c", "merge.verifySignatures=false", "-c", "core.quotePath=false", "-c", "merge.directoryRenames=false",
        "-c", "core.bigFileThreshold=50m", "-c", "grep.lineNumber=false", "-c", "grep.column=false")
# In small letters. Those of a build server run with the repo's secrets as soon as the owner pushes.
OBEYED_PARTS = {".claude", ".vscode", ".idea", ".devcontainer", ".husky", ".githooks", ".github", ".gitlab", ".gitea", ".forgejo", ".circleci", ".woodpecker"}
OBEYED_NAMES = {"claude.md", "claude.local.md", "agents.md", ".mcp.json", ".envrc", ".gitattributes", ".gitmodules", ".gitconfig", ".lfsconfig", ".gitlab-ci.yml",
                ".woodpecker.yml", ".pre-commit-config.yaml", "lefthook.yml", ".lefthook.yml", "jenkinsfile"}
ROOT = 0
LINK, SUBMODULE, NOTHING = "120000", "160000", "000000"
MOST_COMMITS = 1000
LARGE = 200 * 1024 * 1024
SHOWN = 20
LOOKS = 100
SEARCH = 5      # and for that many seconds
MOST_TEXT = 4 * 2 ** 20  # of a file whose lines are compared
LIMIT = 60
CHECKOUT_LIMIT = 1800
MOST_SAID = 32 * 1024 * 1024


class NotTaken(Exception):
    """The lab repo or a bundle is not as it has to be; the message says how."""


class Moved(Exception):
    """The branch or the checkout changed since it was judged; the message is git's, if it said something."""


class TooMuch(NotTaken):
    """git said more than can be looked at."""


def signal_all(p, what):
    """To git and to all it started, a merge driver of the owner's for one, which could otherwise go on or hold our pipe open."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(p.pid, what)


def end(p, done):
    """Stop git the way it can tidy up after: a kill would leave its lock files and half-written ones."""
    signal_all(p, signal.SIGTERM)
    if not done.wait(10):
        signal_all(p, signal.SIGKILL)


def keep_end(pipe, kept):
    """Read a pipe until it closes, and keep the end of it. Nothing is written to a folder that others could fill."""
    with contextlib.suppress(OSError, ValueError), pipe:
        while got := pipe.read1(65536):
            kept[:] = (kept + got)[-65536:]


def read_from(p, most, late):
    """What git says, up to so many bytes: until it closes its end, or is late. When git itself has ended, what it started may have the pipe still,
    in a session of its own that nobody can end with it, and is not waited for."""
    got, still, ready = bytearray(), 0, select.poll()
    ready.register(p.stdout, select.POLLIN)
    while len(got) < most and not late.is_set() and still < 5:
        if ready.poll(200):
            new = os.read(p.stdout.fileno(), min(1 << 20, most - len(got)))
            if not new:
                break
            got += new
            still = 0
        elif p.poll() is not None:
            still += 1
    return bytes(got)


def feed(p, data):
    with contextlib.suppress(OSError):
        p.stdin.write(data)
    with contextlib.suppress(OSError):
        p.stdin.close()


class Verdict:
    """Reasons to return and to hold the work; `blocked` are those that no acceptance lifts. tree is what the branch, at tip, would become."""

    def __init__(self, returned, held, tip=None, tree=None, blocked=()):
        self.returned, self.held, self.tip, self.tree, self.blocked = returned, held, tip, tree, blocked


def gathering(epic):
    """The ref with the joined work of an epic whose walks land together."""
    return f"refs/lid-homelab/epic/{epic}"


def over(epic, walk):
    """The ref under which the desk keeps the merge that it handed over."""
    return f"refs/lid-homelab/over/{epic}/{walk}"


def full(name):
    """The whole name of a ref: a branch is given by its own."""
    return name if name.startswith("refs/") else f"refs/heads/{name}"


def called(name):
    return "the work that is gathered" if name.startswith("refs/") else name


class Lab:
    """The lab repo, or another one that walks are for. With `objects`, git writes to that folder and only reads the repo, and sees both.

    Where something goes into is the name of a branch, or an epic's gathering ref."""

    def __init__(self, repo, objects=None, others=None):
        """others: {account: (its number, its groups)} of those that must not be able to write to the repo."""
        self.repo, self.others, self.env, self.said = Path(repo), others, {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}, ""
        if objects:
            real = self.text("rev-parse", "--path-format=absolute", "--git-path", "objects")
            self.env |= {"GIT_OBJECT_DIRECTORY": str(objects), "GIT_ALTERNATE_OBJECT_DIRECTORIES": quoted(real)}

    def git(self, *args, ok=(0,), data=None, out=None, at=None, limit=LIMIT, most=None):
        """(status, output as bytes) of git in the lab repo, given data (bytes or an open file). NotTaken when the status is not in
        ok, when it takes longer than limit seconds, or when it says more than can be looked at. With `most`, that many bytes are
        enough: git is stopped there, and what it said until then is the answer."""
        try:
            p = subprocess.Popen(["git", *SAFE, "-C", str(at or self.repo), *map(str, args)], stderr=subprocess.PIPE, env=self.env,
                                 stdout=out or subprocess.PIPE, start_new_session=True,
                                 stdin=subprocess.PIPE if isinstance(data, bytes) else data or subprocess.DEVNULL)
        except OSError as e:
            raise NotTaken(f"git could not be run: {e.strerror}") from None
        late, done, err = threading.Event(), threading.Event(), bytearray()
        timer = threading.Timer(limit, lambda: (late.set(), end(p, done)))
        timer.daemon = True
        reader = threading.Thread(target=keep_end, args=(p.stderr, err), daemon=True)
        got, enough = b"", False
        try:
            timer.start()
            reader.start()
            if isinstance(data, bytes):
                threading.Thread(target=feed, args=(p, data), daemon=True).start()
            if out:
                p.wait()
            else:
                got = read_from(p, MOST_SAID + 1 if most is None else most, late)
                enough = len(got) == (MOST_SAID + 1 if most is None else most)
        finally:
            if enough or sys.exc_info()[0]:
                threading.Thread(target=end, args=(p, done), daemon=True).start()
            if p.stdout:
                p.stdout.close()
            p.wait()
            done.set()
            timer.cancel()
            reader.join(1)
            if reader.is_alive():
                signal_all(p, signal.SIGTERM)  # something that git started has our pipe still
        self.said = last_line(bytes(err))
        if late.is_set():
            raise NotTaken(f"git {args[0]} took longer than {limit} seconds")
        if enough and most is None:
            raise TooMuch("it changes more files than can be looked at")
        if p.returncode not in ok and not enough:
            raise NotTaken(f"git {args[0]}: {self.said or f'status {p.returncode}'}")
        return p.returncode, got

    def text(self, *args, **more):
        return self.git(*args, **more)[1].decode(errors="replace").strip()

    def is_there(self):
        return (self.repo / ".git").exists() or (self.repo / "HEAD").exists()

    # @spec WORK-RUNNER-012
    def problem(self):
        """Why this repo is not to be used, or None. git runs what a repo's settings name, and it would run as the owner."""
        if not self.others or not self.is_there():
            return None
        try:
            if why := open_to([str(self.repo)], self.others) or open_to([folder for folder, _ in self.worktrees()], self.others):
                return why
            places = sorted({self.text("rev-parse", "--path-format=absolute", what) for what in ("--git-dir", "--git-common-dir")})
            return open_to(places, self.others) or open_to([entry.path for place in places for entry in os.scandir(place)], self.others, above=False)
        except (OSError, NotTaken) as e:
            return f"who can write to the repo {self.repo} cannot be told: {e}"

    def tip(self, branch):
        code, out = self.git("rev-parse", "--verify", "--quiet", f"{full(branch)}^{{commit}}", ok=(0, 1, 128))
        if code:
            raise NotTaken(f"the repo {self.repo} has no branch {branch}" if self.repo.is_dir() else f"there is no repo at {self.repo}")
        return out.decode().strip()

    # @spec WORK-RUNNER-004
    def check_ready(self, branch):
        """NotTaken when a walk into this branch could not start."""
        self.tip(branch)
        if self.git("symbolic-ref", "-q", f"refs/heads/{branch}", ok=(0, 1, 128))[0] == 0:
            raise NotTaken(f"{branch} is only another name for a branch in the repo {self.repo}; give that branch's own name")
        if self.text("rev-parse", "--is-shallow-repository") == "true":
            raise NotTaken(f"the repo {self.repo} is a shallow clone; run git fetch --unshallow in it")

    def has(self, branch, commit):
        """Whether this commit is on the branch."""
        return is_commit(commit) and self.git("merge-base", "--is-ancestor", commit, self.tip(branch), ok=(0, 1, 128))[0] == 0

    # @spec WORK-RUNNER-003
    def give(self, into, file):
        """Write a bundle of these branches or gathering refs alone into an open file. Returns the commit that each stands at there."""
        for name in into:
            self.tip(name)
        self.git("bundle", "create", "-q", "-", *map(full, into), out=file, limit=600)
        file.seek(0)
        heads = {}
        while (line := file.readline()) != b"\n":
            if not line.startswith((b"#", b"@", b"-")):
                commit, name = line.decode().split()
                heads[name] = commit
        file.seek(0, 2)
        return [heads[full(name)] for name in into]

    # @spec WORK-RUNNER-071, WORK-RUNNER-078
    def follow(self, epic, where):
        """Have an epic's gathering ref stand where a branch does, or at a commit."""
        self.git("update-ref", "-m", f"lid-homelab: as {where}", gathering(epic), where if is_commit(where) else self.tip(where))

    # ---- Work that comes back ----

    # @spec WORK-RUNNER-041, WORK-RUNNER-051
    @contextlib.contextmanager
    def quarantine(self, bundle, walk):
        """(a Lab that sees the bundle's objects beside the repo's, the walk's commit). Nothing is written to the repo.

        git checks every object here: before 2.46 or so, a fetch from a bundle leaves out the checks that the settings ask for."""
        with tempfile.TemporaryDirectory(prefix="objects-", dir=Path(bundle).parent) as folder:
            seen, commit, ref = Lab(self.repo, folder), None, f"refs/heads/walk/{walk}".encode()
            with open(bundle, "rb", buffering=0) as f:  # git reads on from where this stops
                if not re.fullmatch(rb"# v[23] git bundle\n", f.readline(100)):
                    raise NotTaken("this is not a git bundle")
                while (line := f.readline(4096)) != b"\n":
                    if not line.endswith(b"\n"):
                        raise NotTaken("the bundle is damaged")
                    number, _, name = line[:-1].partition(b" ")
                    if name == ref:
                        commit = number.decode(errors="replace")
                if not is_commit(commit):
                    raise NotTaken(f"the bundle does not hold the branch walk/{walk}")
                seen.git("index-pack", "--stdin", "--fix-thin", "--strict", data=f)
            if seen.git("cat-file", "-e", f"{commit}^{{commit}}", ok=(0, 1, 128))[0]:
                raise NotTaken(f"walk/{walk} is not a commit")
            seen.git("rev-list", "--objects", "--quiet", commit, "--not", "--all")  # nothing it needs is missing
            yield seen, commit

    # @spec WORK-RUNNER-040
    def take(self, bundle, epic, walk):
        """Fetch the walk's branch, and nothing else, from a bundle that has been in quarantine. Returns its commit."""
        ref = f"refs/lid-homelab/in/{epic}/{walk}"
        self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "--no-auto-maintenance",
                 Path(bundle).absolute(), f"+refs/heads/walk/{walk}:{ref}")
        return self.text("rev-parse", "--verify", f"{ref}^{{commit}}")

    # ---- Judging ----

    # @spec WORK-RUNNER-042, WORK-RUNNER-043, WORK-RUNNER-044, WORK-RUNNER-045, WORK-RUNNER-046, WORK-RUNNER-047, WORK-RUNNER-048, WORK-RUNNER-049
    # @spec WORK-RUNNER-052, WORK-RUNNER-053
    # @spec WORK-RUNNER-075, WORK-RUNNER-076
    def judge(self, commit, base, scope, into, mode, gathered=None, moves=True, before=(), guided=()):
        """What becomes of the work. Both what its commits did and what the merge would do to the branch are held to the card.
        gathered: for work that lands an epic, the commit with all that is gathered. All of that is judged then, and none needs to be added.
        moves: whether the merge will move the branch, and with it the owner's checkout of it.
        before: the merges of the same walk's work that the owner was to land.
        guided: the walks that are why the mode is `manual`, where it is not this one."""
        tip, returned, held, blocked = self.tip(into), [], [], []
        if self.git("merge-base", "--is-ancestor", gathered or base, commit, ok=(0, 1))[0]:
            return Verdict(["it lacks some of the work that is gathered; refresh, and merge what that brings" if gathered else
                            "the work does not descend from the commit the walk started from"], held)
        own = self.text("rev-list", f"--max-count={MOST_COMMITS + 1}", commit, f"^{gathered or base}", f"^{tip}").split()
        if not own and not gathered:
            return Verdict([f"there is no commit beyond where the walk started that is not in {called(into)} already"], held)
        if len(own) > MOST_COMMITS:
            return Verdict([f"it has more than {MOST_COMMITS} commits; join them into fewer"], held)
        if gathered:
            own = self.text("rev-list", commit, f"^{tip}").split()
        code, tree, conflicts = self.try_merge(tip, commit)
        changes = self.commits_change(own) | (set() if code else self.differ(tip, tree))
        outside = {path for path, _, _ in changes if not in_scope(path, scope)}
        if outside:
            returned.append(f"these files are outside the card's scope: {names(outside)}")
        if code:
            returned.append(f"it does not merge into {called(into)} as it is now; these files conflict: {names(conflicts)}")
        # @spec WORK-WAYS-042
        if missing := self.left_out(tip, tree or self.text("rev-parse", f"{tip}^{{tree}}"), before):
            why = f"{called(into)} has had commits of this work before and took back what they did, so git leaves that out of a merge, and these files lack something of it: {names(missing)}"
            if self.git("merge-base", "--is-ancestor", tip, commit, ok=(0, 1))[0]:  # it has not
                returned.append(f"{why}. Refresh, merge what that brings, bring back there what the walk still needs, as with git revert of the commit that took it back, and hand it in again")
            else:  # its session has seen that, so it may have left it out on purpose
                held.append(f"{why}. Look whether that is meant")
        if mode == "manual":
            held.append(f"it brings the work of walks that you guide ({names(guided)}), so it waits for your review" if guided else  # @spec WORK-RUNNER-087
                        "you guide this walk, so its work waits for your review")
        obeyed = {path for path, _, _ in changes if is_obeyed(path)}
        if obeyed:
            held.append(f"it changes files that other programs run or follow by themselves: {names(obeyed)}")
        sizes = self.sizes({blob for _, kind, blob in changes if kind not in (SUBMODULE, NOTHING)})
        targets = self.targets({blob for _, kind, blob in changes if kind == LINK and sizes[blob] <= 4096})
        leading = {path for path, kind, blob in changes if kind == SUBMODULE or kind == LINK and (blob not in targets or leads_out(path, targets[blob]))}
        if leading:
            held.append(f"it adds submodules, or links that lead out of the repo or into its .git: {names(leading)}")
        written = sum(sizes.get(blob, 0) for _, _, blob in changes)  # one object may stand under many names
        if written > LARGE:
            held.append(f"its files are large, {written // 2 ** 20} MiB in all")
        if not code and moves:  # @spec WORK-WAYS-022
            try:
                mine = self.in_the_way(tip, tree, into)
            except TooMuch:
                mine = set()
                blocked.append("your checkout has more changes of its own than can be looked at")
            if mine:
                blocked.append(f"your checkout has changes of its own in files it would write: {names(mine)}")
            if self.is_rebased(into):
                blocked.append(f"you are in the middle of a rebase of {into}")
        return Verdict(returned, held + blocked, tip, tree, blocked)

    def commits_change(self, commits):
        """(path, mode, object) of all that these commits change. A merge counts for what it holds that no parent of its does;
        what a merge drops shows in what the work does to the branch."""
        _, out = self.git("diff-tree", "--stdin", "-r", "-z", "-c", "--root", "--no-commit-id", "--no-renames", "--raw", "--no-abbrev",
                          data="".join(c + "\n" for c in commits).encode())
        return read_raw(out)

    def differ(self, one, other):
        return read_raw(self.git("diff-tree", "-r", "-z", "--no-renames", "--raw", "--no-abbrev", one, other)[1])

    def sizes(self, blobs):
        """{object: its size in bytes}"""
        out = self.git("cat-file", "--batch-check=%(objectname) %(objectsize)", data="".join(b + "\n" for b in blobs).encode())[1].decode()
        return {name: int(size) for name, size in (line.split() for line in out.splitlines())}

    def targets(self, blobs):
        """{object: where the link that it is leads}, of small objects, read in one go."""
        out, found = self.git("cat-file", "--batch", data="".join(b + "\n" for b in blobs).encode())[1] if blobs else b"", {}
        while out:
            head, _, out = out.partition(b"\n")
            name, _, size = head.decode().split()
            found[name], out = out[:int(size)].decode(errors="surrogateescape"), out[int(size) + 1:]
        return found

    def try_merge(self, tip, commit):
        """(0, tree, []) or (1, None, the files that conflict)."""
        code, out = self.git("merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", tip, commit, ok=(0, 1))
        tree, *files = out.decode(errors="surrogateescape").split("\0")
        return (1, None, [f for f in files if f]) if code else (0, tree, [])

    def worktrees(self):
        """[(folder, the full name of the branch that is checked out there, or None)] of the repo's own checkout and its other worktrees, where they are there."""
        _, out = self.git("worktree", "list", "--porcelain", "-z")
        found = [dict(line.partition(" ")[::2] for line in part.split("\0") if line) for part in out.decode(errors="surrogateescape").split("\0\0")]
        return [(fields["worktree"], fields.get("branch")) for fields in found if fields and "bare" not in fields and os.path.isdir(fields["worktree"])]

    def checked_out(self, branch):
        """The folder this branch is checked out in, or None."""
        return next((folder for folder, there in self.worktrees() if there == full(branch)), None)

    def is_rebased(self, branch):
        """Whether a rebase of this branch is under way, in any worktree. The branch then is checked out nowhere."""
        common = Path(self.text("rev-parse", "--path-format=absolute", "--git-common-dir"))
        for file in (*common.glob("rebase-*/head-name"), *common.glob("worktrees/*/rebase-*/head-name")):
            with contextlib.suppress(OSError):
                if file.read_text(errors="replace").strip() == full(branch):
                    return True
        return False

    def in_the_way(self, tip, tree, into):
        """Files the merge would write in which the owner's checkout has changes, those not yet added to git included."""
        where = self.checked_out(into)
        if not where:
            return set()
        writes = {path for path, _, _ in self.differ(tip, tree)}
        _, out = self.git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=no", at=where)
        mine = {entry[3:] for entry in out.decode(errors="surrogateescape").split("\0") if entry}
        # What git does not know of is asked for only where the merge writes: a lab may hold any number of other files.
        asked = sorted(writes | {p for w in writes for p in parents(w) if is_no_folder(os.path.join(where, p))})
        for i in range(0, len(asked), 200):
            _, out = self.git("--literal-pathspecs", "ls-files", "--others", "-z", "--", *asked[i:i + 200], at=where)
            mine |= {entry.rstrip("/") for entry in out.decode(errors="surrogateescape").split("\0") if entry}
        above = {parent for m in mine for parent in parents(m)}
        return {w for w in writes if w in mine or w in above or any(p in mine for p in parents(w))}

    # @spec WORK-PAGE-011, WORK-PAGE-013
    def diff(self, one, other, limit=1024 * 1024):
        """(git's text of the changes between two trees, whether it was cut, the files that change)"""
        files = sorted({path for path, _, _ in self.differ(one, other)})
        _, data = self.git("diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", one, other, "--",
                           limit=30, most=limit + 1)
        cut = len(data) > limit
        if cut:
            data = data[:data.rfind(b"\n", 0, limit) + 1]
        return data.decode(errors="replace"), cut, files

    # ---- Merging ----

    def join(self, tree, parents, message):
        """A new commit in the owner's name, on no branch yet."""
        who = {}
        for key, default in (("user.name", "lid-homelab"), ("user.email", "lid-homelab@localhost")):
            who[key] = self.text("config", key, ok=(0, 1)) or default
        return self.text(*(x for k, v in who.items() for x in ("-c", f"{k}={v}")), "commit-tree", tree, *(x for parent in parents for x in ("-p", parent)),
                         "-F", "-", data=message.encode())

    # @spec WORK-RUNNER-060, WORK-RUNNER-061, WORK-RUNNER-062
    def merge(self, commit, into, verdict, message):
        """Put the very tree that was judged on the branch, if the branch still stands where it did. Returns the merge commit."""
        made = self.join(verdict.tree, (verdict.tip, commit), message)
        where = self.checked_out(into)
        if where:
            code, _ = self.git("merge", "-q", "--ff-only", "--no-squash", "--no-autostash", "--no-overwrite-ignore", made, ok=(0, 1, 2, 128),
                               at=where, limit=CHECKOUT_LIMIT)
        else:
            code, _ = self.git("update-ref", "-m", "lid-homelab: merge", full(into), made, verdict.tip, ok=(0, 1, 128))
        said = self.said
        if code or self.tip(into) != made:
            raise Moved(said)
        return made

    # @spec WORK-RUNNER-063
    def merged(self, commit, into, base, signed):
        """The commit by which the desk merged this work into the branch, or None. Its message ends in `signed`."""
        for line in self.text("rev-list", "--first-parent", "--merges", "--parents", full(into), f"^{base}").splitlines():
            made, _, *others = line.split()
            if commit in others and self.says(made, signed):
                return made
        return None

    def says(self, made, signed):
        """Whether the message of a commit ends in this."""
        return self.text("log", "-1", "--format=%B", made).endswith(signed.strip())

    # ---- Work that the owner lands ----

    def handed(self, epic, walk):
        """{branch: [its commit, and the parents of that]} of those that the desk has made for a walk's work, or that have such a name."""
        out = self.text("for-each-ref", "--format=%(refname:lstrip=2) %(objectname) %(parent)", f"refs/heads/lid-homelab/{epic}/")
        found = {name: commits for name, *commits in map(str.split, out.splitlines())}
        return {name: commits for name, commits in found.items() if re.fullmatch(rf"{re.escape(f'lid-homelab/{epic}/{walk}')}(\.[0-9]+)?", name)}

    # @spec WORK-WAYS-020, WORK-WAYS-021
    def hand_over(self, commit, verdict, message, epic, walk):
        """Put the very tree that was judged on a new branch, as a merge into where the other one stands. Returns (the merge commit, the new branch)."""
        made, there = self.join(verdict.tree, (verdict.tip, commit), message), self.handed(epic, walk)
        name = f"lid-homelab/{epic}/{walk}"
        branch = next(b for b in itertools.chain([name], (f"{name}.{n}" for n in itertools.count(2))) if b not in there)
        self.git("update-ref", "-m", "lid-homelab: handed over", over(epic, walk), made)
        self.git("update-ref", "-m", "lid-homelab: handed over", full(branch), made, "")  # and not where there is one by now
        return made, branch

    # @spec WORK-WAYS-035
    def handed_over(self, commit, epic, walk, signed, known):
        """(the merge, its branch) of this work where a stop came before that was written down, or None. known: the merges that were."""
        for branch, (made, *parents) in self.handed(epic, walk).items():
            if (made not in known and parents[1:] == [commit] and self.says(made, signed)
                    and self.try_merge(parents[0], commit)[1] == self.text("rev-parse", f"{made}^{{tree}}")):
                self.git("update-ref", "-m", "lid-homelab: handed over", over(epic, walk), made)
                return made, branch
        return None

    def joined(self, made, tree):
        """(the files that would still change if what the desk's merge changed were joined with a tree, those that cannot be joined). Both are taken as changes
        to what the desk merged into, since the history also has what was taken out again."""
        _, out = self.git("merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", self.join(tree, (f"{made}^1",), "as it is"), made, ok=(0, 1))
        whole, *files = out.decode(errors="surrogateescape").split("\0")
        beside = {file for file in files if file}
        return {path for path, _, _ in self.differ(tree, whole)} - beside, beside

    # @spec WORK-WAYS-025, WORK-WAYS-041
    def has_work(self, made, at, within):
        """Whether the files at a commit have all that the desk's merge changed: True, False, or "beside others" where others have changed the same places and
        its lines are still there. within: a folder for what git writes for this."""
        with tempfile.TemporaryDirectory(prefix=".bundle-", dir=within) as folder:
            aside = Lab(self.repo, folder)
            lacks, beside = aside.joined(made, aside.text("rev-parse", "--verify", f"{at}^{{tree}}"))
            return not lacks and all(aside.has_lines(made, at, file) for file in beside) and (not beside or "beside others")

    def has_lines(self, made, at, path):
        """Whether a file has, at a commit, every line that the desk's merge added to it, and none more of those that it took out."""
        def lines(commit):
            text = self.git("cat-file", "blob", f"{commit}:{path}", ok=(0, 128), most=MOST_TEXT + 1)[1]
            return Counter(text.split(b"\n")) if len(text) <= MOST_TEXT else None
        was, is_, now = lines(f"{made}^1"), lines(made), lines(at)
        if None in (was, is_, now):
            return False
        return not (is_ - was) - now and not (was - is_) & (now - is_)

    # @spec WORK-WAYS-025, WORK-WAYS-039, WORK-WAYS-041
    def landed_at(self, made, tip, within):
        """The commit that brought the work to a branch that stands at tip now, or None while it is not there."""
        there, until = self.has_work(made, tip, within), time.monotonic() + SEARCH
        if not there:
            return None
        whole, landed = there is True, tip
        paths = sorted({path for path, _, _ in self.differ(f"{made}^1", made)})
        if len(paths) > LOOKS:  # git holds every commit against each of them
            paths = sorted({path.split("/")[0] for path in paths})[:LOOKS]
        paths = [path for path in paths if "\n" not in path and "\r" not in path]
        with contextlib.suppress(NotTaken):  # it is there, whichever commit brought it
            for some in ([paths, []] if paths else [[]]):  # at last by every commit: a file may have had another name when it came
                asked = "\n".join([landed, f"^{made}^1", "--", *some, ""]).encode(errors="surrogateescape")
                for at in self.git("--literal-pathspecs", "rev-list", "--first-parent", f"--max-count={LOOKS}", "--stdin", data=asked, limit=SEARCH)[1].decode().split():
                    if time.monotonic() > until or not (there := self.has_work(made, at, within)):
                        break
                    whole, landed = whole or there is True, at
                if time.monotonic() > until or not self.has_work(made, f"{landed}^1", within):
                    break
        return landed if whole else None

    # @spec WORK-WAYS-042
    def left_out(self, tip, tree, before):
        """The files that lack something of this work in a tree, though the branch has had its commits and git takes them for known.
        before: the merges of the same walk's work that were handed over, the last one first."""
        had = next((made for made in before if not self.git("merge-base", "--is-ancestor", f"{made}^2", tip, ok=(0, 1))[0]), None)
        gone = self.joined(had, self.text("rev-parse", f"{tip}^{{tree}}"))[0] if had else set()  # by the branch, and not by the session
        return gone and gone & self.joined(had, tree)[0]

    # @spec WORK-WAYS-031
    def drop(self, branch, made):
        """Remove a branch that the desk has made. Whether that is settled: one that is checked out stays for now, and one that stands elsewhere is not the desk's."""
        if self.text("for-each-ref", "--format=%(objectname)", full(branch)) != made:  # which fails where the repo is away
            return True
        if self.checked_out(branch) or self.is_rebased(branch):
            return False
        self.git("update-ref", "-d", full(branch), made, ok=(0, 1, 128))
        return True


def leads_out(path, target):
    """Whether a link at this path leads out of the repo or into its .git. Its folder is a real one, so its leading `..` mean what they say. One after a name
    may be behind another link."""
    parts = [p for p in target.split("/") if p not in ("", ".")]
    while parts and parts[0] == "..":
        parts.pop(0)
    where = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
    return (target.startswith("/") or ".." in parts or where in ("..", ".") or where.startswith("../")
            or where.split("/")[0].lower() == ".git")


def way_to(place):
    """All that decides what is at this place, itself the last: the folders above it, the links on the way, and the folders above what they lead to."""
    found, left, at = ["/"], os.path.abspath(place).split("/")[1:], "/"
    for _ in range(1000):
        if not left:
            return found
        part, left = left[0], left[1:]
        path = os.path.normpath(os.path.join(at, part))
        if os.path.islink(path):
            found.append(path)
            target = os.readlink(path)
            left, at = [p for p in target.split("/") if p not in ("", ".")] + left, "/" if target.startswith("/") else at
        else:
            at = path
            found.append(path)
    raise OSError(f"{place} has too many links on the way")


def open_to(places, others, above=True):
    """Why somebody else than this account and root could change these places, or, with above, put something else there; or None."""
    trusted, seen = (ROOT, os.getuid()), {}
    for place in places:
        real = os.path.realpath(place)
        for path in way_to(place) if above else [real]:
            info = seen[path] = seen.get(path) or os.lstat(path)
            if info.st_uid not in trusted:
                return f"{path} belongs to another account than yours and root's, which could make git run its programs as you"
            if stat.S_ISLNK(info.st_mode):
                continue  # who can put another in its place is told by the folder it is in
            who = [name for name, (_, groups) in others.items() if info.st_mode & 0o002 or info.st_mode & 0o020 and info.st_gid in groups]
            if not who and info.st_mode & 0o020 and "system.posix_acl_access" in os.listxattr(path):
                who = ["an account on its access list"]
            if who and not (path != real and info.st_mode & stat.S_ISVTX):  # in a folder like /tmp others cannot replace what is ours
                return f"{who[0]} can write to {path}, and could make git run its programs as you"
    return None


def quoted(path):
    """A path as git takes it in a list of folders."""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def is_no_folder(path):
    try:
        return not stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def last_line(data):
    lines = data.decode(errors="replace").strip().splitlines()
    return plain(lines[-1], 200) if lines else ""


def parents(path):
    """Every folder above a path."""
    parts = path.split("/")
    return ["/".join(parts[:n]) for n in range(1, len(parts))]


def read_raw(out):
    """(path, new mode, new object) from git's raw output with -z; one or more parents."""
    fields, found = out.decode(errors="surrogateescape").split("\0"), set()
    for head, path in zip(fields[::2], fields[1::2]):
        parents = len(head) - len(head.lstrip(":"))
        parts = head.lstrip(":").split(" ")
        found.add((path, parts[parents], parts[2 * parents + 1]))
    return found


def in_scope(path, scope):
    return any(path.startswith(s[:-2]) if s.endswith("/**") else path == s for s in scope)


@functools.lru_cache(maxsize=4096)
def spread(scope):
    """(the paths of a scope, all folders above them)"""
    paths = frozenset(path.removesuffix("/**") for path in scope)
    return paths, frozenset(path.rsplit("/", n)[0] for path in paths for n in range(1, path.count("/") + 1))


def overlaps(one, other):
    """Whether two scopes have a path in common, or one lies below the other."""
    (a, above_a), (b, above_b) = spread(tuple(one)), spread(tuple(other))
    return not (a.isdisjoint(b) and a.isdisjoint(above_b) and b.isdisjoint(above_a))


def is_obeyed(path):
    parts = path.lower().split("/")
    return parts[-1] in OBEYED_NAMES or bool(OBEYED_PARTS & set(parts))


def plain(text, most=80):
    """A name from the work, as one line that can be shown anywhere."""
    text = text.encode(errors="surrogateescape").decode(errors="backslashreplace")
    text = "".join(c if c.isprintable() and not text_problem(f".{c}") else c.encode("unicode_escape").decode() for c in text)
    text = "".join(c for c, n in zip(text, marks(text)) if n <= MARKS)
    return re.sub(r"\s{2,}", " ", text)[:most]


def names(paths):
    paths = sorted(paths)
    more = f" and {len(paths) - SHOWN} more" if len(paths) > SHOWN else ""
    return ", ".join(map(plain, paths[:SHOWN])) + more
