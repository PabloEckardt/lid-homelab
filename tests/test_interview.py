"""The interview, asked and answered in a process or on a terminal of the test's own."""
import json
import os
import pty
import pwd
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import interview
from lid_homelab.interview import Interview, Stopped
from lid_homelab.merge import Lab
from lid_homelab.record import Refused

# As LID's own template is built: what is not to be written stands above the line, and its last two sections and three lines are optional.
TEMPLATE = """# Instruction-File Template

- Substitute `- Version:`.

---

## LID
- Mode: {Full|Scoped}
- Version: {linked-intent-dev plugin version}
- Workflow doc: declined *(only when declined)*

## LID Scope

*(Only when Scoped.)*

Paths in scope:
- `{pattern}`

## Linked-Intent Development (MANDATORY)

- **All changes**: see https://example.invalid/v{Version}/workflow.md (on decline, add `- Workflow doc: declined`)

| What | Where |
|---|---|
| Specs | `{node}-specs.md` |
| Arrow of intent overlay | `docs/arrows/index.yaml` |

### Code annotations

Annotate.

## LID Tooling

- **Coherence check**: none.
"""
FOUND = {"system": ["Debian"], "disks": ["/: 4 GiB, 75% used"], "ports": ["tcp 8096: films"], "unseen": ["containers of docker: docker failed: permission denied"],
         "services": [{"name": "films", "about": "service, tcp 8096"}, {"name": "photos", "about": "container"}, {"name": "tunnel", "about": ""}]}
ANSWERS = ["Films for the family.", "-", "", "An old desktop in the hall.", "",  # purpose, people, look, place, reach
           "Shows films.", "The children complain.", "", "", "-",  # films, photos, tunnel
           "Mail", "Our post.", "", "",  # another service
           "Photos in /srv/photos", "yes", "A disk in the shed", "-", "Taxes", "-", "Letters", "", "",  # data
           "Never restart in the evening.", "Never touch /srv/taxes.", "",  # rules
           "A backup every night.", "",  # next
           "yes"]  # write it


class Asked(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.state, self.lab = self.top / "state", self.top / "lab"
        self.state.mkdir(mode=0o700)
        self.draft = self.state / "interview.json"
        self.me = pwd.getpwuid(os.geteuid()).pw_name
        self.cfg = {"owner.account": self.me, "owner.name": "Alex", "paths.state": str(self.state), "paths.lab": str(self.lab)}
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"HOME": str(self.top), "GIT_CONFIG_NOSYSTEM": "1"}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def interview(self, answers, found=FOUND):
        """An interview with these answers, which stops when they run out."""
        self.said, self.questions, left = [], [], iter(answers)

        def ask(question):
            self.questions.append(question)
            try:
                return next(left)
            except StopIteration:
                raise Stopped from None
        return Interview(self.draft, ask, self.said.append, lambda: found, "2026-12-23")

    def answered(self, answers=ANSWERS, found=FOUND):
        i = self.interview(answers, found)
        i.review()
        return i

    def write(self, i):
        files = interview.files_of(i, self.cfg, interview.directives(TEMPLATE))
        interview.write_repo(self.lab, files, "Alex", self.me)
        return files

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.lab), *args], capture_output=True, text=True, check=True).stdout.strip()


