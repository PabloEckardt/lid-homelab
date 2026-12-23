"""Take a walk's work into the lab repo: judge it in quarantine, fetch it, merge it. Runs as the owner.

Nothing here checks out or runs what the work brings, and git's hooks are off throughout.
Design: docs/intent/work/runner/runner-design.md, "Taking work back" and "Merging"
"""
import contextlib
import os
import posixpath
import re
import subprocess
import tempfile
from pathlib import Path

from .record import is_commit, text_problem

SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "transfer.fsckObjects=true", "-c", "fetch.fsckObjects=true",
        "-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "submodule.recurse=false", "-c", "gc.auto=0",
        "-c", "maintenance.auto=false", "-c", "commit.gpgSign=false", "-c", "merge.verifySignatures=false", "-c", "core.quotePath=false", "-c", "merge.directoryRenames=false",
        "-c", "core.bigFileThreshold=50m")
OBEYED_PARTS = {".claude", ".vscode", ".idea", ".devcontainer", ".husky", ".githooks"}
OBEYED_NAMES = {"claude.md", "claude.local.md", "agents.md", ".mcp.json", ".envrc", ".gitattributes", ".gitmodules", ".gitconfig"}
LINK, SUBMODULE, NOTHING = "120000", "160000", "000000"
MOST_COMMITS = 1000
LARGE = 200 * 1024 * 1024
SHOWN = 20
LIMIT = 60


class NotTaken(Exception):
    """The lab repo or a bundle is not as it has to be; the message says how."""


class Moved(Exception):
    """The branch or the checkout changed since it was judged; the message is git's, if it said something."""


class Verdict:
    def __init__(self, returned, held, tip=None, tree=None):
        self.returned, self.held, self.tip, self.tree = returned, held, tip, tree


