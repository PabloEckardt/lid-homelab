"""The desk's socket. Which account asks is what the system says; a test stands in for it only to play the other account."""
import contextlib
import functools
import io
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import cli, desk, wire
from lid_homelab.desk import Desk
from lid_homelab.record import Record, Refused
from lid_homelab.wire import Broken, Refusal
from tests.test_record import AGREED, card, post, repos

ME, OTHER = os.getuid(), 2 ** 31 - 7


class Base(unittest.TestCase):
    accounts = {"owner": OTHER, "agent": ME}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.path = str(self.top / "desk.sock")
        self.desk = Desk(self.top, repos(self.top / "lab"), **self.accounts)
        self.desk.listen(self.path)
        self.thread = threading.Thread(target=self.desk.run)
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.desk.end)

    def ask(self, verb, **more):
        return wire.ask(verb, path=self.path, **more)

    def refused(self, verb, *says, **more):
        with self.assertRaises(Refusal) as e:
            self.ask(verb, **more)
        for s in says:
            self.assertIn(s, str(e.exception))

    def raw(self, data, close=False):
        """The desk's answer to these bytes, or b"" when it drops the connection."""
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(10)
            s.connect(self.path)
            s.sendall(data)
            if close:
                s.shutdown(socket.SHUT_WR)
            got = b""
            while piece := s.recv(65536):
                got += piece
            return got

    def walk(self, *events, name="photos"):
        """An epic whose walk has gone through these, written past the desk's rules on approval."""
        with self.desk.change():
            self.desk.record.post(json.dumps(post(name)).encode(), "agent")
            for kind, more in events:
                self.desk.record.add(name, {"kind": kind, "by": "desk", "walk": "one", **more})


