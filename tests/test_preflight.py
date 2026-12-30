"""What is told of a card before it is approved, and the numbers for new specs. The hands are played by the test, but for the closed room, which is real where
bwrap can make one."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import config, trial, wire
from lid_homelab.approval import Approval
from lid_homelab.merge import Lab
from lid_homelab.preflight import AGAIN, LARGE, NAMED, NUMBERS, OTHERS, RETRY, files_run, is_for_the_agent, read, shown, unexpected
from lid_homelab.record import Record, Refused
from lid_homelab.runner import Runner
from tests import test_runner
from tests.test_record import post
from tests.test_runner import card

CHECKS = [{"run": "sh tests/run.sh", "now": "passes"}, {"run": "grep -q timer films.txt", "now": "fails"}]


class Base(test_runner.Base):
    now = 1000.0

    def begin(self):
        self.record = Record(self.state, repos=tuple(self.labs()))
        self.runner = Runner(self.record, Approval(self.record), self.labs())
        self.ahead = self.runner.preflight
        self.ahead.clock = lambda: self.now

    def draft(self, *walks, name="photos", lands="each"):
        self.record.post(json.dumps(post(name, walks=list(walks), lands=lands)).encode(), "agent")
        self.look()

    def look(self):
        """What the desk's thread does, until nothing is left to read."""
        self.runner.risk.sweep()
        while wanted := self.ahead.to_read():
            self.ahead.found[wanted[0]] = read(*wanted[1])

    def shows(self, walk="one", epic="photos"):
        found = self.record.epic(epic)
        return self.ahead.shows(found, found.walks[walk])

    def told(self, kind, *says, walk="one", epic="photos"):
        """That exactly one warning or hint says this."""
        found = [text for text in self.shows(walk, epic)[kind] if all(s in text for s in says)]
        self.assertEqual(len(found), 1, self.shows(walk, epic))

    def quiet(self, walk="one", epic="photos"):
        got = self.shows(walk, epic)
        self.assertEqual((got["warnings"], got["hints"]), ([], []))

    def end(self, *ends, commit=None, said=""):
        """The hands try the next card, and its commands end so."""
        got = self.ahead.offer()
        self.ahead.given(got["id"], commit or self.git(self.repo, "rev-parse", "main"))
        self.ahead.tried(got["id"], [{"ended": e, "said": said} for e in ends])
        return got

    def tries(self, walk="one", epic="photos"):
        return [e for e in self.record.epic(epic).walks[walk].events if e["kind"] == "tried"]


