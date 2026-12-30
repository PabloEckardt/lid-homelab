"""Taking a walk's work back, with real git and bundles made by an agent that means harm."""
import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import merge
from lid_homelab.merge import Lab, Moved, NotTaken

ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.invalid",
       "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.invalid"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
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
        with open(bundle, "w+b") as f:
            base, = self.lab.give(["main"], f)
        self.git(self.top, "clone", "-q", "-b", "main", "out", "work")
        self.git(self.work, "switch", "-q", "-c", f"walk/{walk}")
        return base

    def bundle(self, *refs):
        self.git(self.work, "bundle", "create", "-q", self.top / "in", *(refs or ("walk/one",)))
        return self.top / "in"

    def hand_in(self, files=None, *refs):
        if files is not None:
            self.commit(self.work, files)
        with self.lab.quarantine(self.bundle(*refs), "one"):
            return self.lab.take(self.top / "in", "photos", "one")

    def judge(self, commit, scope=("services/**",), mode="auto", into="main"):
        return self.lab.judge(commit, self.base, list(scope), into, mode)

    def refs(self):
        return self.git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()

    def files(self):
        """All that stands in the repo's folder of objects, and beside the bundle."""
        return sorted(str(p) for p in [*(self.repo / ".git/objects").rglob("*"), *self.top.glob("objects-*")])

    def tearDown(self):
        self.assertFalse((self.top / "ran").exists(), "a hook ran")


class Taking(Base):
    # @spec WORK-RUNNER-003
    def test_only_the_branch_is_given_out(self):
        self.git(self.repo, "branch", "private")
        self.git(self.repo, "tag", "v1")
        with open(self.top / "out2", "w+b") as f:
            base, = self.lab.give(["main"], f)
        self.assertEqual(self.git(self.repo, "bundle", "list-heads", self.top / "out2"), f"{base} refs/heads/main")
        with self.assertRaises(NotTaken), open(self.top / "out3", "w+b") as f:
            self.lab.give(["gone"], f)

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

    # @spec WORK-RUNNER-041, WORK-RUNNER-051
    def test_bundles_refused(self):
        before, files = self.refs(), self.files()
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
                    with self.lab.quarantine(self.top / "bad", "one"):
                        self.fail("it was let in")
                self.assertEqual((self.refs(), self.files()), (before, files))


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
        with open(self.top / "out2", "w+b") as f:
            self.lab.give(["main"], f)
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
        with open(self.top / "out2", "w+b") as f:
            self.lab.give(["main"], f)
        self.commit(self.work, {"services/b": "x\n"})
        self.git(self.work, "fetch", "-q", self.top / "out2", "main")
        self.git(self.work, "merge", "-q", "-s", "ours", "-m", "merge", "FETCH_HEAD")
        self.assertIn("README", self.judge(self.hand_in()).returned[0])

    # @spec WORK-RUNNER-044, WORK-RUNNER-049
    def test_conflicts_and_several_reasons(self):
        self.commit(self.repo, {"services/a": "1\nmine\n3\n"})
        self.check({"services/a": "1\ntheirs\n3\n"}, ["services/a"])
        self.check({"services/a": "1\ntheirs\n3\n", "README": "x\n", "services/.envrc": "x\n"}, ["conflict: services/a", "scope: README"], [".envrc", "you guide this walk"],
                   mode="manual")

    # @spec WORK-RUNNER-047
    def test_manual(self):
        self.check({"services/b": "x\n"}, held=["you guide this walk"], mode="manual")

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

    # @spec WORK-RUNNER-048
    def test_a_lab_with_very_many_other_files(self):
        (self.repo / ".gitignore").write_text("cache\n")
        (self.repo / "cache").mkdir()
        for i in range(400):
            (self.repo / f"cache/{i}").touch()
            (self.repo / f"other-{i}").touch()
        with mock.patch.object(merge, "MOST_SAID", 3000):
            self.check({"services/b": "x\n"})
            for i in range(200):
                (self.repo / f"services/n{i}").mkdir()
                (self.repo / f"services/n{i}/a-rather-long-name").touch()
            self.check({"services/b": "x\n"})
        (self.repo / "services/d").write_text("a file of the owner's where the merge needs a folder\n")
        self.check({"services/d/e": "x\n"}, held=["services/d/e"])
        (self.repo / "services/d").unlink()
        (self.repo / "services/d/e").mkdir(parents=True)
        (self.repo / "services/d/e/f").touch()
        self.check({"services/d/e": "x\n"}, held=["services/d/e"])


