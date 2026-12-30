"""Other machines that run sessions for the main one: what is told to which, who may ask for what, the door, and the connection."""
import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import cli, config, desk, hands, machines, sshd, system, wire
from lid_homelab.approval import Approval
from lid_homelab.desk import MAX_OPEN, Desk
from lid_homelab.record import MAIN, Record, Refused
from lid_homelab.runner import AWAY, Runner
from lid_homelab.system import Failed
from lid_homelab.system import Refused as NotDone
from lid_homelab.wire import FORM, Refusal
from tests import test_desk, test_runner
from tests.test_config import FAR, KEYS, MINIMAL
from tests.test_record import card, post, repos

HERE = {"workshop": KEYS[0], "attic": KEYS[1]}


class Shared(test_runner.Base):
    """What each machine's hands are told."""

    def begin(self):
        self.record = Record(self.state, machines=(MAIN, *HERE))
        self.now = 1000.0
        self.runner = Runner(self.record, Approval(self.record), self.labs(), clock=lambda: self.now)

    def jobs(self, machine=MAIN, **still):
        self.runner.hear(machine)
        return [(j["do"], j["walk"]) for j in self.runner.jobs({("photos", w): s for w, s in still.items()}, machine=machine)]

    def walks(self, *more, **on):
        self.epic("photos", *(card(name, scope=[f"services/{name}/**"], machine=machine) for name, machine in on.items()), *more)

    # @spec WORK-RUNNER-081
    def test_each_is_told_of_its_own(self):
        self.walks(a=MAIN, b="workshop", c="attic")
        self.assertEqual([self.jobs(m) for m in (MAIN, "workshop", "attic")], [[("start", "a")], [("start", "b")], [("start", "c")]])
        self.started("a")
        self.started("b")
        self.assertEqual([self.jobs(m) for m in (MAIN, "workshop")], [[("resume", "a")], [("resume", "b")]])
        self.assertEqual(self.jobs("workshop", b=0, a=0), [("end", "a")])  # as when its card was given to another machine

    # @spec WORK-RUNNER-001, WORK-RUNNER-082
    def test_three_on_each(self):
        self.walks(a=MAIN, b=MAIN, c=MAIN, d=MAIN, e="workshop")
        self.assertEqual(self.jobs(), [("start", "a"), ("start", "b"), ("start", "c")])
        for name in "abc":
            self.started(name)
        self.assertEqual((self.jobs(a=0, b=0, c=0), self.jobs("workshop")), ([], [("start", "e")]))
        self.assertIn("3 walks are under way on main", self.runner.offers()[1]["photos", "d"])

    # @spec WORK-RUNNER-083
    def test_the_same_files_on_two_machines(self):
        self.walks(card("b", scope=["services/a/deep"], machine="workshop"), a=MAIN)
        self.started("a")
        self.assertEqual(self.jobs("workshop"), [])
        self.assertIn("changes the same files", self.runner.offers()[1]["photos", "b"])

    # @spec WORK-RUNNER-086
    def test_quiet_ones(self):
        self.walks(a=MAIN, b="workshop")
        self.started("a")
        self.started("b")
        self.jobs(a=9999)
        self.jobs("workshop", b=0)
        self.assertEqual(self.runner.quiet, {("photos", "a")})
        self.jobs("workshop", b=9999)
        self.jobs(a=0)
        self.assertEqual(self.runner.quiet, {("photos", "b")})

    # @spec WORK-RUNNER-084
    def test_a_machine_that_is_silent(self):
        self.walks(card("c", waits_on=["b"], scope=["c"], machine="workshop"), a=MAIN, b="workshop")
        self.assertEqual([self.runner.away(m) for m in (MAIN, "workshop")], [None, None])  # the desk has only just begun
        self.now += AWAY - 1
        self.jobs()
        self.now += 2
        self.assertIsNone(self.runner.away(MAIN))
        self.assertIn("Nothing has been heard from workshop for more than 3 minutes", self.runner.away("workshop"))
        from lid_homelab.page import waiting
        says = lambda: {w["walk"]: w["label"] for w in waiting(self.record.epic("photos"), self.runner) if w["walk"]}  # noqa: E731
        self.assertEqual(says(), {"b": "no word"})  # c waits for b, and a is well
        self.started("b")
        self.assertEqual(says(), {"b": "no word"})
        self.jobs("workshop", b=0)
        self.assertEqual(says(), {})
        self.runner.hear("workshop", form=FORM + 1)
        self.assertIn("has another version of lid-homelab", self.runner.away("workshop"))
        self.runner.hear("workshop", form=FORM)
        self.assertIsNone(self.runner.away("workshop"))
        self.now += AWAY + 1
        self.assertIn("systemctl status lid-homelab-hands", self.runner.away(MAIN))
        self.record.machines = (MAIN,)
        self.assertIn("the config has no machine workshop any more", self.runner.away("workshop"))

    # @spec WORK-PREFLIGHT-026, WORK-PREFLIGHT-027
    def test_checks_are_tried_where_the_card_says(self):
        checks = [{"run": "true", "now": "passes"}]
        self.record.post(json.dumps(post("photos", walks=[card("a", checks=checks, scope=["a"]), card("b", checks=checks, scope=["b"], machine="workshop")])).encode(), "agent")
        ahead, self.risk_tip = self.runner.preflight, self.git(self.repo, "rev-parse", "main")
        ahead.tips = lambda: ({"lab": {"main": self.risk_tip}}, {})
        self.assertIsNone(ahead.offer("attic"))
        one, two = ahead.offer(MAIN), ahead.offer("workshop")
        self.assertEqual((one["walk"], two["walk"]), ("a", "b"))
        for got in (one, two):
            ahead.given(got["id"], self.risk_tip)
        with self.assertRaisesRegex(Refused, "nobody waits"):
            ahead.tried(one["id"], [{"ended": 0, "said": ""}], "workshop")
        ahead.tried(two["id"], [{"ended": 0, "said": ""}], "workshop")
        ahead.tried(one["id"], [{"ended": 0, "said": ""}], MAIN)
        epic = self.record.epic("photos")
        self.assertEqual([[e["kind"] for e in epic.walks[w].events] for w in "ab"], [["tried"]] * 2)
        self.record.revise(json.dumps(post("photos", walks=[card("b", checks=[{"run": "false", "now": "fails"}], scope=["b"], machine="workshop")])).encode(), "agent", 1)
        epic = self.record.epic("photos")
        self.assertEqual((ahead.shows(epic, epic.walks["b"])["trying"], ahead.is_untried(epic)), ("", True))
        self.now += AWAY + 1
        shows = ahead.shows(epic, epic.walks["b"])
        self.assertIn("waits for workshop", shows["trying"])
        self.assertEqual((shows["value"], ahead.is_untried(epic)), ("none", False))


