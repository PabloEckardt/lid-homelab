"""The desk's side of applying, with the real root helper in the same process, on folders of the test's own."""
import contextlib
import hashlib
import json
import os
import socket
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import apply, page, root
from lid_homelab.apply import Applier, change_of
from lid_homelab.approval import WrongPassword
from lid_homelab.desk import Desk
from lid_homelab.merge import Lab, NotTaken
from lid_homelab.record import Refused
from tests import test_runner
from tests.test_record import card, repos
from tests.test_runner import PASSWORD

HERE = "changes/photos/one"


class Base(test_runner.Base):
    maxDiff = None

    def setUp(self):
        super().setUp()
        self.etc = self.top / "etc"
        self.etc.mkdir()
        trusted = mock.patch.object(root, "TRUSTED", {0, 65534, os.getuid()})  # in a namespace, / belongs to nobody
        trusted.start()
        self.addCleanup(trusted.stop)
        (self.etc / "old").write_text("before\n")
        self.helper = None
        self.start_helper()

    def begin(self):
        end = time.monotonic() + 10
        while True:  # a script that the helper starts holds the record's lock, until it is a process of its own
            try:
                super().begin()
                break
            except Refused:
                if time.monotonic() > end:
                    raise
                time.sleep(0.02)
        self.applier = Applier(self.runner, str(self.top / "root.sock"))

    def start_helper(self):
        if self.helper:
            self.stop_helper()
        if not (self.top / "root").exists():
            (self.top / "root").mkdir()
            root.put_key(self.top / "root", " ".join(self.runner.approval.public_key().split()[:2]))
        self.helper = root.Helper(self.top / "root", os.getuid())
        self.helper.listen(self.top / "root.sock")
        self.serving = threading.Thread(target=self.helper.serve_all, daemon=True)
        self.serving.start()
        self.addCleanup(self.stop_helper)

    def stop_helper(self):
        """As its process would end: nothing of it may listen on when the next one starts."""
        self.helper.ending = True
        with contextlib.suppress(OSError):
            self.helper.listener.shutdown(socket.SHUT_RDWR)
        self.serving.join(5)
        self.helper.listener.close()
        (self.top / "root.sock").unlink(missing_ok=True)
        end = time.monotonic() + 20
        while self.helper.busy and time.monotonic() < end:
            time.sleep(0.02)

    def change(self, do="true", check="true", undo="", touches=("old",), uses=(), at=HERE, **files):
        listed = f"touches = {json.dumps([str(self.etc / t) for t in touches])}\nuses = {json.dumps(list(uses))}\n"
        return {f"{at}/do": do + "\n", f"{at}/check": check + "\n", f"{at}/undo": undo + "\n", f"{at}/change.toml": listed, **files}

    def merged(self, files, walk="one", epic="photos"):
        self.epic(epic, card(walk, scope=["services/**"]))
        self.started(walk, epic)
        self.hand(files, walk, epic)

    def on(self, walk="one", epic="photos"):
        return self.record.epic(epic).walks[walk].machine

    def look(self, walk="one", epic="photos"):
        return self.applier.look(epic, walk, threading.RLock)

    def apply(self, walk="one", epic="photos", password=PASSWORD):
        self.applier.apply(password, epic, walk, self.look(walk, epic)["package"])

    def settled(self, seconds=20):
        end = time.monotonic() + seconds
        while self.applier.pending() and time.monotonic() < end:
            self.applier.settle()
            time.sleep(0.02)
        self.assertEqual(self.applier.pending(), [])


