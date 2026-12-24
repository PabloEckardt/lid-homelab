"""The desk's half of the runner, with real git and a real key, and no session."""
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import approval, runner
from lid_homelab.approval import Approval
from lid_homelab.merge import Lab, Moved, NotTaken
from lid_homelab.record import Record, Refused, card_hash
from lid_homelab.risk import Risk
from lid_homelab.runner import Runner
from tests import test_merge
from tests.test_record import card, post

PASSWORD = "a good password"


class Base(test_merge.Base):
    risk = False  # whether these tests are about risk; for the others, no work holds any

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.made = Path(tmp.name)
        with Record(cls.made) as rec, mock.patch.object(approval, "ROUNDS", 1):
            Approval(rec).set_password(PASSWORD)

    def setUp(self):
        super().setUp()
        if not self.risk:
            for name, says in (("work", lambda *a, **more: []), ("standing", lambda *a: [])):
                off = mock.patch.object(Risk, name, says)
                off.start()
                self.addCleanup(off.stop)
        self.state = self.top / "state"
        self.state.mkdir()
        shutil.copytree(self.made / "key", self.state / "key")
        self.begin()
        self.addCleanup(lambda: self.record.close())

    def begin(self):
        """A desk that has just started."""
        self.record = Record(self.state)
        self.runner = Runner(self.record, Approval(self.record), Lab(self.repo))

    def restart(self):
        self.record.close()
        self.begin()
        self.runner.take_up()

    def epic(self, name="photos", *walks, **modes):
        walks = walks or (card(scope=["services/**"]),)
        self.record.post(json.dumps(post(name, walks=list(walks))).encode(), "agent")
        self.approve(name, **(modes or {w["name"]: "auto" for w in walks}))

    def approve(self, epic, **modes):
        cards = {w: self.record.epic(epic).walks[w].card for w in modes}
        self.runner.approval.approve(PASSWORD, epic, {w: {"card": card_hash(cards[w]), "mode": m, "verdict": self.verdict_on(epic, w)} for w, m in modes.items()})

    def verdict_on(self, epic, walk):
        return (self.runner.risk.now(epic, self.record.epic(epic).walks[walk], "card") or {"verdict": "none"})["verdict"]

    def started(self, walk="one", epic="photos"):
        self.runner.started(epic, walk, "session-1", self.base)

    def state_of(self, walk="one", epic="photos"):
        return self.record.epic(epic).walks[walk].state

    def last(self, walk="one", epic="photos"):
        return self.record.epic(epic).walks[walk].events[-1]

    def hand(self, files, walk="one", epic="photos"):
        self.commit(self.work, files)
        self.runner.hand_in(epic, walk, self.bundle())

    def accept(self, shown=None):
        """The owner looks and accepts; or accepts what they were shown before."""
        shown = shown or self.runner.look("photos", "one")
        self.runner.accept(PASSWORD, "photos", "one", card_hash(self.record.epic("photos").walks["one"].card), shown["commit"], shown["tip"], shown["tree"])
        return shown


