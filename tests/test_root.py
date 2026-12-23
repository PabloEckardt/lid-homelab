"""The root helper, with real scripts and real signatures, on folders of the test's own. Needs to be root in a namespace or a container."""
import contextlib
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from lid_homelab import approval, root, wire
from lid_homelab.record import Refused

ROOT = Path(__file__).resolve().parent.parent
PUT_BACK = """
import sys
sys.path.insert(0, sys.argv[1])
from lid_homelab import root
root.need_root = lambda what: None
root.put_back(sys.argv[-1], sys.argv[2])
"""


class Base(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.keys = Path(tmp.name)
        for name in ("key", "other"):
            subprocess.run([approval.KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", cls.keys / name], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.state, self.etc = self.top / "state", self.top / "etc"
        self.state.mkdir()
        self.etc.mkdir()
        (self.etc / "old").write_text("before\n")
        (self.etc / "old").chmod(0o640)
        self.put_back = self.top / "put_back.py"
        self.put_back.write_text(PUT_BACK)
        program = (sys.executable, "-I", str(self.put_back), str(ROOT), str(self.state))
        real = root.Run.script
        patch = mock.patch.object(root.Run, "script", lambda run, name, limit: real(run, name, limit, program))
        patch.start()
        self.addCleanup(patch.stop)
        self.count = 0
        self.helper = root.Helper(self.state, os.getuid())

    def package(self, do="", check="true", undo="", touches=("old", "new"), files=None, **more):
        return json.dumps({"format": 1, "epic": "films", "walk": "one", "commit": "a" * 40, "do": do, "check": check, "undo": undo,
                           "touches": [str(self.etc / t) for t in touches], "files": files or {}, **more}, sort_keys=True)

    def statement(self, package=None, key="key", at=None, **more):
        """(what is signed, its signature, the public key)"""
        self.count += 1
        doc = {"at": (at or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "epic": "films", "format": 1, "id": f"{self.count:032x}", "kind": "apply",
               "walks": {"one": {"package": hashlib.sha256((package or "").encode()).hexdigest()}}, **more}
        said = json.dumps(doc, sort_keys=True, separators=(",", ":"))
        r = subprocess.run([approval.KEYGEN, "-Y", "sign", "-n", approval.NAMESPACE, "-f", self.keys / key], input=said.encode(), capture_output=True, check=True)
        return said, r.stdout.hex(), (self.keys / f"{key}.pub").read_text()

    def begin(self, package=None, **more):
        self.helper.begin(*self.statement(package, **more), package or "")
        return f"{self.count:032x}"

    def ended(self, number, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            got = self.helper.state_of(number)
            if got["state"] in root.OVER and not self.helper.busy:
                return got
            time.sleep(0.02)
        self.fail(f"it did not end: {got} {self.output(number)}")

    def apply(self, *args, **more):
        number = self.begin(self.package(*args, **more))
        return number, self.ended(number)

    def output(self, number):
        return self.helper.output(number)["text"]

    def files(self):
        return {str(p.relative_to(self.etc)): os.readlink(p) if p.is_symlink() else p.read_text() if p.is_file() else None for p in sorted(self.etc.rglob("*"))}


class Applying(Base):
    # @spec APPLY-030, APPLY-032, APPLY-033, APPLY-039
    def test_a_change_that_works(self):
        do = f"cp services/new '{self.etc}/new'\n./services/program > '{self.etc}/old'\ncat\numask; env; pwd\nps -o tty= -p $$ 2>/dev/null || true\necho done"
        with mock.patch.dict(os.environ, {"SECRET": "of the helper's"}):
            number, got = self.apply(do, f"test -s '{self.etc}/new'", files={"services/new": {"text": "a\r\n\tb", "program": False}, "services/program": {"text": "#!/bin/sh\necho ran\n", "program": True}})
        self.assertEqual(got, {"state": "applied", "reason": None, "changed": []}, self.output(number))
        self.assertEqual(self.files(), {"new": "a\n\tb", "old": "ran\n"})
        self.assertEqual((self.etc / "new").read_bytes(), b"a\r\n\tb")
        said = self.output(number)
        self.assertIn("done\n", said)
        self.assertIn("0022\n", said)
        self.assertIn("HOME=/root\n", said)
        self.assertNotIn("SECRET", said)
        self.assertRegex(said, r"(?s)== do, .*== do ended with status 0 ==.*== check, .*== check ended with status 0 ==")

    # @spec APPLY-034, APPLY-035, APPLY-037
    def test_what_fails_is_taken_back(self):
        (self.etc / "folder/in").mkdir(parents=True)
        (self.etc / "folder/in/file").write_text("x")
        (self.etc / "folder/link").symlink_to("in/file")
        before, modes = self.files(), {p: os.lstat(p).st_mode for p in self.etc.rglob("*")}
        change = f"cd '{self.etc}'; echo after > old; chmod 600 old; echo x > new; rm -r folder; echo y > folder; "
        for do, check, why in ((change + "false; echo not reached", "true", "do ended with status 1"), (change, "exit 3", "check ended with status 3"),
                               (change + "false | true", "true", "do ended with status 1"), (change + 'echo "$nothing"', "true", "do ended with status 1")):
            number, got = self.apply(do, check, "echo undone", touches=("old", "new", "folder"))
            self.assertEqual((got["state"], got["reason"]), ("rolled-back", why), self.output(number))
            self.assertEqual(self.files(), before)
            self.assertEqual({p: os.lstat(p).st_mode for p in self.etc.rglob("*")}, modes)
            self.assertNotIn("not reached", self.output(number))
            self.assertIn("undone\n", self.output(number))
            self.assertFalse((self.state / number / "saved").exists())

    # @spec APPLY-035, APPLY-037
    def test_small_differences_count(self):
        number, got = self.apply(f"chmod 600 '{self.etc}/old'; false", touches=("old",))
        self.assertEqual((got["state"], os.stat(self.etc / "old").st_mode & 0o777), ("rolled-back", 0o640))
        real = root.copy

        def copy(one, other):  # one that does not copy what it should
            real(one, other)
            if ".lid-homelab-" in other:
                os.chmod(other, 0o777)
        with mock.patch.object(root, "copy", copy):
            number, got = self.apply(f"chmod 600 '{self.etc}/old'; false", touches=("old",))
        self.assertEqual(got["state"], "broken")
        self.assertIn("old is not as it was", got["reason"])

    # @spec APPLY-036
    def test_put_back_when_the_undo_wants_it(self):
        undo = f"cat '{self.etc}/old'; put-back; cat '{self.etc}/old'; test ! -e '{self.etc}/new'"
        number, got = self.apply(f"echo after > '{self.etc}/old'; touch '{self.etc}/new'; false", undo=undo)
        self.assertEqual(got["state"], "rolled-back", self.output(number))
        self.assertIn("after\nbefore\n", self.output(number))
        with self.assertRaisesRegex(Refused, "while it runs"), mock.patch.object(root, "need_root"):
            root.put_back(number, self.state)
        number, got = self.apply(f"put-back; echo x > '{self.etc}/old'")  # only an undo has it
        self.assertEqual((got["state"], self.files()["old"]), ("rolled-back", "before\n"))

    # @spec APPLY-037
    def test_an_undo_that_fails(self):
        number, got = self.apply(f"echo after > '{self.etc}/old'; false", undo="exit 7")
        self.assertEqual((got["state"], got["reason"]), ("broken", "do ended with status 1. Then it could not be taken back: undo ended with status 7"))
        self.assertEqual(self.files(), {"old": "before\n"})  # and still the files are back
        number, got = self.apply(f"rm -r '{self.state}'/*/saved; rm '{self.etc}/old'; false", touches=("old",))
        self.assertEqual(got["state"], "broken")
        self.assertIn("could not be put back", got["reason"])

    # @spec APPLY-034
    def test_a_script_that_does_not_end(self):
        pid = self.top / "pid"
        for do in (f"sleep 60 & echo $! > {pid}; trap '' TERM; sleep 60", f"(trap '' TERM; sleep 60) & echo $! > {pid}; sleep 60"):
            began = time.monotonic()
            with mock.patch.dict(root.LIMITS, do=0.3):
                number, got = self.apply(do)
            self.assertEqual((got["state"], got["reason"][:14]), ("rolled-back", "do took longer"))
            self.assertLess(time.monotonic() - began, 15)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid.read_text()), 0)

    # @spec APPLY-034
    def test_what_a_script_leaves_running(self):
        pid, began = self.top / "pid", time.monotonic()
        number, got = self.apply(f"sleep 60 & echo $! > {pid}")
        self.assertEqual(got["state"], "applied")
        self.assertLess(time.monotonic() - began, 5)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)

    # @spec APPLY-039
    def test_a_script_that_says_a_lot(self):
        number, got = self.apply("echo first; head -c 3000000 /dev/zero | tr '\\0' x; echo last")
        said = self.output(number)
        self.assertEqual(got["state"], "applied")
        self.assertLess(len(said), 2 * root.KEPT + 1000)
        for part in ("first\n", "last\n", "bytes left out here"):
            self.assertIn(part, said)

    # @spec APPLY-031
    def test_what_is_not_saved(self):
        os.mkfifo(self.etc / "pipe")
        (self.etc / "many").mkdir()
        for i in range(30):
            (self.etc / f"many/{i}").write_text("x" * 1000)
        for name, limits, why in (("pipe", {}, "a pipe"), ("many", {"MOST_FILES": 20}, "20 files"), ("many", {"MOST_BYTES": 20000}, "leave data out")):
            with mock.patch.multiple(root, **limits) if limits else contextlib.nullcontext():
                number, got = self.apply("touch " + str(self.etc / "ran"), touches=(name,))
            self.assertEqual(got["state"], "not-begun")
            self.assertIn(why, got["reason"])
        (self.etc / "mount").mkdir()
        if not os.getuid() and not subprocess.run(["mount", "-t", "tmpfs", "none", self.etc / "mount"], capture_output=True).returncode:
            self.addCleanup(subprocess.run, ["umount", self.etc / "mount"])
            number, got = self.apply("touch " + str(self.etc / "ran"), touches=("mount",))
            self.assertIn("mounted filesystem", got["reason"])
        self.assertFalse((self.etc / "ran").exists())


class Undoing(Base):
    def undo(self, of, changed=()):
        self.helper.begin(*self.statement(kind="undo", walks={"one": {"apply": of, "changed": list(changed)}}), "")
        return self.ended(f"{self.count:032x}")

    # @spec APPLY-040
    def test_the_owner_undoes_it(self):
        number, _ = self.apply(f"echo after > '{self.etc}/old'; echo x > '{self.etc}/new'", undo="echo bye")
        self.helper = root.Helper(self.state, os.getuid())  # a week later
        self.assertEqual(self.undo(number)["state"], "undone")
        self.assertEqual(self.files(), {"old": "before\n"})
        self.assertIn("bye\n", self.output(number))
        with self.assertRaisesRegex(Refused, "not applied"):
            self.undo(number)
        number, _ = self.apply()
        with self.assertRaisesRegex(Refused, "not applied"):  # signed for another walk
            self.helper.begin(*self.statement(epic="other", kind="undo", walks={"one": {"apply": number, "changed": []}}), "")

    # @spec APPLY-041
    def test_what_changed_since(self):
        number, _ = self.apply(f"echo after > '{self.etc}/old'")
        (self.etc / "old").write_text("the owner's own\n")
        self.assertEqual(self.helper.state_of(number)["changed"], [str(self.etc / "old")])
        with self.assertRaisesRegex(Refused, "look again"):
            self.undo(number)
        self.assertEqual(self.files()["old"], "the owner's own\n")
        self.assertEqual(self.undo(number, [str(self.etc / "old")])["state"], "undone")
        self.assertEqual(self.files()["old"], "before\n")

    # @spec APPLY-037
    def test_an_undo_that_fails(self):
        number, _ = self.apply(undo="exit 1")
        got = self.undo(number)
        self.assertEqual((got["state"], got["reason"]), ("broken", "It could not be taken back: undo ended with status 1"))

    # @spec APPLY-038
    def test_a_stop_at_any_moment(self):
        """The helper's process ends at each step in turn, and another one finds what it left."""
        do, undo = f"echo after > '{self.etc}/old'; echo x > '{self.etc}/new'", "echo undone"
        for step, state in (("saving", "not-begun"), ("doing", "rolled-back"), ("checking", "rolled-back"), ("undoing", "rolled-back")):
            package = self.package(do + ("; false" if step == "undoing" else ""), undo=undo)
            real = root.Run.now

            class Stopped(BaseException):
                pass

            def now(run, to, **more):
                real(run, to, **more)
                if to == step:
                    if to == "checking":
                        (self.etc / "old").write_text("half\n")
                    raise Stopped
            hook = mock.patch.object(threading, "excepthook", lambda *_: None)
            stop = mock.patch.object(root.Run, "save", side_effect=Stopped) if step == "saving" else mock.patch.object(root.Run, "now", now)
            with hook, stop:
                number = self.begin(package)
                end = time.monotonic() + 10
                while self.helper.busy and time.monotonic() < end:
                    time.sleep(0.02)
            self.assertEqual(self.helper.state_of(number)["state"], step)
            self.assertEqual(root.under_way(self.state), "films/one")
            self.helper = root.Helper(self.state, os.getuid())
            self.helper.busy = self.helper.runs()[-1]
            with self.assertRaisesRegex(Refused, "being carried out"):
                self.begin(self.package())
            self.helper.take_up()
            self.assertEqual(self.helper.state_of(number)["state"], state, step)
            self.assertEqual(self.files(), {"old": "before\n"}, step)
            self.assertIsNone(root.under_way(self.state))
        # and while the owner's own undo runs
        number, _ = self.apply(do, undo=undo)
        with mock.patch.object(root.Run, "take_back", side_effect=Stopped), mock.patch.object(threading, "excepthook", lambda *_: None):
            self.helper.begin(*self.statement(kind="undo", walks={"one": {"apply": number, "changed": []}}), "")
            time.sleep(0.3)
        self.helper = root.Helper(self.state, os.getuid())
        self.helper.take_up()
        self.assertEqual([self.helper.state_of(n)["state"] for n in (number, f"{self.count:032x}")], ["undone", "undone"])
        self.assertEqual(self.files(), {"old": "before\n"})


class Believing(Base):
    def refused(self, why, *args):
        with self.assertRaisesRegex(Refused, why):
            self.helper.begin(*args)
        self.assertEqual([p for p in os.listdir(self.state) if root.ID.fullmatch(p)], [])
        self.assertIsNone(self.helper.busy)

    # @spec APPLY-021, APPLY-022, APPLY-023, APPLY-025
    def test_what_it_refuses(self):
        good = self.package("touch " + str(self.etc / "ran"))
        said, signature, key = self.statement(good)
        self.refused("does not hold", said.replace("films", "filmz"), signature, key, good)
        self.refused("does not hold", said, "00" * 100, key, good)
        self.refused("right form", said, "zz", key, good)
        self.refused("not the one that was signed", said, signature, key, good + " ")
        self.refused("public key", said, signature, "ssh-rsa AAAA", good)
        for more, why in (({"kind": "approve"}, "not an apply"), ({"kind": "accept"}, "not an apply"), ({"kind": "accept", "walks": {"one": {"apply": "0" * 32, "changed": []}}}, "not an apply"), ({"format": 2}, "not an apply"), ({"walks": {}}, "not an apply"),
                          ({"walks": {"one": {"package": "x"}, "two": {"package": "x"}}}, "not an apply"), ({"id": "../../x"}, "not an apply"), ({"more": 1}, "not an apply"),
                          ({"epic": "other"}, "another walk"), ({"kind": "undo", "walks": {"one": {"apply": "0" * 32, "changed": []}}}, "not applied"),
                          ({"at": datetime.now(timezone.utc) - timedelta(minutes=11)}, "ten minutes"), ({"at": datetime.now(timezone.utc) + timedelta(minutes=11)}, "ten minutes")):
            self.refused(why, *self.statement(good, **more), good)
        for files, touches in (({"../out": {"text": "x", "program": False}}, ("old",)), ({}, ("../../x/../y",))):
            bad = self.package(files=files, touches=touches)
            self.refused("plain path", *self.statement(bad), bad)
        self.assertFalse((self.state / "approval.pub").exists())  # nothing that is refused leaves a key behind
        self.assertFalse((self.etc / "ran").exists())

    # @spec APPLY-022, APPLY-024, APPLY-025
    def test_once_and_one_at_a_time(self):
        package = self.package("sleep 0.5")
        first = self.statement(package)
        self.helper.begin(*first, package)
        with self.assertRaisesRegex(Refused, "films/one; wait"):
            self.begin(package)
        self.ended(f"{1:032x}")
        with self.assertRaisesRegex(Refused, "has been used"):
            self.helper.begin(*first, package)
        with self.assertRaisesRegex(Refused, "sudo lid-homelab trust"):
            self.begin(package, key="other")
        # @spec APPLY-026
        (self.top / "owner/key").mkdir(parents=True)
        (self.top / "owner/key/approval.pub").write_text((self.keys / "other.pub").read_text())
        with mock.patch.object(root, "need_root"):
            root.trust({"paths.state": str(self.top / "owner")}, self.state)
        self.ended(self.begin(package, key="other"))
        with self.assertRaisesRegex(Refused, "sudo lid-homelab trust"):
            self.begin(package)

    # @spec APPLY-020
    def test_who_may_ask(self):
        path = self.top / "root.sock"
        self.helper.listen(path)
        self.addCleanup(self.helper.listener.close)
        threading.Thread(target=self.helper.serve_all, daemon=True).start()
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        self.assertEqual(wire.ask("state", id="0" * 32, path=str(path)), {"state": None})
        for bad in ({"verb": "state"}, {"verb": "trust"}, {"verb": "state", "id": 1}, {"verb": ["state"]}):
            with socket.socket(socket.AF_UNIX) as s:
                s.connect(str(path))
                wire.send(s, bad)
                self.assertIn("refused", wire.read_line(s, 5)[0])
        self.helper.owner = os.getuid() + 1
        with self.assertRaises(wire.Broken):
            wire.ask("state", id="0" * 32, path=str(path))


class Process(Base):
    # @spec APPLY-038
    def test_the_real_program_is_killed(self):
        """A helper of its own process is killed in the middle of `do`, and the next one takes the change back."""
        code = ("import os, sys\nsys.path.insert(0, sys.argv[1])\nfrom lid_homelab import root\nimport pwd\nroot.need_root = lambda what: None\n"
                "root.main({'owner.account': pwd.getpwuid(os.getuid()).pw_name}, sys.argv[2], sys.argv[3])")
        path = str(self.top / "s")

        def start():
            p = subprocess.Popen([sys.executable, "-I", "-c", code, str(ROOT), str(self.state), path])
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
            for _ in range(100):
                with contextlib.suppress(wire.Broken):
                    wire.ask("state", id="0" * 32, path=path)
                    return p
                time.sleep(0.05)
            self.fail("it did not start")
        package = self.package(f"echo after > '{self.etc}/old'; echo now; sleep 5")
        p = start()
        said, signature, key = self.statement(package)
        wire.ask("begin", said=said, signature=signature, key=key, package=package, path=path)
        for _ in range(100):
            if (self.etc / "old").read_text() == "after\n":
                break
            time.sleep(0.05)
        p.send_signal(signal.SIGKILL)
        p.wait()
        self.assertEqual((self.etc / "old").read_text(), "after\n")
        start()
        for _ in range(200):
            got = wire.ask("state", id=f"{1:032x}", path=path)
            if got["state"] in root.OVER:
                break
            time.sleep(0.05)
        self.assertEqual((got["state"], (self.etc / "old").read_text()), ("rolled-back", "before\n"))
        self.assertIn("was stopped", got["reason"])
