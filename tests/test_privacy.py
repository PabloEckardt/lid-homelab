"""The privacy scan, run as a program on throwaway repos.

What it looks for is written here in pieces, so that this file passes the scan itself."""
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN = ROOT / "tools" / "privacy-scan"
D, C, AT, S = ".", ":", "@", "/"
LAN = D.join(("192", "168", "7", "23"))
ZERO = "0" * 40
MAIL = "sam" + AT + "gmail.com"
TOOLS = ("privacy-scan", "privacy-hook", "install-hooks")


class Repo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "re po"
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

    def scan(self, *args, env=None, cwd=None, stdin=""):
        r = subprocess.run([sys.executable, str(SCAN), *args], cwd=cwd or self.repo, env={**self.env, **(env or {})},
                           capture_output=True, text=True, input=stdin)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def kinds(self, text):
        """The kinds found in one staged file holding text."""
        self.write("f.txt", text)
        r = self.scan("--staged")
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return sorted({line.split()[1] for line in r.stdout.splitlines() if line.startswith("f.txt:")})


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
                    dot(("169", "254", "3", "4")), f"::ffff:{LAN}", f"app.{LAN}.nip.io", f"...{LAN}", f"{LAN}.51234",
                    dot(("192", "168", "007", "023")), dot(("1", "2", "3", "4", "5"))],
                   ["127.0.0.1", "0.0.0.0", "255.255.255.0", "224.0.0.251", "192.0.2.7", "198.51.100.7", "203.0.113.7",
                    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16", "1.2.3",
                    "300.1.1.1"])

    # @spec PRIVACY-002
    def test_ipv6(self):
        self.check("ipv6",
                   [C.join(("2a01", "4f8", "1", "2", "", "5")), C.join(("fd12", "3456", "", "1")),
                    C.join(("fe80", "", "1ff", "fe23", "4567", "890a")), "[" + C.join(("2600", "", "1")) + "]:443",
                    "from " + C.join(("fe80", "", "1ff", "fe23", "4567", "890a")) + ": icmp_seq=1",
                    "addr:" + C.join(("fd12", "3456", "", "1")), "face:" + C.join(("fd12", "3456", "", "1")),
                    C.join(("2a01", "4f8", "1", "2", "3", "4", "5", "6")) + ":"],
                   ["::1", "2001:db8::1", "3fff::1", "12:30:45", "a::b", "[::2]", "std::string", "ff02::1", "2000::/3", "fc00::/7", "fd00::/8", "fe80::/10"])

    # @spec PRIVACY-003
    def test_mac(self):
        pairs = ("3c", "22", "fb", "0a", "1b", "2c")
        self.check("mac", [C.join(pairs), "-".join(pairs).upper(), "mac:" + C.join(pairs), C.join(pairs) + ": associated",
                            "mac-" + "-".join(pairs), C.join(pairs + ("01", "02")),
                            "MAC=" + C.join(("ff",) * 6 + pairs + ("08", "00")), C.join(("00",) * 6 + pairs + ("01",) * 3)],
                   ["00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:00:5e:00:53:01", "00-00-5E-00-53-AF",
                    C.join((pairs * 3)[:16])])

    # @spec PRIVACY-004
    def test_email(self):
        self.check("email", ["sam" + AT + "gmail.com", "s.k+x" + AT + "mail.sam-k.org", "<sam" + AT + "proton.me>",
                             "sam" + AT + "müller.de", "sam" + AT + "firma.xn--p1ai", MAIL + "-old", MAIL + ".1", MAIL + ".7z", MAIL.replace(AT, "%40")],
                   ["alex@example.com", "a@mail.example.org", "a@b.example", "a@b.test", "a@b.invalid",
                    "alex@users.noreply.github.com", "git@github.com", "noreply@anthropic.com", "backup@home.service",
                    "tick@home.timer", "pkg@1.2.3", "actions/checkout@v7.0.1", "alex%40example.com"])

    # @spec PRIVACY-005
    def test_home(self):
        self.check("home", [S + "home/sam", S + "Users/sam/x", "box:" + S + "home/sam.k/x", "C:\\Users" + "\\sam\\x",
                            "'" + S + "home/alexander'", S + "home/alexé/x", S + "home/élodie", S + "home//sam", S + "var/home/sam",
                            S + "mnt/disk/home/sam", "$ROOT" + S + "home/sam", "C:\\Users" + "\\Élodie", "c:\\users" + "\\sam",
                            "file://" + S + "home/sam", '"' + "\\/home" + '\\/sam\\/x"', "s/" + "\\/home" + "\\/sam//"],
                   ["/home/alex", "/home/alex/lab", "/Users/alex.", "/home/lidagent/x", "/home/lidreader", "/home/<you>", "/home/$USER", "/home",
                    "https://example.com/home/page", "src/pages/home/view.js"])

    # @spec PRIVACY-006
    def test_host(self):
        self.check("host", ["nas" + ".lan", "box.tail1234" + ".ts.net", "http://nas" + ".lan:80/", "NAS" + ".LAN", "nas" + ".lan.conf",
                            "box.tail1234" + ".ts.net.crt", "*.nas" + ".lan", ".nas" + ".lan"],
                   ["planet.land", "the .lan suffix", "nas.example", "app.ts", "ts.network", "a.ts.networks"])

    # @spec PRIVACY-007
    def test_secret(self):
        body = "A1b2C3d4" * 6
        self.check("secret",
                   ["-----BEGIN " + "OPENSSH PRIVATE KEY-----", "-----BEGIN " + "PRIVATE KEY-----", "gh" + "p_" + body[:36],
                    "github" + "_pat_" + body, "sk-" + "ant-api03-" + body, "sk-" + "proj-" + body,
                    "AK" + "IA" + "ABCDEFGH23456789", "xox" + "b-1234567890-" + body[:20], "tskey" + "-auth-" + body[:20],
                    "AGE-SECRET-" + "KEY-1" + "Q" * 58, "AGE-SECRET-" + "KEY-PQ-1" + "Q" * 58, "xox" + "c-1234567890-" + body[:20],
                    "xox" + "d-" + body, "xapp" + "-1-" + body, "PuTTY-User-Key-" + "File-3: ssh-ed25519",
                    "---- BEGIN SSH2 " + "ENCRYPTED PRIVATE KEY ----"],
                   ["-----BEGIN PUBLIC KEY-----", "task-force", "sk-", "ghp_short"])

    # @spec PRIVACY-008
    def test_name(self):
        self.names("# mine\nzorblax\nMy Box\n\n")
        self.check("name", ["zorblax", "ZORBLAX-2", "the_zorblax_repo", "my box"], ["zorblaxes", "zorblax2", "mybox"])

    # @spec PRIVACY-008
    def test_name_with_accents_however_encoded(self):
        for listed, used in (("NFC", "NFD"), ("NFD", "NFC")):
            self.names(unicodedata.normalize(listed, "zorbläx") + "\n")
            self.assertEqual(self.kinds("at " + unicodedata.normalize(used, "Zorbläx") + "\n"), ["name"])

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
        self.write("f.txt", "/home/alex" * 200_000 + "\n" + "2001:db8:" * 200_000 + "\n" + "1.2." * 1000)
        r = subprocess.run([sys.executable, str(SCAN), "--staged"], cwd=self.repo, env=self.env, capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 1, r.stderr)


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

    # @spec PRIVACY-025
    def test_mark_and_comments(self):
        self.names("\ufeffzorblax\nquuxly  # my nas\n#hidden\n")
        self.assertEqual(self.kinds("zorblax"), ["name"])
        self.assertEqual(self.kinds("quuxly"), ["name"])
        self.assertEqual(self.kinds("hidden, my nas"), [])

    # @spec PRIVACY-035
    def test_unreadable_list(self):
        self.names("")
        f = self.home / ".config/lid-homelab/private-names"
        f.write_bytes(b"caf\xe9\n")
        self.assertEqual(self.scan("--staged").returncode, 2)
        f.unlink()
        f.mkdir()
        self.assertEqual(self.scan("--staged").returncode, 2)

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

    # @spec PRIVACY-022
    def test_exceptions_for_a_push_are_the_committed_ones(self):
        self.write("a.txt", LAN)
        self.commit()
        old = self.git("rev-parse", "HEAD").stdout.strip()
        line = f"refs/heads/x {old} refs/heads/x {ZERO}\n"
        self.write(".privacy-allow", f"ipv4: {LAN} -- the example\n")
        self.assertEqual(self.scan("--staged").returncode, 0)
        self.assertEqual(self.scan("--push", stdin=line).returncode, 1)
        self.assertEqual(self.scan("--history").returncode, 1)
        self.commit()
        new = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("switch", "-q", "--orphan", "pages")
        self.commit()
        self.assertEqual(self.scan("--push", stdin=line).returncode, 0)
        self.assertEqual(self.scan("--history").returncode, 0)
        self.git("branch", "-D", "main")  # no ref holds the exception now, only the commit being pushed
        self.assertEqual(self.scan("--push", stdin=line).returncode, 1)
        self.assertEqual(self.scan("--push", stdin=line.replace(old, new)).returncode, 0)

    # @spec PRIVACY-022, PRIVACY-035
    def test_exceptions_that_cannot_be_read(self):
        self.write(".privacy-allow", f"ipv4: {LAN} -- the example\n")
        blob = self.git("rev-parse", ":.privacy-allow").stdout.strip()
        (self.repo / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assertEqual(self.scan("--staged").returncode, 2)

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
        self.write("old.txt", LAN + "\n")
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

    # @spec PRIVACY-030
    def test_staged_links_and_submodules(self):
        self.names("zorblax\n")
        (self.repo / "link").symlink_to(S + "home/sam/x")
        self.git("add", "link")
        self.assertEqual(self.scan("--staged").returncode, 1)
        self.git("rm", "-qf", "link")
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",sub")
        self.assertEqual(self.scan("--staged").returncode, 0)
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",zorblax")
        self.assertEqual(self.scan("--staged").returncode, 1)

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
        for text, code in ((f"fix {LAN}\n", 1), (f"fix\n\n# On {LAN}\n", 1), (f"fix\n# - >8 -\n{LAN}\n", 1),
                           (f"fix\n; ------------------------ >8 ------------------------\n{LAN}\n", 0),
                           (f"fix\n# ------------------------ >8 ------------------------\n{LAN}\n", 0)):
            with self.subTest(text):
                f.write_text(text)
                self.assertEqual(self.scan("--message", str(f)).returncode, code)
        f.write_bytes(b"caf\xe9\n")
        self.assertIn("binary", self.scan("--message", str(f)).stdout)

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
            "tag of a tag": lambda: (self.git("tag", "-a", "u", "-m", LAN), self.git("tag", "-a", "t", "-m", "x", "u"),
                                     self.git("tag", "-d", "u")),
            "branch name": lambda: self.git("branch", "side-zorblax"),
            "binary": lambda: (self.write("b.png", b"\0"), self.commit(), self.git("rm", "-qf", "b.png"), self.commit()),
            "message not UTF-8": lambda: self.git("-c", "i18n.commitEncoding=latin1", "commit", "-q", "--allow-empty", "-F",
                                                  str(self.latin())),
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
                self.git("branch", "-D", "side-zorblax", ok=False)
                self.assertEqual(self.scan("--history").returncode, 0, name)

    def latin(self):
        f = self.base / "latin"
        f.write_bytes(b"caf\xe9\n")
        return f

    # @spec PRIVACY-033
    def test_history_of_a_merged_signed_tag(self):
        self.commit()
        c = self.git("rev-parse", "HEAD").stdout.strip()
        t = self.git("rev-parse", "HEAD^{tree}").stdout.strip()
        who = "Alex <alex@example.com> 1700000000 +0000"
        for tagger, note in ((f"Sam <{MAIL}>", "x"), ("Alex <alex@example.com>", LAN)):
            raw = (f"tree {t}\nparent {c}\nauthor {who}\ncommitter {who}\nmergetag object {c}\n type commit\n tag v1\n"
                   f" tagger {tagger} 1700000000 +0000\n \n {note}\n\nmerge\n")
            made = self.git("hash-object", "-t", "commit", "-w", "--stdin", input=raw).stdout.strip()
            self.git("update-ref", "refs/heads/m", made)
            self.assertEqual(self.scan("--history").returncode, 1)
        self.git("update-ref", "-d", "refs/heads/m")
        self.assertEqual(self.scan("--history").returncode, 0)

    # @spec PRIVACY-033, PRIVACY-035
    def test_history_is_what_git_stores(self):
        self.write("a.txt", LAN)
        self.commit()
        bad = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("update-ref", "-d", "HEAD")
        self.write("a.txt", "clean")
        self.commit()
        self.git("branch", "bad", bad)
        self.git("replace", bad, "HEAD")
        self.assertEqual(self.scan("--history").returncode, 1)
        self.git("replace", "-d", bad)
        blob = self.git("rev-parse", "bad:a.txt").stdout.strip()
        (self.repo / ".git/objects" / blob[:2] / blob[2:]).unlink()
        self.assertEqual(self.scan("--history").returncode, 2)

    # @spec PRIVACY-040
    def test_history_names_the_earliest_commit_with_that_version(self):
        self.write("a.txt", LAN + "\n")
        self.commit()
        first = self.git("rev-parse", "HEAD").stdout.strip()
        for i in range(3):
            self.write("b.txt", str(i))
            self.commit()
        lines = [x for x in self.scan("--history").stdout.splitlines() if "ipv4" in x]
        self.assertEqual(len(lines), 1)
        self.assertIn(first[:12], lines[0])

    # @spec PRIVACY-036
    def test_push_scans_what_is_sent(self):
        self.commit()
        clean = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("switch", "-qc", "side")
        self.commit(LAN)
        bad = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("tag", "-a", "t", "-m", LAN, clean)
        tag = self.git("rev-parse", "t").stdout.strip()
        ref = "refs/heads/x"
        self.names("zorblax\n")
        for line, code in ((f"{ref} {clean} {ref} {ZERO}\n", 0), (f"{ref} {bad} {ref} {ZERO}\n", 1), ("", 0),
                           (f"(delete) {ZERO} {ref} {bad}\n", 0), (f"refs/tags/t {tag} refs/tags/t {ZERO}\n", 1),
                           (f"{ref} {clean} {ref} {ZERO}\n{ref} {bad} {ref} {ZERO}\n", 1),
                           (f"{ref} {clean} refs/heads/zorblax {ZERO}\n", 1), ("nonsense\n", 2),
                           (f"{ref} {'1' * 40} {ref} {ZERO}\n", 2)):
            with self.subTest(line):
                self.assertEqual(self.scan("--push", stdin=line).returncode, code)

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
        tip = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertEqual(self.scan("--push", cwd=self.base / "shallow", stdin=f"main {tip} main {ZERO}\n").returncode, 2)
        self.assertEqual(self.scan("--history").returncode, 0)
        grafts = self.repo / ".git/info/grafts"
        grafts.parent.mkdir(exist_ok=True)
        grafts.write_text(self.git("rev-parse", "HEAD").stdout)
        self.assertEqual(self.scan("--history").returncode, 2)
        grafts.unlink()
        self.git("update-ref", "refs/odd/blob", self.git("hash-object", "-w", "--stdin", input="x").stdout.strip())
        self.assertEqual(self.scan("--history").returncode, 2)

    # @spec PRIVACY-035
    def test_could_not_scan(self):
        self.assertEqual(self.scan("--staged", cwd=self.base).returncode, 2)
        self.assertEqual(self.scan("--message", str(self.base / "gone")).returncode, 2)
        self.assertEqual(self.scan().returncode, 2)
        self.write("a.txt", "clean")
        self.assertEqual(self.scan("--staged", env={"PATH": "/nonexistent"}).returncode, 2)
        (self.repo / ".git/index").write_bytes(b"not an index")
        self.assertEqual(self.scan("--staged").returncode, 2)

    # @spec PRIVACY-035
    def test_an_error_of_its_own(self):
        fake = self.base / "bin" / "git"
        fake.parent.mkdir()
        real = shutil.which("git")
        fake.write_text(f'#!/bin/sh\n[ "$1" = diff-index ] && {{ printf ":bad {LAN}"; exit 0; }}\nexec "{real}" "$@"\n')
        fake.chmod(0o755)
        self.write("a.txt", "clean")
        r = self.scan("--staged", env={"PATH": f"{fake.parent}:{os.environ['PATH']}"})
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(LAN, r.stdout + r.stderr)

    # @spec PRIVACY-033
    def test_signatures_and_a_tags_own_name(self):
        self.names("zorblax\n")
        self.commit()
        c = self.git("rev-parse", "HEAD").stdout.strip()
        t = self.git("rev-parse", "HEAD^{tree}").stdout.strip()
        who = "Alex <alex@example.com> 1700000000 +0000"
        begin, end = "-----BEGIN PGP SIGNATURE-----", "-----END PGP SIGNATURE-----"
        heads = f"tree {t}\nparent {c}\nauthor {who}\ncommitter {who}\n"
        tag = f"object {c}\ntype commit\ntag %s\ntagger {who}\n\nx\n%s"
        cases = [  # the lone name between slashes and pluses is what a signature's random letters can look like
            ("commit", f"{heads}gpgsig {begin}\n \n ab/zorblax+cd\n =ab12\n {end}\n\nx\n", 0),
            ("commit", f"{heads}gpgsig {begin}\n Comment: zorblax\n \n abcd\n {end}\n\nx\n", 1),
            ("commit", f"{heads}\nx\n{begin}\nzorblax\n", 1),
            ("commit", f"{heads}\nx\n{begin}\nabcd\n{end}\nzorblax\n", 1),
            ("tag", tag % ("v1", f"{begin}\n\nab/zorblax+cd\n{end}\n"), 0),
            ("tag", tag % ("v1", f"{begin}\nVersion: zorblax 1\n\nabcd\n{end}\n"), 1),
            ("tag", tag % ("zorblax", ""), 1),
        ]
        for kind, raw, code in cases:
            with self.subTest(raw):
                made = self.git("hash-object", "-t", kind, "-w", "--stdin", input=raw).stdout.strip()
                self.git("update-ref", "refs/tags/made", made)
                self.assertEqual(self.scan("--history").returncode, code)

    # @spec PRIVACY-033
    def test_history_of_an_empty_repo(self):
        self.assertEqual(self.scan("--history").returncode, 0)


