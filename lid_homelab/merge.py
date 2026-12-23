"""Take a walk's work into the lab repo: fetch it from a bundle, judge it, merge it. Runs as the owner.

Nothing here checks out or runs what the work brings, and git's hooks are off throughout.
Design: docs/intent/work/runner/runner-design.md, "Taking work back" and "Merging"
"""
import posixpath
import re
import subprocess
from pathlib import Path

from .record import is_commit, text_problem

SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "transfer.fsckObjects=true", "-c", "fetch.fsckObjects=true",
        "-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "-c", "submodule.recurse=false", "-c", "gc.auto=0",
        "-c", "maintenance.auto=false", "-c", "commit.gpgSign=false", "-c", "merge.verifySignatures=false", "-c", "core.quotePath=false")
OBEYED_PARTS = {".claude", ".vscode", ".idea", ".devcontainer", ".husky", ".githooks"}
OBEYED_NAMES = {"claude.md", "claude.local.md", "agents.md", ".mcp.json", ".envrc", ".gitattributes", ".gitmodules", ".gitconfig"}
LINK, SUBMODULE = "120000", "160000"
SHOWN = 20
LIMIT = 300


class NotTaken(Exception):
    """The lab repo or a bundle is not as it has to be; the message says how."""


class Moved(Exception):
    """The branch or the checkout changed since it was judged."""


class Verdict:
    def __init__(self, returned, held, tip):
        self.returned, self.held, self.tip = returned, held, tip


