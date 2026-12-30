"""The root helper, with real scripts and real signatures, on folders of the test's own. Needs to be root in a namespace or a container."""
import base64
import contextlib
import hashlib
import json
import os
import secrets
import signal
import socket
import struct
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
root.TRUSTED = {0, 65534}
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
        real = root.Run.script
        patch = mock.patch.object(root.Run, "script", lambda run, name, limit: real(run, name, limit, (sys.executable, "-I", str(self.put_back), str(ROOT), str(self.state))))
        patch.start()
        self.addCleanup(patch.stop)
        trusted = mock.patch.object(root, "TRUSTED", {0, 65534})  # in a namespace, / belongs to nobody
        trusted.start()
        self.addCleanup(trusted.stop)
        root.put_key(self.state, " ".join((self.keys / "key.pub").read_text().split()[:2]))
        # Ids of this test's own: where the control group can be written, a script's group is named after its run, and all tests here share one.
        self.first = self.count = secrets.randbits(100) << 16
        self.helper = root.Helper(self.state, os.getuid())

    def package(self, do="", check="true", undo="", touches=("old", "new"), files=None, **more):
        return json.dumps({"format": 2, "epic": "films", "walk": "one", "repo": "lab", "machine": "main", "commit": "a" * 40, "do": do, "check": check, "undo": undo,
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
        self.assertEqual(got, {"state": "applied", "reason": None, "changed": [], "above": None, "touches": [str(self.etc / "old"), str(self.etc / "new")]}, self.output(number))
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

    # @spec APPLY-036, APPLY-044
    def test_put_back_while_nothing_can_be_written(self):
        real = root.Run.write
        with mock.patch.object(root.Run, "write", lambda run: run.about["state"] != "undoing" and real(run)):
            number, got = self.apply(f"echo after > '{self.etc}/old'; false", undo=f"put-back; grep before '{self.etc}/old'")
        self.assertEqual(got["state"], "rolled-back", self.output(number))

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
        os.link(self.etc / "many/1", self.etc / "second")
        number, got = self.apply("touch " + str(self.etc / "ran"), touches=("many",))
        self.assertIn("second name", got["reason"])
        self.assertEqual(self.apply(touches=("many", "second"))[1]["state"], "applied")
        # @spec APPLY-043
        for how in (("-t", "tmpfs", "none"), ("--bind", self.etc / "many")):  # the second is the same filesystem once more
            (self.etc / "data/deep").mkdir(parents=True, exist_ok=True)
            self.mount(*how, self.etc / "data/deep")
            for path in ("data", "data/deep"):
                number, got = self.apply("touch " + str(self.etc / "ran"), touches=(path,))
                self.assertEqual(got["state"], "not-begun")
                self.assertIn("mounted filesystem", got["reason"])
        self.assertFalse((self.etc / "ran").exists())

    def mount(self, *args):
        subprocess.run(["mount", *map(str, args)], check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["umount", "-l", args[-1]], capture_output=True)

    # @spec APPLY-043
    def test_a_disk_that_the_change_mounted(self):
        """What is on it stays, whoever puts back and whenever."""
        disk = self.top / "disk"
        disk.mkdir()
        (disk / "photo").write_text("the only copy")
        (self.etc / "there").mkdir()
        self.addCleanup(subprocess.run, ["umount", "-l", self.etc / "there"], capture_output=True)
        self.addCleanup(subprocess.run, ["umount", "-l", self.etc / "media"], capture_output=True)
        for name in ("media", "there"):
            for undo in ("", "put-back", f"put-back || true; umount '{self.etc}/{name}'; put-back"):
                number, got = self.apply(f"mkdir -p '{self.etc}/{name}'; mount --bind '{disk}' '{self.etc}/{name}'", "false", undo, touches=(name,))
                self.assertEqual((disk / "photo").read_text(), "the only copy", self.output(number))
                self.assertEqual(got["state"], "rolled-back" if "umount" in undo else "broken", self.output(number))
                self.assertIn("" if "umount" in undo else f"mounted at {self.etc}/{name}", got["reason"])
                subprocess.run(["umount", self.etc / name], capture_output=True)
            number, got = self.apply(f"mkdir -p '{self.etc}/{name}'; mount --bind '{disk}' '{self.etc}/{name}'", touches=(name,))
            self.assertEqual(got, {"state": "applied", "reason": None, "changed": [str(self.etc / name)], "above": None, "touches": [str(self.etc / name)]})
            self.helper.begin(*self.statement(kind="undo", walks={"one": {"apply": number, "changed": [str(self.etc / name)]}}), "")
            self.assertEqual(self.ended(f"{self.count:032x}")["state"], "broken")
            self.assertEqual((disk / "photo").read_text(), "the only copy")
            subprocess.run(["umount", self.etc / name], capture_output=True)

    # @spec APPLY-043
    def test_a_mount_that_shows_the_same(self):
        (self.etc / "there").mkdir()
        self.addCleanup(subprocess.run, ["umount", "-l", self.etc / "there"], capture_output=True)
        number, got = self.apply(f"mount --bind '{self.etc}/there' '{self.etc}/there'; false", touches=("there",))
        self.assertEqual(got["state"], "broken")
        self.assertIn(f"mounted at {self.etc}/there", got["reason"])

    # @spec APPLY-005
    def test_a_path_that_others_could_lead_elsewhere(self):
        (self.etc / "real/in").mkdir(parents=True)
        (self.etc / "link").symlink_to("real")
        (self.etc / "open").mkdir()
        (self.etc / "open").chmod(0o777)
        (self.etc / "sticky/roots").mkdir(parents=True)
        (self.etc / "sticky").chmod(0o1777)
        for path, why in (("link/in/x", f"{self.etc}/link is a link; name the path it leads to, {self.etc}/real/in/x"), ("open/x", "others than root can write in"), ("open/x/y", "others than root can write in"),
                          ("sticky/x", "others than root can write in"), ("sticky/new/x", "others than root can write in"), ("old/x", "is not a folder")):
            number, got = self.apply("touch " + str(self.etc / "ran"), touches=(path,))
            self.assertEqual(got["state"], "not-begun")
            self.assertIn(why, got["reason"])
        with mock.patch.object(root, "TRUSTED", {65534}):
            number, got = self.apply("touch " + str(self.etc / "ran"), touches=("real/x",))
            self.assertIn("belongs to another account than root", got["reason"])
        self.assertFalse((self.etc / "ran").exists())
        for path in ("open", "link", "real/in/x", "sticky/roots/x"):
            self.assertEqual(self.apply(touches=(path,))[1]["state"], "applied", path)
        # and when the way was opened while the change ran
        (self.etc / "real/conf").write_text("before")
        (self.etc / "aside").mkdir()
        (self.etc / "aside/conf").write_text("not to be touched")
        number, got = self.apply(f"cd '{self.etc}'; echo x > real/conf; mv real was; ln -s aside real; false", touches=("real/conf",))
        self.assertEqual(got["state"], "broken")
        self.assertIn("real is a link", got["reason"])
        self.assertIn(f"its copy is {self.state}/{number}/saved/0", got["reason"])
        self.assertEqual(((self.etc / "aside/conf").read_text(), (self.state / number / "saved/0").read_text()), ("not to be touched", "before"))

    # @spec APPLY-030, APPLY-035
    def test_folders_that_do_makes(self):
        before = self.files()
        number, got = self.apply(f"mkdir -p '{self.etc}/a/b'; echo x > '{self.etc}/a/b/c'; echo y > '{self.etc}/a/d'; false", touches=("a/b/c", "a/d"))
        self.assertEqual((got["state"], self.files()), ("rolled-back", before), got)

    # @spec APPLY-046
    def test_what_a_touched_link_leads_to(self):
        (self.etc / "link").symlink_to("old")
        for do, touches, state in ((f"echo x > '{self.etc}/link'; false", ("link",), "broken"), (f"echo x > '{self.etc}/link'; false", ("link", "old"), "rolled-back"),
                                   (f"ln -sfn other '{self.etc}/link'; false", ("link",), "rolled-back")):
            number, got = self.apply(do, touches=touches)
            self.assertEqual(got["state"], state, got)
            self.assertIn(f"{self.etc}/old, which a touched link leads to" if state == "broken" else "", got["reason"])
            self.assertEqual(os.readlink(self.etc / "link"), "old")
            (self.etc / "old").write_text("before\n")

    # @spec APPLY-047
    def test_a_folder_of_any_depth(self):
        deep = f"cd '{self.etc}'; mkdir -p new; cd new; mkdir -p $(printf 'd/%.0s' $(seq 1500)); "
        number, got = self.apply(deep, touches=("new",))
        self.assertEqual(got["state"], "applied", got)
        number, got = self.apply(deep + "false", touches=("new",))
        self.assertEqual(got["state"], "rolled-back", got)
        subprocess.run(["rm", "-rf", self.etc / "new"], check=True)

    # @spec APPLY-044
    def test_a_full_disk(self):
        """A small disk of its own, that the change fills to the last byte."""
        fill = "dd if=/dev/zero of='{}' bs=4k 2>/dev/null; "
        for where in ("helper", "both"):
            with self.subTest(where):
                disk = self.top / where
                disk.mkdir()
                self.mount("-t", "tmpfs", "-o", "size=1m", "none", disk)
                state, etc = disk / "state", disk / "etc" if where == "both" else self.etc
                state.mkdir()
                etc.mkdir(exist_ok=True)
                (etc / "old").write_text("before\n" * 20000)
                root.put_key(state, " ".join((self.keys / "key.pub").read_text().split()[:2]))
                self.helper, self.state = root.Helper(state, os.getuid()), state
                waste = f"{disk}/waste"
                for do, undo, end, why in ((f"echo after > '{etc}/old'; ({fill.format(waste)}) || true; false", f"rm '{waste}'; put-back", "rolled-back", "do ended with status 1"),
                                           (f"({fill.format(waste)}) || true; echo said", f"rm '{waste}'", "applied", ""),
                                           (f"({fill.format(etc / 'old')}) || true; false" if where == "both" else "false", "", "rolled-back", "do ended with status 1"),
                                           (f"echo after > '{etc}/old'; ({fill.format(waste)}) || true; false", "", "broken" if where == "both" else "rolled-back", None)):
                    package = json.dumps({**json.loads(self.package(do, undo=undo)), "touches": [str(etc / "old")]}, sort_keys=True)
                    number = self.begin(package)
                    got = self.ended(number)
                    self.assertEqual(got["state"], end, (got, self.output(number)))
                    self.assertIn(why or "", got["reason"] or "")
                    if end == "rolled-back":
                        self.assertEqual((etc / "old").read_text(), "before\n" * 20000)
                    self.assertEqual([p.name for p in etc.iterdir() if p.name.startswith(".lid")], [])
                    (disk / "waste").unlink(missing_ok=True)
                    (etc / "old").write_text("before\n" * 20000)
                # so full that not even a run can be made
                (disk / "waste").unlink(missing_ok=True)
                subprocess.run(["dd", "if=/dev/zero", f"of={waste}", "bs=1k"], capture_output=True)
                with self.assertRaisesRegex(Refused, "No space left"):
                    self.begin(self.package())
                self.assertEqual([p for p in os.listdir(state) if p.startswith(".new")], [])
                self.assertIsNone(self.helper.busy)
                (disk / "waste").unlink()
                end = time.monotonic() + 15
                while root.under_way(state) and time.monotonic() < end:
                    time.sleep(0.1)
                self.assertIsNone(root.under_way(state))

    # @spec APPLY-044
    def test_what_cannot_be_written_down_is_told(self):
        real = root.Run.write
        full = [True]

        def write(run):
            if full[0] and run.about["state"] in ("undoing", "rolled-back"):
                run.unwritten = True
                return False
            return real(run)
        with mock.patch.object(root.Run, "write", write), mock.patch.object(root.time, "sleep", lambda s, real=time.sleep: real(min(s, 0.1))):
            number, got = self.apply(f"echo after > '{self.etc}/old'; false")
            self.assertEqual((got["state"], self.files()), ("rolled-back", {"old": "before\n"}))
            self.assertEqual(json.loads((self.state / number / "state.json").read_text())["state"], "doing")
            full[0] = False
            end = time.monotonic() + 5
            while root.under_way(self.state) and time.monotonic() < end:
                time.sleep(0.02)
        self.assertEqual(json.loads((self.state / number / "state.json").read_text())["state"], "rolled-back")
        self.assertEqual(self.helper.live, {})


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

    # @spec APPLY-005, APPLY-041, APPLY-065
    def test_a_folder_that_was_missing(self):
        """As the skill for changes has it: `do` makes the folder, and `touches` names the file alone."""
        do = f"mkdir -p '{self.etc}/x.d'; echo x > '{self.etc}/x.d/ours'"
        before = self.files()
        number, _ = self.apply(do, touches=("x.d/ours",))
        self.assertEqual(self.undo(number)["state"], "undone")
        self.assertEqual((self.files(), (self.etc / "x.d").exists()), (before, False))
        # What somebody else has put there since is not lost without the owner's word.
        number, _ = self.apply(do, touches=("x.d/ours",))
        (self.etc / "x.d/theirs").write_text("theirs\n")
        self.assertEqual(self.helper.state_of(number)["changed"], [str(self.etc / "x.d")])
        with self.assertRaisesRegex(Refused, "look again"):
            self.undo(number)
        # In a folder that is there already, only the file goes, and the folder keeps its mode.
        (self.etc / "x.d/ours").unlink()
        (self.etc / "x.d").chmod(0o700)
        number, _ = self.apply(do, touches=("x.d/ours",))
        self.assertEqual(self.undo(number)["state"], "undone")
        self.assertEqual((os.listdir(self.etc / "x.d"), (self.etc / "x.d").stat().st_mode & 0o777), (["theirs"], 0o700))

    # @spec APPLY-048
    def test_the_later_one_first(self):
        first, _ = self.apply(f"echo first > '{self.etc}/old'", touches=("old",))
        other, _ = self.apply(touches=("new",))
        second = self.begin(json.dumps({**json.loads(self.package(f"echo second > '{self.etc}/old'", touches=("old",))), "epic": "later"}, sort_keys=True), epic="later")
        self.ended(second)
        self.assertEqual([self.helper.state_of(n)["above"] for n in (first, other, second)], ["later/one", None, None])
        with self.assertRaisesRegex(Refused, "later/one was applied later"):
            self.undo(first, [str(self.etc / "old")])
        self.helper.begin(*self.statement(epic="later", kind="undo", walks={"one": {"apply": second, "changed": []}}), "")
        self.assertEqual(self.ended(f"{self.count:032x}")["state"], "undone")
        self.assertEqual((self.files()["old"], self.helper.state_of(first)["above"]), ("first\n", None))
        self.assertEqual(self.undo(first, [str(self.etc / "old")])["state"], "undone")
        self.assertEqual(self.files()["old"], "before\n")

    # @spec APPLY-041
    def test_large_and_busy_folders(self):
        (self.etc / "data").mkdir()
        number, got = self.apply(f"truncate -s 40G '{self.etc}/data/image'; touch '{self.etc}/data/quick'", touches=("data",))
        began = time.monotonic()
        self.assertEqual(self.helper.state_of(number)["changed"], [])
        with mock.patch.object(root, "MOST_MARKED", 1):  # too many to tell counts as changed
            self.assertEqual(self.helper.state_of(number)["changed"], [str(self.etc / "data")])
        self.assertEqual(self.undo(number)["state"], "undone")
        self.assertLess(time.monotonic() - began, 5)
        real = os.lstat
        with mock.patch.object(root.os, "lstat", lambda p, **k: (_ for _ in ()).throw(FileNotFoundError(2, "gone")) if str(p).endswith("/quick") and threading.current_thread() is not threading.main_thread() else real(p, **k)):
            number, got = self.apply(f"touch '{self.etc}/data/quick'", touches=("data",))
        self.assertEqual((got["state"], got["changed"]), ("applied", [str(self.etc / "data")]))

    # @spec APPLY-041
    def test_a_change_that_leaves_size_and_time_alone(self):
        number, _ = self.apply(f"echo after > '{self.etc}/old'", touches=("old",))
        old, was = self.etc / "old", os.stat(self.etc / "old")
        os.chmod(old, was.st_mode)
        os.utime(old, ns=(1, 1))
        self.assertEqual(self.helper.state_of(number)["changed"], [])  # touched, and still the same
        old.write_text("AFTER\n")
        os.utime(old, ns=(was.st_atime_ns, was.st_mtime_ns))
        self.assertEqual(self.helper.state_of(number)["changed"], [str(old)])
        old.write_text("after\n")
        self.assertEqual(self.helper.state_of(number)["changed"], [])
        subprocess.run(["setcap", "cap_net_raw+ep", old], check=False, capture_output=True)
        os.setxattr(old, "trusted.x" if os.getuid() else "user.x", b"1")
        self.assertEqual(self.helper.state_of(number)["changed"], [str(old)])

    # @spec APPLY-030
    def test_a_pipe_put_in_a_files_place(self):
        """By another account, in a folder of its own that is touched as a whole, between a look at the file and its opening."""
        (self.etc / "data").mkdir()
        (self.etc / "data/file").write_text("x")
        real = root.every

        def every(path):
            for name, info in real(path):
                if name.endswith("/file") and str(self.etc) in name and os.path.isfile(name):
                    os.unlink(name)
                    os.mkfifo(name)
                yield name, info
        with mock.patch.object(root, "every", every), mock.patch.object(root, "check_size"):
            number, got = self.apply("true", touches=("data",))
        self.assertEqual(got["state"], "not-begun")
        self.assertIn("changed while it was being read", got["reason"])
        (self.etc / "pipe").unlink(missing_ok=True)
        os.mkfifo(self.etc / "pipe")
        real_run = subprocess.run
        with mock.patch.object(root, "COPYING", 0.3), mock.patch.object(root.subprocess, "run", lambda c, **k: real_run(["cat", self.etc / "pipe"] if c[0] == "cp" else c, **k)):
            number, got = self.apply("true", touches=("old",))
        self.assertEqual(got["state"], "not-begun")
        self.assertIn("could not be copied within", got["reason"])

    # @spec APPLY-045
    def test_an_undo_that_ends_the_helper(self):
        class Stopped(BaseException):
            pass
        ran, real = [], root.Run.script

        def script(run, name, limit):
            ran.append(name)
            if name == "undo":
                raise Stopped
            real(run, name, limit)
        for how in ("fails", "undone by the owner"):
            ran.clear()
            with mock.patch.object(root.Run, "script", script), mock.patch.object(threading, "excepthook", lambda *_: None):
                number = self.begin(self.package(f"echo after > '{self.etc}/old'{'; false' if how == 'fails' else ''}"))
                while self.helper.busy:
                    time.sleep(0.02)
                if how != "fails":
                    self.helper.begin(*self.statement(kind="undo", walks={"one": {"apply": number, "changed": []}}), "")
                    while self.helper.busy:
                        time.sleep(0.02)
                for start in range(3):
                    self.helper = root.Helper(self.state, os.getuid())
                    with contextlib.suppress(Stopped):
                        self.helper.take_up()
            got = self.helper.state_of(number)
            self.assertEqual((ran.count("undo"), got["state"], self.files()["old"]), (2, "broken", "before\n"))
            self.assertIn("undo was cut off 2 times", got["reason"])
            self.assertIsNone(root.under_way(self.state))

    # @spec APPLY-047
    def test_an_error_nobody_foresaw(self):
        number, _ = self.apply(f"echo after > '{self.etc}/old'")
        with mock.patch.object(root.Run, "put_back", side_effect=RecursionError), mock.patch.object(root.traceback, "print_exception"):
            got = self.undo(number)
        self.assertEqual([self.helper.state_of(n)["state"] for n in (number, f"{self.count:032x}")], ["broken", "broken"])
        self.assertIn("RecursionError", got["reason"])
        (self.etc / "old").write_text("the owner has put it right\n")
        self.helper = root.Helper(self.state, os.getuid())
        self.helper.take_up()
        self.assertEqual(self.files()["old"], "the owner has put it right\n")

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
                written = real(run, to, **more)
                if to == step:
                    if to == "checking":
                        (self.etc / "old").write_text("half\n")
                    raise Stopped
                return written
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
        self.refused("sudo lid-homelab trust", said, signature, "ssh-rsa AAAA", good)
        for more, why in (({"kind": "approve"}, "not an apply"), ({"kind": "accept"}, "not an apply"), ({"kind": "accept", "walks": {"one": {"apply": "0" * 32, "changed": []}}}, "not an apply"), ({"format": 2}, "not an apply"), ({"walks": {}}, "not an apply"),
                          ({"walks": {"one": {"package": "x"}, "two": {"package": "x"}}}, "not an apply"), ({"id": "../../x"}, "not an apply"), ({"more": 1}, "not an apply"),
                          ({"epic": "other"}, "another walk"), ({"kind": "undo", "walks": {"one": {"apply": "0" * 32, "changed": []}}}, "not applied"),
                          ({"at": datetime.now(timezone.utc) - timedelta(minutes=11)}, "ten minutes"), ({"at": datetime.now(timezone.utc) + timedelta(minutes=11)}, "ten minutes")):
            self.refused(why, *self.statement(good, **more), good)
        for more in ({"machine": "attic"}, {"walk": "two"}, {"format": 1}, {"repo": 1}, {"more": 1}):  # each signed for this walk
            bad = self.package(**more)
            self.refused("another walk or machine", *self.statement(bad), bad)
        bad = json.dumps({key: value for key, value in json.loads(good).items() if key != "machine"}, sort_keys=True)
        self.refused("another walk or machine", *self.statement(bad), bad)
        for files, touches in (({"../out": {"text": "x", "program": False}}, ("old",)), ({}, ("../../x/../y",))):
            bad = self.package(files=files, touches=touches)
            self.refused("plain path", *self.statement(bad), bad)
        self.assertFalse((self.etc / "ran").exists())
        # @spec APPLY-025
        (self.state / "approval.pub").unlink()  # nobody has told the helper a key, and it takes none from who asks
        self.refused("does not know your password yet.*sudo lid-homelab trust", *self.statement(good), good)
        self.assertFalse((self.state / "approval.pub").exists())
        self.assertIn("trust", self.helper.knows(key)["problem"])
        self.assertFalse((self.etc / "ran").exists())

    # @spec APPLY-022, APPLY-024, APPLY-025
    def test_once_and_one_at_a_time(self):
        package = self.package("sleep 0.5")
        first = self.statement(package)
        self.helper.begin(*first, package)
        with self.assertRaisesRegex(Refused, "films/one; wait"):
            self.begin(package)
        self.ended(f"{self.first + 1:032x}")
        with self.assertRaisesRegex(Refused, "has been used"):
            self.helper.begin(*first, package)
        with self.assertRaisesRegex(Refused, "sudo lid-homelab trust"):
            self.begin(package, key="other")
        self.assertEqual([self.helper.knows((self.keys / f"{k}.pub").read_text())["problem"] is None for k in ("key", "other")], [True, False])

    # @spec APPLY-026, APPLY-027
    def test_trust(self):
        folder = self.top / "owner/key"

        def put(password, public=None):
            subprocess.run(["rm", "-rf", folder], check=True)
            folder.mkdir(parents=True)
            subprocess.run([approval.KEYGEN, "-q", "-t", "ed25519", "-a", "1", "-N", password, "-C", "", "-f", folder / "approval"], check=True)
            if public:
                (folder / "approval.pub").write_text(public)

        def trust(password="the owner's own"):
            with mock.patch.object(root, "need_root"):
                return root.trust({"paths.state": str(self.top / "owner")}, self.state, lambda: password)
        before = (self.state / "approval.pub").read_text()
        with self.assertRaisesRegex(Refused, "no password is set"):
            trust()
        for args, why in ((("somebody else's",), "not the password"), (("",), "opens without the password"), (("the owner's own", (self.keys / "other.pub").read_text()), "not that of the key"),
                          (("the owner's own", "ssh-rsa AAAA"), "right form")):
            put(*args)
            with self.assertRaisesRegex(Refused, why):
                trust()
        # A file that says it has a password, and is not encrypted: ssh-keygen asks for one, and takes any.
        put("")
        lines = (folder / "approval").read_text().split("\n")
        data = base64.b64decode("".join(lines[1:-2]))

        def word(text):
            return struct.pack(">I", len(text)) + text
        plain = b"openssh-key-v1\0" + word(b"none") + word(b"none") + word(b"")
        self.assertTrue(data.startswith(plain))
        for cipher in (b"none", b"aes256-ctr"):
            made = b"openssh-key-v1\0" + word(cipher) + word(b"bcrypt") + word(word(b"0" * 16) + struct.pack(">I", 1)) + data[len(plain):]
            (folder / "approval").write_text("\n".join([lines[0], base64.encodebytes(made).decode().strip(), lines[-2], ""]))
            if cipher == b"none":
                self.assertEqual(approval.keygen("-Y", "sign", "-n", approval.NAMESPACE, "-f", folder / "approval", passwords=("any",), data=b"x")[0], 0)
                with mock.patch.object(root, "is_locked", return_value=True), self.assertRaisesRegex(Refused, "opens without the password"):
                    trust()  # each of the two checks is enough
            with self.assertRaises(Refused):
                trust()
        put("the owner's own")
        for wrong in ("", "wrong", "not the password"):
            with self.assertRaisesRegex(Refused, "not the password"):
                trust(wrong)
        (folder / "approval").rename(folder / "elsewhere")
        (folder / "approval").symlink_to("elsewhere")
        with self.assertRaisesRegex(Refused, "cannot be read"):
            trust()
        self.assertEqual((self.state / "approval.pub").read_text(), before)
        put("the owner's own")
        trust()
        self.assertEqual((self.state / "approval.pub").read_text().split(), (folder / "approval.pub").read_text().split()[:2])
        self.assertEqual([p for p in os.listdir(self.state) if p != "approval.pub"], [])

    # @spec APPLY-029
    def test_what_is_given_up(self):
        package = self.package("touch " + str(self.etc / "ran"))
        statement = self.statement(package)
        self.assertEqual(self.helper.void(f"{self.first + 1:032x}")["state"], "not-begun")
        self.assertEqual(os.listdir(self.state / f"{self.first + 1:032x}"), ["state.json"])
        with self.assertRaisesRegex(Refused, "has been used"):
            self.helper.begin(*statement, package)
        number, _ = self.apply()
        self.assertEqual(self.helper.void(number)["state"], "applied")  # too late
        with self.assertRaises(Refused):
            self.helper.void("../x")

    # @spec APPLY-020
    def test_who_may_ask(self):
        path = self.top / "root.sock"
        self.helper.listen(path)
        self.addCleanup(self.helper.listener.close)
        self.addCleanup(setattr, self.helper, "ending", True)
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
        code = ("import os, sys\nsys.path.insert(0, sys.argv[1])\nfrom lid_homelab import root\nimport pwd\nroot.need_root = lambda what: None\nroot.TRUSTED = {0, 65534}\n"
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
            got = wire.ask("state", id=f"{self.first + 1:032x}", path=path)
            if got["state"] in root.OVER:
                break
            time.sleep(0.05)
        self.assertEqual((got["state"], (self.etc / "old").read_text()), ("rolled-back", "before\n"), got)
        self.assertIn("was stopped", got["reason"])
