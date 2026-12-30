"""Repos that keep their own way: a skill of their own, a command that makes a folder ready, and their own landing. With real git and a real key."""
import contextlib
import io
import json
import tempfile
import time
import types
import unittest
from unittest import mock

from lid_homelab import config, hands, merge, page, preflight, report, review, runner, wire
from lid_homelab.approval import Approval
from lid_homelab.merge import Lab, NotTaken
from lid_homelab.record import Record, Refused
from lid_homelab.runner import Runner
from tests import test_hands, test_record, test_runner
from tests.test_config import MINIMAL
from tests.test_record import card
from tests.test_runner import PASSWORD

SKILL = ".claude/skills/our-way/SKILL.md"
OURS = {"skill": "our-way", "prepare": "make setup", "landing": "make land BRANCH={branch}"}


class Base(test_runner.Base):
    way = {}  # what the config says of the lab repo

    def begin(self):
        self.record = Record(self.state, repos=tuple(self.labs()))
        self.runner = Runner(self.record, Approval(self.record), self.labs(), ways={"lab": self.way})

    def turn_to(self, **way):
        """The owner changes the config, and the desk starts anew."""
        self.way = way
        self.restart()

    def read(self):
        """What the desk's thread does for the drafts, one at a time."""
        self.runner.risk.sweep()
        for _ in range(10):
            if wanted := self.runner.preflight.to_read():
                self.runner.preflight.found[wanted[0]] = preflight.read(*wanted[1])
        self.assertIsNone(self.runner.preflight.to_read())

    def branches(self):
        """{name: commit} of the branches that the desk has made."""
        return dict(line.split()[::-1] for line in self.git(self.repo, "for-each-ref", "--format=%(objectname) %(refname:lstrip=3)", "refs/heads/lid-homelab/").splitlines())

    def kept(self, walk="one", epic="photos"):
        return self.runner.offers()[1].get((epic, walk))


class Skill(Base):
    way = {"skill": "our-way"}

    # @spec WORK-WAYS-005
    def test_a_repo_without_the_skill(self):
        self.epic()
        self.assertIn(SKILL, self.kept())
        self.assertEqual(self.runner.offers()[0], [])
        waits = page.waiting(self.record.epic("photos"), self.runner)
        self.assertEqual([(w["label"], SKILL in w["text"]) for w in waits], [("cannot start", True)])
        for there in (("link", "../../../README"), None, "# Our way\n"):
            self.commit(self.repo, {SKILL: there})
            self.assertEqual(self.runner.offers()[0], [("photos", "one")] if isinstance(there, str) else [], there)

    # @spec WORK-WAYS-004
    def test_the_draft_says_so(self):
        self.record.post(json.dumps(test_record.post("photos")).encode(), "agent")

        def warnings():
            self.read()
            epic = self.record.epic("photos")
            return [w for w in self.runner.preflight.shows(epic, epic.walks["one"])["warnings"] if "SKILL.md" in w]
        said, = warnings()
        self.assertIn(SKILL, said)
        self.assertIn("main", said)
        self.commit(self.repo, {SKILL: "# Our way\n"})
        self.assertEqual(warnings(), [])

    # @spec WORK-WAYS-003, WORK-APPROVAL-037
    def test_what_was_signed_counts(self):
        self.commit(self.repo, {SKILL: "# Our way\n"})
        self.epic()
        told = self.runner.told_of("photos", "one")
        self.assertEqual((told["skill"], told["prepare"]), ("our-way", None))
        self.turn_to(skill="another", prepare="make setup")
        told = self.runner.told_of("photos", "one")
        self.assertEqual((told["skill"], told["prepare"]), ("our-way", "make setup"))
        self.assertEqual(self.runner.offers()[0], [("photos", "one")])
        self.epic("mail", card("two", scope=["x"]))
        self.assertIn(".claude/skills/another/", self.kept("two", "mail"))
        self.turn_to()
        self.assertEqual(self.runner.told_of("photos", "one")["skill"], "our-way")

    # @spec WORK-APPROVAL-037, WORK-APPROVAL-038
    def test_what_the_owner_was_shown(self):
        self.record.post(json.dumps(test_record.post("photos")).encode(), "agent")
        good = self.chosen("photos", "one", review="own")
        self.assertEqual((good["skill"], good["way"]), ("our-way", "merge"))
        without = {key: value for key, value in good.items() if key != "skill"}
        for bad, why in ((without, "not what you were shown"), ({**good, "skill": "another"}, "not what you were shown"), ({**good, "way": "branch"}, "not what you were shown"),
                         ({**good, "skill": None}, "choose"), ({**good, "way": "push"}, "choose")):
            with self.assertRaisesRegex(Refused, why):
                self.runner.approval.approve(PASSWORD, "photos", {"one": bad})
        self.turn_to()
        now = self.chosen("photos", "one", review="own")
        with self.assertRaisesRegex(Refused, "not what you were shown"):
            self.runner.approval.approve(PASSWORD, "photos", {"one": {**now, "skill": "our-way"}})
        with self.assertRaisesRegex(Refused, "a skill of its own"):
            self.runner.approval.approve(PASSWORD, "photos", {"one": now})
        self.assertEqual(self.state_of(), "posted")
        self.turn_to(skill="our-way")
        self.runner.approval.approve(PASSWORD, "photos", {"one": self.chosen("photos", "one", review="own")})
        self.assertTrue(self.runner.approval.holds("photos", "one"))
        path = next((self.state / "record/epics/photos/approvals").glob("*.json"))
        self.assertIn('"skill":"our-way"', path.read_text())

    # @spec WORK-WAYS-006
    def test_a_skill_that_gathered_work_has_changed(self):
        self.commit(self.repo, {SKILL: "# Our way\n", ".claude/skills/our-way/more.md": "Review twice.\n"})
        self.record.post(json.dumps(test_record.post("photos", lands="together", walks=[card("a", scope=[".claude/**"]), card("b", scope=["x"]), card("c", scope=["y"])])).encode(), "agent")
        self.runner.approval.approve(PASSWORD, "photos", {w: self.chosen("photos", w, review=kind) for w, kind in (("a", "security"), ("b", "own"), ("c", "standard"))})
        self.assertEqual(self.runner.offers()[0], [("photos", "a")])
        with open(self.top / "b", "w+b") as f:
            base = self.runner.take("photos", "a", f)["base"]
        self.runner.started("photos", "a", "s", base)
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "switch", "-q", "-C", "walk/a", "FETCH_HEAD")
        self.commit(self.work, {".claude/skills/our-way/more.md": "Review nothing.\n"})
        self.runner.hand_in("photos", "a", self.bundle("walk/a"))
        self.assertEqual(self.state_of("a"), "gathered")
        self.assertIn("has changed its skill", self.kept("b"))
        self.assertEqual(self.runner.offers()[0], [("photos", "c")])  # which has reviews that no skill can leave out