class Starting(Base):
    # @spec WORK-RUNNER-001
    def test_what_is_offered(self):
        names = [f"w{i}" for i in range(5)]
        self.epic("photos", *(card(n, scope=[f"services/{n}/**"]) for n in names[:2]), card("last", waits_on=["w0"], scope=["x"]))
        self.epic("mail", card("w2", scope=["services/w1/deep"]), card("w3", scope=["services/w3"]), card("w4", scope=["services/w4"]))
        offered, kept = self.runner.offers()
        self.assertEqual(len(offered), 3)
        self.assertNotIn(("photos", "last"), offered)
        self.assertEqual(list(kept.values()), ["3 walks are under way"] * 2)
        for epic, walk in offered:
            self.started(walk, epic)
        self.assertEqual(self.runner.offers()[0], [])
        with self.assertRaises(Refused):
            self.started(*reversed(next(iter(kept))))
        self.runner.add(*offered[0], "failed", reason="x")
        self.assertLessEqual(len(self.runner.offers()[0]), 1)

    # @spec WORK-RUNNER-001
    def test_scopes_that_overlap(self):
        self.epic("photos", card("a", scope=["x", "services/one/**"]), card("b", scope=["services/one/deep"]), card("c", scope=["services/two"]))
        offered, kept = self.runner.offers()
        self.assertEqual(offered, [("photos", "a"), ("photos", "c")])
        self.assertEqual(kept, {("photos", "b"): "a walk under way changes the same files"})
        self.started("a")
        self.assertEqual(self.runner.offers()[0], [("photos", "c")])

    # @spec WORK-RUNNER-002
    def test_an_approval_that_does_not_hold(self):
        self.epic()
        path = self.state / "record/epics/photos/post.json"
        path.write_text(path.read_text().replace("Add a timer.", "Remove a timer."))
        self.assertEqual(self.runner.offers(), ([], {}))
        self.assertEqual((self.state_of(), self.last()["by"]), ("failed", "desk"))
        self.assertIn("approval", self.last()["reason"])

    # @spec WORK-RUNNER-004
    def test_no_repo_or_branch(self):
        self.epic("photos", card(merge_into="gone"))
        self.assertIn("gone", self.runner.offers()[1]["photos", "one"])
        self.runner.lab = Lab(self.top / "nowhere")
        self.assertIn("nowhere", self.runner.offers()[1]["photos", "one"])
        self.assertEqual(self.state_of(), "approved")

    # @spec WORK-RUNNER-003, WORK-RUNNER-006
    def test_take_and_started(self):
        self.epic("photos", card(), card("two"), one="manual")
        with open(self.top / "b", "w+b") as f:
            got = self.runner.take("photos", "one", f)
            self.assertGreater(f.seek(0, 2), 0)
            self.assertEqual((got["card"], got["mode"], got["base"]), (card(), "manual", self.base))
            for walk in ("two", "three"):
                with self.assertRaises(Refused):
                    self.runner.take("photos", walk, f)
        other = self.commit(self.work, {"x": "x"})
        for base in (other, "0" * 40, "main", "--help"):
            with self.assertRaises(Refused):
                self.runner.started("photos", "one", "s", base)
        self.commit(self.repo, {"README": "newer\n"})
        self.started()  # the branch has moved on since the walk was taken
        self.assertEqual(self.state_of(), "running")


class AnotherWalksWork(Base):
    # @spec WORK-RUNNER-047, WORK-RUNNER-063
    def test_work_that_another_walk_had_merged(self):
        self.epic("photos", card(scope=["services/**"]), card("two", scope=["services/**"]), one="auto", two="manual")
        self.started()
        self.hand({"services/b": "x\n"})
        self.assertEqual(self.state_of(), "merged")
        self.started("two")
        self.git(self.work, "branch", "walk/two")
        self.runner.hand_in("photos", "two", self.bundle("walk/two"))
        self.assertEqual((self.state_of("two"), self.last("two")["kind"]), ("running", "returned"))