class Asked(test_desk.Base):
    """What the desk answers to a request that came through a door."""

    def setUp(self):
        with mock.patch.object(test_desk, "Desk", lambda *a, **more: Desk(*a, **more, machines=HERE)):
            super().setUp()
        self.desk.record.post(json.dumps(post("photos", walks=[card("a"), card("b", machine="workshop", scope=["b"])])).encode(), "agent")

    def until(self, is_so):
        end = time.monotonic() + 15
        while not is_so() and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(is_so())

    # @spec WORK-DESK-026
    def test_who_and_what(self):
        for key in ("workshop", KEYS[2], "", 3, None, [KEYS[0]]):
            self.refused("next", "does not know this machine", machine=key, sessions=[], form=FORM)
        asks = {"post": {"post": "{}"}, "revise": {"post": "{}", "of": 1}, "show": {"epic": None}, "follow": {"epic": "photos", "after": 0}, "machines": {}, "note": {"epic": "photos", "walk": None, "text": "x"}, "to-read": {}}
        for verb, more in asks.items():
            self.refused(verb, "may not ask that", machine=KEYS[0], **more)
        self.assertEqual(self.ask("to-try", machine=KEYS[0]), {"trial": None})
        self.desk.who = {test_desk.ME: desk.OWNER}
        self.refused("card", "may not ask that", machine=KEYS[0], epic="photos", walk="b")
        self.refused("show", "may not ask that", machine=KEYS[0], epic=None)

    # @spec WORK-DESK-027
    def test_only_its_own_walks(self):
        before = self.desk.record.epic("photos").events
        both = {"epic": "photos", "walk": "a"}
        for verb, more in (("card", {}), ("take", {}), ("started", {"session": "s", "base": "b"}), ("failed", {"reason": "x"}), ("ask", {"question": "x"}), ("amend", {"why": "x", "changes": {}}), ("wait", {})):
            self.refused(verb, "the machine workshop has no such walk", machine=KEYS[0], **both, **more)
        with open(self.top / "x", "w+b") as f:
            f.write(b"xyz")
            self.refused("hand-in", "has no such walk", machine=KEYS[0], **both, bundle=f)
        for epic, walk in (("photos", "z"), ("films", "a"), ("photos", None), ("../photos", "b")):
            self.refused("card", "the machine workshop has no such walk", machine=KEYS[0], epic=epic, walk=walk)
        self.refused("card", "nobody has approved it", machine=KEYS[0], epic="photos", walk="b")  # its own is judged as any
        self.assertEqual(self.desk.record.epic("photos").events, before)
        self.assertEqual(self.ask("next", machine=KEYS[1], form=FORM, sessions=[{"epic": "photos", "walk": "b", "still": 0}]), {"jobs": [{"do": "end", "epic": "photos", "walk": "b"}]})

    # @spec WORK-RUNNER-085
    def test_attach_to_a_session_that_is_elsewhere(self):
        cfg = config.Config({"agent.account": "lidagent", "paths.work": "/w"}, set(), {})
        with mock.patch.object(hands.os, "execvp") as go, mock.patch("builtins.print"):
            with self.assertRaisesRegex(hands.Trouble, "its session is on workshop"):
                hands.attach(cfg, "photos", "b", path=self.path)
            go.assert_not_called()
            hands.attach(cfg, "photos", "a", path=self.path)
            go.assert_called_once()

    # @spec WORK-DESK-028
    def test_how_many_at_once(self):
        """Neither another machine nor the agent account here can take up the other's places."""
        waits = {"sessions": [], "form": FORM}
        until = lambda key, n: self.until(lambda: self.desk.open[key] == n)  # noqa: E731
        with contextlib.ExitStack() as held:
            for _ in range(desk.DOORS):
                s = held.enter_context(socket.socket(socket.AF_UNIX))
                s.connect(str(self.path))
                wire.send(s, {"verb": "next", "machine": KEYS[0], **waits})
            until(KEYS[0], desk.DOORS)
            self.assertEqual(self.desk.open[test_desk.ME], 0)
            self.refused("card", "12 requests of this machine are open", machine=KEYS[0], epic="photos", walk="b")
            self.refused("card", "nobody has approved it", epic="photos", walk="a")
            self.assertEqual(self.ask("to-try", machine=KEYS[1]), {"trial": None})
            self.refused("next", "does not know this machine", machine="made up", **waits)
        until(test_desk.ME, 0)
        self.assertEqual(self.desk.open["made up"], 0)
        with self.desk.changed:
            self.desk.changed.notify_all()
        self.desk.open[test_desk.ME] = MAX_OPEN - 1
        self.assertEqual(self.ask("show", epic=None)["epics"][0]["name"], "photos")
        until(test_desk.ME, MAX_OPEN - 1)
        self.desk.open[test_desk.ME] = MAX_OPEN
        self.refused("show", f"{MAX_OPEN} requests", epic=None)
        self.desk.open[test_desk.ME] = 0

    # @spec WORK-DESK-029, WORK-DESK-030
    def test_when_each_was_heard(self):
        self.assertEqual(self.ask("machines"), {"machines": {name: {"heard": None, "older": False} for name in (MAIN, *HERE)}})
        with mock.patch.object(desk, "WAIT_NEXT", 0):
            self.ask("next", machine=KEYS[0], sessions=[], form=FORM)
        self.refused("next", "another version", machine=KEYS[1], sessions=[], form=FORM + 1)
        self.refused("next", "another version", machine=KEYS[1], sessions=[])
        got = self.ask("machines")["machines"]
        self.assertEqual((got["workshop"]["heard"] < 5, got["attic"], got[MAIN]["heard"]), (True, {"heard": got["attic"]["heard"], "older": True}, None))
        self.assertIsNotNone(got["attic"]["heard"])
        self.refused("to-try", "another version", machine=KEYS[1])
        with mock.patch.object(desk, "WAIT_NEXT", 0):
            self.ask("next", machine=KEYS[1], sessions=[], form=FORM)
        self.assertEqual(self.ask("to-try", machine=KEYS[1]), {"trial": None})
        self.refused("next", "another version", machine=KEYS[0], sessions=[], form=FORM + 1)
        self.refused("take", "another version", machine=KEYS[0], epic="photos", walk="b")