class Changes(Base):
    # @spec APPLY-001, APPLY-003, APPLY-004
    def test_the_package(self):
        self.merged(self.change("cp services/a x", uses=["services/run", "services/deep/**"], **{"services/run": "#!/bin/sh\n", "services/deep/x/y": "é\t1\n", "services/not": "x\n"}))
        self.assertEqual((self.state_of(), self.last()["change"], self.on()), ("merged", True, "to-apply"))
        self.commit(self.repo, {"services/run": "later\n", f"{HERE}/do": "later\n"})
        got = self.look()
        self.assertEqual(got["files"], {"services/run": {"text": "#!/bin/sh\n", "program": False}, "services/deep/x/y": {"text": "é\t1\n", "program": False}})
        self.assertEqual((got["do"], got["check"], got["touches"], got["commit"]), ("cp services/a x\n", "true\n", [str(self.etc / "old")], self.last()["commit"]))
        self.assertEqual((got["repo"], got["machine"]), ("lab", "main"))  # @spec APPLY-016
        package = {k: got[k] for k in root.PACKAGE}
        self.assertEqual(got["package"], hashlib.sha256(json.dumps(package, sort_keys=True).encode()).hexdigest())

    # @spec APPLY-004
    def test_a_walk_without_one(self):
        self.merged({"services/a": "x\n"})
        self.assertEqual((self.state_of(), "change" in self.last(), self.on()), ("merged", False, None))
        with self.assertRaisesRegex(Refused, "no change"):
            self.look()
        with self.assertRaisesRegex(Refused, "no change"):
            self.applier.apply(PASSWORD, "photos", "one", "0" * 64)

    # @spec APPLY-001
    def test_only_its_own_folder_is_in_scope(self):
        self.merged(self.change(at="changes/photos/two"))
        self.assertEqual(self.last()["kind"], "returned")
        self.assertIn("outside the card's scope", self.last()["reason"])

    # @spec APPLY-002
    def test_a_change_that_the_branch_has_moved_from(self):
        """Held work whose change was sound and is not any more: the owner is told before they accept it."""
        self.merged({**self.change(uses=["README"]), "services/.envrc": "x\n"})
        self.assertEqual(self.state_of(), "held")
        self.assertEqual(len(self.runner.look("photos", "one")["reasons"]), 1)
        self.git(self.repo, "mv", "README", "READ")
        self.git(self.repo, "commit", "-qm", "rename")
        self.assertIn("would be returned: changes/photos/one/change.toml: uses has 'README'", self.runner.look("photos", "one")["reasons"][0])

    # @spec APPLY-002
    def test_changes_that_are_not_sound(self):
        good = self.change()
        toml = f"{HERE}/change.toml"

        def without(name):
            return {k: v for k, v in good.items() if k != f"{HERE}/{name}"}
        long = "x" * 200000
        for files, said in ((without("do"), ["lacks do"]), ({**good, f"{HERE}/check": " \n"}, ["check is blank"]), ({**good, f"{HERE}/do": "echo 0\ufe0e\n"}, ["do holds a character that cannot be seen (U+FE0E)"]),
                            ({**good, toml: 'touches = ["/etc/a\u00a0b"]\nuses = []\n'}, ["touches has '/etc/a"]), ({**good, toml: 'touches = ["/etc/a\ufe0f"]\nuses = []\n'}, ["change.toml holds a character that cannot be seen (U+FE0F)"]),
                            (self.change(uses=["services/a\u00a0b"], **{"services/a\u00a0b": "x"}), ["name that cannot be shown"]), ({**without("undo"), f"{HERE}/README": "x"}, ["lacks undo", "README, which is no part"]), ({**good, toml: "touches = ["}, ["not TOML"]),
                            ({**good, toml: "touches = []\nmore = 1\n"}, ["lacks uses", "not known: more"]), ({**good, toml: 'touches = "x"\nuses = "y"\n'}, ["touches is a list", "uses is a list"]),
                            ({**good, toml: 'touches = ["etc/x", "/etc", "/etc/../x", "/etc/x/", 1, "/etc/a", "/etc/a", "/etc/a/b"]\nuses = []\n'},
                             ["'etc/x', which", "'/etc', which", "'/etc/../x', which", "'/etc/x/', which", "'1', which", "/etc/a twice", "/etc/a/b, which lies in /etc/a"]),
                            ({**good, toml: 'touches = []\nuses = ["services/none", "nowhere/**", "../x", 5]\n'}, ["'services/none', and", "'nowhere/**', and", "'../x', and", "'5', and"]),
                            ({**good, f"{HERE}/do": "echo a\u200bb\n"}, ["do holds a character that cannot be seen (U+200B)"]), ({**good, f"{HERE}/check": "true\r\n"}, ["check holds a carriage return"]),
                            (self.change(uses=["services/link"], **{"services/link": ("link", "a")}), ["uses links"]), (self.change(uses=["services/**"], **{"services/1": long, "services/2": long}), ["more than 256 KiB"]),
                            ({**good, f"{HERE}/do": long + long}, ["more than 256 KiB"]), (self.change(uses=["services/**"], **{f"services/{i}": "" for i in range(201)}), ["200 files"])):
            self.git(self.work, "reset", "-q", "--hard", self.base)
            commit = self.commit(self.work, files)
            change, problems = change_of(Lab(self.work), commit, "photos", "one")
            self.assertIsNotNone(change)
            for part in said:
                self.assertTrue(any(part in p for p in problems), (part, problems))
        (self.work / "services/binary").write_bytes(b"\xff\x00")
        self.commit(self.work, self.change(uses=["services/binary"]))
        self.assertIn("services/binary, which is not text", change_of(Lab(self.work), "HEAD", "photos", "one")[1][0])
        self.git(self.work, "reset", "-q", "--hard", self.base)
        self.merged(without("do"))
        self.assertEqual((self.last()["kind"], self.state_of()), ("returned", "running"))
        self.hand(good)  # put right, by the same session
        self.assertEqual((self.state_of(), self.on()), ("merged", "to-apply"))


    # @spec APPLY-005
    def test_a_change_in_a_place_that_is_not_safe(self):
        (self.etc / "open").mkdir()
        (self.etc / "open").chmod(0o777)
        self.merged(self.change(touches=("open/x",)))
        self.assertEqual((self.last()["kind"], self.state_of()), ("returned", "running"))
        self.assertIn("others than root can write in", self.last()["reason"])
        self.hand(self.change(touches=("open",)))
        self.assertEqual((self.state_of(), self.on()), ("merged", "to-apply"))