class Commands(unittest.TestCase):
    # @spec WORK-PREFLIGHT-003
    def test_which_files_a_command_runs(self):
        for command, files in (("sh build.sh && test -f out/a.html", ["build.sh"]), ("./tests/run tests.x | tail -3", ["tests/run"]), ("sh -eu a/b.sh c/d.sh", ["a/b.sh"]),
                               ("A=1 env B=2 tests/run", ["tests/run"]), ("python3 -B tool.py -c x", ["tool.py"]), ("time sh z.sh > out/log 2>&1", ["z.sh"]), ("(. lib/x.sh)", ["lib/x.sh"]),
                               ("set -e; test -d x && sh 'a b/../c.sh'", ["c.sh"]), ("cat x | python3 -W error -X dev tools/y.py", ["tools/y.py"]), ("bash -euo pipefail -O globstar a.sh", ["a.sh"]),
                               ("node --import tsx --require=./z.js --test tests/a.mjs", ["tests/a.mjs"]), ("sh a.sh # && sh b.sh", ["a.sh"]), ("grep -c '' x | sh c.sh", ["c.sh"]), ("ruby -r set b.rb", ["b.rb"]),
                               # What an earlier part may have made
                               ("make && ./build/app --version", []), ("go build -o bin/films . && bin/films list", []), ("npm run build; node dist/index.js", []), ("sh a.sh || sh b.sh", ["a.sh"]),
                               ("python3 -m venv v\nv/bin/pip -V", []), ("for f in a b; do sh x/$f; sh c.sh; done", []),
                               # A text or a module, behind options of all kinds
                               ("bash -euo pipefail -c 'make test | tail -3'", []), ("python3 -W error -m unittest", []), ("python3 -Xdev -m pytest -q", []), ("node --eval 'x' a.js", []), ("sh -s a", []), ("sh - <a", []), ("cat a.sh | bash -s -- --quick", []),
                               ("node --test-reporter spec --test tests/a.mjs", []), ("node --input-type module -e 'x'", []), ("node --test --no-warnings tests/a.mjs", ["tests/a.mjs"]),
                               ("sh 2>/dev/null tests/a.sh", ["tests/a.sh"]), ("perl -I blib/lib t/a.t", ["t/a.t"]), ("command make && ./build/app", []),
                               # What an earlier part has written, which sending words away is not
                               ("echo 'print(1)' > t.py && python3 t.py", []), ("echo a >>x; sh b.sh", []), ("command -v jq >/dev/null 2>&1; sh b.sh", []), ("echo a >&2; test -f x >/dev/null 2>&1 && sh b.sh", ["b.sh"]),
                               ("grep -c '' out/x", []), ("grep -q '|' out/x", []), ("grep ';' ./x", []),
                               # What is no file, is one of the system's, or cannot be told
                               ("python3 -m unittest tests.x", []), ('bash -c "sh q.sh"', []), ('grep -q "a;b" f.txt', []), ("/usr/bin/x a/b", []), ("cd x && sh y.sh", []), ("sh ../y.sh", []),
                               ("sh $HERE/y.sh", []), ("sh tests/*.sh", []), ('sh "unclosed', []), ("sh", []), ("cat a.sh", [])):
            with self.subTest(command):
                self.assertEqual(files_run(command), files)

    # @spec WORK-PREFLIGHT-023
    def test_what_is_said_of_an_end(self):
        def says(kind, text, now, ended, said="", **more):
            got = unexpected({"run": "x", "now": now}, {"ended": ended, "said": said}, **more)
            self.assertEqual(got[0], kind)
            self.assertIn(text, got[1])
        self.assertIsNone(unexpected({"run": "x", "now": "passes"}, {"ended": 0, "said": ""}))
        self.assertIsNone(unexpected({"run": "x", "now": "fails"}, {"ended": 1, "said": ""}))
        says("warning", "failed with status 3 when it was tried. It said last:\nno such film", "passes", 3, "no such film")
        says("hint", "failed with status 3", "passes", 3, later=True)
        says("warning", "failed with status 127 when it was tried: a command in it was not found", "passes", 127)
        says("hint", "a command in it was not found", "fails", 127)  # it proves nothing, unless the walk brings the command
        for command, scope, is_hint in (("sh tests/new.sh", ["tests/**"], False), ("./tests/new.sh | tail", ["tests/new.sh"], False), ("sh tests/new.sh", ["src/**"], True), ("jq . a.json", ["**"], True)):
            with self.subTest(command, scope=scope):  # a shell says the same of a file that the walk is to write, which is as the card says
                self.assertEqual(unexpected({"run": command, "now": "fails"}, {"ended": 127, "said": ""}, scope=scope) is not None, is_hint)
        for later in (True, False):
            says("warning", "passes today already", "fails", 0, later=later)
            for now in ("passes", "fails"):
                says("warning", "did not end in time", now, None, later=later)

    # @spec WORK-PREFLIGHT-021
    def test_what_is_kept_of_what_it_said(self):
        self.assertEqual(shown("a\tb\r\n\n\n\x1b[31mred\x1b[0m\n"), "a b\n\\x1b[31mred\\x1b[0m")
        self.assertEqual(shown("\n" * 5), "")
        many = shown("\n".join(f"line {n} " + "x" * 90 for n in range(1000)))
        self.assertTrue(many.endswith("line 999 " + "x" * 90))
        self.assertLessEqual(len(many), 1000)