class Door(unittest.TestCase):
    """The door by itself, before a desk that says what the test wants."""

    def setUp(self):
        self.top = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True)))
        self.listener = self.enterContext(socket.socket(socket.AF_UNIX))
        self.listener.bind(str(self.top / "desk.sock"))
        self.listener.listen(20)
        self.listener.settimeout(10)

    def open(self, key=KEYS[0], path=None):
        """(what whoever asks reads and writes, the thread that the door is in)"""
        ours, theirs = socket.socketpair()
        self.addCleanup(ours.close)
        ours.settimeout(10)

        def run():
            with theirs:
                machines.door(key, self.top, path or str(self.top / "desk.sock"), theirs.fileno(), theirs.fileno())
                with contextlib.suppress(OSError):
                    theirs.shutdown(socket.SHUT_RDWR)  # as when the program ends
        t = threading.Thread(target=run, daemon=True)
        t.start()
        return ours, t

    def desk(self):
        conn = self.enterContext(self.listener.accept()[0])
        conn.settimeout(10)
        return conn

    def read(self, conn, size=None):
        got = bytearray()
        while (size is None or len(got) < size) and (piece := conn.recv(2 ** 20)):
            got += piece
        return bytes(got)

    def refused(self, conn, says):
        doc = json.loads(self.read(conn))
        self.assertIn(says, doc["refused"][0])

    # @spec MACHINES-023, MACHINES-025
    def test_passes_all_on(self):
        ours, t = self.open()
        bundle, answer = os.urandom(3 * 2 ** 20), os.urandom(3 * 2 ** 20)
        sent = threading.Thread(target=ours.sendall, args=(b'{"verb": "x", "machine": "main", "text": "\\ud800\xc3\xa4"}\n' + bundle,))
        sent.start()
        conn = self.desk()
        doc, rest = wire.read_line(conn, 10)
        self.assertEqual({**doc, "text": 0}, {"verb": "x", "machine": KEYS[0], "text": 0})
        self.assertEqual(rest + self.read(conn, len(bundle) - len(rest)), bundle)
        sent.join()
        threading.Thread(target=lambda: (conn.sendall(answer), conn.close())).start()
        self.assertEqual(self.read(ours), answer)
        t.join(5)
        self.assertFalse(t.is_alive())

    # @spec MACHINES-025
    def test_ends_with_either_side(self):
        ours, t = self.open()
        ours.sendall(b'{"verb": "wait"}\n')
        conn = self.desk()
        wire.read_line(conn, 10)
        ours.close()  # as when the other machine is switched off
        self.assertEqual(self.read(conn), b"")
        t.join(5)
        self.assertFalse(t.is_alive())
        ours, t = self.open()
        ours.sendall(b'{"verb": "hand-in"}\n')
        conn = self.desk()
        wire.read_line(conn, 10)
        conn.sendall(b"no\n")
        conn.close()  # it does not read what follows
        with contextlib.suppress(OSError):
            for _ in range(100):
                ours.sendall(bytes(2 ** 20))
        self.assertEqual(self.read(ours, 3), b"no\n")

    # @spec MACHINES-024
    def test_a_line_that_is_none(self):
        def send(conn, data):
            with contextlib.suppress(OSError):
                conn.sendall(data)
        with mock.patch.object(machines, "FIRST_LINE", 0.3):
            for sent, says in ((b"", "took too long"), (b'{"verb": ', "took too long"), (b"[]\n", "not a JSON object"), (b"GET / HTTP/1.1\n", "not JSON"), (b" " * (wire.MAX_LINE + 2), "too long")):
                ours, _ = self.open()
                threading.Thread(target=send, args=(ours, sent), daemon=True).start()
                self.refused(ours, says)
        self.listener.settimeout(0.1)
        with self.assertRaises(TimeoutError):
            self.listener.accept()

    # @spec MACHINES-026
    def test_twelve(self):
        doors = [self.open() for _ in range(desk.DOORS)]
        for ours, _ in doors:
            ours.sendall(b'{"verb": "wait"}\n')
        conns = [self.desk() for _ in doors]
        self.refused(self.open()[0], f"{desk.DOORS} requests of this machine are open")
        other, _ = self.open(KEYS[1])
        other.sendall(b'{"verb": "wait"}\n')
        self.assertEqual(wire.read_line(self.desk(), 10)[0]["machine"], KEYS[1])
        conns[3].close()
        doors[3][1].join(5)
        again, _ = self.open()
        again.sendall(b'{"verb": "wait"}\n')
        self.assertEqual(wire.read_line(self.desk(), 10)[0]["verb"], "wait")

    # @spec MACHINES-027
    def test_no_desk(self):
        ours, _ = self.open(path=str(self.top / "nobody.sock"))
        ours.sendall(b"{}\n")
        self.refused(ours, "the desk cannot be reached on the main machine")


SSH = r"""#!{python}
import json, os, pathlib, signal, socket, sys
top, args = pathlib.Path({top!r}), sys.argv[1:]
with open(top / "calls", "a") as f:
    f.write(json.dumps([args, os.getcwd(), dict(os.environ)]) + "\n")
said = (top / "says").read_text()
if "-O" in args:
    try:
        s = socket.socket(socket.AF_UNIX); s.connect("ssh"); s.sendall(b"exit")
    except OSError:
        sys.exit(255)
elif "-M" in args:
    if said:
        sys.exit(said)
    listener = socket.socket(socket.AF_UNIX); listener.bind("ssh"); listener.listen(9)
    (top / "master").write_text(str(os.getpid()))
    while True:
        conn = listener.accept()[0]
        if conn.recv(9) == b"exit":
            os.unlink("ssh")
            sys.exit()
else:
    sys.path.insert(0, {repo!r})
    from lid_homelab import machines
    machines.door({key!r}, top / "main", str(top / "desk.sock"))
"""