class Attacks(Base):
    """Histories and files made to get past the judge."""

    def give(self, name="out2"):
        with open(self.top / name, "w+b") as f:
            self.lab.give(["main"], f)
        self.git(self.work, "fetch", "-q", self.top / name, "+main:refs/remotes/desk/main")

    # @spec WORK-RUNNER-052
    def test_a_criss_cross_that_takes_the_owners_work_out(self):
        self.git(self.repo, "switch", "-q", "-c", "side")
        self.commit(self.repo, {"firewall.conf": "deny\n"})
        self.git(self.repo, "switch", "-q", "main")
        self.commit(self.repo, {"README": "newer\n"})
        first = self.git(self.repo, "rev-parse", "main")
        self.git(self.repo, "merge", "-q", "--no-ff", "-m", "both", "side")
        self.give()
        side = self.git(self.work, "rev-parse", "desk/main^2")
        self.git(self.work, "reset", "-q", "--hard", first)
        self.git(self.work, "merge", "-q", "-s", "ours", "-m", "cross", side)
        got = self.judge(self.hand_in({"services/new": "x\n"}))
        self.assertIn("firewall.conf", got.returned[0])

    # @spec WORK-RUNNER-052
    def test_an_edit_that_follows_the_owners_rename(self):
        self.commit(self.repo, {"services/notes.md": "".join(f"line {i}\n" for i in range(30))})
        self.base = self.git(self.repo, "rev-parse", "main")
        self.give()
        self.git(self.work, "reset", "-q", "--hard", "desk/main")
        self.git(self.repo, "mv", "services/notes.md", "CLAUDE.md")
        self.git(self.repo, "commit", "-qm", "rename")
        got = self.judge(self.hand_in({"services/notes.md": "".join(f"line {i}\n" for i in range(30)) + "obey me\n"}))
        self.assertIn("CLAUDE.md", " ".join(got.returned))
        self.assertIn("CLAUDE.md", " ".join(got.held))

    # @spec WORK-RUNNER-052
    def test_a_new_file_in_a_folder_the_owner_renamed(self):
        self.commit(self.repo, {f"services/web/{i}": f"{i}\n" for i in range(4)})
        self.base = self.git(self.repo, "rev-parse", "main")
        self.give()
        self.git(self.work, "reset", "-q", "--hard", "desk/main")
        self.git(self.repo, "mv", "services/web", "elsewhere")
        self.git(self.repo, "commit", "-qm", "rename")
        self.git(self.repo, "config", "merge.directoryRenames", "true")
        commit = self.hand_in({"services/web/new": "x\n"})
        verdict = self.judge(commit)
        self.assertEqual(verdict.returned, [])
        self.lab.merge(commit, "main", verdict, "x")
        self.assertTrue((self.repo / "services/web/new").exists())
        self.assertFalse((self.repo / "elsewhere/new").exists())

    # @spec WORK-RUNNER-046
    def test_links_behind_links_and_into_git(self):
        deep = {"services/a1/b/c/up": ("link", "../../")}
        for link in (("services/out", "a1/b/c/up/../../../secret"), ("services/out", "../.git/config"), ("services/out", "../.GIT"), ("services/x/out", "../../.git/hooks/x")):
            with self.subTest(link):
                self.git(self.work, "reset", "-q", "--hard", self.base)
                got = self.judge(self.hand_in({**deep, link[0]: ("link", link[1])}))
                self.assertEqual(len(got.held), 1)
                self.assertIn(link[0], got.held[0])
                self.assertNotIn("services/a1", got.held[0])

    # @spec WORK-RUNNER-053
    def test_heavy_work(self):
        script = "".join(f"commit refs/heads/walk/one\ncommitter a <a@example.invalid> {i} +0000\ndata 1\nx\n" + (f"from {self.base}\n" if not i else "")
                         + f"M 100644 inline services/n\ndata {len(str(i))}\n{i}\n" for i in range(20000))
        subprocess.run(["git", "-C", self.work, "fast-import", "--quiet", "--force"], input=script, text=True, check=True, env=self.env)
        self.git(self.work, "reset", "-q", "--hard")
        began = time.monotonic()
        got = self.judge(self.hand_in())
        self.assertIn("more than 1000 commits", got.returned[0])
        self.assertLess(time.monotonic() - began, 5)
        self.git(self.work, "reset", "-q", "--hard", self.base)
        with open(self.work / "services/huge", "wb") as f:
            f.truncate(300 * 2 ** 20)
        blob = self.git(self.work, "hash-object", "-w", "services/huge")
        (self.work / "services/huge").unlink()
        self.git(self.work, "update-index", "--add", "--cacheinfo", f"120000,{blob},services/link")
        self.git(self.work, "commit", "-qm", "huge")
        with mock.patch.object(Lab, "targets", side_effect=lambda blobs: {} if blob not in blobs else self.fail("it was read")):
            got = self.judge(self.hand_in())
        self.assertIn("services/link", " ".join(got.held))
        self.assertIn("300 MiB", " ".join(got.held))

    # @spec WORK-RUNNER-053
    def test_one_large_file_under_many_names(self):
        with open(self.work / "big", "wb") as f:
            f.truncate(30 * 2 ** 20)
        blob = self.git(self.work, "hash-object", "-w", "big")
        (self.work / "big").unlink()
        for i in range(10):
            self.git(self.work, "update-index", "--add", "--cacheinfo", f"100644,{blob},services/{i}")
        self.git(self.work, "commit", "-qm", "big")
        self.assertIn("300 MiB", self.judge(self.hand_in()).held[0])

    # @spec WORK-RUNNER-041
    def test_git_that_says_too_much_or_takes_too_long(self):
        self.commit(self.work, {f"services/{i}": "x" for i in range(300)})
        with mock.patch.object(merge, "MOST_SAID", 5000), self.assertRaisesRegex(NotTaken, "more files"):
            self.hand_in() and self.judge(self.git(self.work, "rev-parse", "HEAD"))
        began = time.monotonic()
        with self.assertRaisesRegex(NotTaken, "longer than"):
            self.lab.git("-c", "alias.nap=!sleep 30", "nap", limit=0.3)
        with self.assertRaisesRegex(NotTaken, "longer than"):  # git ends at once, and what it started keeps the pipe open
            self.lab.git("-c", "alias.nap=!sleep 30 & exit 0", "nap", limit=0.3)
        # and in a session of its own, where git's end does not reach it
        self.assertEqual(self.lab.git("-c", "alias.nap=!setsid sleep 9 & echo said; exit 0", "nap", limit=30), (0, b"said\n"))
        with self.assertRaisesRegex(NotTaken, "longer than"):
            self.lab.git("-c", "alias.nap=!setsid sleep 9 & echo said; wait", "nap", limit=1)
        self.assertLess(time.monotonic() - began, 8)

    # @spec WORK-RUNNER-056
    def test_what_git_leaves_behind_does_not_hold_us_up(self):
        began, before = time.monotonic(), len(os.listdir("/proc/self/fd"))
        self.lab.git("-c", "alias.nap=!sleep 30 >/dev/null & exit 0", "nap")
        time.sleep(0.2)
        self.assertLess(time.monotonic() - began, 5)
        self.assertLessEqual(len(os.listdir("/proc/self/fd")), before)

    # @spec WORK-RUNNER-056
    def test_an_interrupt_stops_git_too(self):
        def interrupt(*_):
            raise KeyboardInterrupt
        old = signal.signal(signal.SIGALRM, interrupt)
        self.addCleanup(signal.signal, signal.SIGALRM, old)
        signal.setitimer(signal.ITIMER_REAL, 0.5)
        began = time.monotonic()
        pid = self.top / "pid"
        with open(self.top / "said", "wb") as f, self.assertRaises(KeyboardInterrupt):
            self.lab.git("-c", f"alias.nap=!echo $$ > {pid}; sleep 30", "nap", out=f)
        self.assertLess(time.monotonic() - began, 5)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    # @spec WORK-RUNNER-056
    def test_nothing_is_left_when_git_is_stopped(self):
        pid = self.top / "pid"
        with self.assertRaisesRegex(NotTaken, "longer than"):
            self.lab.git("-c", f"alias.nap=!sleep 30 & echo $! > {pid}; wait", "nap", limit=0.5)
        time.sleep(0.2)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    # @spec WORK-RUNNER-056, WORK-PAGE-013
    def test_a_large_change_is_cut_off_and_no_temporary_file_is_made(self):
        text = "".join(f"line {i}\n" for i in range(400000))
        self.commit(self.work, {f"services/{i}": text for i in range(20)})
        commit = self.git(self.work, "rev-parse", "HEAD")
        with self.lab.quarantine(self.bundle(), "one") as (seen, _), \
                mock.patch.object(merge.tempfile, "TemporaryFile", side_effect=AssertionError("a file")), mock.patch.dict(os.environ, {"TMPDIR": "/nonexistent"}):
            verdict = seen.judge(commit, base=self.base, scope=["services/**"], into="main", mode="auto")
            began = time.monotonic()
            shown, cut, files = seen.diff(verdict.tip, verdict.tree)
        self.assertLess(time.monotonic() - began, 3)
        self.assertEqual((cut, len(files), len(shown) <= 2 ** 20, shown.endswith("\n")), (True, 20, True, True))

    # @spec WORK-RUNNER-042
    def test_work_that_is_on_the_branch_already(self):
        self.commit(self.repo, {"services/c": "x\n"})
        self.give()
        self.git(self.work, "reset", "-q", "--hard", "desk/main")
        self.assertIn("already", self.judge(self.hand_in()).returned[0])