class TheRepo(Base):
    # @spec WORK-PREFLIGHT-002, WORK-PREFLIGHT-050
    def test_no_branch(self):
        self.draft(card(merge_into="next"))
        self.told("warnings", "could not start", "the repo lab has no branch next")
        self.assertEqual(self.shows()["value"], "warned")
        self.git(self.repo, "branch", "next")
        self.look()
        self.quiet()
        self.assertEqual(self.shows()["value"], "clear")

    # @spec WORK-PREFLIGHT-002
    def test_a_repo_that_is_not_to_be_used(self):
        self.draft(card())
        with mock.patch.object(Lab, "problem", return_value="others can write to it"):
            self.look()
            self.told("warnings", "could not start: others can write to it")

    # @spec WORK-PREFLIGHT-002
    def test_a_branch_that_no_walk_can_start_from(self):
        self.git(self.repo, "symbolic-ref", "refs/heads/other", "refs/heads/main")
        self.draft(card(merge_into="other"), card("two"))
        self.told("warnings", "could not start", "only another name for a branch")
        self.quiet("two")
        shallow = self.repo / ".git/shallow"
        shallow.write_text(self.git(self.repo, "rev-parse", "main") + "\n")
        self.ahead.found.clear()
        self.look()
        self.told("warnings", "could not start", "shallow clone", walk="two")
        shallow.unlink()  # the owner fetches the rest, which moves no branch
        self.look()
        self.assertEqual(self.shows("two")["value"], "warned")
        self.now += RETRY + 1
        self.look()
        self.quiet("two")

    # @spec WORK-PREFLIGHT-007
    def test_a_config_that_changes_what_git_prints(self):
        self.commit(self.repo, {"films.py": "x", "tests/test_films.py": "import films\n"})
        theirs = Path(self.state) / "gitconfig"
        theirs.write_text("[grep]\n\tlineNumber = true\n\tcolumn = true\n\tfullName = true\n\tpatternType = perl\n[color]\n\tui = always\n")
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(theirs)}):
            self.draft(card(scope=["films.py"]))
        self.told("hints", "tests/test_films.py")

    # @spec WORK-PREFLIGHT-001, WORK-PREFLIGHT-050
    def test_what_was_read_holds_for_one_commit_and_card(self):
        self.record.post(json.dumps(post("photos", walks=[card()])).encode(), "agent")
        self.runner.risk.sweep()
        epic = self.record.epic("photos")
        self.assertTrue(self.ahead.is_unread(epic))
        self.assertEqual(self.shows()["value"], "none")
        self.look()
        self.assertFalse(self.ahead.is_unread(epic))
        with mock.patch.object(Lab, "git", side_effect=AssertionError("git was asked")):
            self.assertIsNone(self.ahead.to_read())
        self.commit(self.repo, {"more.txt": "x"})
        self.runner.risk.sweep()
        self.assertTrue(self.ahead.is_unread(epic))
        self.look()
        self.assertEqual(len(self.ahead.found), 1)  # and nothing is kept for longer
        self.approve("photos", one="auto")
        self.assertIsNone(self.ahead.to_read())
        self.assertEqual(self.ahead.found, {})

    # @spec WORK-PREFLIGHT-003
    def test_a_check_that_cannot_run(self):
        run = [{"run": "sh tests/films.sh", "now": "fails"}]
        self.draft(card(checks=run, scope=["films.txt"]), card("two", scope=["tests/**"]), card("three", scope=["a.txt"], waits_on=["four"], checks=run), card("four", scope=["b.txt"], waits_on=["two"]))
        self.told("warnings", "`sh tests/films.sh` runs tests/films.sh", "not in the repo")
        self.quiet("three")  # the second adds it, and comes before the fourth, which the third waits on
        self.commit(self.repo, {"tests/films.sh": "true\n"})
        self.look()
        self.quiet()

    # @spec WORK-PREFLIGHT-003
    def test_a_try_that_cannot_run(self):
        self.draft(card(**{"try": {"run": "./show.sh films.txt", "on": "a copy"}}))
        self.told("warnings", "./show.sh", "show.sh")

    # @spec WORK-PREFLIGHT-005
    def test_a_large_walk(self):
        self.draft(card(scope=[f"d/{n}" for n in range(LARGE)]), card("two", scope=[f"e/{n}" for n in range(LARGE + 1)]))
        self.quiet()
        self.told("warnings", "large", f"{LARGE + 1} paths", walk="two")

    # @spec WORK-PREFLIGHT-007
    def test_what_uses_the_scope(self):
        self.commit(self.repo, {"films/list.py": "x", "films/unlist.py": "x", "util.sh": "x", "films/test_list.py": "x", "other/util.sh": "x", "films/list.txt": "x",
                                "tests/test_all.py": "from films.list import a\n", "run.py": "import list, os\nsh('util.sh')\n", "ways.py": "from .list import b\nfrom unlist import c\n",
                                "docs/films.md": "See films/list.py and list.py.\n", "far.sh": "other/util.sh\n", "changes/old/one/do": "films/list.py\n", "apart.py": "enlist.python relist.py\n"})
        self.draft(card(scope=["films/list.py", "films/unlist.py", "util.sh", "films/list.txt"]))
        text = self.shows()["hints"]
        self.assertEqual(len(text), 1)
        # Tests first, then those that use the most of them; neither documents, nor other names that hold one of these, nor what an old walk ran
        self.assertTrue(text[0].endswith("? tests/test_all.py, run.py, ways.py, far.sh"), text[0])
        self.assertEqual(self.shows()["value"], "clear")  # a hint is no warning

    # @spec WORK-PREFLIGHT-007
    def test_at_most_so_many(self):
        self.commit(self.repo, {"films.py": "x", **{f"use{n:02}.py": "import films\n" for n in range(NAMED + 2)}, "tests/test_z.py": "import films\n"})
        self.draft(card(scope=["films.py"]))
        hint = self.shows()["hints"][0]
        self.assertIn("? tests/test_z.py, use00.py", hint)
        self.assertTrue(hint.endswith(", and 3 more"), hint)
        self.assertEqual(hint.count(".py"), NAMED)

    # @spec WORK-PREFLIGHT-008
    def test_the_design(self):
        self.commit(self.repo, {"docs/high-level-design.md": "x"})
        self.draft(card(), card("two", scope=["docs/**"]))
        self.told("hints", "docs/high-level-design.md is not in the scope")
        self.quiet("two")

    # @spec WORK-PREFLIGHT-010
    def test_a_search_that_takes_too_long(self):
        self.commit(self.repo, {"films.py": "x"})
        real = Lab.git

        def git(lab, *args, **more):
            return real(lab, *args, **({**more, "limit": 0.0001} if args[0] == "grep" else more))
        with mock.patch.object(Lab, "git", git):
            self.draft(card(scope=["films.py"]))
        self.told("hints", "could not be searched", "took longer")
        self.assertEqual(self.shows()["value"], "none")
        self.assertIsNone(self.ahead.to_read())