class Connected(Asked):
    """The other end, with a program in ssh's place that opens the door itself."""

    def setUp(self):
        super().setUp()
        (self.top / "main").mkdir()
        self.work = self.top / ("a-long-name-" * 9)  # longer than the path of a socket can be
        self.work.mkdir()
        self.says("")
        ssh = self.top / "ssh"
        ssh.write_text(SSH.format(python=sys.executable, top=str(self.top), repo=str(Path(__file__).resolve().parent.parent), key=KEYS[0]))
        ssh.chmod(0o755)
        home = self.top / "home"
        (home / ".ssh").mkdir(parents=True)
        (home / ".ssh/lid-homelab.pub").write_text(f"{KEYS[0]} lidagent@workshop\n")
        cfg = config.parse(FAR.encode())
        cfg.values["paths.work"] = str(self.work)
        self.cfg, self.main = cfg, machines.Main(cfg, home=home, ssh=str(ssh))
        self.stop, self.log = threading.Event(), []

    def says(self, text):
        (self.top / "says").write_text(text)

    def calls(self):
        return [json.loads(line) for line in (self.top / "calls").read_text().splitlines()] if (self.top / "calls").exists() else []

    def keep(self):
        t = threading.Thread(target=self.main.keep, args=(self.stop, self.log.append), daemon=True)
        t.start()
        self.addCleanup(t.join, 10)
        self.addCleanup(self.stop.set)
        return t

    # @spec MACHINES-040, MACHINES-042
    def test_what_is_asked_goes_through(self):
        self.keep()
        self.until(self.main.connected)
        with mock.patch.object(desk, "WAIT_NEXT", 0):
            self.assertEqual(wire.ask("next", path=self.main, form=FORM, sessions=[{"epic": "photos", "walk": "a", "still": 0}]), {"jobs": [{"do": "end", "epic": "photos", "walk": "a"}]})
        self.assertEqual(self.ask("machines")["machines"]["workshop"]["heard"], 0)
        with self.assertRaisesRegex(Refusal, "may not ask that"):
            wire.ask("show", path=self.main, epic=None)
        for args, folder, environ in self.calls():
            self.assertEqual((folder, set(environ) - {"LC_CTYPE"}), (str(self.work / ".main"), {"PATH", "HOME", "LC_ALL"}))
            pairs = set(zip(args, args[1:]))
            self.assertLessEqual({("-F", "none"), ("-S", "ssh"), ("-p", "22"), ("-l", "lidagent"), ("-o", f"IdentityFile={self.main.key}"), ("-o", "IdentitiesOnly=yes"), ("-o", "IdentityAgent=none"), ("-o", "BatchMode=yes"),
                                  ("-o", "StrictHostKeyChecking=yes"), ("-o", f"KnownHostsCommand=/usr/bin/echo main {self.cfg['main.host_key']}")}, pairs)
            self.assertIn(self.cfg.main, args)
            if "-O" not in args and "-M" not in args:
                self.assertIn(("-o", "ProxyCommand=/bin/false"), pairs)  # it cannot connect by itself
        self.assertEqual([len([1 for args, *_ in self.calls() if mark in args]) for mark in ("-M", "ProxyCommand=/bin/false")], [1, 2])

    # @spec MACHINES-043, MACHINES-044
    def test_while_it_cannot_be_reached(self):
        with self.assertRaisesRegex(wire.Away, "has no connection to the main one"):
            wire.ask("next", path=self.main, form=FORM, sessions=[])
        waits, said = [], ["ssh: connect to host 192.0.2.10 port 22: No route to host"] * 7 + ["lidagent@192.0.2.10: Permission denied (publickey)."] * 2 + ["Host key verification failed."]
        self.says(said[0])

        def wait(seconds):
            if seconds > 1:
                waits.append(seconds)
                self.assertIn({0: "No route to host", 1: "sudo lid-homelab machine add workshop 'ssh-ed25519 ", 2: "another ssh host key"}[(len(waits) > 7) + (len(waits) > 9)], self.main.why())
                if len(waits) == len(said):
                    self.stop.set()
                else:
                    self.says(said[len(waits)])
            else:
                time.sleep(0.01)
            return self.stop.is_set()
        with mock.patch.object(self.stop, "wait", wait):
            self.main.keep(self.stop, self.log.append)
        self.assertEqual(waits, [2, 4, 8, 16, 30, 30, 30, 60, 60, 30])
        self.assertEqual(len(self.log), 3, self.log)
        with self.assertRaisesRegex(wire.Away, "does not run"):
            wire.ask("next", path=self.main, form=FORM, sessions=[])

    # @spec MACHINES-044
    def test_back_at_once(self):
        with mock.patch.multiple(machines, SOON=0.05, LATER=0.1):
            self.says("ssh: No route to host")
            self.keep()
            self.until(lambda: self.log)
            self.says("")
            self.until(self.main.connected)
            self.until(lambda: self.log[1:] == ["connected to the main machine"])
            self.assertFalse((self.work / ".main/why").exists())
            first = int((self.top / "master").read_text())
            os.kill(first, 9)
            self.until(lambda: int((self.top / "master").read_text()) != first and self.main.connected())

    # @spec MACHINES-048
    def test_what_goes_wrong_on_this_side(self):
        """A session that takes the folder away, or puts something in its place, does not end the hands' connection for good."""
        folder = self.work / ".main"
        with mock.patch.multiple(machines, SOON=0.05, LATER=0.1):
            folder.write_text("in the way")
            t = self.keep()
            self.until(lambda: self.log)
            self.assertIn("this machine cannot keep a connection to the main one: ", self.log[0])
            folder.unlink()
            self.until(lambda: self.log[1:] == ["connected to the main machine"])
            shutil.rmtree(folder)
            self.until(lambda: len(self.log) > 2 and self.main.connected())
            self.assertIn("cannot be used any more", self.log[2])
            self.assertTrue(t.is_alive())

    # @spec MACHINES-045
    def test_ends_with_the_hands(self):
        (self.work / ".main").mkdir()
        left = self.main.begin(self.main.command("-N", "-M", self.main.address))
        self.addCleanup(left.kill)
        self.until(self.main.connected)
        t = self.keep()
        self.assertEqual(left.wait(10), 0)
        self.until(lambda: int((self.top / "master").read_text()) != left.pid and self.main.connected())
        new = int((self.top / "master").read_text())
        self.stop.set()
        t.join(10)
        with self.assertRaises(ProcessLookupError):
            os.kill(new, 0)
        self.assertFalse(self.main.connected())

    # @spec MACHINES-045
    def test_the_service(self):
        """What systemd starts keeps the connection, and takes it along when it is told to stop."""
        script = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom lid_homelab import config, hands, machines, trial\n"
                  "cfg = config.parse(open(sys.argv[2], 'rb').read()); cfg.values['paths.work'] = sys.argv[3]\n"
                  "trial.Trials.serve = lambda this: None\nmain = machines.Main\nmachines.Main = lambda cfg: main(cfg, home=sys.argv[4], ssh=sys.argv[5])\nhands.main(cfg)\n")
        (self.top / "far.toml").write_text(FAR)
        p = subprocess.Popen([sys.executable, "-c", script, str(Path(__file__).resolve().parent.parent), str(self.top / "far.toml"), str(self.work), str(self.top / "home"), str(self.top / "ssh")], stderr=subprocess.PIPE)
        self.addCleanup(p.kill)
        self.until(self.main.connected)
        self.until(lambda: self.ask("machines")["machines"]["workshop"]["heard"] is not None)
        p.terminate()
        p.communicate(timeout=15)
        with self.assertRaises(ProcessLookupError):
            os.kill(int((self.top / "master").read_text()), 0)

    # @spec MACHINES-047
    def test_cut_off_while_handing_in(self):
        self.keep()
        self.until(self.main.connected)
        folder = self.work / "photos/b"
        folder.mkdir(parents=True)
        for args in (("init", "-q", "-b", "walk/b"), ("-c", "user.name=x", "-c", "user.email=x@localhost", "commit", "-q", "--allow-empty", "-m", "1"), ("-c", "user.name=x", "-c", "user.email=x@localhost", "commit", "-q", "--allow-empty", "-m", "2")):
            subprocess.run(["git", *args], cwd=folder, check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD^"], cwd=folder, capture_output=True, text=True).stdout.strip()
        (self.work / "photos/b.json").write_text(json.dumps({"base": base}))
        session = hands.Session(self.work, self.main, folder)
        asked = session.ask

        def ask(verb, **more):
            if verb == "card":
                return {"landing": False}
            return asked(verb, **more)
        with mock.patch.object(session, "ask", ask), mock.patch.object(self.desk, "serve", lambda conn, uid, counted: None), self.assertRaisesRegex(hands.Trouble, "The work may have arrived. Run lid-homelab walk wait"):
            session.hand_in()


class Commands(unittest.TestCase):
    """What the owner runs on the main machine. `tests/system` runs those that change something."""

    def setUp(self):
        self.top = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.key = self.top / "host.pub"
        self.key.write_text(f"{KEYS[2]} root@box\n")

    def invite(self, name="workshop", address=None, port=None, ssh="", agent="lidagent"):
        return machines.invite(config.parse(f'{MINIMAL}[agent]\naccount = "{agent}"\n'.encode()), name, address, port, environ={"SSH_CONNECTION": ssh} if ssh else {}, host_key=self.key)

    # @spec MACHINES-001, MACHINES-002
    def test_invite(self):
        plain = f"sudo ./install.sh --main 192.0.2.10 --host-key '{KEYS[2]}' --as workshop"
        came = "198.51.100.7 50000 192.0.2.10 22"
        self.assertIn(f"  {plain}\n", self.invite(ssh=came))
        self.assertNotIn("--port", self.invite(ssh=came))
        self.assertIn(f"  {plain} --port 2222\n", self.invite(ssh="198.51.100.7 50000 192.0.2.10 2222"))
        self.assertIn(f"  {plain} --port 2200 --account agents\n", self.invite(ssh="198.51.100.7 50000 192.0.2.77 2222", address="192.0.2.10", port=2200, agent="agents"))
        self.assertIn(f"  {plain}\nIt takes this machine's ssh port to be 22", self.invite(address="192.0.2.10"))
        with self.assertRaisesRegex(NotDone, "--address"):
            self.invite()

    # @spec MACHINES-003
    def test_names_and_keys_that_do_not_do(self):
        for name in ("main", "Workshop", "a b", ""):
            with self.assertRaisesRegex(NotDone, "a machine's name"):
                self.invite(name, address="192.0.2.10")
            with self.assertRaisesRegex(NotDone, "a machine's name"):
                machines.add(name, KEYS[0])
        for key in ("", "ssh-rsa AAAA", KEYS[0][:-1], KEYS[0] + "A", "x " + KEYS[0]):
            with self.assertRaisesRegex(NotDone, "not the key"):
                machines.add("workshop", key)
        self.key.write_text("ssh-rsa AAAA root@box\n")
        with self.assertRaisesRegex(NotDone, "no Ed25519 host key"):
            self.invite(address="192.0.2.10")

    # @spec MACHINES-004, MACHINES-005, MACHINES-006
    def test_the_config_file(self):
        """One more and one less, whatever else is in the file."""
        for text in (MINIMAL, MINIMAL.rstrip("\n"), MINIMAL + "# the end", MINIMAL + '\n[repos.shop]\npath = "/srv/shop"  # mine\n'):
            one = machines.with_machine(text, "workshop", KEYS[0])
            self.assertTrue(one.startswith(text))
            two = machines.with_machine(one, "attic", KEYS[1])
            self.assertEqual(config.parse(two.encode()).machines, HERE)
            self.assertEqual(machines.without_machine(two, "attic"), one)
            self.assertEqual(config.parse(machines.without_machine(two, "workshop").encode()).machines, {"attic": KEYS[1]})
            self.assertEqual(machines.without_machine(one, "workshop").rstrip("\n"), text.rstrip("\n"))
        by_hand = f'{MINIMAL}\n# the one in the shed\n[ machines."workshop" ] # old\n# its key\nkey = "{KEYS[0]}"\n\n# what follows is about the shop\n[repos.shop]\npath = "/srv/shop"\n'
        self.assertEqual(machines.without_machine(by_hand, "workshop"), f'{MINIMAL}\n# the one in the shed\n\n# what follows is about the shop\n[repos.shop]\npath = "/srv/shop"\n')
        inline = f'machines = {{ workshop = {{ key = "{KEYS[0]}" }} }}\n' + MINIMAL
        for change in (lambda: machines.without_machine(inline, "workshop"), lambda: machines.with_machine(inline, "attic", KEYS[1]),
                       lambda: machines.without_machine(f'{MINIMAL}[machines]\nworkshop.key = "{KEYS[0]}"\n', "workshop"),
                       lambda: machines.with_machine(MINIMAL + 'x = """\n', "attic", KEYS[1])):
            with self.assertRaisesRegex(NotDone, "cannot change safely"):
                change()

    @contextlib.contextmanager
    def changing(self, text, fails=(), kind=Failed, always=False):
        """Yields (what is done, in its order, and what holds then), with stand-ins for all that changes the machine. Each of `fails` breaks the first time, or always."""
        did, on = [], {"file": text, "in": config.parse(text.encode()).machines}

        class Fake(machines.Changing):
            def __init__(self):
                self.was, self.cfg = on["file"], config.parse(on["file"].encode())

            def step(self, name, change=lambda: None):
                did.append(name)
                if name in fails and (always or did.count(name) == 1):
                    raise kind(f"{name} broke")
                change()

            def write(self, text):
                self.step("write", lambda: on.update(file=text))

            def let_in(self, those):
                on["in"] = {name: key for name, key in on["in"].items() if key in those.values()}  # as sshd.let_in does, whatever follows
                self.step("let_in", lambda: on.update({"in": those}))

            def restart(self):
                self.step("restart")

        with mock.patch.multiple(machines, Changing=Fake, only_one=contextlib.nullcontext, loaded=lambda: None), \
                mock.patch.object(sshd, "lets_in", lambda key: key in on["in"].values()), mock.patch("builtins.print"):
            yield did, on

    # @spec MACHINES-007
    def test_adding_that_fails(self):
        old = machines.with_machine(MINIMAL, "workshop", KEYS[0])
        for fails in ("write", "let_in", "restart"):
            with self.subTest(fails), self.changing(old, [fails]) as (did, on):
                with self.assertRaisesRegex(Failed, f"{fails} broke") as e:
                    machines.add("attic", KEYS[1])
                self.assertIn("Everything is as it was before", e.exception.args[1])
                self.assertEqual(on, {"file": old, "in": {"workshop": KEYS[0]}})
                self.assertEqual(did[-3:], ["write", "let_in", "restart"])
        with self.changing(old, ["let_in"], always=True) as (did, on), self.assertRaises(Failed) as e:  # what is wrong was so before
            machines.add("workshop", KEYS[0])
        self.assertEqual(e.exception.args, ("let_in broke", "Everything is as it was before."))

    # @spec MACHINES-011, MACHINES-013
    def test_a_key_that_goes_stays_out(self):
        """Wherever `remove` is stopped, the key is out before the config is written. Whatever fails, the rest is done and the key is not put back."""
        old = machines.with_machine(machines.with_machine(MINIMAL, "workshop", KEYS[0]), "attic", KEYS[1])
        for fails in ([], ["let_in"], ["write"], ["restart"], ["let_in", "write", "restart"]):
            with self.subTest(fails), self.changing(old, fails) as (did, on):
                with self.assertRaises(Failed) if fails else contextlib.nullcontext() as e:
                    machines.remove("workshop")
                self.assertEqual((did, on["in"]), (["let_in", "write", "restart"], {"attic": KEYS[1]}))
                self.assertEqual(config.parse(on["file"].encode()).machines, HERE if "write" in fails else {"attic": KEYS[1]})
                if fails:
                    self.assertEqual(e.exception.args, (*(f"{name} broke" for name in fails), "workshop is not let in. Run this again once that is mended"))
        with self.changing(old, ["let_in", "write"], OSError) as (did, on), self.assertRaisesRegex(Failed, "let_in broke"):
            machines.remove("workshop")
        self.assertEqual(did, ["let_in", "write", "restart"])

    # @spec MACHINES-003, MACHINES-010
    def test_a_name_or_a_key_that_is_there(self):
        old = machines.with_machine(MINIMAL, "workshop", KEYS[0])
        with self.changing(old) as (did, on):
            for name, key, says in (("workshop", KEYS[1], "workshop is there with another key"), ("attic", KEYS[0], "this is the key of workshop")):
                with self.assertRaisesRegex(NotDone, says):
                    machines.add(name, key)
            self.assertEqual((did, on["file"]), ([], old))
            machines.add("workshop", KEYS[0])
            self.assertEqual((did, on), (["write", "let_in", "restart"], {"file": old, "in": {"workshop": KEYS[0]}}))

    # @spec MACHINES-004
    def test_line_ends_stay(self):
        text = (MINIMAL + "# mine\n").replace("\n", "\r\n")
        (self.top / "config.toml").write_bytes(text.encode())
        with mock.patch.object(config, "SYSTEM_PATH", str(self.top / "config.toml")):
            self.assertEqual(machines.Changing.text(), text)
        self.assertEqual(machines.without_machine(machines.with_machine(text, "workshop", KEYS[0]), "workshop").rstrip("\n"), text.rstrip("\n"))

    # @spec MACHINES-012
    def test_who_can_hold_the_lock(self):
        lock = self.top / "lock"
        lock.touch(0o644)
        with mock.patch.object(system, "LOCK", str(lock)):
            with system.only_one():
                self.assertEqual(lock.stat().st_mode & 0o777, 0o600)
                with self.assertRaisesRegex(NotDone, "another command"), system.only_one():
                    pass
            lock.unlink()
            with system.only_one():
                self.assertEqual(lock.stat().st_mode & 0o777, 0o600)

    # @spec MACHINES-008
    def test_list(self):
        told = {"main": {"heard": 3, "older": False}, "workshop": {"heard": None, "older": False}, "attic": {"heard": 400, "older": True}, "shed": {"heard": 1, "older": False}}
        with mock.patch.object(wire, "ask", return_value={"machines": told}):
            self.assertEqual(machines.listed().splitlines(), ["main      heard from 3 seconds ago", "workshop  not heard from since the desk was started",
                                                              "attic     heard from 6 minutes ago; it has another version of lid-homelab, so run install.sh there from the version that is here",
                                                              "shed      heard from 1 second ago"])

    # @spec MACHINES-009
    def test_on_another_machine(self):
        far = config.parse(FAR.encode())
        for line in ("post x", "draft x", "revise x --of 1", "why x", "page", "trust", "interview", "put-back x", "desk", "reader", "root", "machine list", "machine invite x", "machine add x y", "machine remove x", "door x"):
            err = io.StringIO()
            with mock.patch.object(cli.config, "load", return_value=far), contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(line.split()), 1, line)
            self.assertIn(f"this is for the main machine, at {far.main}", err.getvalue(), line)
        for line, to in (("hands", "hands.main"), ("attach a b", "hands.attach"), ("amend a b c", "hands.amend")):
            with mock.patch.object(cli.config, "load", return_value=far), mock.patch(f"lid_homelab.{to}", return_value=None) as done:
                self.assertEqual(cli.main(line.split()), 0)
            done.assert_called_once()


