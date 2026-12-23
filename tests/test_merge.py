"""Taking a walk's work back, with real git and bundles made by an agent that means harm."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import merge
from lid_homelab.merge import Lab, Moved, NotTaken

ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.invalid",
       "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.invalid"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.env = {**ENV, "HOME": str(self.top)}
        patch = mock.patch.dict(os.environ, self.env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.repo, self.work = self.top / "lab", self.top / "work"
        self.git(self.top, "init", "-q", "-b", "main", "lab")
        self.commit(self.repo, {"services/a": "1\n2\n3\n", "README": "lab\n"})
        self.lab = Lab(self.repo)
        for hook in ("post-merge", "post-checkout", "reference-transaction", "pre-merge-commit", "post-commit", "post-index-change"):
            path = self.repo / ".git/hooks" / hook
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"#!/bin/sh\necho {hook} >> {self.top}/ran\n")
            path.chmod(0o755)
        self.base = self.start()

    def git(self, where, *args, ok=True):
        r = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-C", where, *args], env=self.env, capture_output=True, text=True)
        if ok and r.returncode:
            raise AssertionError(f"git {args}: {r.stderr}")
        return r.stdout.strip()

    def commit(self, repo, files, message="work"):
        """files: {path: text, None to delete, or ("link", target)}"""
        for name, text in files.items():
            path = Path(repo, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            if text is None or path.is_symlink():
                path.unlink()
            if isinstance(text, tuple):
                path.symlink_to(text[1])
            elif text is not None:
                path.write_text(text)
        self.git(repo, "add", "-A", "-f")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(repo, "rev-parse", "HEAD")

    def start(self, walk="one"):
        """What the hands do: a clone of the desk's bundle, on the walk's branch."""
        bundle = self.top / "out"
        with open(bundle, "wb") as f:
            base = self.lab.give("main", f)
        self.git(self.top, "clone", "-q", "-b", "main", "out", "work")
        self.git(self.work, "switch", "-q", "-c", f"walk/{walk}")
        return base

    def bundle(self, *refs):
        self.git(self.work, "bundle", "create", "-q", self.top / "in", *(refs or ("walk/one",)))
        return self.top / "in"

    def hand_in(self, files=None, *refs):
        if files is not None:
            self.commit(self.work, files)
        return self.lab.take(self.bundle(*refs), "photos", "one")

    def judge(self, commit, scope=("services/**",), mode="auto", into="main"):
        return self.lab.judge(commit, self.base, list(scope), into, mode)

    def refs(self):
        return self.git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()

    def tearDown(self):
        self.assertFalse((self.top / "ran").exists(), "a hook ran")


class Taking(Base):
    # @spec WORK-RUNNER-003
    def test_only_the_branch_is_given_out(self):
        self.git(self.repo, "branch", "private")
        self.git(self.repo, "tag", "v1")
        with open(self.top / "out2", "wb") as f:
            base = self.lab.give("main", f)
        self.assertEqual(self.git(self.repo, "bundle", "list-heads", self.top / "out2"), f"{base} refs/heads/main")
        with self.assertRaises(NotTaken), open(self.top / "out3", "wb") as f:
            self.lab.give("gone", f)

    # @spec WORK-RUNNER-040, WORK-RUNNER-050
    def test_only_the_branch_is_taken(self):
        before = self.refs()
        self.commit(self.work, {"services/b": "x\n"})
        for ref in ("refs/heads/main", "refs/heads/other", "refs/tags/v9", "refs/lid-homelab/in/photos/two"):
            self.git(self.work, "update-ref", ref, "HEAD")
        commit = self.hand_in(None, "--all")
        self.assertEqual(commit, self.git(self.work, "rev-parse", "HEAD"))
        self.assertEqual(sorted(self.refs()), sorted([*before, f"refs/lid-homelab/in/photos/one {commit}"]))
        self.assertFalse((self.repo / ".git/FETCH_HEAD").exists())
        self.commit(self.work, {"services/b": "y\n"})
        self.git(self.work, "commit", "-q", "--amend", "-m", "again")  # work handed in again need not descend from the last
        self.assertNotEqual(self.hand_in(), commit)

    # @spec WORK-RUNNER-041
    def test_bundles_refused(self):
        before = self.refs()
        self.commit(self.work, {"services/b": os.urandom(20000).hex()})
        good = self.bundle().read_bytes()
        cases = {"empty": b"", "not a bundle": b"x" * 500, "cut short": good[:len(good) // 2], "changed": good[:-900] + b"\0" * 880 + good[-20:]}
        self.git(self.work, "branch", "other")
        cases["no such branch"] = self.bundle("other").read_bytes()
        tree = self.git(self.work, "rev-parse", "HEAD^{tree}")
        for name in (".git", "..", ".GIT"):
            blob = self.git(self.work, "rev-parse", "HEAD:README")
            raw = f"100644 {name}\0".encode() + bytes.fromhex(blob)
            bad = subprocess.run(["git", "-C", self.work, "hash-object", "-t", "tree", "-w", "--literally", "--stdin"], input=raw,
                                 env=self.env, capture_output=True, check=True).stdout.decode().strip()
            commit = self.git(self.work, "commit-tree", bad, "-p", "HEAD", "-m", "x")
            self.git(self.work, "update-ref", "refs/heads/walk/one", commit)
            cases[f"a file named {name}"] = self.bundle().read_bytes()
            self.git(self.work, "update-ref", "refs/heads/walk/one", self.git(self.work, "commit-tree", tree, "-p", self.base, "-m", "y"))
        for what, data in cases.items():
            with self.subTest(what):
                (self.top / "bad").write_bytes(data)
                with self.assertRaises(NotTaken):
                    self.lab.take(self.top / "bad", "photos", "one")
                self.assertEqual(self.refs(), before)


class Judging(Base):
    def check(self, files, returned=(), held=(), **more):
        """Judge one commit with these files; each reason named must be given, and no other."""
        self.git(self.work, "reset", "-q", "--hard", self.base)
        got = self.judge(self.hand_in(files), **more)
        for reasons, want in ((got.returned, returned), (got.held, held)):
            self.assertEqual(len(reasons), len(want), reasons)
            for words in want:
                self.assertEqual(sum(words in reason for reason in reasons), 1, (words, reasons))
        return got

    def test_good_work(self):
        self.check({"services/b": "x\n", "services/a": None})
        self.check({"README": "x\n"}, scope=["README"])
        self.check({"services/link": ("link", "a")})
        self.check({"services/x/link": ("link", "../../README")})

    # @spec WORK-RUNNER-042
    def test_nothing_done_or_another_start(self):
        self.assertIn("no commit", self.judge(self.hand_in()).returned[0])
        self.git(self.work, "checkout", "-q", "--orphan", "new")
        self.commit(self.work, {"services/b": "x"})
        self.git(self.work, "branch", "-f", "walk/one")
        self.assertIn("does not descend", self.judge(self.hand_in()).returned[0])

    # @spec WORK-RUNNER-043
    def test_scope(self):
        self.check({"README": "x\n"}, ["README"])
        self.check({"servicesx/b": "x"}, ["servicesx/b"])
        self.check({"README": "x\n"}, ["README"], scope=["README/**"])
        self.check({"README": None}, ["README"])
        self.check({"services/a": "x\n"}, ["services/a"], scope=["services"])
        self.check({"odd\nname \x1b[2J": "x"}, ["odd\\nname"])
        self.check({"hangul \u3164 filler": "x", "way \u202e round": "x"}, ["\\u3164"])
        many = self.check({f"f{i}": "x" for i in range(40)}, ["f0"]).returned[0]
        self.assertIn("more", many)
        self.assertLess(len(many), 2000)
        # changed and changed back, then renamed out of the scope
        self.git(self.work, "reset", "-q", "--hard", self.base)
        self.commit(self.work, {"README": "x\n", "services/b": "x\n"})
        got = self.judge(self.hand_in({"README": "lab\n"}))
        self.assertIn("README", got.returned[0])
        self.git(self.work, "reset", "-q", "--hard", self.base)
        self.git(self.work, "mv", "services/a", "moved")
        self.assertIn("moved", self.judge(self.hand_in({})).returned[0])

    # @spec WORK-RUNNER-045
    def test_files_that_tools_obey(self):
        for name in (".claude/settings.json", ".CLAUDE/x", "CLAUDE.md", "claude.local.md", "AGENTS.md", ".mcp.json", ".vscode/tasks.json",
                     ".idea/x", ".envrc", ".gitattributes", ".gitmodules", ".gitconfig", ".husky/pre-commit", ".githooks/x", ".devcontainer/x"):
            with self.subTest(name):
                self.check({f"services/{name}": "x\n"}, held=[name])
        self.check({"services/claude": "x\n", "services/AGENTS.md.txt": "x\n"})
        self.commit(self.work, {"services/.envrc": "x\n"})
        self.assertIn(".envrc", self.judge(self.hand_in({"services/.envrc": None})).held[0])

    # @spec WORK-RUNNER-046
    def test_links_and_submodules(self):
        for target in ("/etc/passwd", "../../x", "x/../../../y", "../.."):
            with self.subTest(target):
                self.check({"services/link": ("link", target)}, held=["services/link"])
        self.git(self.work, "reset", "-q", "--hard", self.base)
        self.git(self.work, "update-index", "--add", "--cacheinfo", f"160000,{self.base},services/sub")
        self.git(self.work, "commit", "-q", "-m", "sub")
        self.assertIn("services/sub", self.judge(self.hand_in()).held[0])

    # @spec WORK-RUNNER-043, WORK-RUNNER-045
    def test_what_a_merge_commit_brings(self):
        """A file that only a merge commit of the walk's holds is judged too; what the branch already had is not."""
        self.commit(self.repo, {"README": "newer\n"})
        with open(self.top / "out2", "wb") as f:
            self.lab.give("main", f)
        self.commit(self.work, {"services/b": "x\n"})
        self.git(self.work, "fetch", "-q", self.top / "out2", "main")
        self.git(self.work, "merge", "-q", "--no-commit", "FETCH_HEAD")
        got = self.judge(self.hand_in({}))
        self.assertEqual((got.returned, got.held), ([], []))
        Path(self.work, "services/.envrc").write_text("x\n")
        self.git(self.work, "add", "-A", "-f")
        self.git(self.work, "commit", "-q", "--amend", "-m", "merge")
        self.assertIn(".envrc", self.judge(self.hand_in()).held[0])

    # @spec WORK-RUNNER-043
    def test_a_merge_that_undoes_the_owners_change(self):
        self.commit(self.repo, {"README": "newer\n"})
        with open(self.top / "out2", "wb") as f:
            self.lab.give("main", f)
        self.commit(self.work, {"services/b": "x\n"})
        self.git(self.work, "fetch", "-q", self.top / "out2", "main")
        self.git(self.work, "merge", "-q", "-s", "ours", "-m", "merge", "FETCH_HEAD")
        self.assertIn("README", self.judge(self.hand_in()).returned[0])

    # @spec WORK-RUNNER-044, WORK-RUNNER-049
    def test_conflicts_and_several_reasons(self):
        self.commit(self.repo, {"services/a": "1\nmine\n3\n"})
        self.check({"services/a": "1\ntheirs\n3\n"}, ["services/a"])
        self.check({"services/a": "1\ntheirs\n3\n", "README": "x\n", "services/.envrc": "x\n"}, ["conflict: services/a", "scope: README"], [".envrc", "manual"],
                   mode="manual")

    # @spec WORK-RUNNER-047
    def test_manual(self):
        self.check({"services/b": "x\n"}, held=["manual"], mode="manual")

    # @spec WORK-RUNNER-048
    def test_the_owners_own_changes(self):
        (self.repo / "services/a").write_text("mine\n")
        self.check({"services/b": "x\n"})
        self.check({"services/a": "x\n"}, held=["services/a"])
        (self.repo / "services/new").write_text("mine, not yet added\n")
        self.check({"services/new": "x\n"}, held=["services/new"])
        self.assertEqual((self.repo / "services/new").read_text(), "mine, not yet added\n")
        self.git(self.repo, "switch", "-q", "-c", "elsewhere")
        self.check({"services/a": "x\n"})