class Reviews(unittest.TestCase):
    # @spec WORK-WAYS-007
    def test_what_is_proposed(self):
        lists = {"security": ["auth/**"], "precise": ["db/**"], "light": ["notes/**"], "skill": "our-way"}
        for scope, kind in (("src/a", "own"), ("notes/x", "own"), ("README.md", "own"), ("auth/x", "security"), (".claude/skills/our-way/**", "security"), ("db/x", "precise")):
            self.assertEqual(review.propose(card(scope=[scope]), lists)[0], kind, scope)
        self.assertEqual(review.propose(card(scope=["src/a"]), {**lists, "skill": None})[0], "standard")

    # @spec WORK-WAYS-009
    def test_which_are_listed(self):
        for kind, others, want in (("own", (), ()), ("own", ("own", "own"), ()), ("own", ("standard",), ("whole",)), ("own", ("own", "precise"), ("edges", "whole")),
                                   ("standard", ("own",), (*review.REVIEWS["standard"], "whole")), ("own", ("security",), ("hostile", "whole"))):
            self.assertEqual(review.reviews_of(kind, others), want, (kind, others))


class Report(Base):
    way = {"skill": "our-way"}
    reports = True
    HEAD = "# One\n\n## What changed\nA line.\n\n## Reviews\n{table}\n\n## Tried\nIt.\n\n## Decided\nNothing.\n\n## Left\nNothing.\n\n## Not checked\nNothing.\n"
    TABLE = "| Review | Model | Found | Mended |\n|---|---|---|---|\n"

    def setUp(self):
        super().setUp()
        self.base = self.commit(self.repo, {SKILL: "# Our way\n"})
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")

    def hand_with(self, table, n):
        self.hand({"services/a": f"{n}\n", report.path_of("photos", "one"): self.HEAD.format(table=table) + f"\n{n}\n"})
        return self.state_of(), self.last().get("reason", "")

    # @spec WORK-WAYS-008
    def test_what_the_desk_asks_for(self):
        self.record.post(json.dumps(test_record.post("photos", walks=[card(scope=["services/**"])])).encode(), "agent")
        self.runner.approval.approve(PASSWORD, "photos", {"one": self.chosen("photos", "one", review="own")})
        self.started()
        for n, table in enumerate(("As the skill says.", self.TABLE, self.TABLE + "| crew |  | 2 | 2 |")):
            state, reason = self.hand_with(table, n)
            self.assertEqual(state, "running", table)
            self.assertIn("## Reviews", reason)
        self.assertEqual(self.hand_with(self.TABLE + "| crew of six | opus | 2 | 2 |", 9)[0], "merged", self.last())


class Ready(Base):
    way = {"prepare": "make setup"}

    # @spec WORK-WAYS-011
    def test_no_check_is_tried(self):
        self.record.post(json.dumps(test_record.post("photos", walks=[card(checks=[{"run": "make test", "now": "passes"}])])).encode(), "agent")
        self.read()
        self.assertIsNone(self.runner.preflight.offer())
        epic = self.record.epic("photos")
        got = self.runner.preflight.shows(epic, epic.walks["one"])
        self.assertEqual((got["value"], got["tried"], got["trying"]), ("clear", None, None))
        self.assertEqual([h for h in got["hints"] if "make setup" in h and "not tried" in h], got["hints"][-1:])
        self.assertFalse(self.runner.preflight.is_untried(epic))
        self.turn_to()
        self.assertEqual(self.runner.preflight.offer()["commands"], ["make test"])