class Applying(Base):
    # @spec APPLY-012, APPLY-050
    def test_applied_and_undone(self):
        self.merged(self.change(f"cp services/new '{self.etc}/old'; echo a secret", uses=["services/new"], **{"services/new": "after\n"}))
        self.apply()
        self.assertEqual((self.on(), self.record.epic("photos").state), ("applying", "working"))
        self.settled()
        self.assertEqual((self.on(), (self.etc / "old").read_text()), ("applied", "after\n"))
        self.assertEqual(self.record.epic("photos").state, "needs-owner")  # to be closed
        self.assertIn("a secret", self.applier.output("photos", "one", threading.RLock))
        self.assertFalse([p for p in (self.state / "record").rglob("*") if p.is_file() and b"a secret" in p.read_bytes()])  # @spec APPLY-039
        # @spec APPLY-040, APPLY-052
        self.record.add("photos", {"kind": "closed", "by": "owner"})
        with self.assertRaises(WrongPassword):
            self.applier.undo("not the password", "photos", "one", [])
        self.assertEqual(self.on(), "applied")
        self.applier.undo(PASSWORD, "photos", "one", [])
        self.settled()
        self.assertEqual((self.on(), (self.etc / "old").read_text(), self.record.epic("photos").state), ("undone", "before\n", "closed"))
        self.apply()  # and once more
        self.settled()
        self.assertEqual(self.on(), "applied")

    # @spec APPLY-050, APPLY-054
    def test_one_that_fails(self):
        self.merged(self.change(f"echo x > '{self.etc}/old'", "false"))
        self.apply()
        self.settled()
        self.assertEqual((self.on(), self.last()["reason"], self.record.epic("photos").state), ("rolled-back", "check ended with status 1", "needs-owner"))
        self.assertEqual((self.etc / "old").read_text(), "before\n")

    # @spec APPLY-013
    def test_what_is_refused_leaves_nothing(self):
        self.merged(self.change("true"))
        package, events = self.look()["package"], len(self.record.epic("photos").events)
        signed = sorted(os.listdir(self.state / "record/epics/photos/approvals"))
        with self.assertRaisesRegex(Refused, "not the change your page showed"):
            self.applier.apply(PASSWORD, "photos", "one", "0" * 64)
        with self.assertRaises(WrongPassword):
            self.applier.apply("not the password", "photos", "one", package)
        self.stop_helper()
        with self.assertRaisesRegex(Refused, "root helper cannot be reached"):
            self.applier.apply(PASSWORD, "photos", "one", package)
        self.assertIn("root helper cannot be reached", self.look()["problem"])
        self.assertEqual((len(self.record.epic("photos").events), self.on()), (events, "to-apply"))
        self.assertEqual(sorted(os.listdir(self.state / "record/epics/photos/approvals")), signed)

    # @spec APPLY-013, APPLY-053
    def test_one_at_a_time(self):
        self.merged(self.change("sleep 1"))
        self.apply()
        with self.assertRaisesRegex(Refused, "applying"):
            self.apply()
        for kind in ("closed", "trashed"):
            with self.assertRaisesRegex(Refused, "the change of one is applying"):
                self.record.add("photos", {"kind": kind, "by": "owner"})
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")
        self.git(self.work, "branch", "-m", "walk/two")
        self.epic("other", card("two", scope=["services/**"]))
        self.base = self.git(self.repo, "rev-parse", "main")
        self.started("two", "other")
        self.commit(self.work, self.change(at="changes/other/two"))
        self.git(self.work, "bundle", "create", "-q", self.top / "in", "walk/two")
        self.runner.hand_in("other", "two", self.top / "in")
        with self.assertRaisesRegex(Refused, "photos/one is being carried out"):
            self.apply("two", "other")
        self.settled()
        # @spec APPLY-014
        self.apply("two", "other")
        self.settled()
        with self.assertRaisesRegex(Refused, "other/two was applied later"):  # @spec APPLY-048
            self.applier.undo(PASSWORD, "photos", "one", [])
        for epic, walk in (("other", "two"), ("photos", "one")):
            self.applier.undo(PASSWORD, epic, walk, [])
            self.settled()
        self.apply("two", "other")
        self.settled()
        self.assertEqual(self.look()["later"], "other/two")
        with self.assertRaisesRegex(Refused, "other/two was merged later"):
            self.apply()
        self.applier.undo(PASSWORD, "other", "two", [])
        self.settled()
        self.apply()
        self.settled()
        self.assertEqual(self.on(), "applied")

    # @spec APPLY-014
    def test_walks_that_landed_together(self):
        """One merge brought both. The one whose work was gathered later is the later one."""
        self.epic("both", card("a", scope=["services/a"]), card("b", scope=["services/b"]), lands="together")
        with open(self.top / "b", "w+b") as f:
            got = self.runner.take("both", "a", f)
        self.runner.started("both", "a", "s", got["base"])
        self.git(self.work, "branch", "-m", "walk/a")
        self.commit(self.work, self.change("echo a > /dev/null", at="changes/both/a"))
        for walk in ("a", "b", "b"):  # and once more, to land it
            self.git(self.work, "bundle", "create", "-q", self.top / "in", f"walk/{walk}")
            self.runner.hand_in("both", walk, self.top / "in")
            if walk == "a":
                self.git(self.work, "fetch", "-q", self.repo, "refs/lid-homelab/epic/both")
                self.git(self.work, "switch", "-q", "-c", "walk/b", "FETCH_HEAD")
                self.runner.started("both", "b", "s", self.git(self.work, "rev-parse", "HEAD"))
                self.commit(self.work, self.change("echo b > /dev/null", at="changes/both/b"))
            else:
                self.git(self.work, "pull", "-q", "--no-rebase", self.repo, "refs/lid-homelab/epic/both")
        one, two = (self.look(walk, "both") for walk in "ab")
        self.assertEqual((one["commit"], one["later"], two["later"]), (two["commit"], None, None))
        self.apply("b", "both")
        self.settled()
        self.assertEqual(self.look("a", "both")["later"], "both/b")
        self.applier.undo(PASSWORD, "both", "b", [])
        self.settled()
        for walk in "ab":
            self.apply(walk, "both")
            self.settled()
        self.assertEqual([self.on(walk, "both") for walk in "ab"], ["applied", "applied"])

    # @spec APPLY-014
    def test_a_repo_that_is_gone(self):
        self.merged(self.change())
        self.runner.labs["shop"] = Lab(self.top / "shop")
        self.git(self.top, "clone", "-q", "lab", "shop")
        self.record.repos = ("lab", "shop")
        self.epic("other", card("two", repo="shop"))
        commit = self.commit(self.top / "shop", self.change(at="changes/other/two"))
        for kind, more in (("started", {"session": "s", "base": commit}), ("handed-in", {"commit": commit}), ("merged", {"commit": commit, "change": True})):
            self.runner.add("other", "two", kind, **more)
        self.apply("two", "other")
        self.settled()
        self.assertEqual(self.look()["later"], "other/two")
        (self.top / "shop").rename(self.top / "away")
        self.assertEqual(self.look()["later"], "other/two")  # the root helper knows what it has touched
        del self.runner.labs["shop"]
        self.assertEqual(self.look()["later"], "other/two")
        shown, real = self.look(), self.applier.ask
        with mock.patch.object(self.applier, "ask", lambda verb, **more: {k: v for k, v in real(verb, **more).items() if k != "touches"}):  # it has lost its folder
            for act in (self.look, lambda: self.applier.apply(PASSWORD, "photos", "one", shown["package"])):
                with self.assertRaisesRegex(Refused, "other/two .* nobody can tell"):
                    act()
        self.stop_helper()
        got = self.look()
        self.assertEqual((got["later"], "cannot be reached" in got["problem"]), (None, True))
        with self.assertRaisesRegex(Refused, "cannot be reached"):
            self.applier.apply(PASSWORD, "photos", "one", got["package"])

    # @spec APPLY-041
    def test_changed_since(self):
        self.merged(self.change(f"echo x > '{self.etc}/old'"))
        self.apply()
        self.settled()
        (self.etc / "old").write_text("mine\n")
        self.assertEqual(self.look()["changed"], [str(self.etc / "old")])
        events = len(self.record.epic("photos").events)
        with self.assertRaisesRegex(Refused, "look again"):
            self.applier.undo(PASSWORD, "photos", "one", [])
        self.assertEqual((self.on(), len(self.record.epic("photos").events)), ("applied", events))
        self.applier.undo(PASSWORD, "photos", "one", [str(self.etc / "old")])
        self.settled()
        self.assertEqual(self.on(), "undone")

    # @spec APPLY-025
    def test_another_key(self):
        """Said on the page, and before anything is signed."""
        self.merged(self.change())
        events = len(self.record.epic("photos").events)
        for make in (lambda: root.put_key(self.top / "root", "ssh-ed25519 " + "A" * 68), (self.top / "root/approval.pub").unlink):  # @spec APPLY-028
            make()
            self.assertIn("sudo lid-homelab trust", self.look()["problem"])
            with self.assertRaisesRegex(Refused, "sudo lid-homelab trust"):
                self.apply()
        self.assertEqual((self.on(), len(self.record.epic("photos").events)), ("to-apply", events))

    # @spec APPLY-029
    def test_what_was_refused_is_not_begun_later(self):
        self.merged(self.change(f"echo x > '{self.etc}/old'"))
        sent, real = [], apply.wire.ask

        def ask(verb, **more):
            if verb == "begin":
                sent.append(more)
                raise apply.wire.Refusal(["no"])
            return real(verb, **more)
        with mock.patch.object(apply.wire, "ask", ask), self.assertRaises(Refused):
            self.apply()
        self.assertEqual(self.last()["kind"], "not-applied")
        with self.assertRaisesRegex(apply.wire.Refusal, "has been used"):  # by a program that kept what was signed
            real("begin", **sent[0])
        self.assertEqual((self.etc / "old").read_text(), "before\n")

    # @spec APPLY-014
    def test_walks_into_two_branches(self):
        """Neither is on the other's branch, so the time of the merge tells which was later."""
        self.merged(self.change("true"))
        first = self.look()
        self.git(self.repo, "branch", "side", self.base)
        self.git(self.work, "reset", "-q", "--hard", self.base)
        commit = self.commit(self.work, self.change(at="changes/other/two"))
        self.git(self.repo, "fetch", "-q", self.work, commit)
        self.epic("other", card("two", scope=["services/**"], merge_into="side"))
        self.started("two", "other")
        self.record.add("other", {"kind": "handed-in", "by": "agent", "walk": "two", "commit": commit})
        time.sleep(1.1)  # the record tells seconds apart
        self.record.add("other", {"kind": "merged", "by": "desk", "walk": "two", "commit": commit, "change": True})
        self.apply("two", "other")
        self.settled()
        self.assertEqual((first["later"], self.look()["later"]), (None, "other/two"))
        self.applier.undo(PASSWORD, "other", "two", [])
        self.settled()
        self.apply()
        self.settled()
        # @spec APPLY-048
        self.assertIsNone(self.look("two", "other")["later"])
        self.apply("two", "other")
        self.settled()
        self.assertEqual(self.look()["above"], "other/two")
        events = len(self.record.epic("photos").events)
        with self.assertRaisesRegex(Refused, "other/two was applied later"):
            self.applier.undo(PASSWORD, "photos", "one", [])
        self.assertEqual(len(self.record.epic("photos").events), events)

    # @spec APPLY-050, APPLY-051
    def test_restarts(self):
        self.merged(self.change("sleep 0.3"))
        self.apply()
        self.restart()
        self.settled()
        self.assertEqual(self.on(), "applied")
        self.applier.undo(PASSWORD, "photos", "one", [])
        self.settled()
        with mock.patch.object(apply.wire, "ask", side_effect=[{"problem": None}, apply.wire.Broken("cut off")]):  # the desk ends before it was handed over
            self.applier.apply(PASSWORD, "photos", "one", json.loads('"%s"' % hashlib.sha256(apply.package_of(self.runner.lab, "photos", self.record.epic("photos").walks["one"]).encode()).hexdigest()))
        self.assertEqual(self.on(), "applying")
        self.restart()
        self.settled()
        self.assertEqual((self.on(), self.last()["kind"]), ("to-apply", "not-applied"))
        self.assertIn("not begun", self.last()["reason"])
        self.assertEqual(self.helper.void(self.applier.last(self.record.epic("photos").walks["one"], "applying"))["state"], "not-begun")

    # @spec APPLY-015
    def test_set_aside(self):
        self.merged(self.change())
        self.runner.add("photos", "one", "set-aside", by="owner")
        self.assertEqual((self.on(), page.waiting(self.record.epic("photos"), self.runner)), ("set-aside", [{"walk": None, "label": "close", "text": "Every walk is merged."}]))
        self.apply()
        self.settled()
        self.assertEqual(self.on(), "applied")