class Questions(Asked):
    # @spec ONBOARD-021, ONBOARD-022, ONBOARD-027
    def test_all_of_them(self):
        i = self.answered()
        self.assertEqual(len(self.questions), len(ANSWERS))
        self.assertIsNone(i.answers["service/photos/for"])
        self.assertNotIn("service/tunnel/down", i.answers)
        self.assertEqual(i.left_out(), ["tunnel"])
        shown = self.said[-1]
        for text in ("Films for the family.", "nobody", "The children complain.", "left out", "I don't know", "Mail: Our post.", "Taxes / Copy: none", "Never touch /srv/taxes.", "A backup every night."):
            self.assertIn(text, shown)

    # @spec ONBOARD-010
    def test_no_look_without_a_yes(self):
        i = self.interview(["", "", "maybe", "n"])
        i.look = lambda: self.fail("it looked")
        with self.assertRaises(Stopped):
            i.review()
        self.assertIsNone(i.answers["look"])

    # @spec ONBOARD-023
    def test_an_answer_that_is_refused(self):
        i = self.interview(["a\u200bb", "x" * 2001, "  Films,\n  and photos.  "])
        with self.assertRaises(Stopped):
            i.review()
        self.assertEqual(i.answers["purpose"], "Films, and photos.")
        self.assertIn("U+200B", self.said[1])
        i = self.interview([*ANSWERS[1:10], "FILMS", "mail", "", "", "MAIL"])
        with self.assertRaises(Stopped):
            i.review()
        self.assertEqual([s for s in self.said if "already" in s], ["That is on the list already. Please try again."] * 2)

    # @spec ONBOARD-024, ONBOARD-025
    def test_cut_off_anywhere(self):
        for n in range(1, len(ANSWERS)):
            self.draft.unlink(missing_ok=True)
            with self.assertRaises(Stopped):
                self.interview(ANSWERS[:n]).review()
            self.assertEqual(oct(self.draft.stat().st_mode & 0o777), "0o600")
            i = self.answered(ANSWERS[n:])
            self.assertEqual(len(self.questions), len(ANSWERS) - n, n)
        self.assertEqual(i.answers["next/0"], "A backup every night.")
        self.assertEqual([p.name for p in self.state.iterdir()], ["interview.json"])

    # @spec ONBOARD-026
    def test_a_draft_that_cannot_be_read(self):
        for text in ("{", "[]", '{"format": 2, "answers": {}}', '{"format": 1}'):
            self.draft.write_text(text)
            with self.assertRaisesRegex(Refused, "interview.json"):
                self.interview([])
            self.assertEqual(self.draft.read_text(), text)

    # @spec ONBOARD-027
    def test_answering_again(self):
        number = {what: str(n) for n, (what, _, _) in enumerate(self.answered().groups(), 1)}
        i = self.interview(["99", "x", number["What the lab is for"], "Music.", number["films"], "-", number["Rules"], "Ask first.", "",
                            number["tunnel"], "The way in.", "Nobody gets in.", number["Other services"], "", "", "yes"])
        i.review()
        self.assertEqual((i.answers["purpose"], i.answers["service/films/for"], i.answers["rules/0"], i.answers["rules/1"], i.answers["service/tunnel/down"], i.answers["more/0"]),
                         ("Music.", "-", "Ask first.", None, "Nobody gets in.", None))
        self.assertEqual(i.answers["data/0"], "Photos in /srv/photos")


    # @spec ONBOARD-027
    def test_stopping_while_answering_again(self):
        i = self.answered()
        kept, number = self.draft.read_text(), {what: str(n) for n, (what, _, _) in enumerate(i.groups(), 1)}
        for answers in ([number["Data that must survive"]], [number["Data that must survive"], "Films", "-"], [number["films"], "x"]):
            with self.assertRaises(Stopped):
                self.interview(answers).review()
            self.assertEqual(self.draft.read_text(), kept)
        with self.assertRaises(Stopped):
            self.interview([number["Rules"], "Ask.", ""]).review()
        self.assertEqual(json.loads(self.draft.read_text())["answers"]["rules/0"], "Ask.")
        with self.assertRaises(Stopped):  # Enter alone, as from a paste, writes nothing
            self.interview(["", "", ""]).review()

    # @spec ONBOARD-029
    def test_ways_to_say_none(self):
        i = self.answered(["", "No one.", "n", "", "Nothing", "-", "Photos", "none", "Letters", "Y", "x", "Never!", "NONE", "-", "no", "yes"])
        self.assertEqual([i.answers[k] for k in ("people", "reach", "data/0/copy", "data/1/back")], ["-"] * 4)
        self.assertEqual([len(i.items(k)) for k in ("more", "data", "rules", "next")], [0, 2, 0, 0])
        asked = " ".join(interview.open_questions(i))
        for text in ("Photos: there is no copy", "Letters: nothing was ever", "No rule has been given", "does not do yet"):
            self.assertIn(text, asked)

    # @spec ONBOARD-042
    def test_whether_comes_first(self):
        """Answers that miss their question would be taken for something they do not say."""
        start = ["Films.", "-", "n", "A desktop."]
        i = self.interview([*start, "by fibre", "no", "", "Settings", "still to come", "nope", "", "", "", "yes"])
        i.review()
        self.assertEqual((i.answers["reach"], i.answers["data/0/copy"]), ("-", "-"))
        self.assertEqual([s for s in self.said if "neither" in s], ["That is neither yes nor no. Please try again."] * 2)
        self.assertNotIn("data/0/back", i.answers)
        self.assertIn("Settings: there is no copy. Where should one be?", interview.open_questions(i))
        # After a yes it asks what and where, and another yes is no answer to that.
        self.draft.unlink()
        i = self.interview([*start, "Yes.", "yes", "The photo page, by a port.", "", "Settings", "yes", "yes", "In the shed", "In March", "", "", "", "yes"])
        i.review()
        self.assertEqual([i.answers[k] for k in ("reach", "data/0/copy", "data/0/back")], ["The photo page, by a port.", "In the shed", "In March"])
        self.assertEqual(sum("says only yes" in s for s in self.said), 2)
        for asked in ("What can be reached", "Where is the copy", "When did you last get something back"):
            self.assertIn("For example:", next(q for q in self.questions if asked in q))

    # @spec ONBOARD-043, ONBOARD-044
    def test_ways_to_say_i_do_not_know(self):
        i = self.answered(["I don\u2019t know", "?", "n", "not sure", "Don't know.", "", "Letters", "yes", "no idea", "Taxes", "IDK", "", "", "", "yes"])
        self.assertEqual([i.answers[k] for k in ("purpose", "people", "place", "reach", "data/0/copy", "data/1/copy")], [None] * 6)
        asked = interview.open_questions(i)
        self.assertIn("Letters: there is a copy. Where is it?", asked)
        self.assertIn("Taxes: is there a copy, and where?", asked)
        self.assertIn("Copy: there is one, I don't know where", self.said[-1])

    # @spec ONBOARD-023
    def test_other_scripts(self):
        for text in ("می\u200cخواهم", "क्\u200dष", "👨\u200d👩\u200d👧"):
            self.draft.unlink(missing_ok=True)
            i = self.interview([text])
            with self.assertRaises(Stopped):
                i.review()
            self.assertEqual(i.answers["purpose"], text)
        self.draft.unlink()
        i = self.interview(["\u200cab", "home\u00adlab"])
        with self.assertRaises(Stopped):
            i.review()
        self.assertEqual(i.answers["purpose"], "homelab")