class OtherWalks(Base):
    # @spec WORK-PREFLIGHT-004, WORK-PREFLIGHT-006
    def test_the_same_files(self):
        self.epic("films", card(scope=["services/films/**"]))
        self.draft(card(scope=["services/**"]), card("two", scope=["docs/**"]))
        self.draft(card(scope=["services/films/list.txt"]), name="music")
        self.quiet("two")
        self.told("hints", "one of the epic films", "approved before")
        self.told("hints", "one of the epic music", "can be approved as well")
        self.told("hints", "one of the epic photos", "can be approved as well", epic="music")
        self.assertEqual(self.shows()["value"], "clear")
        self.started(epic="films")
        self.told("hints", "one of the epic films", "waits for it")
        self.hand({"CLAUDE.md": "x", "services/films/a": "x"}, epic="films")  # returned
        self.assertEqual(self.state_of(epic="films"), "running")

    # @spec WORK-PREFLIGHT-004
    def test_work_that_waits(self):
        self.epic("films", card(scope=["services/**"]), one="manual")
        self.started(epic="films")
        self.hand({"services/films/a": "x"}, epic="films")
        self.assertEqual(self.state_of(epic="films"), "held")
        self.git(self.repo, "branch", "next")
        self.draft(card(scope=["services/films/a"]), card("two", scope=["services/films/a"], merge_into="next"))
        self.told("warnings", "one of the epic films", "not on the branch yet")
        self.assertEqual(self.shows("two")["warnings"], [])  # it goes elsewhere
        self.told("hints", "one of the epic films", "on another branch, main", walk="two")
        self.record.add("films", {"kind": "stopped", "by": "owner", "walk": "one"})
        self.record.add("films", {"kind": "trashed", "by": "owner"})
        self.quiet()

    # @spec WORK-PREFLIGHT-012
    def test_many_walks_on_the_same_files(self):
        for n in range(OTHERS + 3):
            self.draft(card(scope=["services/films/list.txt"]), name=f"films-{n}")
        self.epic("held", card(scope=["services/**"]), one="manual")
        self.started(epic="held")
        self.hand({"services/films/a": "x"}, epic="held")
        self.draft(card(scope=["services/films/**"]))
        self.told("warnings", "one of the epic held")  # work that waits is never among those that are left out
        self.assertEqual(len(self.shows()["hints"]), OTHERS)  # one place is the warning's
        self.told("hints", "More walks of other epics")

    # @spec WORK-PREFLIGHT-012
    def test_no_draft_holds_up_the_desk(self):
        """An agent may have 20 drafts, each of 30 walks with 100 paths."""
        walks = [[card(f"w{n}", scope=[f"a{e}/b{n}/c{p}" for p in range(100)]) for n in range(30)] for e in range(20)]
        for e, some in enumerate(walks):
            self.record.post(json.dumps(post(f"e{e}", walks=some)).encode(), "agent")
        self.runner.risk.sweep()
        began = time.process_time()
        for epic in self.record.epics():
            for walk in epic.walks.values():
                self.ahead.shows(epic, walk)
            self.ahead.together(epic)
        self.assertLess(time.process_time() - began, 10)

    # @spec WORK-PREFLIGHT-009
    def test_they_could_land_together(self):
        def together(*walks, name, **more):
            self.draft(*walks, name=name, **more)
            return self.ahead.together(self.record.epic(name))
        both = card(scope=["a.txt"]), card("two", scope=["a.txt"], waits_on=["one"]), card("three", scope=["b.txt"])
        self.assertEqual(together(*both, name="a"), ["one", "two"])
        self.assertEqual(together(*both, name="b", lands="together"), [])
        self.assertEqual(together(both[0], both[2], name="c"), [])
        self.git(self.repo, "branch", "next")
        self.assertEqual(together(*both[:2], card("three", merge_into="next"), name="d"), [])  # these could not
        self.approve("a", one="auto")
        self.assertEqual(self.ahead.together(self.record.epic("a")), [])  # and this is settled now