class Lab:
    def __init__(self, repo):
        self.repo = Path(repo)

    def git(self, *args, ok=(0,), data=None, out=None):
        """(status, output as bytes) of git in the lab repo, given data (bytes or an open file); NotTaken when the status is not in ok."""
        try:
            given = {"input": data} if isinstance(data, bytes) else {"stdin": data or subprocess.DEVNULL}
            r = subprocess.run(["git", *SAFE, "-C", str(self.repo), *map(str, args)], stderr=subprocess.PIPE,
                               stdout=out or subprocess.PIPE, timeout=LIMIT, **given)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise NotTaken(f"git {args[0]} did not finish: {type(e).__name__}") from None
        if r.returncode not in ok:
            said = r.stderr.decode(errors="replace").strip().splitlines()
            raise NotTaken(f"git {args[0]}: {plain(said[-1]) if said else f'status {r.returncode}'}")
        return r.returncode, r.stdout

    def text(self, *args, **more):
        return self.git(*args, **more)[1].decode(errors="replace").strip()

    def tip(self, branch):
        code, out = self.git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}", ok=(0, 1, 128))
        if code:
            raise NotTaken(f"the lab repo {self.repo} has no branch {branch}" if self.repo.is_dir() else f"there is no lab repo at {self.repo}")
        return out.decode().strip()

    def has(self, branch, commit):
        """Whether this commit is on the branch."""
        return is_commit(commit) and self.git("merge-base", "--is-ancestor", commit, self.tip(branch), ok=(0, 1, 128))[0] == 0

    # @spec WORK-RUNNER-003
    def give(self, branch, file):
        """Write a bundle of this branch alone into an open file. Returns the commit it stands at."""
        tip = self.tip(branch)
        self.git("bundle", "create", "-q", "-", f"refs/heads/{branch}", out=file)
        return tip

    # @spec WORK-RUNNER-040, WORK-RUNNER-041
    def take(self, bundle, epic, walk):
        """Fetch the walk's branch, and nothing else, from a bundle. Returns its commit."""
        ref = f"refs/lid-homelab/in/{epic}/{walk}"
        # Before git 2.46 or so, a fetch from a bundle leaves out the checks of objects that the settings ask for.
        with open(bundle, "rb", buffering=0) as f:  # git reads on from where this stops
            if not re.fullmatch(rb"# v[23] git bundle\n", f.readline(100)):
                raise NotTaken("this is not a git bundle")
            while (line := f.readline(4096)) != b"\n":
                if not line.endswith(b"\n"):
                    raise NotTaken("the bundle is damaged")
            self.git("index-pack", "--stdin", "--fix-thin", "--strict", data=f)
        self.git("fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "--no-auto-maintenance",
                 Path(bundle).absolute(), f"+refs/heads/walk/{walk}:{ref}")
        return self.text("rev-parse", "--verify", f"{ref}^{{commit}}")

    # ---- Judging ----

    # @spec WORK-RUNNER-042, WORK-RUNNER-043, WORK-RUNNER-044, WORK-RUNNER-045, WORK-RUNNER-046, WORK-RUNNER-047, WORK-RUNNER-048, WORK-RUNNER-049
    def judge(self, commit, base, scope, into, mode):
        tip, returned, held = self.tip(into), [], []
        if self.git("merge-base", "--is-ancestor", base, commit, ok=(0, 1))[0]:
            return Verdict(["the work does not descend from the commit the walk started from"], held, tip)
        if commit == base:
            return Verdict(["there is no commit beyond where the walk started"], held, tip)
        changes = self.changes(commit, base, tip)
        outside = {path for path, _, _ in changes if not in_scope(path, scope)}
        if outside:
            returned.append(f"these files are outside the card's scope: {names(outside)}")
        code, tree, conflicts = self.try_merge(tip, commit)
        if code:
            returned.append(f"it does not merge into {into} as it is now; these files conflict: {names(conflicts)}")
        if mode == "manual":
            held.append("the walk is manual, so you accept its work yourself")
        obeyed = {path for path, _, _ in changes if is_obeyed(path)}
        if obeyed:
            held.append(f"it changes files that tools run or obey: {names(obeyed)}")
        leading = {path for path, kind, blob in changes if kind == SUBMODULE or kind == LINK and self.leads_out(path, blob)}
        if leading:
            held.append(f"it adds submodules, or links that lead out of the repo: {names(leading)}")
        if not code:
            mine = self.in_the_way(tip, tree, into)
            if mine:
                held.append(f"your checkout has changes of its own in files it would write: {names(mine)}")
        return Verdict(returned, held, tip)

    def changes(self, commit, base, tip):
        """(path, mode, object) of all that the work's own commits change, and of the work as a whole.

        A commit already on the branch is the owner's. A merge counts for what it holds that no parent of its does; one that
        drops what the branch had shows in the work as a whole."""
        own = self.text("rev-list", commit, f"^{base}", f"^{tip}").split()
        found = set()
        for one in own:
            _, out = self.git("diff-tree", "-r", "-z", "-c", "--root", "--no-commit-id", "--no-renames", "--raw", "--no-abbrev", one)
            found |= read_raw(out)
        start = self.text("merge-base", tip, commit)
        _, out = self.git("diff-tree", "-r", "-z", "--no-renames", "--raw", "--no-abbrev", start, commit)
        return found | read_raw(out)

    def leads_out(self, path, blob):
        target = self.git("cat-file", "blob", blob)[1].decode(errors="surrogateescape")
        where = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
        return target.startswith("/") or where in ("..", ".") or where.startswith("../")

    def try_merge(self, tip, commit):
        """(0, tree, []) or (1, None, the files that conflict)."""
        code, out = self.git("merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", tip, commit, ok=(0, 1))
        tree, *files = out.decode(errors="surrogateescape").split("\0")
        return (1, None, [f for f in files if f]) if code else (0, tree, [])

    def checked_out(self, branch):
        return self.text("symbolic-ref", "-q", "HEAD", ok=(0, 1)) == f"refs/heads/{branch}" and self.text("rev-parse", "--is-bare-repository") == "false"

    def in_the_way(self, tip, tree, into):
        """Files the merge would write in which the owner's checkout has changes, those not yet added to git included."""
        if not self.checked_out(into):
            return set()
        writes = {path for path, _, _ in read_raw(self.git("diff-tree", "-r", "-z", "--no-renames", "--raw", "--no-abbrev", tip, tree)[1])}
        _, out = self.git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--ignored=matching")
        mine = {entry[3:].rstrip("/") for entry in out.decode(errors="surrogateescape").split("\0") if entry}
        return {w for w in writes if any(w == m or w.startswith(m + "/") or m.startswith(w + "/") for m in mine)}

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
    def merge(self, commit, into, tip, message):
        """Merge work that was judged against this tip of the branch. Returns the merge commit."""
        code, tree, _ = self.try_merge(tip, commit)
        if code:
            raise Moved()
        who = {}
        for key, default in (("user.name", "lid-homelab"), ("user.email", "lid-homelab@localhost")):
            who[key] = self.text("config", key, ok=(0, 1)) or default
        made = self.text(*(x for k, v in who.items() for x in ("-c", f"{k}={v}")), "commit-tree", tree, "-p", tip, "-p", commit, "-F", "-",
                         data=message.encode())
        if self.checked_out(into):
            code, _ = self.git("merge", "-q", "--ff-only", "--no-autostash", "--no-overwrite-ignore", made, ok=(0, 1, 2, 128))
        else:
            code, _ = self.git("update-ref", "-m", "lid-homelab: merge", f"refs/heads/{into}", made, tip, ok=(0, 1, 128))
        if code or self.tip(into) != made:
            raise Moved()
        return made

    # @spec WORK-RUNNER-063
    def merged(self, commit, into, base):
        """The commit that merged this work into the branch, or None."""
        for line in self.text("rev-list", "--first-parent", "--merges", "--parents", f"refs/heads/{into}", f"^{base}").splitlines():
            made, _, *others = line.split()
            if commit in others:
                return made
        return None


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


def plain(text):
    """A name from the work, as one line that can be shown anywhere."""
    text = text.encode(errors="surrogateescape").decode(errors="backslashreplace")
    text = "".join(c if c.isprintable() and not text_problem(f".{c}") else c.encode("unicode_escape").decode() for c in text)
    return re.sub(r"\s{2,}", " ", text)[:80]


def names(paths):
    paths = sorted(paths)
    more = f" and {len(paths) - SHOWN} more" if len(paths) > SHOWN else ""
    return ", ".join(map(plain, paths[:SHOWN])) + more