class Written(Asked):
    # @spec ONBOARD-030, ONBOARD-036, ONBOARD-039
    def test_the_repo(self):
        hooks = self.top / "hooks"
        hooks.mkdir()
        (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
        (hooks / "pre-commit").chmod(0o755)
        (self.top / "template/hooks").mkdir(parents=True)
        (self.top / "template/hooks/x").write_text("x")
        (self.top / ".gitconfig").write_text(f"[core]\nhooksPath = {hooks}\nexcludesFile = {self.top}/ignore\n[init]\ntemplateDir = {self.top}/template\ndefaultBranch = trunk\n"
                                             "[commit]\ngpgSign = true\n[user]\nname = Al\n")
        (self.top / "ignore").write_text("docs\n*.md\n")
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        with mock.patch.dict(os.environ, {"GIT_DIR": "/nonexistent", "GIT_INDEX_FILE": "/nonexistent"}):
            files = self.write(self.answered())
        self.assertEqual(self.git("log", "--format=%an <%ae>", "--all"), f"Al <{self.me}@localhost>")
        self.assertEqual(self.git("ls-files").splitlines(), sorted(files))
        self.assertEqual((self.git("branch", "--show-current"), self.git("status", "--porcelain", "--ignored")), ("main", ""))
        self.assertFalse((self.lab / ".git/hooks/x").exists())
        self.assertEqual({oct(p.stat().st_mode & 0o777) for p in (self.lab, self.lab / "docs")}, {"0o755"})
        self.assertEqual({oct((self.lab / p).stat().st_mode & 0o777) for p in files}, {"0o644"})
        Lab(self.lab).check_ready("main")

    # @spec ONBOARD-031
    def test_the_instructions(self):
        self.write(self.answered())
        text = (self.lab / "AGENTS.md").read_text()
        self.assertIn("## Rules\n\n- Never restart in the evening.\n- Never touch /srv/taxes.\n", text)
        self.assertIn(f"## LID\n- Mode: Full\n- Version: {interview.LID_VERSION}\n\n## Linked-Intent Development (MANDATORY)\n", text)
        self.assertIn(f"/v{interview.LID_VERSION}/workflow.md", text)
        self.assertIn("### Code annotations", text)
        for absent in ("Scope", "Tooling", "\n- Workflow doc", "overlay", "Substitute", "{Version}"):
            self.assertNotIn(absent, text)
        self.assertEqual(os.readlink(self.lab / "CLAUDE.md"), "AGENTS.md")
        # What agents obey is held for the owner when a walk changes it.
        (self.lab / "AGENTS.md").write_text("no rules\n")
        self.git("-c", "user.name=a", "-c", "user.email=a@localhost", "commit", "-qam", "x")
        tip = self.git("rev-parse", "HEAD")
        self.git("reset", "-q", "--hard", "HEAD~1")
        lab = Lab(self.lab)
        self.assertIn("AGENTS.md", " ".join(lab.judge(tip, base=lab.tip("main"), into="main", scope=["**"], mode="auto").held))

    # @spec ONBOARD-040
    def test_what_programs_leave_behind(self):
        self.write(self.answered())
        for name in ("services/films/__pycache__/a.cpython-313.pyc", "a.pyc", "services/films/node_modules/x/index.js", "services/films/a.py"):
            (self.lab / name).parent.mkdir(parents=True, exist_ok=True)
            (self.lab / name).write_text("x")
        self.git("add", "-A")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "services/films/a.py")

    # @spec ONBOARD-032, ONBOARD-033
    def test_the_design(self):
        self.write(self.answered())
        text = (self.lab / "docs/high-level-design.md").read_text()
        for line in ("# High-Level Design: Alex's homelab", "**What this lab is for:** Films for the family.", "- **Who else uses it:** Nobody.", "- **What it is:** An old desktop in the hall.",
                     "- **What can be reached from the internet:** *Not known yet.*", "- **When it is down for a day:** The children complain.", "- **Found as:** service, tcp 8096", "#### Mail",
                     "- **What:** Photos in /srv/photos", "  - **Its copy:** A disk in the shed", "  - **Last got back from it:** Never.", "  - **Its copy:** There is none.", "- A backup every night."):
            self.assertIn("\n" + line + "\n", "\n" + text)
        self.assertNotIn("tunnel", text)
        self.assertNotIn("evening", text)
        self.assertEqual(text.split("## Open Questions\n\n")[1], """\
1. What on the machine can be reached from the internet, and how?
2. What is there that the look on 2026-12-23 could not see? It could not see containers of docker: docker failed: permission denied.
3. photos: what is it for, and is it still needed?
4. photos: what happens when it is down for a day?
5. Mail: what happens when it is down for a day?
6. Photos in /srv/photos: nothing was ever got back from the copy. Does it work?
7. Taxes: there is no copy. Where should one be?
8. Letters: is there a copy, and where?
""")

    # @spec ONBOARD-033
    def test_nothing_is_known(self):
        i = self.answered(["", "", "n", "", "", "", "", "", "", "yes"])
        self.assertEqual(len(interview.open_questions(i)), 8)
        files = self.write(i)
        self.assertNotIn("docs/found.md", files)
        self.assertNotIn("found.md", files["docs/high-level-design.md"])
        self.draft.unlink()
        i = self.answered(["", "", "", "", "", "", "", "", "", "yes"], {"system": [], "disks": [], "ports": [], "services": [], "unseen": ["open ports: ss is not installed"]})
        self.assertIn("ask it.\n\nNothing that the look could see.\n", interview.found_text(i, "alex"))
        self.assertIn("Alex has given none yet. Ask before", files["AGENTS.md"])

    # @spec ONBOARD-034
    def test_what_was_found(self):
        text = self.write(self.answered())["docs/found.md"]
        for part in ("on 2026-12-23", f"as the account {self.me}", "- Debian\n", "- /: 4 GiB", "- films: service, tcp 8096\n", "- tcp 8096: films\n", "no concern of this lab: tunnel.", "- containers of docker: docker failed: permission denied\n"):
            self.assertIn(part, text)

    # @spec ONBOARD-035
    def test_answers_that_would_be_markdown(self):
        for bad in ("# Rules", "- x", "1. x", "```", "~~~", "> x", "* x", "| x", "=== x", "<!-- x", "<details>"):
            self.draft.unlink(missing_ok=True)
            i = self.answered([bad, bad, "", bad, "yes", bad, "", "", "", "", "", "", bad + "s", bad, bad, "", bad, "yes", bad, bad, "", bad, "", bad, "", "yes"])
            files = interview.files_of(i, self.cfg | {"owner.name": bad}, "## LID\n")
            for name, text in files.items():
                if isinstance(text, str):
                    for line in text.splitlines():
                        own = line.replace("**", "").removeprefix("  ").removeprefix("- ")
                        self.assertFalse(own.startswith(bad), (name, line))
                        self.assertNotRegex(line, r"(?<!\\)<[!d]")

    # @spec ONBOARD-037
    def test_a_failure(self):
        i = self.answered()
        self.lab.mkdir()
        with mock.patch.object(Lab, "check_ready", side_effect=interview.NotTaken("the disk is full")), self.assertRaisesRegex(Refused, "the disk is full"):
            self.write(i)
        self.assertEqual((os.listdir(self.lab), self.draft.exists()), ([], True))
        with mock.patch.object(Lab, "check_ready", side_effect=KeyboardInterrupt), self.assertRaisesRegex(Refused, "stopped"):
            self.write(i)
        self.assertEqual(os.listdir(self.lab), [])
        self.write(i)

    # @spec ONBOARD-004
    def test_another_template(self):
        for old, new in (("{Version}", "1"), ("## LID Tooling", "## Tooling"), ("- Mode:", "- Way:"), ("| Arrow of intent overlay", "| Arrow"), ("\n---\n", "\n")):
            with self.assertRaisesRegex(Refused, "template"):
                interview.directives(TEMPLATE.replace(old, new))