class Trying(Base):
    def setUp(self):
        super().setUp()
        self.commit(self.repo, {"tests/run.sh": "true\n", "films.txt": "x\n"})

    # @spec WORK-PREFLIGHT-020, WORK-PREFLIGHT-021, WORK-PREFLIGHT-050
    def test_a_card_is_tried_once(self):
        self.draft(card(checks=CHECKS, **{"try": {"run": "cat films.txt", "on": "nothing"}}), card("two"))
        self.assertEqual((self.shows()["value"], self.shows()["trying"], self.shows("two")["value"], self.shows("two")["trying"]), ("none", "", "clear", None))
        self.assertTrue(self.ahead.is_untried(self.record.epic("photos")))
        got = self.end(0, 1, 2, said="No film.")
        self.assertEqual({k: got[k] for k in ("epic", "walk", "repo", "branch", "commands")}, {"epic": "photos", "walk": "one", "repo": "lab", "branch": "main",
                                                                                                "commands": ["sh tests/run.sh", "grep -q timer films.txt", "cat films.txt"]})
        event, = self.tries()
        self.assertEqual((event["by"], event["of"], event["commit"], [e["ended"] for e in event["checks"]], event["try"]),
                         ("agent", self.record.epic("photos").walks["one"].sha256, self.git(self.repo, "rev-parse", "main"), [0, 1], {"ended": 2, "said": "No film."}))
        self.assertEqual((self.shows()["value"], self.shows()["tried"], self.shows()["warnings"]), ("clear", event, []))
        self.assertIsNone(self.ahead.offer())
        self.assertFalse(self.ahead.is_untried(self.record.epic("photos")))
        self.restart()
        self.look()
        self.assertIsNone(self.ahead.offer())

    # @spec WORK-PREFLIGHT-020, WORK-PREFLIGHT-021
    def test_again_when_the_branch_moves(self):
        self.draft(card(checks=CHECKS))
        self.end(0, 1)
        self.commit(self.repo, {"films.txt": "timer\n"})
        self.look()
        self.assertIsNone(self.ahead.offer())
        self.now += AGAIN
        self.end(0, 1)
        self.assertEqual(len(self.tries()), 1)  # it ended as before, so there is nothing new to write
        self.now += AGAIN
        self.assertIsNone(self.ahead.offer())
        self.commit(self.repo, {"films.txt": "timer 2\n"})
        self.look()
        self.end(0, 0)
        self.assertEqual(len(self.tries()), 2)
        self.told("warnings", "`grep -q timer films.txt` passes today already")
        self.assertEqual(self.shows()["value"], "warned")

    # @spec WORK-PREFLIGHT-020, WORK-PREFLIGHT-022
    def test_a_card_that_changes(self):
        self.draft(card(checks=CHECKS), card("two", scope=["b.txt"]))
        self.end(1, 1)
        self.told("warnings", "failed with status 1")
        got, new = None, card(checks=CHECKS[:1])
        self.record.revise(json.dumps(post("photos", walks=[new, card("two", scope=["b.txt"])])).encode(), "agent", 1)
        self.assertEqual((self.shows()["trying"], self.shows()["tried"]), ("", None))
        got = self.ahead.offer()  # at once
        self.assertEqual(got["commands"], ["sh tests/run.sh"])
        self.record.revise(json.dumps(post("photos", walks=[card("two", scope=["b.txt"])])).encode(), "agent", 2)
        with self.assertRaisesRegex(Refused, "not the one that was tried"):
            self.ahead.tried(got["id"], [{"ended": 0, "said": ""}])
        self.assertIsNone(self.ahead.offer())

    # @spec WORK-PREFLIGHT-022
    def test_what_does_not_say_how_it_ended(self):
        self.draft(card(checks=CHECKS))
        commit, good = self.git(self.repo, "rev-parse", "main"), {"ended": 0, "said": ""}
        for ends in ([], [good], [good] * 3, [good, None], [good, {"ended": 0}], [good, {**good, "more": 1}], [good, {"ended": "0", "said": ""}], [good, {"ended": True, "said": ""}],
                     [good, {"ended": 256, "said": ""}], [good, {"ended": 0, "said": 1}]):
            with self.subTest(ends), self.assertRaises(Refused):
                number = self.ahead.offer()["id"]
                self.ahead.given(number, commit)
                self.ahead.tried(number, ends)
            self.ahead.offered.clear()
        with self.assertRaises(Refused):  # the desk had not given it a branch yet
            self.ahead.tried(self.ahead.offer()["id"], [good, good])
        with self.assertRaisesRegex(Refused, "nobody waits"):
            self.ahead.tried("0" * 32, [good, good])
        self.assertEqual(self.tries(), [])

    # @spec WORK-PREFLIGHT-023
    def test_what_may_come_with_another_walk(self):
        self.draft(card(scope=["a.txt"]), card("two", scope=["b.txt"], waits_on=["one"], checks=CHECKS))
        self.end(1, 0)
        self.told("hints", "failed with status 1", walk="two")
        self.told("warnings", "passes today already", walk="two")

    # @spec WORK-PREFLIGHT-023
    def test_what_is_gathered_is_not_on_the_branch(self):
        """The checks are tried on the branch."""
        self.draft(card(scope=["a.txt"]), card("two", scope=["b.txt"], waits_on=["one"], checks=CHECKS[:1]), lands="together")
        self.end(1)
        self.approve("photos", one="auto", two="auto")
        with open(self.top / "taken", "w+b") as f:
            self.runner.take("photos", "one", f)
        self.started()
        self.hand({"a.txt": "x"})
        self.assertEqual(self.state_of(), "gathered")
        self.record.add("photos", {"kind": "failed", "by": "desk", "walk": "two", "reason": "x"})
        self.told("hints", "failed with status 1", walk="two")
        self.assertEqual(self.shows("two")["warnings"], [])

    # @spec WORK-PREFLIGHT-024
    def test_what_could_not_be_tried(self):
        self.draft(card(checks=CHECKS))
        self.ahead.untried(self.ahead.offer()["id"], "no room can be made ")
        self.assertEqual((self.shows()["value"], self.shows()["trying"]), ("none", "no room can be made"))
        self.assertFalse(self.ahead.is_untried(self.record.epic("photos")))  # nobody waits for it now
        self.assertIsNone(self.ahead.offer())
        self.now += AGAIN
        self.end(0, 1)
        self.assertEqual(self.shows()["value"], "clear")
        # What was seen on an earlier commit is still shown, and why it was not tried on this one
        self.commit(self.repo, {"films.txt": "y\n"})
        self.look()
        self.now += AGAIN
        self.ahead.untried(self.ahead.offer()["id"], "no room this time")
        self.assertEqual((self.shows()["value"], self.shows()["trying"], bool(self.shows()["tried"])), ("none", "no room this time", True))
        self.assertFalse(self.ahead.is_untried(self.record.epic("photos")))

    # @spec WORK-PREFLIGHT-025
    def test_hands_that_do_not_answer(self):
        self.draft(card(checks=CHECKS), card("two", scope=["b.txt"], checks=CHECKS))
        self.assertEqual([self.ahead.offer()["walk"] for _ in range(6)], ["one"] * 3 + ["two"] * 3)
        self.assertIsNone(self.ahead.offer())
        self.assertIn("nothing was heard of it", self.shows()["trying"])
        self.now += AGAIN
        self.assertIsNone(self.ahead.offer())  # one whose commands end the hands would do so for ever
        self.commit(self.repo, {"films.txt": "y\n"})
        self.look()
        self.now += AGAIN
        self.end(0, 1)

    # @spec WORK-PREFLIGHT-020
    def test_only_drafts(self):
        self.draft(card(checks=CHECKS))
        self.approve("photos", one="auto")
        self.assertIsNone(self.ahead.offer())
        self.record.add("photos", {"kind": "failed", "by": "desk", "walk": "one", "reason": "x"})
        self.assertEqual(self.ahead.offer()["walk"], "one")
        self.record.add("photos", {"kind": "closed", "by": "owner"})
        self.assertIsNone(self.ahead.offer())

    # @spec WORK-PREFLIGHT-051
    def test_what_the_owner_was_shown(self):
        self.draft(card(checks=CHECKS))
        shown = self.chosen("photos", "one")
        self.assertEqual(shown["preflight"], "none")
        self.end(1, 1)
        with self.assertRaisesRegex(Refused, "found out about its card is not what you were shown"):
            self.runner.approval.approve(test_runner.PASSWORD, "photos", {"one": shown})
        self.approve("photos", one="auto")
        self.assertEqual(self.record.epic("photos").walks["one"].agreed["preflight"], "warned")
        self.assertTrue(self.runner.approval.holds("photos", "one"))

    # @spec WORK-DESK-025
    def test_what_is_for_the_agent(self):
        self.draft(card(checks=CHECKS))
        walk = self.record.epic("photos").walks["one"]
        event = {"kind": "tried", "of": walk.sha256, "checks": [{"ended": 0, "said": ""}, {"ended": 1, "said": ""}]}
        self.assertFalse(is_for_the_agent(event, walk))
        event["checks"][1]["ended"] = 0
        self.assertTrue(is_for_the_agent(event, walk))
        self.assertFalse(is_for_the_agent({**event, "of": "0" * 64}, walk))
        self.assertTrue(is_for_the_agent({"kind": "advised", "way": "split"}, walk))
        self.assertFalse(is_for_the_agent({"kind": "advised", "way": "none"}, walk))
        self.assertFalse(is_for_the_agent({"kind": "judged"}, walk))