class Watching(Base):
    # @spec APPLY-050, APPLY-010
    def test_the_desk_writes_the_end_down(self):
        self.merged(self.change("echo 'a\u00a0b'; sleep 0.2", **{}))
        self.record.close()
        desk = Desk(self.state, repos(self.repo), os.getuid(), 2 ** 31 - 7)
        self.addCleanup(desk.record.close)
        desk.applier.socket = str(self.top / "root.sock")
        desk.ending = False
        threading.Thread(target=desk.watch, daemon=True).start()
        self.addCleanup(setattr, desk, "ending", True)
        shown = page.machine(desk, "photos", "one")
        self.assertIn("a⟨U+00A0⟩b", shown["do"])
        self.assertEqual(shown["files"], [])
        desk.apply("photos", "one", shown["package"], PASSWORD)
        end = time.monotonic() + 15
        while desk.record.epic("photos").walks["one"].machine != "applied" and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(desk.record.epic("photos").walks["one"].machine, "applied")


class Events(unittest.TestCase):
    # @spec APPLY-052
    def test_the_table_is_the_designs(self):
        """The design's table of events is what the record goes by."""
        from lid_homelab.record import MACHINE_EVENTS
        text = (Path(__file__).resolve().parent.parent / "docs/intent/apply/apply-design.md").read_text()
        rows = [[c.strip() for c in line.strip("|").split("|")] for line in text.split("## What the record says")[1].split("## ")[0].splitlines() if line.startswith("| `")]
        found = {kind.strip("`"): (set(x.strip("` ") for x in adds.split(",") if x.strip()), set(x.strip("` ") for x in start.split(",")), to.strip("`")) for kind, adds, start, to in rows if kind != "`merged`"}
        self.assertEqual(found, {kind: (set(adds), set(start), to) for kind, (adds, start, to) in MACHINE_EVENTS.items()})