class Lab:
    """The lab repo. With `objects`, git writes to that folder and only reads the repo, and sees both."""

    def __init__(self, repo, objects=None):
        self.repo, self.env, self.said = Path(repo), {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}, ""
        if objects:
            real = self.text("rev-parse", "--path-format=absolute", "--git-path", "objects")
            self.env |= {"GIT_OBJECT_DIRECTORY": str(objects), "GIT_ALTERNATE_OBJECT_DIRECTORIES": quoted(real)}

    def git(self, *args, ok=(0,), data=None, out=None, at=None):
        """(status, output as bytes) of git in the lab repo, given data (bytes or an open file); NotTaken when the status is not in ok."""
        try:
            given = {"input": data} if isinstance(data, bytes) else {"stdin": data or subprocess.DEVNULL}
            r = subprocess.run(["git", *SAFE, "-C", str(at or self.repo), *map(str, args)], stderr=subprocess.PIPE, env=self.env,
                               stdout=out or subprocess.PIPE, timeout=LIMIT, **given)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise NotTaken(f"git {args[0]} did not finish: {type(e).__name__}") from None
        self.said = last_line(r.stderr)
        if r.returncode not in ok:
            raise NotTaken(f"git {args[0]}: {self.said or f'status {r.returncode}'}")
        return r.returncode, r.stdout

    def text(self, *args, **more):
        return self.git(*args, **more)[1].decode(errors="replace").strip()

    def tip(self, branch):
        code, out = self.git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}", ok=(0, 1, 128))
        if code:
            raise NotTaken(f"the lab repo {self.repo} has no branch {branch}" if self.repo.is_dir() else f"there is no lab repo at {self.repo}")
        return out.decode().strip()

    # @spec WORK-RUNNER-004
    def check_ready(self, branch):
        """NotTaken when a walk into this branch could not start."""
        self.tip(branch)
        if self.text("rev-parse", "--is-shallow-repository") == "true":
            raise NotTaken(f"the lab repo {self.repo} is a shallow clone; run git fetch --unshallow in it")

    def has(self, branch, commit):
        """Whether this commit is on the branch."""
        return is_commit(commit) and self.git("merge-base", "--is-ancestor", commit, self.tip(branch), ok=(0, 1, 128))[0] == 0

    # @spec WORK-RUNNER-003
    def give(self, branch, file):
        """Write a bundle of this branch alone into an open file. Returns the commit it stands at."""
        tip = self.tip(branch)
        self.git("bundle", "create", "-q", "-", f"refs/heads/{branch}", out=file)
        return tip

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
    def judge(self, commit, base, scope, into, mode):
        """What becomes of the work. Both what its commits did and what the merge would do to the branch are held to the card."""
        tip, returned, held = self.tip(into), [], []
        if self.git("merge-base", "--is-ancestor", base, commit, ok=(0, 1))[0]:
            return Verdict(["the work does not descend from the commit the walk started from"], held)
        own = self.text("rev-list", f"--max-count={MOST_COMMITS + 1}", commit, f"^{base}", f"^{tip}").split()
        if not own:
            return Verdict([f"there is no commit beyond where the walk started that is not on {into} already"], held)
        if len(own) > MOST_COMMITS:
            return Verdict([f"it has more than {MOST_COMMITS} commits; join them into fewer"], held)
        code, tree, conflicts = self.try_merge(tip, commit)
        changes = self.commits_change(own) | (set() if code else self.differ(tip, tree))
        outside = {path for path, _, _ in changes if not in_scope(path, scope)}
        if outside:
            returned.append(f"these files are outside the card's scope: {names(outside)}")
        if code:
            returned.append(f"it does not merge into {into} as it is now; these files conflict: {names(conflicts)}")
        if mode == "manual":
            held.append("the walk is manual, so you accept its work yourself")
        obeyed = {path for path, _, _ in changes if is_obeyed(path)}
        if obeyed:
            held.append(f"it changes files that tools run or obey: {names(obeyed)}")
        sizes = self.sizes({blob for _, kind, blob in changes if kind not in (SUBMODULE, NOTHING)})
        leading = {path for path, kind, blob in changes if kind == SUBMODULE or kind == LINK and (sizes[blob] > 4096 or self.leads_out(path, blob))}
        if leading:
            held.append(f"it adds submodules, or links that lead out of the repo or into its .git: {names(leading)}")
        if sum(sizes.values()) > LARGE:
            held.append(f"its files are large, {sum(sizes.values()) // 2 ** 20} MiB in all")
        if not code:
            mine = self.in_the_way(tip, tree, into)
            if mine:
                held.append(f"your checkout has changes of its own in files it would write: {names(mine)}")
            if self.is_rebased(into):
                held.append(f"you are in the middle of a rebase of {into}")
        return Verdict(returned, held, tip, tree)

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

    def leads_out(self, path, blob):
        """A link's folder is a real one, so its leading `..` mean what they say. One after a name may be behind another link."""
        target = self.git("cat-file", "blob", blob)[1].decode(errors="surrogateescape")
        parts = [p for p in target.split("/") if p not in ("", ".")]
        while parts and parts[0] == "..":
            parts.pop(0)
        where = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
        return (target.startswith("/") or ".." in parts or where in ("..", ".") or where.startswith("../")
                or where.split("/")[0].lower() == ".git")

    def try_merge(self, tip, commit):
        """(0, tree, []) or (1, None, the files that conflict)."""
        code, out = self.git("merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", tip, commit, ok=(0, 1))
        tree, *files = out.decode(errors="surrogateescape").split("\0")
        return (1, None, [f for f in files if f]) if code else (0, tree, [])

    def checked_out(self, branch):
        """The folder this branch is checked out in, the repo's own or another worktree of it, or None."""
        _, out = self.git("worktree", "list", "--porcelain", "-z")
        for part in out.decode(errors="surrogateescape").split("\0\0"):
            fields = dict(line.partition(" ")[::2] for line in part.split("\0") if line)
            if fields.get("branch") == f"refs/heads/{branch}" and "bare" not in fields and os.path.isdir(fields["worktree"]):
                return fields["worktree"]
        return None

    def is_rebased(self, branch):
        """Whether a rebase of this branch is under way, in any worktree. The branch then is checked out nowhere."""
        common = Path(self.text("rev-parse", "--path-format=absolute", "--git-common-dir"))
        for file in (*common.glob("rebase-*/head-name"), *common.glob("worktrees/*/rebase-*/head-name")):
            with contextlib.suppress(OSError):
                if file.read_text(errors="replace").strip() == f"refs/heads/{branch}":
                    return True
        return False

    def in_the_way(self, tip, tree, into):
        """Files the merge would write in which the owner's checkout has changes, those not yet added to git included."""
        where = self.checked_out(into)
        if not where:
            return set()
        writes = {path for path, _, _ in self.differ(tip, tree)}
        _, out = self.git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignored=matching", at=where)
        mine = {entry[3:].rstrip("/") for entry in out.decode(errors="surrogateescape").split("\0") if entry}
        above = {parent for m in mine for parent in parents(m)}
        return {w for w in writes if w in mine or w in above or any(p in mine for p in parents(w))}

    # @spec WORK-PAGE-011, WORK-PAGE-013
    def diff(self, commit, into, merged=None, limit=1024 * 1024):
        """(what the work changes on its branch, or did when it was merged; whether it was cut), as text of git's."""
        one, other = (f"{merged}^1", merged) if merged else (self.text("merge-base", self.tip(into), commit), commit)
        with subprocess.Popen(["git", *SAFE, "-C", str(self.repo), "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
                               "--src-prefix=a/", "--dst-prefix=b/", one, other, "--"],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
            data = p.stdout.read(limit + 1)
            cut = len(data) > limit
            if cut:
                p.kill()
                data = data[:data.rfind(b"\n", 0, limit) + 1]
        if p.returncode and not cut:
            raise NotTaken("git could not show the changes")
        return data.decode(errors="replace"), cut

    # ---- Merging ----

    # @spec WORK-RUNNER-060, WORK-RUNNER-061, WORK-RUNNER-062
    def merge(self, commit, into, verdict, message):
        """Put the very tree that was judged on the branch, if the branch still stands where it did. Returns the merge commit."""
        who = {}
        for key, default in (("user.name", "lid-homelab"), ("user.email", "lid-homelab@localhost")):
            who[key] = self.text("config", key, ok=(0, 1)) or default
        made = self.text(*(x for k, v in who.items() for x in ("-c", f"{k}={v}")), "commit-tree", verdict.tree, "-p", verdict.tip, "-p", commit,
                         "-F", "-", data=message.encode())
        where = self.checked_out(into)
        if where:
            code, _ = self.git("merge", "-q", "--ff-only", "--no-squash", "--no-autostash", "--no-overwrite-ignore", made, ok=(0, 1, 2, 128),
                               at=where)
        else:
            code, _ = self.git("update-ref", "-m", "lid-homelab: merge", f"refs/heads/{into}", made, verdict.tip, ok=(0, 1, 128))
        said = self.said
        if code or self.tip(into) != made:
            raise Moved(said)
        return made

    # @spec WORK-RUNNER-063
    def merged(self, commit, into, base, signed):
        """The commit by which the desk merged this work into the branch, or None. Its message ends in `signed`."""
        for line in self.text("rev-list", "--first-parent", "--merges", "--parents", f"refs/heads/{into}", f"^{base}").splitlines():
            made, _, *others = line.split()
            if commit in others and self.text("log", "-1", "--format=%B", made).endswith(signed.strip()):
                return made
        return None


def quoted(path):
    """A path as git takes it in a list of folders."""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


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


def overlaps(one, other):
    """Whether two scopes have a path in common, or one lies below the other."""
    def pair(a, b):
        a, b = a.removesuffix("/**"), b.removesuffix("/**")
        return a == b or a.startswith(b + "/") or b.startswith(a + "/")
    return any(pair(a, b) for a in one for b in other)


def is_obeyed(path):
    parts = path.lower().split("/")
    return parts[-1] in OBEYED_NAMES or bool(OBEYED_PARTS & set(parts))


def plain(text, most=80):
    """A name from the work, as one line that can be shown anywhere."""
    text = text.encode(errors="surrogateescape").decode(errors="backslashreplace")
    text = "".join(c if c.isprintable() and not text_problem(f".{c}") else c.encode("unicode_escape").decode() for c in text)
    return re.sub(r"\s{2,}", " ", text)[:most]


def names(paths):
    paths = sorted(paths)
    more = f" and {len(paths) - SHOWN} more" if len(paths) > SHOWN else ""
    return ", ".join(map(plain, paths[:SHOWN])) + more
