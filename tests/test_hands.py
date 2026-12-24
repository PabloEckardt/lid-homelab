"""The hands with a real desk, real git and a real tmux on a socket of the test's own. `claude` is a stand-in; no model is asked."""
import json
import os
import shutil
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import desk, hands, wire
from lid_homelab.desk import Desk
from lid_homelab.hands import Hands, Session, Trouble
from lid_homelab.record import card_hash
from tests import test_runner
from tests.test_record import card, post

ROOT = Path(__file__).resolve().parent.parent
KEY = ("photos", "one")
# It notes how it was called and, unless told to be silent, writes a transcript as Claude Code does. Then it does what the test left for it.
CLAUDE = """#!/usr/bin/python3 -I
import json, os, pathlib, sys, time
top = pathlib.Path(os.environ["HOME"])
args = sys.argv[1:]
with open(top / "calls", "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd()}) + "\\n")
session = args[args.index("--resume" if "--resume" in args else "--session-id") + 1]
print("Welcome", flush=True)
if not (top / "silent").exists():
    folder = top / ".claude/projects/x"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{session}.jsonl").touch()
if (top / "short").exists():
    sys.exit()
time.sleep(120)
"""


class Base(test_runner.Base):
    def begin(self):
        """The runner's tests open the record themselves; here the desk does."""
        self.desk = Desk(self.state, self.repo, 2 ** 31 - 7, os.getuid())
        self.record, self.runner = self.desk.record, self.desk.runner
        self.path = str(self.top / "desk.sock")
        self.desk.listen(self.path)
        self.thread = threading.Thread(target=self.desk.run)
        self.thread.start()

    def stop_desk(self):
        self.desk.end()
        self.thread.join()

    def setUp(self):
        super().setUp()
        self.addCleanup(self.stop_desk)
        for name, value in (("WAIT", 0.2), ("WAIT_NEXT", 0.05)):
            patch = mock.patch.object(desk, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.hands_work = self.top / "agents"
        self.hands_work.mkdir()
        fake = self.top / "claude"
        fake.write_text(CLAUDE)
        fake.chmod(0o755)
        self.hands = self.new_hands()
        self.addCleanup(lambda: subprocess.run(["tmux", "-S", self.hands_work / ".tmux", "kill-server"], capture_output=True))
        self.folder = self.hands_work / "photos/one"

    def new_hands(self):
        return Hands(self.hands_work, path=self.path, claude=str(self.top / "claude"), tmux=shutil.which("tmux"))

    def calls(self, n):
        """How the stand-in was called, once it was n times."""
        for _ in range(1000):
            path = self.top / "calls"
            got = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
            if len(got) >= n:
                break
            time.sleep(0.02)
        self.assertEqual(len(got), n)
        return got

    def begun(self):
        for _ in range(1000):
            if not self.hands.begins:
                return
            self.hands.check_begins(self.hands.live())
            time.sleep(0.02)
        self.fail("it did not begin")

    def gone(self):
        for _ in range(1000):
            if not self.hands.live():
                return
            time.sleep(0.02)
        self.fail("a session is still there")

    def go(self, *walks, **modes):
        self.epic("photos", *walks, **modes)
        self.hands.turn()
        self.calls(1)

    def session(self, cwd=None):
        return Session(self.hands_work, path=self.path, cwd=cwd or self.folder)

    def owner(self, kind, **more):
        with self.desk.change():
            self.runner.add(*KEY, kind, by="owner", **more)


class Starting(Base):
    # @spec WORK-RUNNER-005, WORK-RUNNER-008
    def test_a_start(self):
        (self.top / ".claude.json").write_text('{"theme": "dark", "projects": {"/x": {"a": 1}}}')
        self.go()
        call = self.calls(1)[0]
        session = self.last()["session"]
        self.assertEqual((self.state_of(), self.last()["base"], call["cwd"]), ("running", self.base, str(self.folder)))
        self.assertEqual(call["args"][:4], ["--permission-mode", "auto", "--session-id", session])
        self.assertIn("walk one of epic photos, in auto mode", call["args"][4])
        self.assertEqual(self.git(self.folder, "branch", "--show-current"), "walk/one")
        self.assertEqual(self.git(self.folder, "status", "--short"), "")
        self.assertEqual(self.git(self.folder, "rev-parse", "desk/main"), self.base)
        doc = json.loads((self.top / ".claude.json").read_text())
        self.assertEqual(doc, {"theme": "dark", "projects": {"/x": {"a": 1}, str(self.folder): {"hasTrustDialogAccepted": True}}})
        self.begun()
        self.assertEqual(list(self.hands.live()), [KEY])
        self.hands.turn()
        self.calls(1)

    def test_a_manual_walk(self):
        self.go(one="manual")
        self.assertIn("The owner drives", self.calls(1)[0]["args"][4])

    # @spec WORK-RUNNER-005
    def test_an_earlier_folder(self):
        self.go()
        (self.folder / "left").write_text("x")
        self.owner("stopped")
        self.hands.turn()
        self.gone()
        for n in (1, 2):
            self.approve("photos", one="auto")
            self.hands.turn()
            self.calls(n + 1)
            self.assertFalse((self.folder / "left").exists())
            self.owner("stopped")
            self.hands.turn()
            self.gone()
        self.assertTrue((self.folder.parent / "one.1/left").exists())
        self.assertEqual(sorted(p.name for p in self.folder.parent.iterdir()), ["one", "one.1", "one.1.json", "one.2", "one.2.json", "one.json"])

    # @spec WORK-RUNNER-007
    def test_sessions_that_do_not_begin(self):
        (self.top / "silent").touch()
        with mock.patch.object(hands, "BEGIN", 0.5):
            self.go()
            time.sleep(0.6)
            self.hands.turn()
        self.assertEqual(self.state_of(), "failed")
        self.assertIn("Welcome", self.last()["reason"])
        self.gone()
        (self.top / "short").touch()
        self.approve("photos", one="auto")
        self.hands.turn()
        self.calls(2)
        self.gone()
        self.hands.turn()
        self.assertIn("ended before it began", self.last()["reason"])

    # @spec WORK-RUNNER-007
    def test_a_restart_while_a_session_should_begin(self):
        (self.top / "silent").touch()
        self.go()
        self.hands = self.new_hands()
        with mock.patch.object(hands, "BEGIN", 0.3):
            self.hands.turn()
            time.sleep(0.4)
            self.hands.turn()
        self.assertEqual(self.state_of(), "failed")

    def test_a_tmux_with_no_session(self):
        self.assertEqual(self.hands.live(), {})  # as the real one says it, with no socket there
        for said in ("no server running on /x/.tmux", "error connecting to /x/.tmux (No such file or directory)", "no sessions", "no current target",
                     "server exited unexpectedly", "server exited", "lost server"):
            with mock.patch.object(self.hands, "tmux", side_effect=Trouble(f"tmux -S: {said}")):
                self.assertEqual(self.hands.live(), {}, said)

    # @spec WORK-RUNNER-022
    def test_a_tmux_that_does_not_answer(self):
        self.go()
        self.begun()
        with mock.patch.object(self.hands, "tmux", side_effect=Trouble("tmux did not finish: TimeoutExpired")), self.assertRaises(Trouble):
            self.hands.turn()
        self.hands.turn()
        self.calls(1)
        self.assertEqual((self.state_of(), list(self.hands.live())), ("running", [KEY]))

    def test_a_start_that_goes_wrong(self):
        (self.top / ".claude.json").write_text("{")
        self.epic()
        self.hands.turn()
        self.assertEqual(self.state_of(), "failed")
        self.assertIn(".claude.json", self.last()["reason"])
        self.assertEqual((self.top / ".claude.json").read_text(), "{")

    # @spec WORK-RUNNER-009
    def test_only_its_own_tmux(self):
        self.epic()
        seen, real = [], subprocess.run

        def run(command, *args, **more):
            seen.append(command)
            return real(command, *args, **more)
        with mock.patch.object(hands.subprocess, "run", run):
            self.hands.turn()
            self.hands.live()
        calls = [c for c in seen if c[0].endswith("tmux")]
        self.assertGreater(len(calls), 2)
        for c in calls:
            self.assertEqual(c[1:3], ["-S", str(self.hands_work / ".tmux")])


class Keeping(Base):
    # @spec WORK-RUNNER-022, WORK-RUNNER-023
    def test_a_session_that_ends(self):
        self.go()
        self.begun()
        session = self.last()["session"]
        for n in (2, 3):
            self.hands.tmux("kill-server")
            self.gone()
            self.hands.turn()
            call = self.calls(n)[-1]
            self.assertEqual((call["args"][2:4], call["cwd"]), (["--resume", session], str(self.folder)))
            self.assertIn("cut off", call["args"][4])
        self.hands.tmux("kill-server")
        self.gone()
        self.hands.turn()
        self.calls(3)
        self.assertEqual(self.state_of(), "failed")
        self.assertIn("3 times", self.last()["reason"])

    # @spec WORK-RUNNER-022
    def test_a_stop_before_the_session_opened(self):
        self.epic()
        with mock.patch.object(self.hands, "open", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.hands.turn()
        self.assertEqual(self.state_of(), "running")
        self.hands = self.new_hands()
        self.hands.turn()
        args = self.calls(1)[0]["args"]
        self.assertEqual(args[2:4], ["--session-id", self.last()["session"]])
        self.assertIn("walk one of epic photos", args[4])

    # @spec WORK-RUNNER-024
    def test_a_stop_by_the_owner(self):
        self.go()
        self.owner("stopped")
        self.hands.turn()
        self.gone()
        self.assertTrue(self.folder.is_dir())

    # @spec WORK-RUNNER-028
    def test_news_that_nobody_waits_for(self):
        self.go()
        self.begun()
        wire.ask("ask", path=self.path, epic="photos", walk="one", question="Which?")
        self.owner("answered", answer="The second.")
        with mock.patch.object(self.hands, "live", return_value={KEY: 61}):
            self.hands.turn()
        self.assertIn("lid-homelab walk wait", self.calls(2)[1]["args"][4])
        self.assertEqual(list(self.hands.live()), [KEY])
        self.assertIn("The second.", self.session().wait())

    # @spec WORK-RUNNER-032
    def test_a_desk_that_is_away(self):
        self.go()
        self.stop_desk()
        with mock.patch.object(hands, "AGAIN", 0.05), mock.patch.object(hands, "log") as log:
            t = threading.Thread(target=self.hands.serve)
            self.addCleanup(self.hands.stop.set)
            t.start()
            end = time.monotonic() + 20
            while log.call_count < 2 and time.monotonic() < end:
                time.sleep(0.02)
            self.assertGreater(log.call_count, 1)
            self.begin()
            self.epic("mail", card("two", scope=["mail/**"]))
            self.calls(2)
            self.hands.stop.set()
            t.join(5)
        self.assertEqual(set(self.hands.live()), {KEY, ("mail", "two")})


class Speaking(Base):
    def setUp(self):
        super().setUp()
        self.go()

    def later(self, act):
        """What act returns, and the thread it runs in."""
        got = []
        t = threading.Thread(target=lambda: got.append(act()))
        t.start()
        return got, t

    def until(self, state):
        for _ in range(1000):
            if self.state_of() == state:
                return
            time.sleep(0.02)
        self.fail(f"it is {self.state_of()}")

    # @spec WORK-RUNNER-020, WORK-RUNNER-032
    def test_a_question(self):
        got, t = self.later(lambda: self.session().question("Which disk?"))
        self.until("waiting")
        with mock.patch.object(hands, "AGAIN", 0.05):
            self.stop_desk()
            time.sleep(0.2)
            self.begin()
            time.sleep(0.3)
            self.assertEqual(got, [])
            self.owner("answered", answer="The second {disk}.")
            t.join(5)
        self.assertEqual(got, ["The owner answers:\nThe second {disk}."])

    # @spec WORK-RUNNER-021, WORK-RUNNER-030, WORK-RUNNER-031
    def test_work_from_start_to_end(self):
        session = self.session(self.folder / "services")
        self.assertEqual(json.loads(session.card())["card"]["change"], "Add a timer.")
        with self.assertRaisesRegex(Trouble, "no commit of its own"):
            session.hand_in()
        (self.folder / "services/a").write_text("1\ntheirs\n3\n")
        with self.assertRaisesRegex(Trouble, "not committed"):
            session.hand_in()
        self.assertEqual(self.state_of(), "running")
        self.git(self.folder, "commit", "-qam", "work")
        self.commit(self.repo, {"services/a": "1\nmine\n3\n"})
        said = session.hand_in()
        self.assertIn("returned", said)
        self.assertIn("services/a", said)
        before = self.git(self.folder, "rev-parse", "HEAD")
        self.assertIn("git merge desk/main", session.refresh())
        self.assertEqual((self.git(self.folder, "rev-parse", "HEAD"), self.git(self.folder, "status", "--short")), (before, ""))
        self.git(self.folder, "merge", "-q", "-s", "recursive", "-X", "ours", "-m", "merge", "desk/main")
        self.assertIn("merged as", session.hand_in())
        self.assertEqual((self.repo / "services/a").read_text(), "1\ntheirs\n3\n")
        self.assertEqual([p.name for p in self.folder.parent.iterdir() if p.suffix == ".bundle"], [])

    # @spec WORK-RUNNER-021
    def test_held_and_failed(self):
        self.commit(self.folder, {"services/.envrc": "x\n"})
        self.assertIn(".envrc", self.session().hand_in())
        self.owner("returned", reason="Leave it out.")
        self.assertIn("Leave it out.", self.session().wait())
        self.session().fail("It cannot be done.")
        self.assertEqual(self.state_of(), "failed")

    def test_other_folders(self):
        (self.hands_work / "photos/one.1").mkdir()
        for cwd in (self.top, self.hands_work, self.hands_work / "photos", self.hands_work / "photos/one.1"):
            with self.assertRaises(Trouble):
                self.session(cwd)


class Attaching(unittest.TestCase):
    # @spec WORK-RUNNER-025
    def test_attach(self):
        cfg = {"agent.account": "lidagent", "paths.work": "/w"}
        with mock.patch.object(hands.os, "execvp") as go, mock.patch("builtins.print") as said:
            hands.attach(cfg, "photos", "one")
            self.assertIn("Never type a password", said.call_args[0][0])
            self.assertEqual(go.call_args[0][1], ["sudo", "-u", "lidagent", "-H", "/usr/bin/tmux", "-S", "/w/.tmux", "attach", "-t", "=photos_one"])
            for bad in (("..", "one"), ("photos", "-x"), ("a", "b;c")):
                with self.assertRaises(Trouble):
                    hands.attach(cfg, *bad)
        go.assert_called_once()


del test_runner


if __name__ == "__main__":
    unittest.main()
