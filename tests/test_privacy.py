"""The privacy scan, run as a program on throwaway repos.

What it looks for is written here in pieces, so that this file passes the scan itself."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "tools" / "privacy-scan"
D, C, AT, S = ".", ":", "@", "/"
LAN = D.join(("192", "168", "7", "23"))
ZERO = "0" * 40


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.home = self.base / "h"
        self.repo.mkdir()
        self.home.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C.UTF-8",
                    "GIT_AUTHOR_NAME": "Alex", "GIT_AUTHOR_EMAIL": "alex@example.com",
                    "GIT_COMMITTER_NAME": "Alex", "GIT_COMMITTER_EMAIL": "alex@example.com"}
        self.git("init", "-q", "-b", "main")

    def git(self, *args, env=None, ok=True, **kw):
        r = subprocess.run(["git", *args], cwd=self.repo, env={**self.env, **(env or {})}, capture_output=True, text=True, **kw)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def write(self, path, content, add=True):
        p = self.repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode())
        if add:
            self.git("add", "--", path)

    def commit(self, message="work", **kw):
        self.git("commit", "-q", "--allow-empty", "-m", message, **kw)

    def names(self, text):
        f = self.home / ".config" / "lid-homelab" / "private-names"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)

    def scan(self, *args, env=None, cwd=None):
        r = subprocess.run([sys.executable, str(SCAN), *args], cwd=cwd or self.repo, env={**self.env, **(env or {})},
                           capture_output=True, text=True)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def kinds(self, text):
        """The kinds found in one staged file holding text."""
        self.write("f.txt", text)
        r = self.scan("--staged")
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return [line.split()[1] for line in r.stdout.splitlines() if line.startswith("f.txt:")]


class Finds(Repo):
    def check(self, kind, found, passed):
        for text in found:
            with self.subTest(found=text):
                self.assertEqual(self.kinds(f"x {text} y\n"), [kind])
        for text in passed:
            with self.subTest(passed=text):
                self.assertEqual(self.kinds(f"x {text} y\n"), [])

    # @spec PRIVACY-001
    def test_ipv4(self):
        dot = D.join
        self.check("ipv4",
                   [LAN, dot(("10", "0", "0", "5")), dot(("172", "20", "1", "1")), dot(("100", "80", "3", "4")),
                    dot(("81", "2", "69", "160")), f"http://{LAN}:8080/", f"host_{LAN}", f"ip={LAN}.", f"({LAN}/24)",
                    dot(("169", "254", "3", "4")), f"::ffff:{LAN}"],
                   ["127.0.0.1", "0.0.0.0", "255.255.255.0", "224.0.0.251", "192.0.2.7", "198.51.100.7", "203.0.113.7",
                    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "1.2.3", "1.2.3.4.5",
                    "300.1.1.1"])

    # @spec PRIVACY-002
    def test_ipv6(self):
        self.check("ipv6",
                   [C.join(("2a01", "4f8", "1", "2", "", "5")), C.join(("fd12", "3456", "", "1")),
                    C.join(("fe80", "", "1ff", "fe23", "4567", "890a")), "[" + C.join(("2600", "", "1")) + "]:443"],
                   ["::1", "2001:db8::1", "3fff::1", "12:30:45", "a::b", "[::2]", "std::string", "ff02::1", "2000::/3", "fc00::/7", "fd00::/8", "fe80::/10"])

    # @spec PRIVACY-003
    def test_mac(self):
        pairs = ("3c", "22", "fb", "0a", "1b", "2c")
        self.check("mac", [C.join(pairs), "-".join(pairs).upper()],
                   ["00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:00:5e:00:53:01", "00-00-5E-00-53-AF",
                    C.join(pairs * 3)])

    # @spec PRIVACY-004
    def test_email(self):
        self.check("email", ["sam" + AT + "gmail.com", "s.k+x" + AT + "mail.sam-k.org", "<sam" + AT + "proton.me>"],
                   ["alex@example.com", "a@mail.example.org", "a@b.example", "a@b.test", "a@b.invalid",
                    "alex@users.noreply.github.com", "git@github.com", "noreply@anthropic.com", "backup@home.service",
                    "tick@home.timer", "pkg@1.2.3", "actions/checkout@v7.0.1"])

    # @spec PRIVACY-005
    def test_home(self):
        self.check("home", [S + "home/sam", S + "Users/sam/x", "box:" + S + "home/sam.k/x", "C:\\Users" + "\\sam\\x",
                            "'" + S + "home/alexander'"],
                   ["/home/alex", "/home/alex/lab", "/Users/alex.", "/home/lidagent/x", "/home/<you>", "/home/$USER", "/home",
                    "https://example.com/home/page"])

    # @spec PRIVACY-006
    def test_host(self):
        self.check("host", ["nas" + ".lan", "box.tail1234" + ".ts.net", "http://nas" + ".lan:80/", "NAS" + ".LAN"],
                   ["planet.land", "the .lan suffix", "nas.example"])

    # @spec PRIVACY-007
    def test_secret(self):
        body = "A1b2C3d4" * 6
        self.check("secret",
                   ["-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----BEGIN " + "PRIVATE KEY-----", "gh" + "p_" + body[:36],
                    "github" + "_pat_" + body, "sk-" + "ant-api03-" + body, "sk-" + "proj-" + body,
                    "AK" + "IA" + "ABCDEFGH23456789", "xox" + "b-1234567890-" + body[:20], "tskey" + "-auth-" + body[:20],
                    "AGE-SECRET-" + "KEY-1" + "Q" * 58],
                   ["-----BEGIN PUBLIC KEY-----", "task-force", "sk-", "ghp_short"])

    # @spec PRIVACY-008
    def test_name(self):
        self.names("# mine\nzorblax\nMy Box\n\n")
        self.check("name", ["zorblax", "ZORBLAX-2", "the_zorblax_repo", "my box"], ["zorblaxes", "zorblax2", "mybox"])

    # @spec PRIVACY-009
    def test_binary(self):
        for data in (b"\x89PNG\x00\x01", b"caf\xe9\n", "hi".encode("utf-16")):
            with self.subTest(data):
                self.assertEqual(self.kinds(data), ["binary"])

    def test_every_finding_on_a_line_has_its_place(self):
        self.write("f.txt", f"ok\n{LAN} and {LAN}\n")
        lines = self.scan("--staged").stdout.splitlines()
        self.assertEqual([line.split()[0] for line in lines[:2]], ["f.txt:2:1", "f.txt:2:18"])

    def test_a_long_line_is_quick(self):
        self.write("f.txt", "aB3." * 500_000 + "\n" + "a" * 2_000_000 + "\n" + "a:" * 1_000_000)
        r = subprocess.run([sys.executable, str(SCAN), "--staged"], cwd=self.repo, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)


class NamesAndExceptions(Repo):
    # @spec PRIVACY-020
    def test_no_names(self):
        for text in (None, "# nothing yet\n\n"):
            if text is not None:
                self.names(text)
            r = self.scan("--staged")
            self.assertEqual(r.returncode, 0)
            self.assertIn("only the general kinds", r.stdout + r.stderr)
            self.assertEqual(self.scan("--staged", "--require-names").returncode, 2)
        self.names("zorblax\n")
        r = self.scan("--staged", "--require-names")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("only the general kinds", r.stdout + r.stderr)

    # @spec PRIVACY-021
    def test_short_name(self):
        self.names("zorblax\nab\n")
        r = self.scan("--staged")
        self.assertEqual(r.returncode, 2)
        self.assertIn("line 2", r.stderr)

    # @spec PRIVACY-022
    def test_exception_is_for_the_whole_text_and_its_kind_and_staged(self):
        entry = f"# why\n\nipv4: {LAN} -- the example\n"
        self.write(".privacy-allow", entry, add=False)
        self.assertEqual(self.kinds(LAN), ["ipv4"])
        self.git("add", ".privacy-allow")
        self.assertEqual(self.kinds(LAN), [])
        self.assertEqual(self.kinds(LAN + "4"), ["ipv4"])
        self.write(".privacy-allow", f"host: {LAN} -- wrong kind\n")
        self.assertEqual(self.kinds(LAN), ["ipv4"])

    # @spec PRIVACY-023
    def test_binary_exception_is_for_one_version(self):
        self.write("p.png", b"\x00one")
        blob = self.git("rev-parse", ":p.png").stdout.strip()
        self.write(".privacy-allow", f"binary: p.png@{blob} -- made on a blank VM\n")
        self.assertEqual(self.scan("--staged").returncode, 0)
        self.write("p.png", b"\x00two")
        self.assertEqual(self.scan("--staged").returncode, 1)

    # @spec PRIVACY-024
    def test_bad_exceptions(self):
        for line in (f"ipv4: {LAN}", f"{LAN} -- why", "ipv4:  -- why", f"ipv4: {LAN} -- ", "name: zorblax -- why",
                     "secret: x -- why", "ipv5: x -- why"):
            with self.subTest(line):
                self.write(".privacy-allow", "# one\n" + line + "\n")
                r = self.scan("--staged")
                self.assertEqual(r.returncode, 2)
                self.assertIn("line 2", r.stderr)


class Modes(Repo):
    # @spec PRIVACY-030
    def test_staged_reads_the_index(self):
        self.write("a.txt", LAN)
        self.write("a.txt", "clean", add=False)
        self.assertEqual(self.scan("--staged").returncode, 1)
        self.git("add", "a.txt")
        self.write("a.txt", LAN, add=False)
        self.assertEqual(self.scan("--staged").returncode, 0)

    # @spec PRIVACY-030
    def test_staged_reads_whole_changed_files_and_no_others(self):
        self.write("old.txt", LAN)
        self.commit()
        self.write("new.txt", "clean")
        self.assertEqual(self.scan("--staged").returncode, 0)
        self.write("old.txt", LAN + "\nmore")
        self.assertEqual(self.scan("--staged").returncode, 1)
        self.git("rm", "-qf", "old.txt")
        self.assertEqual(self.scan("--staged").returncode, 0)

    # @spec PRIVACY-030
    def test_staged_from_a_folder_below_and_odd_paths(self):
        self.write("sub/ü \n:x.txt", LAN)
        self.assertEqual(self.scan("--staged", cwd=self.repo / "sub").returncode, 1)

    # @spec PRIVACY-030, PRIVACY-040
    def test_staged_paths(self):
        self.names("zorblax\n")
        self.write("docs/zorblax/a.txt", "clean")
        r = self.scan("--staged")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("zorblax", r.stdout + r.stderr)

    # @spec PRIVACY-031
    def test_staged_people(self):
        self.write("a.txt", "clean")
        for var in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
            self.assertEqual(self.scan("--staged", env={var: "sam" + AT + "gmail.com"}).returncode, 1)
        self.names("zorblax\n")
        self.assertEqual(self.scan("--staged", env={"GIT_AUTHOR_NAME": "Zorblax"}).returncode, 1)

    # @spec PRIVACY-032
    def test_message(self):
        f = self.base / "msg"
        for text, code in ((f"fix {LAN}\n", 1), (f"fix\n\n# On {LAN}\n", 0),
                           (f"fix\n# ------------------------ >8 ------------------------\n{LAN}\n", 0)):
            with self.subTest(text):
                f.write_text(text)
                self.assertEqual(self.scan("--message", str(f)).returncode, code)

    # @spec PRIVACY-033
    def test_history_keeps_what_was_removed(self):
        self.write("a.txt", LAN)
        self.commit()
        bad = self.git("rev-parse", "HEAD").stdout.strip()
        self.write("a.txt", "clean")
        self.commit()
        r = self.scan("--history")
        self.assertEqual(r.returncode, 1)
        self.assertIn(bad[:12], r.stdout)
        self.assertEqual(self.scan("--staged").returncode, 0)

    # @spec PRIVACY-033
    def test_history_paths_messages_people_tags_and_refs(self):
        self.names("zorblax\n")
        self.write("a.txt", "clean")
        self.commit()
        self.assertEqual(self.scan("--history").returncode, 0)
        cases = {
            "path": lambda: (self.git("mv", "a.txt", "zorblax.txt"), self.commit()),
            "message": lambda: self.commit(f"moved to {LAN}"),
            "author": lambda: self.commit(env={"GIT_AUTHOR_EMAIL": "sam" + AT + "gmail.com"}),
            "committer": lambda: self.commit(env={"GIT_COMMITTER_NAME": "zorblax"}),
            "tag message": lambda: self.git("tag", "-a", "t", "-m", LAN),
            "tagger": lambda: self.git("tag", "-a", "t", "-m", "x", env={"GIT_COMMITTER_EMAIL": "sam" + AT + "gmail.com"}),
            "other branch": lambda: (self.git("switch", "-qc", "side"), self.commit(LAN), self.git("switch", "-q", "main")),
            "detached": lambda: (self.git("switch", "-q", "--detach"), self.commit(LAN)),
        }
        for name, act in cases.items():
            with self.subTest(name):
                act()
                r = self.scan("--history")
                self.assertEqual(r.returncode, 1, name)
                self.assertNotIn("zorblax", r.stdout.lower())
                self.git("switch", "-q", "-f", "main")
                self.git("reset", "-q", "--hard", self.git("rev-list", "--max-parents=0", "HEAD").stdout.strip())
                self.git("tag", "-d", "t", ok=False)
                self.git("branch", "-D", "side", ok=False)
                self.assertEqual(self.scan("--history").returncode, 0, name)

    # @spec PRIVACY-033
    def test_history_of_a_merge(self):
        self.write("a.txt", "one\n")
        self.commit()
        self.git("switch", "-qc", "side")
        self.write("b.txt", "two\n")
        self.commit()
        self.git("switch", "-q", "main")
        self.write("c.txt", "three\n")
        self.commit()
        self.git("merge", "-q", "--no-commit", "side")
        self.write("d.txt", LAN)
        self.commit("merge")
        self.assertEqual(self.scan("--history").returncode, 1)

    # @spec PRIVACY-034
    def test_shallow(self):
        self.commit("one")
        self.commit("two")
        self.git("clone", "-q", "--depth", "1", "file://" + str(self.repo), str(self.base / "shallow"))
        self.assertEqual(self.scan("--history", cwd=self.base / "shallow").returncode, 2)

    # @spec PRIVACY-035
    def test_could_not_scan(self):
        self.assertEqual(self.scan("--staged", cwd=self.base).returncode, 2)
        self.assertEqual(self.scan("--message", str(self.base / "gone")).returncode, 2)
        self.assertEqual(self.scan().returncode, 2)

    # @spec PRIVACY-033
    def test_history_of_an_empty_repo(self):
        self.assertEqual(self.scan("--history").returncode, 0)


class Output(Repo):
    # @spec PRIVACY-040, PRIVACY-041
    def test_never_prints_what_it_found(self):
        self.names("zorblax\n")
        mail = "sam" + AT + "gmail.com"
        self.write(f"{LAN}/zorblax.txt", f"{LAN} {mail} zorblax\n")
        r = self.scan("--staged", env={"GIT_AUTHOR_EMAIL": mail})
        self.assertEqual(r.returncode, 1)
        self.git("commit", "-qm", f"zorblax {LAN}", env={"GIT_AUTHOR_EMAIL": mail})
        h = self.scan("--history")
        self.assertEqual(h.returncode, 1)
        for text in (LAN, mail, "zorblax"):
            self.assertNotIn(text, r.stdout + r.stderr + h.stdout + h.stderr)
        self.write("clean.txt", "clean")
        self.assertEqual(self.scan("--staged").returncode, 0)


class WhereItRuns(Repo):
    # @spec PRIVACY-050
    def test_hooks_refuse_the_commit(self):
        for path in ("tools/privacy-scan", ".githooks/pre-commit", ".githooks/commit-msg"):
            self.write(path, (ROOT / path).read_bytes())
            (self.repo / path).chmod(0o755)
            self.assertTrue(os.access(ROOT / path, os.X_OK), path)
        self.git("add", "-A")
        self.git("config", "core.hooksPath", ".githooks")
        self.git("commit", "-qm", "clean")
        self.write("a.txt", LAN)
        self.assertNotEqual(self.git("commit", "-qm", "x", ok=False).returncode, 0)
        self.write("a.txt", "clean")
        self.assertNotEqual(self.git("commit", "-qm", f"at {LAN}", ok=False).returncode, 0)
        mail = {"GIT_AUTHOR_EMAIL": "sam" + AT + "gmail.com"}
        self.assertNotEqual(self.git("commit", "-qm", "x", ok=False, env=mail).returncode, 0)
        self.git("commit", "-qm", "clean again")

    # @spec PRIVACY-051
    def test_workflow(self):
        text = (ROOT / ".github/workflows/check.yml").read_text()
        for needed in ("push:", "pull_request:", "fetch-depth: 0", "tools/privacy-scan --history",
                       "python3 -m unittest discover -s tests -t ."):
            self.assertIn(needed, text)


if __name__ == "__main__":
    unittest.main()