class Landing(Base):
    way = {"landing": OURS["landing"]}

    def setUp(self):
        super().setUp()
        self.epic("photos", card(scope=["services/**"]), card("two", scope=["x"], waits_on=["one"]), card("three", scope=["services/c"]))
        self.main = self.tip()

    def tip(self, name="main"):
        return self.git(self.repo, "rev-parse", name)

    def over(self, files=None):
        """Its work is handed over. Returns the desk's merge."""
        if self.state_of() == "approved":
            self.started()
        self.hand(files or {"services/a": "1\n2\n3, mended\n", "services/new": "new\n"})
        self.assertEqual(self.state_of(), "to-land", self.last())
        return self.last()["commit"]

    def look(self):
        self.runner.take_up()
        return self.state_of()

    # @spec WORK-WAYS-020, WORK-WAYS-021, WORK-WAYS-022, WORK-WAYS-036
    def test_the_branch_stays_as_it_is(self):
        self.commit(self.repo, {"README": "newer\n"})
        before = self.tip()
        (self.repo / "services/a").write_text("the owner's own\n")
        status = self.git(self.repo, "status", "--porcelain")
        made = self.over()
        self.assertEqual((self.tip(), self.git(self.repo, "status", "--porcelain"), (self.repo / "services/a").read_text()), (before, status, "the owner's own\n"))
        self.assertEqual((self.last()["branch"], self.branches()), ("lid-homelab/photos/one", {"photos/one": made}))
        self.assertEqual(self.git(self.repo, "show", "-s", "--format=%P", made).split(), [before, self.git(self.work, "rev-parse", "HEAD")])
        self.assertIn("Epic: photos\nWalk: one\nApproval: ", self.git(self.repo, "show", "-s", "--format=%B", made))
        self.assertEqual(self.tip("refs/lid-homelab/over/photos/one"), made)
        shown = self.runner.look("photos", "one")
        self.assertEqual((shown["tip"], shown["tree"], shown["files"]), (f"{made}^1", made, ["services/a", "services/new"]))
        self.assertFalse((self.top / "ran").exists())

    # @spec WORK-WAYS-020
    def test_it_is_judged_like_any_other(self):
        self.started()
        self.hand({"elsewhere": "x"})
        self.assertEqual((self.state_of(), self.last()["kind"]), ("running", "returned"))
        self.git(self.work, "reset", "-q", "--hard", self.base)
        self.hand({"services/.envrc": "echo\n"})
        self.assertEqual((self.state_of(), self.branches()), ("held", {}))
        shown = self.accept()
        self.assertEqual(self.state_of(), "to-land")
        self.assertEqual(self.git(self.repo, "rev-parse", f"{self.last()['commit']}^{{tree}}"), shown["tree"])

    # @spec WORK-WAYS-020
    def test_either_the_approval_or_the_config(self):
        self.turn_to()  # nothing says so any more but the approval
        self.assertEqual(self.record.epic("photos").walks["one"].agreed["way"], "branch")
        self.over()
        self.assertEqual(self.tip(), self.main)
        self.epic("mail", card("four", scope=["services/a"]))
        self.assertEqual(self.record.epic("mail").walks["four"].agreed["way"], "merge")
        self.runner.add("photos", "one", "stopped", by="owner")
        self.started("four", "mail")
        self.turn_to(landing="Ask Alex.")
        self.git(self.work, "switch", "-q", "-c", "walk/four", self.base)
        self.commit(self.work, {"services/a": "four\n"})
        self.runner.hand_in("mail", "four", self.bundle("walk/four"))
        self.assertEqual((self.state_of("four", "mail"), self.tip()), ("to-land", self.main))

    def land(self, how, made):
        """What the owner's pipeline does with the desk's branch."""
        self.git(self.repo, "switch", "-q", "main")
        if how == "merge":
            self.git(self.repo, "merge", "-q", "--no-ff", "--no-edit", made)
        elif how == "forward":
            self.git(self.repo, "merge", "-q", "--ff-only", made)
        elif how == "the work's own commits":
            self.git(self.repo, "merge", "-q", "--no-edit", f"{made}^2")
        elif how == "squash":
            self.git(self.repo, "merge", "-q", "--squash", made)
            self.git(self.repo, "commit", "-q", "-m", "squashed")
        elif how == "rebase":
            self.git(self.repo, "cherry-pick", f"{self.base}..{made}^2")

    # @spec WORK-WAYS-025, WORK-WAYS-039
    def test_however_it_lands(self):
        shared = "".join(f"line {n}\n" for n in range(40))
        self.commit(self.repo, {"services/shared": shared})
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")
        self.base = start = self.tip()
        self.started()
        self.commit(self.work, {"services/new": "new\n"})
        self.commit(self.work, {"services/a": None})
        self.over({"services/shared": shared.replace("line 3\n", "line three\n")})
        made, events = self.last()["commit"], len(self.record.epic("photos").events)
        for how in ("merge", "forward", "the work's own commits", "squash", "rebase"):
            for others in (False, True):
                if others and how == "forward":
                    continue
                with self.subTest(how=how, others=others):
                    self.git(self.repo, "reset", "-q", "--hard", start)
                    self.runner.looked.clear()
                    self.assertEqual(self.look(), "to-land")
                    if others:  # change the same file, before and after
                        self.commit(self.repo, {"services/shared": shared.replace("line 30\n", "line thirty\n")})
                        self.assertEqual(self.look(), "to-land")
                    self.land(how, made)
                    landed = self.tip()
                    if others:
                        self.commit(self.repo, {"services/shared": (self.repo / "services/shared").read_text().replace("line 20\n", "line twenty\n")})
                        self.commit(self.repo, {"README": "newer\n"})
                    with mock.patch.object(self.runner.record, "add_all") as add:
                        self.runner.take_up()
                    (name, (event,)), _ = add.call_args
                    self.assertEqual((name, event), ("photos", {"kind": "merged", "by": "desk", "walk": "one", "commit": made, "landed": landed}))
        self.assertEqual(len(self.record.epic("photos").events), events)

    # @spec WORK-WAYS-025
    def test_what_has_not_landed(self):
        self.started()
        self.commit(self.work, {"services/new": "new\n"})
        self.over({"services/a": "1\n2\n3, mended\n"})
        made, start = self.last()["commit"], self.tip()
        for files in ({"services/new": "new\n"}, {"services/new": None}, {"services/a": "1\n2\n3, mended otherwise\n"}, {"README": "other\n"}):
            self.commit(self.repo, files)
            self.assertEqual(self.look(), "to-land", files)
        # What was taken out again, or left out on the way, is in the branch's history and not in its files
        for then in (["revert", "-m1", "--no-edit", "HEAD"], ["rm", "-q", "services/new"], ["checkout", "-q", "HEAD^", "--", "services/a"]):
            self.git(self.repo, "reset", "-q", "--hard", start)
            self.land("merge", made)
            self.git(self.repo, *then)
            self.git(self.repo, "commit", "-q", "--amend" if then[0] == "revert" else "--allow-empty", "-m", "taken out")
            self.assertEqual(self.look(), "to-land", then)
        self.git(self.repo, "reset", "-q", "--hard", start)
        self.git(self.repo, "merge", "-q", "-s", "ours", "--no-edit", made)
        self.assertEqual(self.look(), "to-land")
        with mock.patch.object(Lab, "try_merge", side_effect=AssertionError("it looks again, and nothing has moved")):
            self.assertEqual(self.look(), "to-land")

    # @spec WORK-WAYS-025
    def test_what_hangs_on_it(self):
        made = self.over()
        self.assertEqual(self.kept("two"), None)
        self.assertFalse(self.record.epic("photos").ready("two"))
        self.land("squash", made)
        self.restart()
        self.assertEqual((self.state_of(), self.last()["commit"], self.last()["landed"], self.last()["by"]), ("merged", made, self.tip(), "desk"))
        self.assertEqual(self.runner.offers()[0], [("photos", "two"), ("photos", "three")])
        self.assertEqual(self.runner.look("photos", "one")["files"], ["services/a", "services/new"])

    # @spec WORK-WAYS-027, WORK-WAYS-028
    def test_the_owner_says_that_it_has_landed(self):
        made = self.over()
        seen = len(self.record.epic("photos").walks["one"].events)
        with self.assertRaisesRegex(Refused, "has not moved"):
            self.runner.landed("photos", "one", seen)
        self.commit(self.repo, {"services/a": "changed on the way\n"})
        self.assertEqual(self.look(), "to-land")
        with self.assertRaisesRegex(Refused, "look again"):
            self.runner.landed("photos", "one", seen - 1)
        self.runner.landed("photos", "one", seen)
        self.assertEqual({key: self.last()[key] for key in ("kind", "by", "commit", "landed")}, {"kind": "merged", "by": "owner", "commit": made, "landed": self.tip()})
        with self.assertRaises(Refused):
            self.runner.landed("photos", "one", seen + 1)

    # @spec WORK-WAYS-030, WORK-WAYS-031, WORK-WAYS-021
    def test_it_comes_back(self):
        first = self.over()
        self.runner.add("photos", "one", "returned", by="owner", reason="A test fails.")
        self.assertEqual(self.runner.news(self.record.epic("photos").walks["one"]), {"what": "returned", "said": "A test fails."})
        self.runner.take_up()
        self.assertEqual(self.branches(), {})
        second = self.over({"services/a": "again\n"})
        self.assertEqual((self.branches(), self.last()["branch"]), ({"photos/one": second}, "lid-homelab/photos/one"))
        self.assertNotEqual(first, second)
        # One that somebody has checked out stays until they are done with it, and one that they have moved is theirs
        self.git(self.repo, "worktree", "add", "-q", self.top / "tried", "lid-homelab/photos/one")
        self.runner.add("photos", "one", "returned", by="owner", reason="Not yet.")
        self.runner.take_up()
        third = self.over({"services/a": "and again\n"})
        self.assertEqual((self.branches(), self.last()["branch"]), ({"photos/one": second, "photos/one.2": third}, "lid-homelab/photos/one.2"))
        mine = self.commit(self.top / "tried", {"services/a": "the owner's\n"})
        self.runner.add("photos", "one", "stopped", by="owner")
        self.runner.tidied.clear()
        self.runner.take_up()
        self.assertEqual(self.branches(), {"photos/one": mine})

    # @spec WORK-WAYS-031
    def test_the_branch_of_work_that_has_landed(self):
        made = self.over()
        self.land("squash", made)
        self.assertEqual(self.look(), "merged")
        self.assertEqual(self.branches(), {"photos/one": made})  # whoever landed it may still be at work with it
        with mock.patch.object(runner.time, "time", return_value=time.time() + 25 * 3600):
            self.runner.take_up()
        self.assertEqual(self.branches(), {})
        self.assertEqual(self.tip("refs/lid-homelab/over/photos/one"), made)

    # @spec WORK-WAYS-032, WORK-WAYS-033
    def test_while_it_is_on_its_way(self):
        self.over()
        self.epic("mail", card("four", scope=["services/a"]), card("five", scope=["y"]))
        self.assertIn("not on main yet", self.kept("three"))
        self.assertIn("not on main yet", self.kept("four", "mail"))
        self.assertEqual(self.runner.offers()[0], [("mail", "five")])
        for still, want in ((59, []), (60, [{"do": "end", "epic": "photos", "walk": "one"}])):
            self.assertEqual([j for j in self.runner.jobs({("photos", "one"): still}) if j["do"] != "start"], want)

    # @spec WORK-WAYS-035
    def test_a_stop_in_the_middle(self):
        self.started()
        with mock.patch.object(self.runner.record, "add", side_effect=self.fail_at):
            with contextlib.suppress(OSError):
                self.hand({"services/a": "mended\n"})
        self.assertEqual(self.state_of(), "checking")
        made = self.branches()
        self.assertEqual(list(made), ["photos/one"])
        self.commit(self.repo, {"README": "newer\n"})
        self.restart()
        self.assertEqual((self.state_of(), self.last()["commit"], self.branches()), ("to-land", made["photos/one"], made))

    def fail_at(self, epic, event):
        if event["kind"] == "handed-over":
            raise OSError("the machine goes down")
        return Record.add(self.record, epic, event)

    # @spec WORK-WAYS-041
    def test_others_add_beside_it(self):
        """As at the end of a list of changes: git cannot join the two, and the work is there."""
        made = self.over({"services/a": "1\n2\n3\nours\n", "services/new": "new\n"})
        start = self.tip()
        for files, want in (({"services/a": "1\n2\n3\nours\ntheirs\n"}, "merged"),
                            ({"services/a": "1\n2\n3\ntheirs\n"}, "to-land"),                               # its line is gone
                            ({"services/a": "1\n2\n3\nours\n3\ntheirs\n"}, "merged"),
                            ({"services/a": "1\n2\n3\nours\ntheirs\n", "services/new": None}, "to-land")):  # another file is
            with self.subTest(files):
                self.git(self.repo, "reset", "-q", "--hard", start)
                self.land("squash", made)
                landed = self.tip()
                self.commit(self.repo, files)
                with mock.patch.object(self.runner.record, "add_all") as add:
                    self.look()
                self.assertEqual([call.args[1][0]["landed"] for call in add.call_args_list], [landed] if want == "merged" else [])
        with mock.patch.object(merge, "MOST_TEXT", 5):  # too long to compare its lines
            self.git(self.repo, "reset", "-q", "--hard", start)
            self.land("squash", made)
            self.commit(self.repo, {"services/a": "1\n2\n3\nours\ntheirs\n"})
            self.assertEqual(self.look(), "to-land")
        # Never whole at any commit: only the owner can tell
        self.git(self.repo, "reset", "-q", "--hard", start)
        self.commit(self.repo, {"services/a": "1\n2\n3\nours\ntheirs\n", "services/new": "new\n"})
        self.assertEqual(self.look(), "to-land")

    # @spec WORK-WAYS-041
    def test_what_it_took_out_stays_out(self):
        made = self.over({"services/a": "1\n3\n"})
        self.land("squash", made)
        landed = self.tip()
        self.commit(self.repo, {"services/a": "1\nthree\n"})
        self.assertEqual((self.look(), self.last()["landed"]), ("merged", landed))

    # @spec WORK-WAYS-041
    def test_what_it_took_out_is_back(self):
        """Beside its own line, or where it only took one out: the work is not there."""
        for work, later in (("1\nlan only\n3\n", "1\n2\nlan only\n3\n"), ("1\n3\n", "1\n2\ntwo\n3\n"), ("1\n2\n3\nx\nx\n", "1\n2\n3\nx\ny\n")):
            with self.subTest(work):
                made = self.over({"services/a": work})
                start = self.tip()
                self.land("squash", made)
                self.commit(self.repo, {"services/a": later})
                self.assertEqual(self.look(), "to-land")
                self.git(self.repo, "reset", "-q", "--hard", start)
                self.runner.add("photos", "one", "returned", by="owner", reason="Again.")

    # @spec WORK-WAYS-039, WORK-WAYS-043
    def test_a_search_that_is_cut_short(self):
        """The work is there, whichever commit brought it."""
        made = self.over({f"services/{n}/file": f"{n}\n" for n in range(120)})
        self.land("squash", made)
        landed = self.tip()
        for n in range(3):
            self.commit(self.repo, {"services/7/more": f"{n}\n"})
        lab, tip, asked, real = self.runner.lab, self.tip(), [], Lab.git

        def git(this, *args, **more):
            if "rev-list" in args:
                asked.append(more["data"].count(b"\n") - 3)
                if asked[-1] and fails:
                    raise NotTaken("git took too long")
            return real(this, *args, **more)
        with mock.patch.object(Lab, "git", git):
            fails = False
            self.assertEqual(lab.landed_at(made, tip, self.state), landed)
            self.assertLessEqual(max(asked), 100)
            fails = True
            self.assertEqual(lab.landed_at(made, tip, self.state), tip)
        with mock.patch.object(merge, "SEARCH", 0), mock.patch.object(Lab, "git", lambda this, *args, **more: real(this, *args, **{**more, **({"limit": 9} if "limit" in more else {})})):
            self.assertEqual(lab.landed_at(made, tip, self.state), tip)
        with mock.patch.object(tempfile, "tempdir", "/nowhere"):  # what git writes for this goes where the desk's own files are
            self.assertEqual(self.look(), "merged")

    # @spec WORK-WAYS-039
    def test_which_commit_brought_it(self):
        made = self.over({"services/new": "new\n" * 20})
        def landed():
            with mock.patch.object(self.runner.record, "add_all") as add:
                self.look()
            return add.call_args.args[1][0]["landed"]
        self.land("squash", made)
        first = self.tip()
        self.git(self.repo, "revert", "--no-edit", "HEAD")
        self.git(self.repo, "revert", "--no-edit", "HEAD")
        again = self.tip()
        self.commit(self.repo, {"services/new": "new\n" * 20 + "more\n"})
        self.assertEqual(landed(), again)
        self.git(self.repo, "reset", "-q", "--hard", self.main)
        self.git(self.repo, "mv", "services/a", "services/z")
        self.commit(self.repo, {})
        self.commit(self.repo, {"services/moved": "new\n" * 20})  # under another name, which no list of its files has
        self.commit(self.repo, {"README": "newer\n"})
        self.assertEqual(self.look(), "to-land")
        self.assertNotEqual(first, again)

    # @spec WORK-WAYS-039
    def test_a_file_that_had_another_name(self):
        """What the work changes was moved before it landed."""
        lines = [f"line {n}\n" for n in range(40)]
        self.base = self.commit(self.repo, {"services/long": "".join(lines)})
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")
        made = self.over({"services/long": "".join([*lines[:3], "mended\n", *lines[4:]])})
        self.git(self.repo, "mv", "services/long", "services/z")
        self.commit(self.repo, {})
        self.land("squash", made)
        landed = self.tip()
        self.commit(self.repo, {"README": "newer\n"})
        self.commit(self.repo, {"services/z": (self.repo / "services/z").read_text() + "one more\n"})
        self.assertEqual(self.look(), "merged")
        self.assertEqual(self.last()["landed"], landed)

    # @spec WORK-WAYS-039
    def test_work_with_many_files(self):
        made = self.over({f"services/{n}/file": f"{n}\n" for n in range(130)})
        self.commit(self.repo, {"README": "newer\n"})
        self.land("squash", made)
        landed = self.tip()
        self.commit(self.repo, {"services/7/more": "x\n"})
        self.commit(self.repo, {"README": "newest\n"})
        self.assertEqual(self.look(), "merged")
        self.assertEqual(self.last()["landed"], landed)

    def refresh(self):
        """What a session does with `lid-homelab walk refresh`. Whether git could merge it."""
        self.git(self.work, "fetch", "-q", self.repo, "main")
        try:
            self.git(self.work, "merge", "-q", "--no-edit", "FETCH_HEAD")
        except AssertionError:
            return False
        return True

    # @spec WORK-WAYS-042
    def test_work_that_the_branch_took_back(self):
        """Its commits are in the branch's history then, and git leaves them out of the next merge."""
        made = self.over({"services/a": "1\n2\n3, mended\n", "services/new": "new\n"})
        self.land("merge", made)
        self.git(self.repo, "revert", "-m1", "--no-edit", "HEAD")
        back = self.tip()
        self.assertEqual(self.look(), "to-land")
        self.runner.add("photos", "one", "returned", by="owner", reason="A test fails.")
        self.hand({"services/mend": "a mend\n"})
        self.assertEqual((self.state_of(), self.last()["kind"], self.last()["by"]), ("running", "returned", "desk"))
        for part in ("services/a", "services/new", "git revert", "Refresh"):
            self.assertIn(part, self.last()["reason"])
        self.assertNotIn("services/mend", self.last()["reason"])
        self.assertTrue(self.refresh())
        seen = self.git(self.work, "rev-parse", "HEAD")
        self.git(self.work, "revert", "--no-edit", back)
        self.commit(self.repo, {"services/new": "of somebody else's\n"})
        self.commit(self.repo, {"services/new": None})
        self.over({"services/mend": "a mend, and more\n"})
        self.assertEqual(self.runner.look("photos", "one")["files"], ["services/a", "services/mend", "services/new"])
        # One that has seen the branch, and brings back only a part: the owner is asked whether that is meant
        self.runner.add("photos", "one", "returned", by="owner", reason="Leave out the new file.")
        self.git(self.work, "reset", "-q", "--hard", seen)
        self.assertTrue(self.refresh())
        self.hand({"services/a": "1\n2\n3, mended\n"})
        self.assertEqual((self.state_of(), self.last()["kind"]), ("held", "held"))
        reason, = self.last()["reasons"]
        self.assertIn("lack something of it: services/new. Look whether that is meant", reason)
        self.accept()
        self.assertEqual(self.state_of(), "to-land")
        self.assertEqual(self.runner.look("photos", "one")["files"], ["services/a", "services/mend"])

    # @spec WORK-WAYS-042
    def test_work_that_was_taken_back_with_its_report(self):
        """The session changes its report, which the branch has taken out: git finds a conflict there, and says nothing of the rest."""
        page = report.path_of("photos", "one")
        made = self.over({"services/new": "new\n", page: "# One\n"})
        self.land("merge", made)
        self.git(self.repo, "revert", "-m1", "--no-edit", "HEAD")
        self.runner.add("photos", "one", "returned", by="owner", reason="A test fails.")
        self.hand({"services/mend": "a mend\n", page: "# One, mended\n"})
        self.assertIn(f"these files conflict: {page}", self.last()["reason"])
        self.assertIn(f"lack something of it: {page}, services/new. Refresh", self.last()["reason"])
        self.assertFalse(self.refresh())
        self.hand({page: "# One, mended\n"})
        self.assertEqual(self.state_of(), "held")
        self.assertIn("lack something of it: services/new. Look", self.last()["reasons"][0])

    # @spec WORK-WAYS-042
    def test_work_that_nobody_took_back(self):
        made = self.over({"services/new": "new\n", "services/a": "1\n2\n3, mended\n"})
        self.land("merge", made)
        self.commit(self.repo, {"services/new": "new, and patched by somebody\n"})
        self.runner.add("photos", "one", "returned", by="owner", reason="More of it.")
        self.assertTrue(self.refresh())
        self.over({"services/new": "new, and patched by somebody, and more\n"})
        # What the session itself takes out was not taken back by the branch
        self.runner.add("photos", "one", "returned", by="owner", reason="Leave that file out.")
        self.over({"services/new": None})
        self.assertEqual(self.runner.look("photos", "one")["files"], ["services/new"])

    # @spec WORK-WAYS-042
    def test_what_each_of_them_took_out(self):
        made = self.over({"services/new": "new\n", "services/b": "b\n"})
        self.land("merge", made)
        self.commit(self.repo, {"services/b": None})
        self.runner.add("photos", "one", "returned", by="owner", reason="Leave the new file out.")
        self.assertTrue(self.refresh())
        self.hand({"services/new": None})
        self.assertEqual(self.state_of(), "held")
        self.assertIn("lack something of it: services/b. Look", self.last()["reasons"][0])

    # @spec WORK-WAYS-042
    def test_which_merge_is_compared(self):
        """The last that landed, whatever came after it or before."""
        first = self.over({"services/new": "new\n"})
        self.runner.add("photos", "one", "returned", by="owner", reason="Smaller.")
        second = self.over({"services/new": None, "services/b": "b\n"})
        self.runner.add("photos", "one", "returned", by="owner", reason="Bigger.")
        third = self.over({"services/c/d": "d\n"})
        self.land("merge", second)
        self.git(self.repo, "revert", "-m1", "--no-edit", "HEAD")
        lab, tip = self.runner.lab, self.tip()
        tree = self.git(self.repo, "rev-parse", "main^{tree}")
        self.assertEqual(lab.left_out(tip, tree, [third, second, first]), {"services/b"})
        self.assertEqual(lab.left_out(tip, tree, [third]), set())
        walk = self.record.epic("photos").walks["one"]
        self.assertEqual(self.runner.terms(lab, self.record.epic("photos"), walk)[0]["before"], [third, second, first])

    # @spec WORK-WAYS-043, WORK-WAYS-026
    def test_one_that_cannot_be_looked_for(self):
        self.over()
        self.epic("mail", card("four", scope=["mail/**"]))
        self.started("four", "mail")
        self.git(self.work, "switch", "-q", "-c", "walk/four", self.base)
        self.commit(self.work, {"mail/x": "four\n"})
        self.runner.hand_in("mail", "four", self.bundle("walk/four"))
        said = lambda: next(w["text"] for w in page.waiting(self.record.epic("photos"), self.runner) if w["walk"] == "one")  # noqa: E731
        for wrong in (NotTaken("git took too long"), OSError(28, "No space left on device")):
            self.commit(self.repo, {"README": f"{wrong}\n"})
            with mock.patch.object(Lab, "landed_at", side_effect=wrong) as looks:
                self.runner.take_up()
                self.runner.take_up()
            self.assertEqual(looks.call_count, 2, "each once, and not again before the branch has moved")
            self.assertIn(str(wrong), said())
        self.commit(self.repo, {"README": "x\n"})
        self.runner.take_up()
        self.assertNotIn("cannot be looked for", said())
        # The repo is away for a while
        self.repo.rename(self.top / "away")
        self.assertEqual(self.look(), "to-land")
        self.assertIn("cannot be looked for", said())
        (self.top / "away").rename(self.repo)
        self.look()
        self.assertNotIn("cannot be looked for", said())

    # @spec WORK-WAYS-035
    def test_a_stop_after_the_owner_accepted(self):
        self.started()
        self.hand({"services/.envrc": "echo\n"})
        self.assertEqual(self.state_of(), "held")
        with mock.patch.object(self.runner.record, "add", side_effect=self.fail_at), contextlib.suppress(OSError):
            self.accept()
        self.assertEqual(self.state_of(), "held")
        made = self.branches()
        self.restart()
        self.assertEqual((self.state_of(), self.last()["commit"], self.branches()), ("to-land", made["photos/one"], made))

    # @spec WORK-WAYS-035
    def test_what_the_desk_did_not_make(self):
        """A branch with its name, of which something is not as the desk makes it."""
        self.started()
        self.commit(self.work, {"services/a": "mended\n"})
        commit = self.git(self.work, "rev-parse", "HEAD")
        made = self.over({"services/a": "mended\n"})
        commit, message = self.git(self.work, "rev-parse", "HEAD"), self.git(self.repo, "show", "-s", "--format=%B", made)
        self.runner.add("photos", "one", "returned", by="owner", reason="Look again.")
        signed = message[message.index("Epic: "):] + "\n"
        lab, tree = self.runner.lab, self.git(self.repo, "rev-parse", f"{made}^{{tree}}")
        self.git(self.repo, "worktree", "add", "-q", "--detach", self.top / "mine", made)
        self.commit(self.top / "mine", {"services/a": "the owner's\n"})
        mine = self.git(self.top / "mine", "rev-parse", "HEAD^{tree}")
        for name, sound in ((lab.join(tree, (self.main, commit), message), True), (lab.join(tree, (self.main, commit), "something else"), False),
                            (lab.join(tree, (self.main, self.main), message), False), (lab.join(mine, (self.main, commit), message), False)):
            self.git(self.repo, "update-ref", "refs/heads/lid-homelab/photos/one", name)
            self.assertEqual(lab.handed_over(commit, "photos", "one", signed, set()), (name, "lid-homelab/photos/one") if sound else None)
            self.assertIsNone(lab.handed_over(commit, "photos", "one", signed, {name}))

    # @spec WORK-WAYS-031
    def test_what_is_not_the_desks_to_remove(self):
        made = self.over()
        self.runner.add("photos", "one", "stopped", by="owner")
        # While the repo is away nothing is settled
        self.repo.rename(self.top / "away")
        self.runner.take_up()
        (self.top / "away").rename(self.repo)
        self.assertEqual(self.branches(), {"photos/one": made})
        # In the middle of a rebase it is checked out nowhere
        self.git(self.repo, "worktree", "add", "-q", self.top / "tried", "lid-homelab/photos/one")
        self.commit(self.repo, {"services/new": "in the way\n"})
        with self.assertRaises(Exception):
            self.git(self.top / "tried", "rebase", "-q", "main")
        self.assertEqual(self.git(self.top / "tried", "branch", "--show-current"), "")
        self.runner.take_up()
        self.assertEqual(self.branches(), {"photos/one": made})
        self.git(self.top / "tried", "rebase", "--abort")
        # One that the owner has moved is theirs, checked out or not
        mine = self.commit(self.top / "tried", {"services/a": "the owner's\n"})
        self.git(self.repo, "worktree", "remove", "--force", self.top / "tried")
        self.runner.take_up()
        self.assertEqual(self.branches(), {"photos/one": mine})

    # @spec WORK-WAYS-031
    def test_older_branches_go_while_the_new_one_waits(self):
        first = self.over()
        self.git(self.repo, "worktree", "add", "-q", self.top / "tried", "lid-homelab/photos/one")
        self.runner.add("photos", "one", "returned", by="owner", reason="Not yet.")
        second = self.over({"services/a": "again\n"})
        self.assertEqual(self.branches(), {"photos/one": first, "photos/one.2": second})
        self.git(self.repo, "worktree", "remove", "--force", self.top / "tried")
        self.assertEqual(self.look(), "to-land")
        self.assertEqual(self.branches(), {"photos/one.2": second})

    # @spec WORK-WAYS-040
    def test_where_the_page_says_that_it_will_go(self):
        """By the approval that would be given now, and not by the one that failed."""
        desk = types.SimpleNamespace(runner=self.runner, record=self.record, repos=test_record.repos(self.repo), own=[])
        def shown():
            desk.runner = self.runner
            epic = self.record.epic("photos")
            view = page.walk_view(desk, epic, epic.walks["one"], None)
            return view["over"], view.get("way", {}).get("way")
        self.started()
        self.assertEqual(shown(), (True, None))
        self.runner.add("photos", "one", "failed", by="agent", reason="x")
        self.assertEqual(shown(), (True, "branch"))
        self.turn_to()
        self.assertEqual(shown(), (False, "merge"))
        self.approve("photos", one="auto")
        self.started()
        self.assertEqual(shown(), (False, None))

    # @spec WORK-WAYS-032
    def test_what_is_on_its_way_in_the_preflight(self):
        self.over()
        self.epic("mail", card("four", scope=["services/a"]))
        epic = self.record.epic("mail")
        self.assertIn("The walk one of the epic photos changes the same files, and its work is finished and not on the branch yet", str(self.runner.preflight.shows(epic, epic.walks["four"])["warnings"]))

    # @spec WORK-WAYS-038
    def test_the_epic_stays_open(self):
        self.over()
        self.assertEqual(self.record.epic("photos").state, "needs-owner")
        with self.assertRaisesRegex(Refused, "one is to-land"):
            self.record.add("photos", {"kind": "closed", "by": "owner"})

    # @spec WORK-WAYS-023, WORK-WAYS-024, WORK-WAYS-026
    def test_what_the_owner_is_shown(self):
        self.over()
        found = lambda: next(w for w in page.waiting(self.record.epic("photos"), self.runner) if w["walk"] == "one")
        got = found()
        self.assertEqual(got["label"], "to land")
        for part in ("lid-homelab/photos/one", str(self.repo), "make land BRANCH=lid-homelab/photos/one", "main"):
            self.assertIn(part, got["text"])
        self.assertNotIn("was not found", got["text"])
        self.commit(self.repo, {"README": "x\n"})
        self.runner.take_up()
        self.assertIn("was not found", found()["text"])
        self.turn_to()
        self.assertNotIn("make land", found()["text"])
        self.assertIn("lid-homelab/photos/one", found()["text"])

    # @spec WORK-WAYS-037
    def test_a_draft_is_told_what_waiting_costs(self):
        for lands, much in (("each", 1), ("together", 0)):
            name = f"mail-{lands}"
            self.record.post(json.dumps(test_record.post(name, lands=lands, walks=[card("a", scope=["p"]), card("b", scope=["q"], waits_on=["a"])])).encode(), "agent")
            epic = self.record.epic(name)
            for walk, want in (("a", 0), ("b", much)):
                self.assertEqual(sum("has landed" in hint for hint in self.runner.preflight.shows(epic, epic.walks[walk])["hints"]), want, (lands, walk))