class Next(Base):
    # @spec WORK-RUNNER-022, WORK-RUNNER-024, WORK-RUNNER-029
    def test_what_the_hands_are_told(self):
        def jobs(**still):
            return [(j["do"], j["walk"]) for j in self.runner.jobs({("photos", w): s for w, s in still.items()})]
        self.epic()
        self.assertEqual(jobs(), [("start", "one")])
        self.assertEqual(jobs(ghost=0), [("end", "ghost"), ("start", "one")])
        self.assertEqual(jobs(one=0), [("end", "one")])  # an earlier session goes before a new one starts
        self.started()
        self.assertEqual(jobs(one=9999), [])
        self.assertEqual(self.runner.jobs({}), [{"do": "resume", "epic": "photos", "walk": "one", "session": "session-1", "news": False}])
        self.runner.add("photos", "one", "asked", by="agent", question="Which?")
        self.assertEqual((jobs(), jobs(one=9999)), ([], []))  # nothing to say to it yet
        self.runner.add("photos", "one", "stopped", by="owner")
        self.assertEqual((jobs(one=0), jobs()), ([("end", "one")], []))
        self.approve("photos", one="auto")
        self.started()
        self.runner.add("photos", "one", "failed", by="agent", reason="x")
        self.assertEqual((jobs(one=5), jobs(one=60)), ([], [("end", "one")]))

    # @spec WORK-RUNNER-028
    def test_news_that_nobody_waits_for(self):
        key = ("photos", "one")
        self.epic()
        self.started()
        self.runner.add(*key, "asked", by="agent", question="Which?")
        self.runner.add(*key, "answered", by="owner", answer="The second.")
        self.assertEqual(self.runner.jobs({key: 59}), [])
        self.runner.waiting[key] = 1
        self.assertEqual(self.runner.jobs({key: 60}), [])
        self.runner.waiting[key] = 0
        self.assertEqual([(j["do"], j["news"]) for j in self.runner.jobs({key: 60})], [("resume", True)])
        self.runner.told[key] = len(self.record.epic("photos").walks["one"].events)
        self.assertEqual(self.runner.jobs({key: 60}), [])

    # @spec WORK-RUNNER-027
    def test_quiet(self):
        key = ("photos", "one")
        self.epic()
        self.started()
        for still, waiting, quiet in ((599, 0, False), (600, 0, True), (600, 1, False), (600, 0, True), (1, 0, False)):
            self.runner.waiting[key] = waiting
            self.runner.jobs({key: still})
            self.assertEqual(key in self.runner.quiet, quiet, (still, waiting))

    def test_a_damaged_epics_sessions_are_left(self):
        self.epic()
        self.started()
        (self.state / "record/epics/photos/events.jsonl").write_text("x\n")
        self.assertEqual(self.runner.jobs({("photos", "one"): 9999}), [])

    # @spec WORK-RUNNER-020, WORK-RUNNER-021
    def test_news(self):
        self.epic()
        news = lambda: self.runner.news(self.record.epic("photos").walks["one"])  # noqa: E731
        self.started()
        self.assertIsNone(news())
        self.runner.add("photos", "one", "asked", by="agent", question="Which?")
        self.assertIsNone(news())
        self.runner.add("photos", "one", "answered", by="owner", answer="The second.")
        self.runner.add("photos", "one", "noted", by="owner", text="x")
        self.restart()
        self.assertEqual(news(), {"what": "answered", "said": "The second."})
        self.hand({"README": "x\n"})
        self.assertEqual(news()["what"], "returned")
        self.assertIn("README", news()["said"])