class Output(Repo):
    # @spec PRIVACY-040, PRIVACY-041
    def test_never_prints_what_it_found(self):
        self.names("zorblax\n")
        mail = MAIL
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

    # @spec PRIVACY-040, PRIVACY-041
    def test_odd_names_on_a_plain_terminal(self):
        self.write("ü\n.txt", LAN)
        self.write("z.txt", LAN)
        r = self.scan("--staged", env={"PYTHONIOENCODING": "ascii"})
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.count("ipv4"), 2)
        self.assertIn("2 found", r.stdout.splitlines()[-1])
        self.commit()
        self.git("branch", "a\u2028b")
        self.assertEqual(self.scan("--history").returncode, 1)


class WhereItRuns(Repo):
    def setUp(self):
        super().setUp()
        for name in TOOLS:
            self.write(f"tools/{name}", (ROOT / "tools" / name).read_bytes(), add=False)
            (self.repo / "tools" / name).chmod(0o755)
        self.git("add", "-A")
        self.git("commit", "-qm", "clean")

    def install(self, cwd=None):
        return subprocess.run([sys.executable, "tools/install-hooks"], cwd=cwd or self.repo, env=self.env,
                              capture_output=True, text=True)

    def refused(self, *args, **kw):
        r = self.git(*args, ok=False, **kw)
        self.assertNotEqual(r.returncode, 0, args)
        self.assertIn("found.", r.stdout + r.stderr)

    # @spec PRIVACY-050
    def test_commits(self):
        self.assertEqual(self.install().returncode, 0)
        self.write("a.txt", LAN)
        self.refused("commit", "-qm", "x")
        self.write("a.txt", "clean")
        self.refused("commit", "-qm", f"at {LAN}")
        self.refused("commit", "-qm", "fix", "-m", f"# at {LAN}")
        self.refused("commit", "-qm", "x", env={"GIT_AUTHOR_EMAIL": MAIL})
        self.git("commit", "-qm", "clean again")
        self.git("switch", "-qc", "side")
        self.write("b.txt", LAN)
        self.git("commit", "-qnm", "slipped past")
        self.git("switch", "-q", "main")
        self.write("c.txt", "clean")
        self.git("commit", "-qm", "on")
        self.refused("merge", "-q", "--no-edit", "side")

    # @spec PRIVACY-050
    def test_a_branch_without_the_scan(self):
        self.assertEqual(self.install().returncode, 0)
        self.git("switch", "-q", "--orphan", "pages")
        self.assertFalse((self.repo / "tools").exists())
        self.write("i.html", LAN)
        self.refused("commit", "-qm", "x")
        self.write("i.html", "clean")
        self.git("commit", "-qm", "x")

    # @spec PRIVACY-052
    def test_push(self):
        remote = self.base / "remote.git"
        self.git("init", "-q", "--bare", str(remote))
        self.git("remote", "add", "origin", str(remote))
        self.assertEqual(self.install().returncode, 0)
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-qc", "side")
        self.write("b.txt", LAN)
        self.git("commit", "-qnm", "slipped past")
        self.git("push", "-q", "origin", "main")  # another branch's finding does not hold this one back
        self.git("switch", "-q", "main")
        self.git("cherry-pick", "side")
        self.refused("push", "-q", "origin", "main")
        self.git("tag", "-a", "t", "-m", LAN, "HEAD~1")
        self.refused("push", "-q", "origin", "t")
        self.assertEqual(self.git("ls-remote", str(remote)).stdout.count("refs/"), 1)

    # @spec PRIVACY-055
    def test_the_installed_copy_decides(self):
        self.assertEqual(self.install().returncode, 0)
        self.write("a.txt", "clean")
        self.assertNotIn("install-hooks", self.git("commit", "-qm", "x").stderr)
        self.write("tools/privacy-scan", "raise SystemExit(0)\n")
        self.write("a.txt", LAN)
        r = self.git("commit", "-qm", "x", ok=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("tools/install-hooks", r.stderr)

    # @spec PRIVACY-053
    def test_install_again_and_from_a_second_tree(self):
        self.assertEqual(self.install().returncode, 0)
        hook = self.repo / ".git/hooks/pre-commit"
        hook.write_text(hook.read_text() + "# an older version\n")
        self.git("worktree", "add", "-q", str(self.base / "two"))
        self.assertEqual(self.install(cwd=self.base / "two").returncode, 0)
        self.assertNotIn("older version", hook.read_text())
        (self.base / "two/a.txt").write_text(LAN)
        self.git("-C", str(self.base / "two"), "add", "a.txt")
        self.refused("-C", str(self.base / "two"), "commit", "-qm", "x")

    # @spec PRIVACY-054
    def test_install_leaves_other_hooks_alone(self):
        hooks = self.repo / ".git/hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("#!/bin/sh\n")
        before = sorted(p.name for p in hooks.iterdir())
        r = self.install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("pre-push", r.stderr)
        self.assertEqual(sorted(p.name for p in hooks.iterdir()), before)
        (hooks / "pre-push").unlink()
        self.git("config", "core.hooksPath", "elsewhere")
        r = self.install()
        self.assertEqual(r.returncode, 1)
        self.assertIn("core.hooksPath", r.stderr)
        self.assertFalse((hooks / "pre-commit").exists())

    # @spec PRIVACY-051
    def test_workflow(self):
        lines = (ROOT / ".github/workflows/check.yml").read_text().splitlines()
        at = lines.index("on:")
        self.assertEqual(lines[at + 1:at + 3], ["  push:", "  pull_request:"])
        self.assertFalse(lines[at + 3].startswith(" "))
        for needed in ("          fetch-depth: 0", "      - run: python3 tools/privacy-scan --history",
                       "      - run: python3 -m unittest discover -s tests -t ."):
            self.assertIn(needed, lines)


if __name__ == "__main__":
    unittest.main()