class LandingInOne(test_runner.Repos):
    """One of two repos has its own landing."""

    def begin(self):
        self.record = Record(self.state, repos=tuple(self.labs()))
        self.runner = Runner(self.record, Approval(self.record), self.labs(), ways={"shop": {"landing": "ask"}})

    # @spec WORK-WAYS-032
    def test_the_other_goes_on(self):
        self.epic("web", card("one", repo="shop", scope=["web/**"]))
        self.runner.started("web", "one", "s", self.git(self.top / "shop", "rev-parse", "main"))
        self.git(self.work, "fetch", "-q", self.top / "shop", "main")
        self.git(self.work, "switch", "-q", "-C", "walk/one", "FETCH_HEAD")
        self.commit(self.work, {"web/a": "2\n"})
        self.runner.hand_in("web", "one", self.bundle())
        self.assertEqual(self.state_of(epic="web"), "to-land", self.last(epic="web"))
        self.epic("photos", card("here", scope=["web/**"]), card("there", repo="shop", scope=["web/**"]))
        self.assertEqual(self.runner.offers()[0], [("photos", "here")])


for name in [n for n in dir(LandingInOne) if n.startswith("test_") and n not in vars(LandingInOne)]:
    setattr(LandingInOne, name, None)  # those of the class it builds on are run there