WANTED = {"AuthorizedKeysFile": "/etc/lid-homelab/machines.keys", "AuthenticationMethods": "publickey", "PubkeyAuthentication": "yes", "PubkeyAcceptedAlgorithms": "ssh-ed25519",
          "AuthorizedKeysCommand": "none", "AuthorizedPrincipalsFile": "none", "AuthorizedPrincipalsCommand": "none", "TrustedUserCAKeys": "none", "ForceCommand": "none",
          "ChrootDirectory": "none", "DisableForwarding": "yes", "PermitTTY": "no", "PermitTunnel": "no", "PermitUserRC": "no", "SetEnv": "SHLVL=1", "MaxSessions": "30",
          "ClientAliveInterval": "15", "ClientAliveCountMax": "4"}  # written out here, so that none can go from the code unnoticed


class Ways(unittest.TestCase):
    """What sshd is told, and what is wrong with what it makes of it. `tests/system` asks a real one."""

    def shown(self, *more, **other):
        holds = {**{key.lower(): value for key, value in WANTED.items()}, "usepam": "yes", **other}
        return "\n".join([*(f"{key} {value}" for key, value in holds.items() if value is not None), "acceptenv LANG", "acceptenv LC_*", *more])

    # @spec MACHINES-020, MACHINES-021
    def test_what_the_files_say(self):
        texts = sshd.texts("lidagent", HERE)
        self.assertEqual([line for line in texts[sshd.KEYS].splitlines() if not line.startswith("#")],
                         [f"restrict,command=\"/usr/local/bin/lid-homelab door '{key}'\" {key} {name}" for name, key in HERE.items()])
        conf = texts[sshd.CONF].splitlines()
        self.assertEqual((conf[1], conf[-1]), ("Match User lidagent", "Match all"))
        self.assertEqual(conf[2:-1], [*(f"    {key} {value}" for key, value in WANTED.items()), "    AcceptEnv TZ"])
        self.assertEqual(sshd.texts("lidagent", {}), {sshd.KEYS: None, sshd.CONF: None})

    # @spec MACHINES-022
    def test_what_sshd_makes_of_them(self):
        judged = lambda *more, **other: sshd.judged(self.shown(*more, **other), "lidagent", ["lidagent"])  # noqa: E731
        self.assertEqual(judged(), [])
        self.assertEqual(judged("allowusers alex", "allowusers lid*", "denyusers mallory", "denyusers *@198.51.100.*", "allowgroups wheel", "allowgroups lidagent", "denygroups guests"), [])
        self.assertEqual(judged("allowusers alex lidagent@192.0.2.0/24"), [])
        for more, other, says in (
                (("allowusers alex",), {}, "AllowUsers leaves out lidagent"), (("denyusers lid?gent",), {}, "DenyUsers shuts out"), (("allowgroups wheel",), {}, "AllowGroups leaves out"),
                (("denygroups lid*",), {}, "DenyGroups shuts out"), ((), {"usepam": "no"}, "UsePAM"),
                (("acceptenv *",), {}, "AcceptEnv"), (("acceptenv BASH_*",), {}, "AcceptEnv"), (("refuseconnection yes",), {}, "RefuseConnection")):
            got = judged(*more, **other)
            self.assertEqual(len(got), 1)
            self.assertIn(says, got[0])
        for key in WANTED:
            for value in ("else", None):
                got = judged(**{key.lower(): value})
                self.assertEqual(len(got), 1, key)
                self.assertIn(f"sshd takes {key} for lidagent to be {value or 'unset'}", got[0])

    # @spec MACHINES-049
    def test_a_match_that_holds_for_some_places(self):
        """In sshd's order, and with all that it includes: any such Match before the package's file, and one that takes more of the environment after it."""
        top = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (top / "d").mkdir()
        ours = top / "d/00-lid-homelab.conf"
        ours.write_text("Match User lidagent\n    AcceptEnv TZ\nMatch all\n")
        before, after, more = top / "d/00-home.conf", top / "d/50-late.conf", top / "more"
        more.write_text("Match Address 192.0.2.1\nAcceptEnv BASH_ENV\n")

        def said(first="", last="", main="Include {top}/d/*.conf\n"):
            before.write_text(first)
            after.write_text(last)
            (top / "main").write_text(main.format(top=top))
            with mock.patch.multiple(sshd, CONF=str(ours), MAIN=str(top / "main")):
                return sshd.from_some_places("lidagent")
        # Before it
        for text in ("", "Match User alex\nPermitTTY no\n", "# Match Address 192.0.2.1\n", "Match Group address-book\n", "Match all\n", "Match User backup # Address\n", "Match User backup Address 192.0.2.1\n",
                     "Match Address 192.0.2.1 User *,!lid*\n", f"Match User backup\nInclude {more}\n", "PermitTTY no Match Address\n", "Match user=lidagent version x\n"):
            self.assertEqual(said(text), [], text)
        for text in ("Match Address 192.0.2.0/24", "match user lidagent localport 2222", 'Match "LocalAddress" 192.0.2.1', "Match 'Address' 192.0.2.1", "Match Host=attic", "  Match User=lidagent RDomain=x", "Match=Address 192.0.2.1",
                     "Match User = lid* Host x", "Match User alex,lidagent Host x", "Match\tSomethingNew x", '"Match" Address 192.0.2.1 # home', "Match Group x\nMatch User *\nMatch Host y"):
            got = said(text + "\n")
            self.assertEqual(len(got), 1, text)
            self.assertIn(f"{before} has a Match on where", got[0])
        for text in ("Include {top}/none {top}/mor*", "Include={top}/more", "include = '{top}/more'", 'Include "{top}/more" # home', "Match User lidagent\nInclude {top}/more", "Include {top}/mor[ef]"):
            self.assertIn(f"{more} has a Match on where", said(text.format(top=top) + "\n")[0], text)
        with mock.patch.object(sshd, "ETC", str(top)):  # from where sshd takes a path that is not whole
            self.assertIn(f"{more} has a Match on where", said("Include more\n")[0])
        self.assertIn(f"{top}/main has a Match on where", said(main="Match LocalPort 22\nInclude {top}/d/*.conf\n")[0])
        # After it, and wherever the file with it is included
        for main in ("Include {top}/d/*.conf\nMatch Host x\nPermitTTY yes\n", "Include={top}/d/*.conf\nMatch Host x\nPermitTTY yes\n"):
            self.assertEqual(said(main=main), [], main)
        for text in ("Match Address 192.0.2.0/24\nPermitTTY yes\nAcceptEnv LC_* TERM\n", "Match Address 192.0.2.0/24 User alex\nAcceptEnv *\n", "Match Address 192.0.2.0/24\nMatch all\nAcceptEnv *\n",
                     "Match User lidagent\nAcceptEnv *\n"):  # what the last says sshd shows by itself
            self.assertEqual(said(last=text), [], text)
        for text in ("Match Address 192.0.2.0/24\nAcceptEnv EDITOR BASH_ENV\n", "Match LocalPort 22\nPermitTTY yes\nacceptenv=LANG *\n", "Match User lid*\nMatch Host x User lidagent\n  AcceptEnv 'LD_*' # home\n",
                     "Match Host x\nAcceptEnv TERMINFO\n"):
            got = said(last=text)
            self.assertEqual(len(got), 1, text)
            self.assertIn(f"{after} has AcceptEnv ", got[0])
        self.assertIn("AcceptEnv EDITOR BASH_ENV in a Match", said(last="Match Host x\nAcceptEnv EDITOR LANG BASH_ENV\n")[0])
        self.assertIn(f"{more} has AcceptEnv BASH_ENV", said(main="Include {top}/d/*.conf {top}/more\n")[0])
        self.assertIn(f"{more} has AcceptEnv BASH_ENV", said(last=f"Match User lidagent\nInclude {more}\n")[0])
        self.assertEqual(said(last=f"Match User alex\nInclude {more}\n"), [])
        more.write_text(f"Include {more}\n")  # sshd refuses it; it ends here as well
        self.assertEqual(said(last=f"Include {more}\n"), [])

    # @spec MACHINES-049
    def test_words_as_sshd_tells_them_apart(self):
        for text, words in (("a  b\tc\r", ["a", "b", "c"]), ("a#b #c d", ["a#b"]), ("#a", []), ("'a b' \"c 'd'\"e", ["a b", "c 'd'e"]), (r"a\ b \"c\" \x '\''", ["a b", '"c"', r"\x", "'"]), ("'' x", ["", "x"]), ("'#a'", ["#a"])):
            self.assertEqual(sshd.words_of(text), words, text)
        for words, asks in ((["User", "a", "Host=b"], [("user", "a"), ("host", "b")]), (["User", "=", "a", "all"], [("user", "a"), ("all", "")]), (["User=", "a", "Host", "=b"], [("user", "a"), ("host", "b")]),
                            (["Invalid-User", "Address", "x"], [("invalid-user", ""), ("address", "x")]), (["User"], [("user", "")])):
            self.assertEqual(sshd.asked(words), asks, words)

    # @spec MACHINES-022, MACHINES-049
    def test_all_that_is_asked_before_it_is_done(self):
        """Whether sshd takes its files, what it shows then, and what it does not show."""
        def run(*command, **more):
            return subprocess.CompletedProcess(command, 0, stdout="lidagent\n" if command[0] == "id" else shown, stderr="")
        good = shown = self.shown()
        with mock.patch.object(sshd.shutil, "which", lambda *a, **k: "/usr/sbin/sshd"), mock.patch.object(sshd, "run", run), mock.patch.object(sshd, "mistake") as mistake, \
                mock.patch.object(sshd, "from_some_places") as places:
            mistake.return_value, places.return_value = 0, []
            self.assertEqual(sshd.wrong("lidagent"), [])
            places.return_value = ["from some places"]
            self.assertEqual(sshd.wrong("lidagent"), ["from some places"])
            places.assert_called_with("lidagent")
            shown = good.replace("usepam yes", "usepam no")
            self.assertIn("UsePAM", sshd.wrong("lidagent")[0])
            mistake.return_value = "line 3"
            self.assertIn("line 3", sshd.wrong("lidagent")[0])
        with mock.patch.object(sshd.shutil, "which", lambda *a, **k: None):
            self.assertIn("no ssh server", sshd.wrong("lidagent")[0])

    # @spec MACHINES-013, MACHINES-022
    def test_what_is_put_back(self):
        """A key that goes is out, and its connections are ended, before anything can fail; what else was there is put back."""
        top = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files, made, ended = (str(top / "keys"), str(top / "conf")), mock.Mock(paths={}), []
        with mock.patch.multiple(sshd, KEYS=files[0], CONF=files[1], FILES=files, BOOTED="/nowhere",
                                 end_connections=lambda agent: ended.append((top / "keys").read_text())), mock.patch.object(sshd, "wrong") as wrong:
            def add(path, kind):
                made.paths[path] = kind
            made.add, wrong.return_value = add, []
            sshd.let_in(made, "lidagent", HERE)
            both, conf = (top / "keys").read_text(), (top / "conf").read_text()
            self.assertEqual((ended, sshd.lets_in(KEYS[0]), sshd.lets_in(KEYS[1]), sshd.lets_in(KEYS[2]), sshd.lets_in(None)), ([], True, True, False, False))
            wrong.return_value = ["sshd has something new"]
            with self.assertRaisesRegex(NotDone, "something new"):
                sshd.let_in(made, "lidagent", {**HERE, "shed": KEYS[2]})
            self.assertEqual(((top / "keys").read_text(), (top / "conf").read_text(), ended), (both, conf, []))
            for those in ({"attic": KEYS[1], "shed": KEYS[2]}, {"attic": KEYS[1]}):
                with self.assertRaisesRegex(NotDone, "something new"):
                    sshd.let_in(made, "lidagent", those)
                self.assertEqual([sshd.lets_in(key) for key in KEYS[:3]], [False, True, False])
                self.assertEqual((top / "conf").read_text(), conf)
            self.assertEqual(ended, [(top / "keys").read_text()])
            sshd.let_in(made, "lidagent", {})
            self.assertEqual((os.listdir(top), made.paths), ([], {}))
            self.assertEqual(len(ended), 2)

    # @spec MACHINES-013, MACHINES-050
    def test_connections_that_stay(self):
        """What could not be ended the first time is tried again, though the key has gone by then, and is said each time. All the rest is done."""
        top = Path(self.enterContext(tempfile.TemporaryDirectory()))
        files, made, did = (str(top / "keys"), str(top / "conf")), mock.Mock(paths={}), []
        made.add = lambda path, kind: made.paths.update({path: kind})

        def end(agent):
            did.append("end")
            raise Failed("one could not be ended")
        with mock.patch.multiple(sshd, KEYS=files[0], CONF=files[1], FILES=files, end_connections=end, read_again=lambda: did.append("read"), wrong=lambda agent: []):
            sshd.let_in(made, "lidagent", HERE)
            sshd.let_in(made, "lidagent", HERE)  # as the installer, after one that was stopped before sshd had read its files
            self.assertEqual(did, ["read", "read"])
            did.clear()
            for those in ({"attic": KEYS[1]}, {"attic": KEYS[1]}, {}, {}):
                with self.assertRaisesRegex(Failed, "one could not be ended"):
                    sshd.let_in(made, "lidagent", those, again=True)
                self.assertEqual([sshd.lets_in(key) for key in KEYS[:2]], [False, bool(those)])
                self.assertEqual((top / "conf").exists(), bool(those))
            self.assertEqual(did, ["end", "read"] * 4)

    @contextlib.contextmanager
    def processes(self, **stays):
        """Yields a function that adds a process to a made-up /proc, and all that was sent to them. stays: which signal each does not mind."""
        top = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ("sshd", "sshd-session", "sleep"):
            (top / name).touch()
        (top / "other").mkdir()
        (top / "other/sshd").touch()
        sent, then, stat = [], {}, os.stat

        def owned(path, **more):
            return mock.Mock(st_uid=1001) if "other" in str(os.path.realpath(path)) else stat(path, **more)

        def add(pid, program="sshd-session", uid=1001, state="S (sleeping)", after=None):
            folder = top / "proc" / str(pid)
            folder.mkdir(parents=True)
            (folder / "status").write_text(f"Name:\tsshd\nState:\t{state}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
            (folder / "stat").write_text(f"{pid} (ssh) d) S {' '.join(['0'] * 18)} 77{pid} 0\n")
            (folder / "exe").symlink_to(top / program)
            then[pid] = after

        def kill(pid, how):
            sent.append((pid, how.name))
            if how.name not in stays.get(f"p{pid}", ()):
                shutil.rmtree(top / "proc" / str(pid), ignore_errors=True)
                if after := then.pop(pid, None):
                    after()
        (top / "proc").mkdir()
        with mock.patch.object(sshd, "PROC", top / "proc"), mock.patch.multiple(sshd.os, kill=kill, stat=owned), mock.patch.object(sshd.time, "sleep"), \
                mock.patch.object(sshd, "account", lambda name: mock.Mock(pw_uid=1001)):
            yield add, sent

    # @spec MACHINES-005
    def test_whose_connections_are_ended(self):
        with self.processes(p5=["SIGTERM"]) as (add, sent):
            add(1, uid=0)
            add(2, "sleep")
            add(3, "other/sshd")
            add(4, state="Z (zombie)")
            add(5)
            add(6, "sshd", after=lambda: add(7))  # one that sshd had let in just before the key went
            sshd.end_connections("lidagent")
            self.assertEqual((sorted(sent[:2]), sent[2:]), ([(5, "SIGTERM"), (6, "SIGTERM")], [(5, "SIGKILL"), (7, "SIGTERM")]))
            self.assertEqual(sshd.connections(1001), {})

    # @spec MACHINES-050
    def test_one_that_does_not_end_or_cannot_be_looked_at(self):
        with self.processes(p5=["SIGTERM", "SIGKILL"]) as (add, sent):
            add(5)
            with self.assertRaisesRegex(Failed, "could not be ended: 5"):
                sshd.end_connections("lidagent")
        with self.processes() as (add, sent):
            add(5)
            real, refused = os.readlink, [1]

            def readlink(path, **more):
                if refused[0]:
                    refused[0] -= 1
                    raise PermissionError(13, "no")
                return real(path, **more)
            with mock.patch.object(sshd.os, "readlink", readlink):
                self.assertEqual(sshd.connections(1001), {5: "775"})  # as of one that ends just now
                refused[0] = 9
                with self.assertRaisesRegex(Failed, "cannot be looked at"):
                    sshd.end_connections("lidagent")
            self.assertEqual(sent, [])

    # @spec MACHINES-014
    def test_an_sshd_with_a_mistake_is_not_told_to_read(self):
        for mistake in ("line 3: Bad configuration option: Nonsense", 0):
            did, err = [], io.StringIO()
            with mock.patch.object(sshd, "BOOTED", "/"), mock.patch.object(sshd, "mistake", lambda: mistake), contextlib.redirect_stderr(err), \
                    mock.patch.object(sshd, "run", lambda *command, **more: did.append(command[1]) or subprocess.CompletedProcess(command, 0)):
                sshd.read_again()
            self.assertEqual((did, "Nonsense" in err.getvalue()), (["is-active"], True) if mistake else (["is-active", "reload"], False))


if __name__ == "__main__":
    unittest.main()