class Numbers(Base):
    def numbers(self, epic="photos", walk="one"):
        return self.record.epic(epic).walks[walk].last("started").get("numbers")

    # @spec WORK-PREFLIGHT-040, WORK-PREFLIGHT-041
    def test_each_walk_has_its_own(self):
        self.base = self.commit(self.repo, {"docs/a/a-specs.md": "- [x] **SITE-A-007**: x\n- [ ] **SITE-A-012**: x\n- [x] **SITE-B-003**: see SITE-A-050\n", "docs/b/b-specs.md": "**OTHER-001**: x\n",
                                            "docs/a/a-design.md": "**SITE-A-099**\n"})
        self.epic("photos", card(scope=["docs/a/**"]), one="manual")
        self.started()
        self.assertEqual(self.numbers(), {"SITE-A": [13, 12 + NUMBERS], "SITE-B": [4, 3 + NUMBERS]})
        self.assertEqual(self.runner.told_of("photos", "one")["numbers"], self.numbers())
        self.git(self.work, "fetch", "-q", self.repo, "main")
        self.git(self.work, "reset", "-q", "--hard", "FETCH_HEAD")
        self.hand({"docs/a/a-specs.md": "**SITE-A-013**: x\n"})
        self.assertEqual(self.state_of(), "held")  # so another may start on the same files
        self.epic("music", card(scope=["docs/**"]))
        self.started(epic="music")
        self.assertEqual(self.numbers("music"), {"OTHER": [2, 1 + NUMBERS], "SITE-A": [13 + NUMBERS, 12 + 2 * NUMBERS], "SITE-B": [4 + NUMBERS, 3 + 2 * NUMBERS]})
        self.assertTrue(self.record.epic("music").damaged is None)

    # @spec WORK-PREFLIGHT-040
    def test_a_repo_without_specs(self):
        self.epic("photos", card())
        self.started()
        self.assertIsNone(self.numbers())
        self.assertEqual(self.runner.told_of("photos", "one")["numbers"], {})