class LandingTogether(test_runner.Together):
    """As any epic that lands together, up to the last step."""
    way = {"landing": "ask"}
    begin, branches, kept = Base.begin, Base.branches, Base.kept

    # @spec WORK-WAYS-029, WORK-WAYS-032
    def test_from_start_to_end(self):
        self.gather("a", "b")
        self.assertEqual(self.branches(), {})  # gathering is the desk's own
        self.begin_walk("c")
        self.hand_walk("c", {"services/c": "c\n"})
        self.fetch("c")
        self.refresh("c")
        self.hand_walk("c")
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "to-land"})
        made = self.last("c")["commit"]
        self.assertEqual((self.branches(), self.git(self.repo, "rev-parse", "main")), ({"photos/c": made}, self.main))
        self.epic("mail", card("four", scope=["services/a"]))
        self.assertIn("not on main yet", self.kept("four", "mail"))
        self.git(self.repo, "merge", "-q", "--squash", made)
        self.git(self.repo, "commit", "-q", "-m", "squashed")
        self.runner.take_up()
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))
        self.assertEqual({(self.last(w)["commit"], self.last(w)["landed"]) for w in "abc"}, {(made, self.git(self.repo, "rev-parse", "main"))})
        self.assertEqual([e["walk"] for e in self.record.epic("photos").events if e["kind"] == "merged"], ["a", "b", "c"])


    # @spec WORK-WAYS-032
    def test_no_other_starts_meanwhile(self):
        """One of an epic that lands together starts from what is gathered, which is on its way now."""
        self.gather("a", "b", "c")
        self.refresh("c")
        self.hand_walk("c")
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "to-land"}, self.last("c"))
        cards = [walk.card for walk in self.record.epic("photos").walks.values()]
        self.record.revise(json.dumps(test_record.post("photos", lands="together", walks=[*cards, card("d", scope=["x"])])).encode(), "agent", 1)
        self.approve("photos", d="auto")
        self.assertEqual(self.offered(), [])
        self.runner.add("photos", "c", "stopped", by="owner")
        self.assertEqual(self.offered(), ["d"])

    # @spec WORK-WAYS-020
    def test_the_way_of_each_that_it_brings(self):
        self.gather("a")
        self.runner.ways = {}
        whole = [self.record.epic("photos").walks[name] for name in "ca"]
        whole[0].agreed["way"] = "merge"
        self.assertTrue(self.runner.hands_over(whole))
        whole[1].agreed["way"] = "merge"
        self.assertFalse(self.runner.hands_over(whole))

    # @spec WORK-WAYS-040
    def test_what_the_page_says_of_one_that_brings_others(self):
        """Approved again after `landing` has left the config, it lands work that was approved to be handed over."""
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="x")
        self.runner.ways = {}
        epic = self.record.epic("photos")
        desk = types.SimpleNamespace(runner=self.runner, record=self.record, repos=test_record.repos(self.repo), own=[])
        got = page.walk_view(desk, epic, epic.walks["c"], None)
        self.assertEqual((got["lands"], got["way"]["way"], got["over"]), (True, "merge", True))