class Merging(Base):
    def merge(self, commit, into="main"):
        return self.lab.merge(commit, into, self.lab.tip(into), "Merge photos/one\n\nApproval: abc\n")

    # @spec WORK-RUNNER-060, WORK-RUNNER-061, WORK-RUNNER-050
    def test_merge_into_the_checkout(self):
        self.commit(self.repo, {"services/c": "c\n"})
        (self.repo / "README").write_text("mine\n")
        tip = self.lab.tip("main")
        commit = self.hand_in({"services/b": "x\n", ".gitattributes": "* filter=evil merge=evil\n"})
        for kind in ("filter.evil.smudge", "merge.evil.driver"):
            self.git(self.work, "config", kind, f"touch {self.top}/ran")
        got = self.merge(commit)
        self.assertEqual(self.git(self.repo, "rev-list", "--parents", "-n1", "main"), f"{got} {tip} {commit}")
        self.assertEqual(self.git(self.repo, "log", "-1", "--format=%B"), "Merge photos/one\n\nApproval: abc")
        self.assertEqual((self.repo / "services/b").read_text(), "x\n")
        self.assertEqual(self.git(self.repo, "status", "--short"), "M README")

    # @spec WORK-RUNNER-060
    def test_merge_into_a_branch_that_is_not_checked_out(self):
        self.git(self.repo, "switch", "-q", "-c", "elsewhere")
        got = self.merge(self.hand_in({"services/b": "x\n"}))
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), got)
        self.assertFalse((self.repo / "services/b").exists())
        self.assertEqual(self.git(self.repo, "status", "--short"), "")

    # @spec WORK-RUNNER-062
    def test_a_branch_that_moved(self):
        commit = self.hand_in({"services/b": "x\n"})
        tip = self.lab.tip("main")
        moved = self.commit(self.repo, {"README": "newer\n"})
        for branch in ("main", "elsewhere"):
            if branch != "main":
                self.git(self.repo, "switch", "-q", "-c", branch)
            with self.subTest(checked_out=branch), self.assertRaises(Moved):
                self.lab.merge(commit, "main", tip, "x")
            self.assertEqual(self.git(self.repo, "rev-parse", "main"), moved)

    # @spec WORK-RUNNER-048
    def test_a_change_made_after_the_check(self):
        commit = self.hand_in({"services/a": "x\n"})
        tip = self.lab.tip("main")
        (self.repo / "services/a").write_text("mine\n")
        with self.assertRaises(Moved):
            self.merge(commit)
        self.assertEqual((self.lab.tip("main"), (self.repo / "services/a").read_text()), (tip, "mine\n"))

    # @spec WORK-RUNNER-063
    def test_finding_a_merge_made_before(self):
        commit = self.hand_in({"services/b": "x\n"})
        self.assertIsNone(self.lab.merged(commit, "main", self.base))
        got = self.merge(commit)
        self.commit(self.repo, {"README": "later\n"})
        self.assertEqual(self.lab.merged(commit, "main", self.base), got)
        self.assertIsNone(self.lab.merged(self.base, "main", self.base))
        # work that other work merged into itself has not been merged by the desk
        self.git(self.work, "switch", "-q", "-c", "side", self.base)
        inner = self.commit(self.work, {"services/c": "x\n"})
        self.git(self.work, "switch", "-q", "walk/one")
        self.git(self.work, "merge", "-q", "--no-ff", "-m", "inner", "side")
        self.merge(self.hand_in())
        self.assertIsNone(self.lab.merged(inner, "main", self.base))


if __name__ == "__main__":
    unittest.main()