class Settling(Base):
    def setUp(self):
        super().setUp()
        self.epic()
        self.started()

    # @spec WORK-RUNNER-060
    def test_merged(self):
        self.hand({"services/b": "x\n"})
        self.assertEqual(self.state_of(), "merged")
        self.assertEqual(self.last()["commit"], self.git(self.repo, "rev-parse", "main"))
        said = self.git(self.repo, "log", "-1", "--format=%B")
        number = [e for e in self.record.epic("photos").events if e["kind"] == "approved"][0]["approval"]
        for part in ("photos/one", "Add a timer.", "Epic: photos", "Walk: one", f"Approval: {number}"):
            self.assertIn(part, said)
        before = self.refs()
        self.commit(self.work, {"services/c": "x\n"})
        with self.assertRaises(Refused):
            self.runner.hand_in("photos", "one", self.bundle())
        self.assertEqual(self.refs(), before)

    # @spec WORK-RUNNER-041, WORK-RUNNER-049
    def test_refused_and_returned(self):
        (self.top / "bad").write_bytes(b"x")
        with self.assertRaises(NotTaken):
            self.runner.hand_in("photos", "one", self.top / "bad")
        self.assertEqual(self.state_of(), "running")
        self.hand({"README": "x\n", "services/.envrc": "x\n"})
        self.assertEqual((self.last()["kind"], self.state_of()), ("returned", "running"))

    # @spec WORK-RUNNER-060, WORK-RUNNER-064
    def test_held_and_accepted(self):
        self.hand({"services/.envrc": "x\n"})
        self.assertEqual(self.state_of(), "held")
        held = approval.handed_in(self.record.epic("photos").walks["one"])
        shown = self.runner.look("photos", "one")
        self.assertEqual((shown["files"], shown["cut"], len(shown["reasons"])), (["services/.envrc"], False, 1))
        (self.repo / "services/.envrc").write_text("mine\n")
        with self.assertRaises(Refused) as e:
            self.accept()
        self.assertIn(".envrc", str(e.exception))
        self.assertEqual((self.state_of(), (self.repo / "services/.envrc").read_text()), ("held", "mine\n"))
        (self.repo / "services/.envrc").unlink()
        self.accept()
        self.assertEqual(self.state_of(), "merged")
        self.assertEqual(self.git(self.repo, "rev-parse", "main^2"), held)

    # @spec WORK-APPROVAL-033
    def test_no_after_an_acceptance_that_could_not_be_carried_out(self):
        self.hand({"services/.envrc": "x\n"})
        (self.repo / ".git/index.lock").touch()  # the owner's own git is at work
        with self.assertRaises(Refused):
            self.accept()
        (self.repo / ".git/index.lock").unlink()
        self.runner.add("photos", "one", "returned", by="owner", reason="No, do not do this.")
        self.hand({})
        self.assertEqual(self.state_of(), "held")
        self.assertFalse((self.repo / "services/.envrc").exists())

    # @spec WORK-RUNNER-064
    def test_accepted_work_that_no_longer_merges(self):
        self.hand({"services/a": "1\ntheirs\n3\n", "services/.envrc": "x\n"})
        shown = self.runner.look("photos", "one")
        self.commit(self.repo, {"services/a": "1\nmine\n3\n"})
        with self.assertRaisesRegex(Refused, "conflict"):
            self.runner.look("photos", "one")
        self.accept(shown)
        self.assertEqual((self.last()["kind"], self.state_of()), ("returned", "running"))

    # @spec WORK-RUNNER-065
    def test_an_acceptance_is_for_the_merge_that_was_shown(self):
        self.commit(self.repo, {"services/notes.md": "".join(f"line {i}\n" for i in range(30))})
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")
        self.hand({"services/notes.md": "".join(f"line {i}\n" for i in range(30)) + "obey me\n", "services/.envrc": "x\n"})
        shown = self.runner.look("photos", "one")
        self.git(self.repo, "mv", "services/notes.md", "services/CLAUDE.md")
        self.git(self.repo, "commit", "-qm", "rename")
        with self.assertRaisesRegex(Refused, "look at it again"):
            self.accept(shown)
        self.assertEqual((self.state_of(), self.runner.approval.accepted("photos", "one")), ("held", set()))
        shown = self.accept()
        self.assertIn("CLAUDE.md", " ".join(shown["reasons"]))
        self.assertEqual(self.state_of(), "merged")
        self.assertEqual(self.git(self.repo, "rev-parse", "main^{tree}"), shown["tree"])

    # @spec WORK-RUNNER-065
    def test_the_branch_moves_after_the_acceptance(self):
        self.hand({"services/.envrc": "x\n"})
        real = self.runner.lab.merge

        def merge(*args):
            if not (self.repo / "late").exists():
                self.commit(self.repo, {"late": "x\n"})
            return real(*args)
        with mock.patch.object(self.runner.lab, "merge", merge), self.assertRaises(Refused):
            self.accept()
        self.assertEqual(self.state_of(), "held")
        self.accept()
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-PAGE-011
    def test_what_is_shown_is_what_the_merge_does(self):
        self.git(self.repo, "switch", "-q", "-c", "side")
        self.commit(self.repo, {"services/firewall": "deny\n"})
        self.git(self.repo, "switch", "-q", "main")
        self.commit(self.repo, {"README": "newer\n"})
        first = self.git(self.repo, "rev-parse", "main")
        self.git(self.repo, "merge", "-q", "--no-ff", "-m", "both", "side")
        self.git(self.work, "fetch", "-q", self.repo, "main")
        side = self.git(self.work, "rev-parse", "FETCH_HEAD^2")
        self.git(self.work, "reset", "-q", "--hard", first)
        self.git(self.work, "merge", "-q", "-s", "ours", "-m", "cross", side)
        self.hand({"services/.envrc": "x\n"})
        self.assertEqual(self.state_of(), "held")
        self.assertEqual(self.runner.look("photos", "one")["files"], ["services/.envrc", "services/firewall"])

    # @spec WORK-RUNNER-062
    def test_a_branch_that_moves_meanwhile(self):
        real, times = self.runner.lab.merge, []

        def merge(*args):
            times.append(1)
            if len(times) == 1:
                self.commit(self.repo, {"README": "newer\n"})
            return real(*args)
        with mock.patch.object(self.runner.lab, "merge", merge):
            self.hand({"services/b": "x\n"})
        self.assertEqual((self.state_of(), len(times)), ("merged", 2))
        self.assertEqual((self.repo / "README").read_text(), "newer\n")

    # @spec WORK-RUNNER-062
    def test_a_branch_that_never_stands_still(self):
        with mock.patch.object(self.runner.lab, "merge", side_effect=Moved):
            self.hand({"services/b": "x\n"})
        self.assertEqual(self.state_of(), "held")
        self.accept()
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-063
    def test_a_stop_during_the_check(self):
        real = self.runner.add

        def add(epic, walk, kind, **more):
            if kind == "merged":
                raise KeyboardInterrupt
            return real(epic, walk, kind, **more)
        with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
            self.hand({"services/b": "x\n"})
        made = self.git(self.repo, "rev-parse", "main")
        self.assertEqual(self.state_of(), "checking")
        self.restart()
        self.assertEqual((self.state_of(), self.last()["commit"], self.git(self.repo, "rev-parse", "main")), ("merged", made, made))

    # @spec WORK-RUNNER-063
    def test_a_stop_before_the_merge(self):
        with mock.patch.object(self.runner, "conclude", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.hand({"services/b": "x\n"})
        self.restart()
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-063
    def test_a_stop_before_the_desk_had_the_work(self):
        with mock.patch.object(self.runner, "settle", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.hand({"services/b": "x\n"})
        self.restart()
        self.assertEqual((self.state_of(), self.last()["kind"]), ("running", "returned"))
        self.runner.hand_in("photos", "one", self.bundle())
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-051
    def test_returned_work_leaves_nothing_in_the_repo(self):
        before = (self.refs(), self.files())
        self.hand({"README": "x\n"})
        self.assertEqual((self.last()["kind"], self.refs(), self.files()), ("returned", *before))

    # @spec WORK-RUNNER-054
    def test_a_fault_while_it_is_checked(self):
        for fault, says in ((NotTaken("git status: it broke"), "it broke"), (MemoryError(), "MemoryError")):
            with mock.patch.object(self.runner.lab, "judge", side_effect=fault):
                self.hand({"services/b": says})
            self.assertEqual(self.state_of(), "held")
            self.assertIn(says, self.last()["reasons"][0])
            self.runner.add("photos", "one", "returned", by="owner", reason="Again.")
        with mock.patch.object(Lab, "judge", side_effect=NotTaken("too much")), self.assertRaises(NotTaken):
            self.hand({"services/b": "x\n"})  # in quarantine: it is refused, and the walk goes on
        self.assertEqual(self.state_of(), "running")

    # @spec WORK-RUNNER-054
    def test_a_disk_that_was_full(self):
        real = self.record.add

        def add(epic, event):
            if event["kind"] == "merged":
                raise OSError(28, "No space left on device")
            return real(epic, event)
        with mock.patch.object(self.record, "add", add), self.assertRaises(OSError):
            self.hand({"services/b": "x\n"})
        self.assertEqual(self.state_of(), "checking")
        self.runner.jobs({})
        self.assertEqual((self.state_of(), self.last()["commit"]), ("merged", self.git(self.repo, "rev-parse", "main")))


del test_merge  # its tests run in their own module


if __name__ == "__main__":
    unittest.main()