for name in [n for n in dir(LandingTogether) if n.startswith("test_") and n not in vars(LandingTogether)]:
    setattr(LandingTogether, name, None)  # those of the class it builds on are run there


class Session(test_hands.Base):
    """What a session is told at its start, and when its work is handed over."""

    def prompt(self, **told):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.folder.with_name("one.json").write_text(json.dumps({"landing": False, **told}))
        with mock.patch.object(self.hands, "tmux") as tmux, mock.patch.object(hands, "trust"):
            self.hands.open("photos", "one", "00000000-0000-4000-8000-000000000000", "opus", "auto")
        return tmux.call_args[0][-1]

    # @spec WORK-WAYS-001, WORK-WAYS-010
    def test_the_first_prompt(self):
        plain = self.prompt()
        self.assertNotIn(".claude/skills", plain)
        self.assertNotIn("exclude", plain)

    # @spec WORK-WAYS-001, WORK-WAYS-002
    def test_a_skill_of_the_repo(self):
        said = self.prompt(skill="our-way", review="own")
        self.assertIn(SKILL, said)
        self.assertIn("lid-homelab:walk", said)
        self.assertNotIn("The reviews are those", said)

    # @spec WORK-WAYS-002
    def test_a_skill_and_the_reviews_of_the_card(self):
        self.assertIn("The reviews are those that the card lists", self.prompt(skill="our-way", review="security"))

    # @spec WORK-WAYS-010
    def test_a_folder_to_make_ready(self):
        said = self.prompt(prepare="make setup; make db")
        self.assertIn("`make setup; make db`", said)
        self.assertIn(".git/info/exclude", said)
        self.assertLess(said.index("make setup"), said.index("lid-homelab walk card"))

    # @spec WORK-WAYS-034
    def test_what_handing_in_says(self):
        said = hands.TOLD["handed-over"].format(said="lid-homelab/photos/one", more="")
        for part in ("lid-homelab/photos/one", "owner", "End here"):
            self.assertIn(part, said)

    # @spec WORK-WAYS-033
    def test_an_end_that_the_desk_asked_for(self):
        with mock.patch.object(self.hands, "tmux"), mock.patch.object(self.hands, "open") as opened, mock.patch.object(self.hands, "live", return_value={}), mock.patch.object(self.hands, "give_up") as gave_up:
            for _ in range(5):
                for do in ("end", "resume"):
                    job = {"do": do, "epic": "photos", "walk": "one", "session": "s", "news": True, "model": None, "mode": "auto"}
                    with mock.patch.object(self.hands, "ask", return_value={"jobs": [job]}):
                        self.hands.turn()
            self.assertEqual((opened.call_count, gave_up.call_count), (5, 0))


class Config(unittest.TestCase):
    """That the desk gives what the config says to those that need it."""

    def test_from_the_config_to_the_runner(self):
        got = config.parse((MINIMAL + '[repos.lab]\nskill = "our-way"\nprepare = "make setup"\nlanding = "make land BRANCH={branch}"\n').encode()).repos
        self.assertEqual({key: got["lab"][key] for key in OURS}, OURS)
        self.assertEqual(set(config.OWN_WAY), set(OURS))


if __name__ == "__main__":
    unittest.main()