HAS_ROOM = shutil.which("bwrap") and subprocess.run(["bwrap", "--unshare-all", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "true"], capture_output=True).returncode == 0


class Room(unittest.TestCase):
    """The hands' side, against a desk that the test plays."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.repo, self.work = self.top / "repo", self.top / "work"
        for folder in (self.repo, self.work):
            folder.mkdir()
        (self.work / "secret").write_text("another walk")
        git = ["git", "-C", self.repo, "-c", "user.name=a", "-c", "user.email=a@example.com"]
        (self.repo / "films.txt").write_text("a film\n")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
            subprocess.run([*git, *args], check=True)
        subprocess.run([*git, "bundle", "create", "-q", self.top / "bundle", "main"], check=True)
        self.trials = trial.Trials(self.work, path="unused")
        self.said = []

    def turn(self, *commands, offers=True):
        """One turn of the hands with these commands. Returns what they told the desk."""
        def ask(verb, path, into=None, **more):
            if verb == "to-try":
                into.write((self.top / "bundle").read_bytes() if offers else b"")
                into.flush()
                return {"trial": {"id": "7", "epic": "photos", "walk": "one", "branch": "main", "commands": list(commands)} if offers else None}
            self.said.append((verb, more))
            return {}
        with mock.patch.object(wire, "ask", ask), mock.patch.object(trial, "log"):
            self.trials.turn()
        self.assertFalse(self.trials.folder.exists())
        return self.said.pop() if self.said else None

    def ends(self, *commands):
        verb, more = self.turn(*commands)
        self.assertEqual((verb, sorted(more), more.get("id")), ("tried", ["ends", "id"], "7"), more)
        return more["ends"]

    # @spec WORK-PREFLIGHT-030, WORK-PREFLIGHT-031, WORK-PREFLIGHT-033
    @unittest.skipUnless(HAS_ROOM, "bwrap can make no room here")
    def test_what_is_in_the_room(self):
        """Everything in it is named here, so that nothing can be reached that nobody thought of: a socket, a disk, another walk."""
        with mock.patch.dict(os.environ, {"TOKEN": "a secret"}):
            ends = self.ends("cat films.txt; echo changed > films.txt; git status --short", "cat films.txt", f"ls -A / /tmp /var; cat {self.work}/secret", "pwd; env | sort; cat /proc/[0-9]*/environ | tr '\\0' '\\n'",
                             "for f in / /etc /usr /repo /dev /var; do ! echo x 2>&1 > $f/planted || exit 0; done; exit 9", "ls /proc | grep -c '^[0-9]'; cat /proc/net/dev | tail -n +3 | cut -d: -f1", "exit 7",
                             "cat; echo end; echo x > /dev/null && echo x > /dev/shm/x && echo x > /var/tmp/x && cat /tmp/x", "git log --oneline desk/main | wc -l; git branch --show-current")
        self.assertEqual([e["ended"] for e in ends], [0, 0, 1, 0, 9, 0, 7, 0, 0], ends)
        self.assertEqual((ends[0]["said"], ends[1]["said"]), ("a film\n M films.txt\n", "a film\n"))  # a clone for each
        links = [name for name in ("bin", "lib", "lib32", "lib64", "sbin") if os.path.lexists(f"/{name}")]
        self.assertEqual(ends[2]["said"].split("\n\n")[0].split(), ["/:", *sorted(["dev", "etc", "proc", "repo", "tmp", "usr", "var", *links])])
        self.assertIn("/var:\ntmp\n", ends[2]["said"])
        self.assertIn("No such file", ends[2]["said"])
        self.assertIn(f"{self.work}/photos/one\n", ends[3]["said"])
        self.assertNotIn("TOKEN", ends[3]["said"])
        processes, *nets = ends[5]["said"].split()
        self.assertLess(int(processes), 8)
        self.assertEqual(nets, ["lo"])
        self.assertEqual(ends[7]["said"], "end\nx\n")
        self.assertEqual(ends[8]["said"].split(), ["1", "main"])
        self.assertEqual((self.repo / "films.txt").read_text(), "a film\n")
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), ["secret"])

    # @spec WORK-PREFLIGHT-036
    @unittest.skipUnless(HAS_ROOM, "bwrap can make no room here")
    def test_what_a_command_can_use_up(self):
        """The limits, made small."""
        fill = "i=0; while head -c 1000000 /dev/zero > {0}/$i 2>/dev/null; do i=$((i+1)); test $i -lt 40 || exit 9; done; echo full"
        size = 4 * 2 ** 20
        with mock.patch.multiple(trial, CLONE=size, TEMPORARY=size, SHARED=size, PROCESSES=20):
            ends = self.ends(*(fill.format(folder) for folder in (".", "/tmp", "/dev/shm")), "prlimit --nproc --noheadings --output SOFT", "for i in $(seq 40); do sleep 0.4 & done; wait; echo all of them")
        self.assertEqual([(e["ended"], e["said"]) for e in ends[:4]], [(0, "full\n")] * 3 + [(0, "20\n")])
        if os.stat("/proc/self/ns/user").st_uid:  # the limit does not bind the machine's real root, whom a container may have here
            self.assertIn("fork", ends[4]["said"])

    # @spec WORK-PREFLIGHT-032, WORK-PREFLIGHT-033
    @unittest.skipUnless(HAS_ROOM, "bwrap can make no room here")
    def test_what_does_not_end(self):
        mark = f"987{os.getpid()}"
        with mock.patch.object(trial, "EACH", 1), mock.patch.object(trial, "WHOLE", 2):
            began = time.monotonic()
            ends = self.ends(f"echo begun; (setsid sleep {mark} &); sleep {mark}", "yes", "true", "true")
        self.assertLess(time.monotonic() - began, 15)
        self.assertEqual([e["ended"] for e in ends], [None, None, None, None])
        self.assertEqual(ends[0]["said"], "begun\n")
        self.assertLessEqual(len(ends[1]["said"]), trial.KEPT)
        time.sleep(0.3)
        left = [p for p in Path("/proc").glob("[0-9]*/cmdline") if mark.encode() in self.line(p)]
        self.assertEqual(left, [])

    @staticmethod
    def line(path):
        try:
            return path.read_bytes()
        except OSError:
            return b""

    # @spec WORK-PREFLIGHT-033
    @unittest.skipUnless(HAS_ROOM, "bwrap can make no room here")
    def test_nothing_of_the_room_gets_outside(self):
        """What git runs is written into the clone, which nobody outside ever sees, and the history that it reads from cannot be changed."""
        self.trials.folder.mkdir()
        (self.trials.folder / "left").write_text("by an earlier run")
        outside, real = [], self.trials.end_of

        def end_of(command, limit):
            got = real(command, limit)
            outside.append(sorted(str(p.relative_to(self.trials.folder)) for p in self.trials.folder.rglob("*")))
            return got
        with mock.patch.object(self.trials, "end_of", end_of):
            self.ends("touch .git/planted; git config core.fsmonitor 'touch /tmp/x'; mkdir -p a/b; chmod 0 a", "touch /repo/planted; git -C /repo config core.fsmonitor 'touch /tmp/x'",
                      "python3 -c 'import os\nfor n in range(3000): os.mkdir(\"d\"); os.chdir(\"d\")'", "true")
        self.assertEqual(len(outside), 5)
        self.assertEqual([folder for folder in outside if folder != outside[0]], [])

    # @spec WORK-PREFLIGHT-035
    def test_a_turn_that_fails(self):
        """Whatever goes wrong with one card, the next one gets its turn."""
        turns = []

        def turn():
            turns.append(1)
            if len(turns) == 3:
                self.trials.stop.set()
            raise [RecursionError("deep"), KeyError("trial"), OSError("full")][len(turns) - 1]
        with mock.patch.object(self.trials, "turn", turn), mock.patch.object(trial, "AGAIN", 0.01), mock.patch.object(trial, "log") as log:
            self.trials.serve()
        self.assertEqual((len(turns), log.call_count), (3, 3))

    # @spec WORK-PREFLIGHT-034
    def test_no_room(self):
        self.trials.bwrap = "/nonexistent/bwrap"
        verb, more = self.turn("touch /tmp/planted")
        self.assertEqual((verb, more["id"]), ("untried", "7"))
        self.assertIn("/nonexistent/bwrap", more["problem"])
        poor = self.top / "poor"
        poor.write_text("#!/bin/sh\necho 'bwrap: No permissions to create new namespace' >&2\nexit 1\n")
        poor.chmod(0o755)
        self.trials.bwrap = str(poor)
        verb, more = self.turn("true")
        self.assertEqual((verb, more["problem"]), ("untried", "no closed room can be made here: bwrap: No permissions to create new namespace"))

    def test_nothing_to_try(self):
        self.assertIsNone(self.turn(offers=False))

    # @spec WORK-PREFLIGHT-035
    def test_beside_the_sessions(self):
        """The hands' service gives the trials a thread of their own."""
        from lid_homelab import hands
        began, turns = threading.Event(), []

        def serve(this):
            began.set()
            time.sleep(30)
        with mock.patch.object(trial.Trials, "serve", serve), mock.patch.object(hands.Hands, "serve", lambda this: turns.append(began.wait(10))), mock.patch("signal.signal"), mock.patch("os.umask"):
            hands.main(config.Config({"paths.work": str(self.work)}, set(), {}))
        self.assertEqual(turns, [True])


if __name__ == "__main__":
    unittest.main()