class Ahead(Base):
    """What is found out about a draft, over the socket. The test plays the hands."""

    def setUp(self):
        super().setUp()
        lab = self.top / "lab"
        for args in (["init", "-q", "-b", "main", lab], ["-C", lab, "-c", "user.name=a", "-c", "user.email=a@example.com", "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", *args], check=True)
        self.ahead = threading.Thread(target=self.desk.look_ahead)
        self.ahead.start()
        self.addCleanup(self.ahead.join)
        self.addCleanup(self.desk.end)

    def run_command(self, *args):
        out = io.StringIO()
        with mock.patch.object(wire, "ask", functools.partial(wire.ask, path=self.path)), mock.patch.object(cli.config, "load", return_value=cli.config.Config({}, set(), {})), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main([*args]), 0)
        return out.getvalue()

    def try_one(self, *ends):
        with open(self.top / "out", "w+b") as f:
            got = self.ask("to-try", into=f)["trial"]
            f.seek(0)
            self.assertTrue(f.read(20).startswith(b"# v2 git bundle"))
        self.ask("tried", id=got["id"], ends=[{"ended": n, "said": "No."} for n in ends])
        return got

    # @spec WORK-DESK-023
    def test_what_the_hands_may_ask(self):
        with mock.patch.object(desk, "WAIT_NEXT", 0.1), open(self.top / "out", "w+b") as f:
            self.assertEqual(self.ask("to-try", into=f), {"trial": None})
        self.ask("post", post=json.dumps(post(walks=[card(checks=[{"run": "true", "now": "passes"}])])))
        got = self.try_one(0)
        self.assertEqual((got["epic"], got["commands"]), ("photo-backup", ["true"]))
        event = next(e for e in self.desk.runner.record.epic("photo-backup").events if e["kind"] == "tried")
        self.assertEqual(event["commit"], self.desk.runner.labs["lab"].tip("main"))  # as the desk knows it
        self.refused("tried", "nobody waits", id=got["id"], ends=[{"ended": 0, "said": ""}])
        self.refused("untried", "nobody waits", id="x", problem="x")
        for uid in (desk.OWNER, desk.READER, None):
            self.assertNotIn(uid, {who for verb in ("to-try", "tried", "untried") for who in desk.VERBS[verb][0]})

    # @spec WORK-DESK-023, WORK-PREFLIGHT-024
    def test_a_branch_that_cannot_be_given(self):
        self.ask("post", post=json.dumps(post(walks=[card(checks=[{"run": "true", "now": "passes"}])])))
        with mock.patch.object(desk.Lab, "give", side_effect=desk.NotTaken("git took longer")), open(self.top / "out", "w+b") as f:
            self.assertEqual(self.ask("to-try", into=f), {"trial": None})
        self.assertEqual(self.ask("show", epic="photo-backup")["epics"][0]["walks"][0]["preflight"]["trying"], "git took longer")

    # @spec WORK-DESK-024
    def test_what_a_post_prints(self):
        file = self.top / "post.json"
        file.write_text(json.dumps(post(walks=[card(merge_into="next"), card("two")])))
        out = self.run_command("post", str(file))
        self.assertIn("photo-backup is posted.", out)
        self.assertIn("\none: warning: This walk could not start: the repo lab has no branch next.\n", out)
        file.write_text(json.dumps(post(walks=[card(), card("two")])))
        out = self.run_command("revise", str(file), "--of", "1")
        self.assertIn("one and two change the same files. Landing together", out)
        self.assertNotIn("warning", out)
        file.write_text(json.dumps(post(walks=[card()])))
        self.assertEqual(self.run_command("revise", str(file), "--of", "2"), "This is revision 3. The owner sees what it changes.\n")

    # @spec WORK-DESK-024, RISK-035
    def test_what_a_post_prints_of_the_risk(self):
        """What a rule finds is known at once, and nothing comes later that would tell the agent."""
        file = self.top / "post.json"
        file.write_text(json.dumps(post(walks=[card(scope=["services/ssh/sshd_config", "services/photos/a.py"])])))
        out = self.run_command("post", str(file))
        self.assertIn("\none: to make it auto: What needs you is services/ssh/sshd_config.", out.replace("the owner", "you"))
        file.write_text(json.dumps(post(walks=[card(scope=["services/ssh/sshd_config"])])))
        self.assertNotIn("to make it auto", self.run_command("revise", str(file), "--of", "1"))

    # @spec WORK-DESK-024
    def test_a_repo_that_takes_long(self):
        with mock.patch.object(desk, "WAIT_READ", 0.2), mock.patch.object(desk, "read", lambda *what: time.sleep(1) or {}):
            began = time.monotonic()
            self.assertEqual(self.ask("post", post=json.dumps(post()))["preflight"]["walks"]["one"]["value"], "none")
            self.assertLess(time.monotonic() - began, 0.9)

    # @spec WORK-DESK-025
    def test_what_draft_tells(self):
        checks = [{"run": "true", "now": "passes"}, {"run": "test -e x", "now": "fails"}]
        self.ask("post", post=json.dumps(post(walks=[card(checks=checks), card("two", checks=checks[:1])])))
        walk = json.loads(self.run_command("draft", "photo-backup"))["found"]["one"]
        self.assertEqual((walk["warnings"], walk["checks"]), ([], "are being tried"))
        got = []
        with mock.patch.object(desk, "WAIT", 0.3), mock.patch.object(self.desk.runner.risk, "is_reading", return_value=False):
            waits = threading.Thread(target=lambda: got.append(json.loads(self.run_command("draft", "photo-backup", "--wait"))), daemon=True)
            waits.start()
            self.assertEqual(self.try_one(0, 0)["walk"], "one")
            time.sleep(0.5)
            self.assertEqual(got, [])  # the second is not tried yet
            self.try_one(0)
            waits.join(5)
            self.assertIn("passes today already", got[0]["found"]["one"]["warnings"][0])
            self.assertEqual((got[0]["found"]["one"]["checks"], got[0]["the_owner"]), ("tried", []))
            # And it is not told that again
            self.assertEqual(self.ask("follow", epic="photo-backup", after=got[0]["event"]), {"epic": None})

    # @spec WORK-DESK-025
    def test_what_draft_tells_of_the_risk(self):
        self.ask("post", post=json.dumps(post(walks=[card(scope=["films.txt"])])))
        risk = self.desk.runner.risk
        with self.desk.change():
            risk.read(risk.offer()["id"], [{"walk": "one", "risk": "high", "reason": "It deletes."}], "m")
        got = json.loads(self.run_command("draft", "photo-backup"))["found"]["one"]
        self.assertEqual((got["verdict"], got["to_make_it_auto"]), ({"verdict": "manual", "reasons": ["It deletes."]}, "is being looked for"))
        with self.desk.change():
            risk.read(risk.offer()["id"], [{"walk": "one", "way": "add", "text": "Copy it first."}], "m")
        got = json.loads(self.run_command("draft", "photo-backup", "--wait"))
        self.assertEqual(got["found"]["one"]["to_make_it_auto"], "Copy it first.")