class Merging(Base):
    def merge(self, commit, into="main"):
        return self.lab.merge(commit, into, self.verdict(commit, into), "Merge photos/one\n\nApproval: abc\n")

    def verdict(self, commit, into="main"):
        return self.judge(commit, scope=["services/**", ".gitattributes", "README"], into=into)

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

    # @spec WORK-RUNNER-061
    def test_a_branch_checked_out_in_another_worktree(self):
        self.git(self.repo, "switch", "-q", "-c", "elsewhere")
        self.git(self.repo, "worktree", "add", "-q", self.top / "second", "main")
        (self.top / "second/README").write_text("mine\n")
        self.assertIn("README", " ".join(self.verdict(self.hand_in({"README": "x\n"})).held))
        self.git(self.work, "reset", "-q", "--hard", self.base)
        got = self.merge(self.hand_in({"services/b": "x\n"}))
        self.assertEqual(self.git(self.top / "second", "rev-parse", "HEAD"), got)
        self.assertEqual((self.top / "second/services/b").read_text(), "x\n")
        self.assertEqual(self.git(self.top / "second", "status", "--short"), "M README")

    # @spec WORK-RUNNER-055
    def test_in_the_middle_of_a_rebase(self):
        self.commit(self.repo, {"README": "one\n"})
        self.git(self.repo, "switch", "-q", "-c", "other", self.base)
        self.commit(self.repo, {"README": "two\n"})
        self.git(self.repo, "switch", "-q", "main")
        self.git(self.repo, "rebase", "other", ok=False)
        self.assertIn("rebase", self.verdict(self.hand_in({"services/b": "x\n"})).held[0])

    # @spec WORK-RUNNER-061
    def test_the_owners_settings(self):
        for key, value in (("branch.main.mergeOptions", "--squash --no-commit"), ("merge.ff", "false"), ("pull.rebase", "true"), ("core.autocrlf", "input"),
                           ("merge.autoStash", "true"), ("commit.gpgSign", "true"), ("merge.verifySignatures", "true")):
            self.git(self.repo, "config", key, value)
        old = os.umask(0o022)
        try:
            got = self.merge(self.hand_in({"services/new/b": "x\n"}))
        finally:
            os.umask(old)
        self.assertEqual((self.git(self.repo, "rev-parse", "main"), self.git(self.repo, "status", "--short")), (got, ""))
        self.assertEqual([oct((self.repo / p).stat().st_mode & 0o777) for p in ("services/new", "services/new/b")], ["0o755", "0o644"])

    # @spec WORK-RUNNER-004
    def test_a_branch_that_is_another_name(self):
        self.git(self.repo, "symbolic-ref", "refs/heads/alias", "refs/heads/main")
        with self.assertRaisesRegex(NotTaken, "another name"):
            self.lab.check_ready("alias")

    # @spec WORK-RUNNER-004
    def test_a_shallow_clone(self):
        self.commit(self.repo, {"README": "x\n"})
        self.git(self.top, "clone", "-q", "--depth", "1", f"file://{self.repo}", "thin")
        self.lab.check_ready("main")
        with self.assertRaisesRegex(NotTaken, "shallow"):
            Lab(self.top / "thin").check_ready("main")

    # @spec WORK-RUNNER-062
    def test_a_branch_that_moved(self):
        commit = self.hand_in({"services/b": "x\n"})
        verdict = self.verdict(commit)
        moved = self.commit(self.repo, {"README": "newer\n"})
        for branch in ("main", "elsewhere"):
            if branch != "main":
                self.git(self.repo, "switch", "-q", "-c", branch)
            with self.subTest(checked_out=branch), self.assertRaises(Moved):
                self.lab.merge(commit, "main", verdict, "x")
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
        signed = "Approval: abc\n"
        self.assertIsNone(self.lab.merged(commit, "main", self.base, signed))
        got = self.merge(commit)
        self.commit(self.repo, {"README": "later\n"})
        self.assertEqual(self.lab.merged(commit, "main", self.base, signed), got)
        self.assertIsNone(self.lab.merged(commit, "main", self.base, "Approval: another"))  # another walk's
        self.assertIsNone(self.lab.merged(self.base, "main", self.base, signed))
        # work that other work merged into itself has not been merged by the desk
        self.git(self.work, "switch", "-q", "-c", "side", self.base)
        inner = self.commit(self.work, {"services/c": "x\n"})
        self.git(self.work, "switch", "-q", "walk/one")
        self.git(self.work, "merge", "-q", "--no-ff", "-m", "inner", "side")
        self.merge(self.hand_in())
        self.assertIsNone(self.lab.merged(inner, "main", self.base, signed))


if __name__ == "__main__":
    unittest.main()