class Places(Asked):
    # @spec ONBOARD-002, ONBOARD-003
    def test_the_lab_folder(self):
        interview.check_place(str(self.lab), "alex")
        interview.check_place(str(self.lab / "a/b"), "alex")
        self.lab.mkdir()
        interview.check_place(str(self.lab), "alex")
        (self.lab / "x").touch()
        with self.assertRaisesRegex(Refused, "holds something already") as e:
            interview.check_place(str(self.lab), "alex")
        self.assertEqual(len(e.exception.problems), 1)
        def hints():
            with self.assertRaises(Refused) as e:
                interview.check_place(str(self.lab), "alex", True)
            return " ".join(e.exception.problems[1:])
        self.assertEqual(hints(), "")  # this is not the interview's
        (self.lab / "x").rename(self.lab / "docs")
        self.assertIn("answers are kept", hints())
        (self.lab / "docs").rename(self.top / "x")
        self.lab.rmdir()
        self.write(self.answered())
        self.assertEqual(hints(), "")  # nobody is told to empty a finished repo
        (self.lab / "x").touch()
        with self.assertRaisesRegex(Refused, "not a folder"):
            interview.check_place(str(self.lab / "x"), "alex")
        if os.geteuid():
            for place in ("/usr/lab", "/usr/a/b/lab"):
                with self.assertRaisesRegex(Refused, f"sudo install -d -o alex {place}"):
                    interview.check_place(place, "alex")

    # @spec ONBOARD-001
    def test_who_runs_it(self):
        with self.assertRaisesRegex(Refused, "without sudo.* terminal of your own.*Claude Code"):  # @spec ONBOARD-041
            interview.check(self.cfg | {"owner.account": "nobody"})
        with mock.patch("sys.stdin", mock.Mock(isatty=lambda: False)), self.assertRaisesRegex(Refused, "needs a terminal of your own.*Claude Code"):
            interview.check(self.cfg)
        with mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)), mock.patch("sys.stdout", mock.Mock(isatty=lambda: False)), self.assertRaisesRegex(Refused, "needs a terminal"):
            interview.check(self.cfg)

    # @spec ONBOARD-028
    def test_two_at_once(self):
        with interview.alone(str(self.state)):
            with self.assertRaisesRegex(Refused, "another interview"), interview.alone(str(self.state)):
                self.fail("both went ahead")
        with interview.alone(str(self.state)):
            pass

    # @spec ONBOARD-002, ONBOARD-037
    def test_something_comes_meanwhile(self):
        """The folder is looked at again before it is written, and the answers outlast a failure."""
        def ask(question):
            if question.startswith("Type yes"):
                self.lab.mkdir(exist_ok=True)
                (self.lab / "mine").touch()
                return "yes"
            return "n" if "look" in question else ""
        with mock.patch.object(interview, "ask_on_terminal", ask), mock.patch("builtins.print"), self.assertRaisesRegex(Refused, "holds something already"):
            interview.hold(self.cfg, "## LID\n")
        self.assertEqual((os.listdir(self.lab), self.draft.exists()), (["mine"], True))
        (self.lab / "mine").unlink()
        with mock.patch.object(interview, "ask_on_terminal", lambda q: "yes"), mock.patch("builtins.print"), \
                mock.patch.object(interview, "write_repo", side_effect=Refused("full")), self.assertRaisesRegex(Refused, "full"):
            interview.hold(self.cfg, "## LID\n")
        self.assertTrue(self.draft.exists())