class Asking(unittest.TestCase):
    # @spec WORK-DESK-015
    def test_a_refusal_before_all_is_sent(self):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as s:
            s.bind(tmp + "/s")
            s.listen()

            def serve(answer):
                conn, _ = s.accept()
                with conn:
                    conn.sendall(answer)
            for answer, error in ((b'{"refused": ["too large"]}\n', Refusal), (b"", Broken)):
                t = threading.Thread(target=serve, args=(answer,))
                t.start()
                with open(tmp + "/bundle", "w+b") as f:
                    f.write(b"x" * 5000000)
                    f.flush()
                    with self.assertRaises(error) as e:
                        wire.ask("hand-in", bundle=f, path=tmp + "/s")
                t.join()
                if answer:
                    self.assertEqual(e.exception.reasons, ["too large"])
        with self.assertRaises(Broken):
            wire.ask("show", path="/nonexistent/s")


RUN = (("approved", {**AGREED, "approval": "0" * 32}), ("started", {"session": "s", "base": "a" * 40}))


class Agent(Base):
    # @spec WORK-DESK-001, WORK-DESK-002, WORK-DESK-011
    def test_what_the_agent_may_ask(self):
        self.assertEqual(self.ask("post", post=json.dumps(post()))["epic"], "photo-backup")
        epic = self.ask("show", epic=None)["epics"][0]
        self.assertEqual((epic["state"], epic["events"][0]["by"]), ("needs-owner", "agent"))
        self.refused("note", "may not", epic="photo-backup", walk=None, text="x")
        for verb in ("approve", "accept", "answer", "stop", "serve", "end", "__init__", "", None, 1, ["post"]):
            self.refused(verb, "may not")
        self.refused("post", "post takes", post=json.dumps(post("x")), by="owner")
        self.assertEqual(len(self.ask("show", epic=None)["epics"]), 1)
        self.refused("show", "nothing", epic="nothing")
        self.refused("failed", epic="photo-backup", walk="one", reason="x")
        self.refused("started", epic="photo-backup", walk="one", session="s", base="a" * 40)

    # @spec WORK-DESK-019, WORK-DESK-021
    def test_a_draft_that_is_talked_over(self):
        self.ask("post", post=json.dumps(post()))
        with mock.patch.object(desk, "WAIT", 0.1):
            self.assertEqual(self.ask("follow", epic="photo-backup", after=1), {"epic": None})
            self.desk.note("agent", "photo-backup", None, "For later.")
            self.assertEqual(self.ask("follow", epic="photo-backup", after=1), {"epic": None})
        self.refused("follow", "nothing", epic="nothing", after=1)
        got = []
        t = threading.Thread(target=lambda: got.append(self.ask("follow", epic="photo-backup", after=1)))
        t.start()
        time.sleep(0.05)
        self.desk.owner("sent-back", "photo-backup", text="Twice a day.")
        t.join(5)
        self.assertEqual((got[0]["epic"]["revision"], got[0]["epic"]["events"][-1]["text"]), (1, "Twice a day."))
        self.assertEqual(self.ask("follow", epic="photo-backup", after=1)["epic"]["name"], "photo-backup")  # it had been said before anybody asked
        doc = json.dumps(post(walks=[card(change="Add two timers.")]))
        self.assertEqual(self.ask("revise", post=doc, of=1)["revision"], 2)
        self.refused("revise", "revision 2", post=doc, of=1)
        self.assertEqual(self.ask("show", epic="photo-backup")["epics"][0]["events"][-1]["by"], "agent")

    # @spec WORK-DESK-022
    def test_an_agent_on_the_owners_account(self):
        """Its revision takes the draft back from an agent, and the owner sees what is new in it."""
        self.ask("post", post=json.dumps(post()))
        self.desk.owner("sent-back", "photo-backup", text="Twice a day.")
        self.desk.revise("owner", json.dumps(post(walks=[card(change="Add two timers.")])), 1)
        epic = self.desk.record.epic("photo-backup")
        self.assertEqual((epic.events[-1]["by"], epic.sent_back, epic.walks["one"].seen["change"]), ("agent", None, card()["change"]))

    # @spec WORK-DESK-020, WORK-DESK-021
    def test_the_commands_for_it(self):
        self.ask("post", post=json.dumps(post()))
        file = self.top / "post.json"

        def run(*args):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(wire, "ask", functools.partial(wire.ask, path=self.path)), mock.patch.object(cli.config, "load", return_value=cli.config.Config({}, set(), {})), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main([*args])
            return code, out.getvalue(), err.getvalue()
        got = json.loads(run("draft", "photo-backup")[1])
        self.assertEqual((got["revision"], got["state"], got["walks"], got["the_owner"], got["post"]), (1, "needs-owner", {"one": "posted"}, [], post()))
        t = threading.Timer(0.3, lambda: self.desk.owner("sent-back", "photo-backup", text="Twice a day."))
        t.start()
        with mock.patch.object(desk, "WAIT", 0.1):
            got = json.loads(run("draft", "photo-backup", "--wait")[1])
        self.assertEqual([(e["kind"], e["text"]) for e in got["the_owner"]], [("sent-back", "Twice a day.")])
        # What it has been told already is not told again
        event = str(got["event"])
        t = threading.Timer(0.3, lambda: self.desk.owner("noted", "photo-backup", text="Not before noon."))
        t.start()
        with mock.patch.object(desk, "WAIT", 0.1):
            got = json.loads(run("draft", "photo-backup", "--wait", "--after", event)[1])
        self.assertEqual([e["text"] for e in got["the_owner"]], ["Not before noon."])
        file.write_text(json.dumps(post(walks=[card(change="Add two timers.")])))
        code, out, _ = run("revise", str(file), "--of", "1")
        self.assertEqual((code, out.splitlines()[0]), (0, "This is revision 2. The owner sees what it changes."))
        self.assertIn("revision 2", run("revise", str(file), "--of", "1")[2])
        self.assertEqual(json.loads(run("draft", "photo-backup")[1])["the_owner"], [])

    def test_the_end_while_repos_are_read(self):
        thread = threading.Thread(target=self.desk.look_ahead)
        thread.start()
        self.desk.end()
        thread.join(5)
        self.assertFalse(thread.is_alive())

    # @spec WORK-DESK-004, WORK-DESK-005
    def test_requests_of_the_wrong_form(self):
        for data in (b"x\n", b"[]\n", b"{}\n", b"\xff\n", b"[" * 100000 + b"\n", b'{"verb": "show"}\n', b'{"verb": "show", "epic": 1}\n',
                     b'{"verb": "next", "form": 1, "sessions": [1]}\n', b'{"verb": "next", "form": 1, "sessions": [{"epic": "a", "walk": "../b", "still": 1}]}\n',
                     b'{"verb": "hand-in", "epic": "a", "walk": "b", "bundle": true}\n', b'{"verb": "hand-in", "epic": "a", "walk": "b", "bundle": -1}\n',
                     b'{"verb": "hand-in", "epic": "a", "walk": "b", "bundle": 536870913}\n'):
            with self.subTest(data[:60]):
                self.assertIn("refused", json.loads(self.raw(data)))
        began = time.monotonic()
        with contextlib.suppress(ConnectionError):  # it may be cut off before it has sent all
            self.assertIn(b"too long", self.raw(b"x" * (3 * wire.MAX_LINE)))
        self.assertLess(time.monotonic() - began, 5)
        self.assertEqual(self.ask("show", epic=None), {"epics": []})

    # @spec WORK-DESK-006
    def test_slow_and_broken_off(self):
        self.walk(*RUN)
        with mock.patch.object(desk, "LINE_LIMIT", 0.3), mock.patch.object(desk, "BUNDLE_LIMIT", 0.3):
            began = time.monotonic()
            self.assertIn(b"too long", self.raw(b'{"verb": '))
            self.raw(b'{"verb": "hand-in", "epic": "photos", "walk": "one", "bundle": 100}\nabc')
            self.assertLess(time.monotonic() - began, 5)
        self.raw(b'{"verb": "hand-in", "epic": "photos", "walk": "one", "bundle": 100}\nabc', close=True)
        self.assertEqual([p.name for p in self.top.glob(".bundle-*")], [])
        self.assertEqual(self.ask("show", epic="photos")["epics"][0]["walks"][0]["state"], "running")

    # @spec WORK-DESK-007
    def test_too_many_at_once(self):
        self.walk(*RUN, ("asked", {"question": "Which?"}))
        waits = []
        for _ in range(desk.MAX_OPEN):
            s = socket.socket(socket.AF_UNIX)
            self.addCleanup(s.close)
            s.connect(self.path)
            waits.append(s)
        for _ in range(100):
            if self.desk.open[ME] == desk.MAX_OPEN:
                break
            time.sleep(0.02)
        self.refused("show", "open", epic=None)
        with mock.patch.dict(self.desk.open, {OTHER: 0}), mock.patch.object(desk.struct, "unpack", return_value=(1, OTHER, 1)):
            self.assertEqual(len(self.ask("show", epic=None)["epics"]), 1)
        for s in waits:
            s.close()
        for _ in range(100):
            if not self.desk.open[ME]:
                break
            time.sleep(0.02)
        self.ask("show", epic=None)

    # @spec WORK-DESK-008, WORK-DESK-010, WORK-RUNNER-020
    def test_a_wait_is_answered_at_once(self):
        self.walk(*RUN)
        self.ask("ask", epic="photos", walk="one", question="Which?")
        got = []
        t = threading.Thread(target=lambda: got.append((self.ask("wait", epic="photos", walk="one"), time.monotonic())))
        t.start()
        while not self.desk.runner.waiting.get(("photos", "one")):
            time.sleep(0.01)
        self.ask("post", post=json.dumps(post("other")))  # others are served meanwhile
        self.assertEqual(got, [])
        with self.desk.change():
            self.desk.record.add("photos", {"kind": "answered", "by": "owner", "walk": "one", "answer": "The second."})
        now = time.monotonic()
        t.join(5)
        self.assertEqual(got[0][0]["news"], {"what": "answered", "said": "The second."})
        self.assertLess(got[0][1] - now, 1)
        for _ in range(100):
            if self.desk.runner.told:
                break
            time.sleep(0.01)
        self.assertEqual((self.desk.runner.told, self.desk.runner.waiting), ({("photos", "one"): 4}, {}))

    # @spec WORK-DESK-009
    def test_nothing_yet(self):
        self.walk(*RUN)
        self.refused("wait", "running", epic="photos", walk="one")
        self.ask("ask", epic="photos", walk="one", question="Which?")
        with mock.patch.object(desk, "WAIT", 0.1), mock.patch.object(desk, "WAIT_NEXT", 0.1):
            self.assertEqual(self.ask("wait", epic="photos", walk="one"), {"news": None})
            self.assertEqual(self.ask("next", form=wire.FORM, sessions=[{"epic": "photos", "walk": "one", "still": 1.5}]), {"jobs": []})
        self.assertEqual(self.ask("next", form=wire.FORM, sessions=[{"epic": "ghost", "walk": "one", "still": 0}])["jobs"][0]["do"], "end")

    # @spec WORK-DESK-014
    def test_a_fault_of_its_own(self):
        with mock.patch.object(self.desk, "show", side_effect=RuntimeError("secret detail")), mock.patch("traceback.print_exc") as log:
            with self.assertRaises(Refusal) as e:
                self.ask("show", epic=None)
        self.assertNotIn("secret", str(e.exception))
        log.assert_called_once()
        self.ask("show", epic=None)

    # @spec WORK-DESK-007, WORK-DESK-017
    def test_a_flood_of_connections(self):
        """While the lock is held, as by a long change, more connections than the desk may have files open."""
        import resource
        limits = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, limits)
        socks = []
        with self.desk.changed, mock.patch("builtins.print"):
            resource.setrlimit(resource.RLIMIT_NOFILE, (len(os.listdir("/proc/self/fd")) + 60, limits[1]))
            for _ in range(200):
                try:
                    s = socket.socket(socket.AF_UNIX)
                    s.settimeout(1)
                    socks.append(s)
                    s.connect(self.path)
                except OSError:
                    break
            time.sleep(0.5)
        for s in socks:
            s.close()
        resource.setrlimit(resource.RLIMIT_NOFILE, limits)
        self.assertTrue(self.thread.is_alive())
        for _ in range(200):
            if not self.desk.open[ME]:
                break
            time.sleep(0.02)
        self.ask("show", epic=None)

    # @spec WORK-DESK-008
    def test_a_slow_branch_holds_nobody_up(self):
        self.walk(*RUN)
        inside, go = threading.Event(), threading.Event()

        def give(lab, into, file):
            inside.set()
            go.wait(5)
            return ["a" * 40]
        with mock.patch("lid_homelab.merge.Lab.give", give):
            t = threading.Thread(target=lambda: self.ask("take", epic="photos", walk="one"))
            t.start()
            self.assertTrue(inside.wait(5))
            began = time.monotonic()
            self.ask("post", post=json.dumps(post("other")))
            self.assertLess(time.monotonic() - began, 1)
            go.set()
            t.join(5)

    # @spec WORK-DESK-007
    def test_refused_waits_leave_nothing(self):
        for i in range(50):
            self.refused("wait", epic=f"none-{i}", walk="one")
        self.assertEqual((self.desk.runner.waiting, self.desk.runner.told), ({}, {}))

    def test_an_answer_longer_than_a_request_may_be(self):
        for i in range(20):
            self.ask("post", post=json.dumps(post(f"e{i}", request="a" * 60000)))
        self.assertEqual(len(self.ask("show", epic=None)["epics"]), 20)

    # @spec WORK-DESK-018
    def test_a_start_that_finds_trouble(self):
        with mock.patch.object(self.desk.runner, "take_up", side_effect=OSError("disk full")), mock.patch("traceback.print_exc") as log:
            self.desk.take_up()
        log.assert_called_once()
        self.ask("show", epic=None)

    # @spec WORK-DESK-012
    def test_two_desks(self):
        with self.assertRaises(Refused):
            Desk(self.top, repos(self.top / "lab"), OTHER, ME)

    # @spec WORK-DESK-013
    def test_the_end(self):
        self.walk(*RUN)
        self.ask("ask", epic="photos", walk="one", question="Which?")
        got, inside, go = [], threading.Event(), threading.Event()
        real = self.desk.record.post

        def slow(*args):
            inside.set()
            go.wait(5)
            return real(*args)
        waiting = threading.Thread(target=lambda: got.append(self.ask("wait", epic="photos", walk="one")))
        waiting.start()
        with mock.patch.object(self.desk.record, "post", slow):
            posting = threading.Thread(target=lambda: got.append(self.ask("post", post=json.dumps(post("late")))))
            posting.start()
            inside.wait(5)
            ending = threading.Thread(target=self.desk.end)
            ending.start()
            time.sleep(0.1)
            self.assertTrue(ending.is_alive())
            go.set()
            for t in (ending, posting, waiting, self.thread):
                t.join(5)
                self.assertFalse(t.is_alive())
        self.assertIn("late", [answer.get("epic") for answer in got])
        self.assertIn({"news": None}, got)
        with Record(self.top) as rec:
            self.assertIsNone(rec.epic("late").damaged)
        with self.assertRaises(Broken):
            self.ask("show", epic=None)


class Owner(Base):
    accounts = {"owner": ME, "agent": OTHER}

    # @spec WORK-DESK-002, WORK-DESK-011
    def test_what_the_owner_may_ask(self):
        self.ask("post", post=json.dumps(post()))
        self.ask("note", epic="photo-backup", walk="one", text="Later.")
        self.ask("note", epic="photo-backup", walk=None, text="Later.")
        self.assertEqual([(e["kind"], e["by"]) for e in self.ask("show", epic="photo-backup")["epics"][0]["events"] if e["kind"] != "judged"],
                         [("posted", "owner"), ("noted", "owner"), ("noted", "owner")])
        for verb, more in (("next", {"sessions": [], "form": wire.FORM}), ("ask", {"epic": "photo-backup", "walk": "one", "question": "x"})):
            self.refused(verb, "may not", **more)


class Stranger(Base):
    accounts = {"owner": OTHER, "agent": OTHER + 1}

    # @spec WORK-DESK-003
    def test_a_stranger(self):
        for verb in desk.VERBS:
            self.refused(verb, "may not", epic=None)


if __name__ == "__main__":
    unittest.main()