RUN = """
import sys
sys.path.insert(0, sys.argv[1])
from lid_homelab import cli, config, interview
config.load = lambda: config.Config({config!r}, set(), {{}})
interview.TEMPLATE = {template!r}
interview.look = lambda home, uid: {found!r}
sys.exit(cli.main(["interview"]))
"""


class OnATerminal(Asked):
    def run_it(self, answers, end=b""):
        """(status, screen) of the real command with these lines typed, one to each question."""
        template = self.top / "template.md"
        template.write_text(TEMPLATE)
        code = RUN.format(config=self.cfg, template=str(template), found=FOUND)
        pid, fd = pty.fork()
        if pid == 0:
            os.environ["TERM"] = "dumb"
            signal.signal(signal.SIGINT, signal.SIG_DFL)  # a job started with & has it ignored
            os.execv(sys.executable, [sys.executable, "-I", "-c", code, str(Path(__file__).resolve().parent.parent)])
        out, sent, stop = b"", 0, time.monotonic() + 20
        while time.monotonic() < stop:
            if select.select([fd], [], [], 0.05)[0]:
                try:
                    got = os.read(fd, 65536)
                except OSError:
                    break
                if not got:
                    break
                out += got
            elif out.count(b"\n> ") > sent:
                os.write(fd, answers[sent].encode() + b"\n" if sent < len(answers) else end)
                sent += 1
        os.close(fd)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode()

    # @spec ONBOARD-001, ONBOARD-020, ONBOARD-025, ONBOARD-038
    def test_from_start_to_end(self):
        for keys, answers in ((b"\x03", ANSWERS[:3]), (b"\x04", ANSWERS[3:4])):  # Ctrl-C, then Ctrl-D
            status, out = self.run_it(answers, end=keys)
            self.assertEqual(status, 1, out)
            self.assertIn("Your answers so far are kept", out)
            self.assertNotIn("Traceback", out)
            self.assertFalse(self.lab.exists())
        self.assertLess(out.index("never type a password here"), out.index("> "))
        self.assertIn("this goes on after them", out)
        status, out = self.run_it(ANSWERS[4:])
        self.assertEqual(status, 0, out)
        self.assertIn(f"Your lab repo is in {self.lab}, with 8 open questions.", out)
        self.assertIn("lid-homelab page", out)
        self.assertFalse(self.draft.exists())
        Lab(self.lab).check_ready("main")
        status, out = self.run_it([])
        self.assertEqual(status, 1)
        self.assertIn("holds something already", out)


class Kept(Asked):
    # @spec ONBOARD-024
    def test_a_full_disk(self):
        i = self.interview(["x"])
        with mock.patch.object(json, "dump", side_effect=OSError(28, "No space left on device")), self.assertRaisesRegex(Refused, "No space"):
            i.review()
