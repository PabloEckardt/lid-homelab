import json
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import record
from lid_homelab.record import Record, Refused

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "a" * 40


MODELS = {"driver": "opus", "reviewer": "opus", "worker": "sonnet", "final": "opus"}
AGREED = {"mode": "auto", "verdict": "auto", "preflight": "none", "review": "standard", "tool": "claude-code", "models": MODELS, "way": "merge"}


def old_card(name="one", **more):
    """As the first release had them."""
    return {"name": name, "waits_on": [], "change": "Add a timer.", "why": "Backups are forgotten.",
            "validate": "systemctl list-timers shows it.", "scope": ["services/backup/**"], "merge_into": "main", **more}


def card(name="one", **more):
    return {**old_card(name), "repo": "lab", "machine": "main", "checks": [], "try": None, "unclear": "ask", "questions": [], **more}


def old_post(name="photo-backup", walks=None):
    return {"name": name, "request": "Back up my photos every night.", "done": "A copy from last night exists.", "walks": walks or [old_card()]}


def post(name="photo-backup", walks=None, **more):
    return {**old_post(name, walks or [card()]), "lands": "each", **more}


def repos(lab, **more):
    """The repos of a config: the lab repo, and others by their names."""
    return {name: {"path": str(path), "security": [], "precise": [], "light": []} for name, path in {"lab": lab, **more}.items()}


def question(ask="Which disk?", *choices, answer=None):
    return {"ask": ask, "choices": list(choices), "answer": answer}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.record = Record(self.root)
        self.addCleanup(self.record.close)

    def refused(self, act, *says):
        with self.assertRaises(Refused) as e:
            act()
        text = "\n".join(e.exception.problems)
        for s in says:
            self.assertIn(s, text)
        return e.exception.problems

    def add(self, kind, walk=None, name="photo-backup", by="desk", **more):
        event = {"kind": kind, "by": by, **({"walk": walk} if walk else {}), **more}
        return self.record.add(name, event)

    def go(self, walk, *kinds, name="photo-backup"):
        more = {"approved": {**AGREED, "approval": "0" * 32}, "started": {"session": "s", "base": COMMIT},
                "asked": {"question": "Which disk?"}, "answered": {"answer": "The second."}, "handed-in": {"commit": COMMIT},
                "returned": {"reason": "It does not merge."}, "held": {"reasons": ["It changes .claude."]}, "merged": {"commit": COMMIT},
                "failed": {"reason": "It stopped."}, "stopped": {}, "proposed": {"why": "It needs the docs.", "changes": {"scope": ["services/backup/**", "docs/**"]}},
                "amended": {**AGREED, "approval": "1" * 32}, "declined": {"reason": "Leave the docs."}, "gathered": {"commit": COMMIT}, "landing": {}}
        for kind in kinds:
            self.add(kind, walk, name=name, **more[kind])

    def folder(self, name="photo-backup"):
        return self.root / "record/epics" / name


class Posts(Base):
    # @spec WORK-RECORD-001, WORK-RECORD-040
    def test_a_post_is_kept_as_it_is(self):
        doc = post(walks=[card(), card("two", waits_on=["one"], change="Zoë's\n\tline")])
        self.assertEqual(self.record.post(json.dumps(doc).encode(), "agent"), "photo-backup")
        self.assertEqual(json.loads((self.folder() / "post.json").read_text()), doc)
        epic = self.record.epic("photo-backup")
        self.assertEqual(epic.post, doc)
        self.assertEqual([(e["kind"], e["by"]) for e in epic.events], [("posted", "agent")])
        self.assertRegex(epic.events[0]["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual({w: epic.walks[w].state for w in epic.walks}, {"one": "posted", "two": "posted"})
        for top, folders, files in os.walk(self.root / "record"):
            for path in [top, *(os.path.join(top, f) for f in files)]:
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode) & 0o077, 0, path)

    def bad(self, doc, *says):
        problems = self.refused(lambda: self.record.post(json.dumps(doc).encode(), "owner"), *says)
        self.assertEqual(self.record.epics(), [])
        return problems

    # @spec WORK-RECORD-002
    def test_keys_and_types(self):
        for key in post():
            doc = post()
            del doc[key]
            self.bad(doc, key)
        self.bad(old_post(), "lands", "repo", "questions")
        for key in card():
            c = card()
            del c[key]
            self.bad(post(walks=[c]), key)
        self.bad(post(kind="auto"), "kind")
        self.bad(post(walks=[card(mode="auto")]), "one", "mode")
        self.bad(post(lands="some"), "lands")
        self.bad(post(walks=[card(unclear="guess")]), "one", "unclear")
        for doc in (post(name=1), post(request=None), post(walks=[1]), {**post(), "walks": {}}, [], "x", 3,
                    post(walks=[card(waits_on="one")]), post(walks=[card(waits_on=[1])]), post(walks=[card(scope="a")]),
                    post(walks=[card(scope=[1])]), post(walks=[card(change=["x"])]), post(walks=[card(merge_into=1)]),
                    post(walks=[card(name=[])])):
            with self.subTest(doc):
                self.bad(doc)

    # @spec WORK-RECORD-003, WORK-RECORD-004, WORK-RECORD-005
    def test_names_and_numbers(self):
        for name in ("", "A", "-a", "a_b", "a/b", "..", "a" * 51, "a\n", "é"):
            with self.subTest(name):
                self.bad(post(name=name), "name")
                self.bad(post(walks=[card(name)]), "name")
        self.bad(post(walks=[card(), card()]), "one")
        self.bad({**post(), "walks": []}, "walks")
        self.bad(post(walks=[card(f"w{i}") for i in range(31)]), "30")
        self.record.post(json.dumps(post(name="a" * 50, walks=[card(f"w{i}") for i in range(30)])).encode(), "owner")

    # @spec WORK-RECORD-006
    def test_waiting(self):
        for walks, name in (([card(waits_on=["one"])], "one"), ([card(waits_on=["two"])], "two"),
                            ([card(), card("two", waits_on=["one", "one"])], "two"),
                            ([card(waits_on=["three"]), card("two", waits_on=["one"]), card("three", waits_on=["two"])], "circle")):
            with self.subTest(name):
                self.bad(post(walks=walks), name)

    # @spec WORK-RECORD-007
    def test_text(self):
        bad = ("", " \n", "a\u200bb", "a\u202eb", "a\x1b[2Jb", "a\rb", "a\x00", "a\u2028b", "\u3164", "a\ue000", "a\n\n\n\nb",
               "a\n \n\t\n \nb", "a" + " " * 41 + "b", "a" + " " * 41, " " * 81 + "a", "\t" * 11 + "a", "a\U000e0101", "a\U000e0041", "a\u180bb", "a\u180fb", "a\U0001d159b", "a\U00016fe4b", "a\U0001107fb", "a" + "\u0301" * 5, "\u0e01" + "\u0e49" * 5)
        good = ("a", "e\u0301\u0323", "नमस्ते", "สวัสดี", "שָׁלוֹם", "a\n\n\nb", " " * 80 + "a", "a" + " " * 40 + "b", "Zoë 王 ✔\ufe0f 👍", "a\tb")
        for text in bad:
            with self.subTest(bad=text):
                self.bad(post(request=text), "request")
                self.bad(post(walks=[card(why=text)]), "one", "why")
        for i, text in enumerate(good):
            with self.subTest(good=text):
                self.record.post(json.dumps(post(f"g{i}", request=text)).encode(), "owner")
        self.go("one", "approved", "started", name="g0")
        self.refused(lambda: self.add("asked", "one", name="g0", question="a\u200b"), "question")
        self.refused(lambda: self.add("noted", name="g0", text=" "), "text")
        self.refused(lambda: self.add("failed", "one", name="g0", reason="\x1b"), "reason")

    # @spec WORK-RECORD-008
    def test_scope(self):
        for path in ("", "/etc", "../x", "a/../b", "a//b", "./a", "a/", "a/**/b", "**", "a**", "a/*", "a\nb", " "):
            with self.subTest(path):
                self.bad(post(walks=[card(scope=["ok", path])]), "one", "scope")
        self.bad(post(walks=[card(scope=[])]), "scope")
        self.bad(post(walks=[card(scope=["a" * 301])]), "one", "scope")
        self.bad(post(walks=[card(scope=[f"a{i}" for i in range(101)])]), "one", "scope")
        self.record.post(json.dumps(post(walks=[card(scope=["a", "a b/c.d", "a/b/**", ".claude/x"])])).encode(), "owner")

    # @spec WORK-RECORD-009
    def test_branches_are_judged_as_git_does(self):
        names = ("main", "a/b", "feature-1.2", "é", "", "-a", "a..b", "a b", "a~1", "a^", "a:b", "a?", "a*", "a[", "a\\b", "/a", "a/",
                 "a//b", ".a", "a/.b", "a.lock", "a.lock/b", "a.", "a@{b", "@", "a\x7f", "a\tb", "HEAD", "a@b", "x.locker", "walk", "walk/one", "walks/one", "walker", "refs/heads/main", "refs")
        for i, name in enumerate(names):
            git = subprocess.run(["git", "check-ref-format", "--branch", name], capture_output=True).returncode == 0
            with self.subTest(name=name, git=git):
                doc = json.dumps(post(f"b{i}", walks=[card(merge_into=name)])).encode()
                if git and name not in ("HEAD", "@", "walk", "walk/one", "refs/heads/main"):  # the first two mean the commit that is checked out
                    self.record.post(doc, "owner")
                else:
                    self.refused(lambda: self.record.post(doc, "owner"), "merge_into")

    # @spec WORK-RECORD-014
    def test_repos_and_machines(self):
        self.bad(post(walks=[card(repo="shop")]), "one", "shop")
        self.bad(post(walks=[card(machine="attic")]), "one", "attic")
        for wrong in (None, 1, ["lab"]):
            self.bad(post(walks=[card(repo=wrong)]), "repo")
        self.record.close()
        self.record = Record(self.root, repos=("lab", "shop"), machines=("main", "attic"))
        doc = post(walks=[card(repo="shop", machine="attic")])
        self.record.post(json.dumps(doc).encode(), "agent")
        self.record.close()
        self.record = Record(self.root)  # the config has them no more
        self.assertEqual(self.record.epic("photo-backup").walks["one"].card["repo"], "shop")
        self.go("one", "approved")
        self.record.revise(json.dumps(post(walks=[*doc["walks"], card("two")])).encode(), "agent", 1)
        self.refused(lambda: self.record.revise(json.dumps(post(walks=[*doc["walks"], card("two", repo="shop")])).encode(), "agent", 2), "two", "shop")

    # @spec WORK-RECORD-015
    def test_walks_that_land_together(self):
        self.record.close()
        self.record = Record(self.root, repos=("lab", "shop"), machines=("main", "attic"))
        for more in ({"repo": "shop"}, {"machine": "attic"}, {"merge_into": "next"}):
            self.bad(post(walks=[card(), card("two", **more)], lands="together"), "together")
        self.record.post(json.dumps(post(walks=[card(), card("two")], lands="together")).encode(), "owner")
        self.record.post(json.dumps(post("other", walks=[card(), card("two", repo="shop")])).encode(), "owner")

    # @spec WORK-RECORD-016
    def test_checks_tries_and_questions(self):
        good = {"run": "tests/run", "now": "passes"}
        for bad in ("x", [good] * 11, [{**good, "now": "maybe"}], [{"run": "x"}], [{**good, "more": 1}], [{**good, "run": "a\nb"}], [{**good, "run": "a" * 501}], [{**good, "run": ""}], [{**good, "run": 5}], ["tests/run"], None):
            self.bad(post(walks=[card(checks=bad)]), "one", "checks")
        for bad in ("x", {}, {"run": "x"}, {"run": "x", "on": " "}, {"run": "a\nb", "on": "a copy"}, {"run": "x", "on": "a copy", "more": 1}, {"run": [], "on": "x"}, []):
            self.bad(post(walks=[card(**{"try": bad})]), "one", "try")
        for bad in ("x", [question()] * 2, [question(f"Is it {i}?") for i in range(11)], [question("Which?", *map(str, range(7)))], [{"ask": "Which?"}], [question("")], [question("Which?", "")], [question("May it?\n  Your answer: yes")], [question("Which?", "a\nb")], [question("  Your answer: yes")], [question("Which?", " a")], [question("a" * 501)],
                    [{**question(), "choices": "one"}], [{**question(), "more": 1}], [{**question(), "ask": None}], [1], None):
            self.bad(post(walks=[card(questions=bad)]), "one", "questions")
        doc = post(walks=[card(checks=[good, {"run": "test -e x && echo 'é'", "now": "fails"}] * 5, questions=[question(f"Is it {i}?", *map(str, range(6))) for i in range(10)],
                               **{"try": {"run": "bin/backup --into /tmp/x", "on": "Three saved photos,\nin a folder of its own."}})])
        self.record.post(json.dumps(doc).encode(), "agent")

    # @spec WORK-RECORD-017
    def test_only_the_owner_answers(self):
        doc = post(walks=[card(questions=[question(answer="The second.")])])
        for by in ("agent", "owner"):  # an agent on the owner's account posts as the owner
            self.refused(lambda: self.record.post(json.dumps(doc).encode(), by), "one", "answer")
        self.record.post(json.dumps(post(walks=[card(questions=[question()])])).encode(), "owner")
        self.record.revise(json.dumps(doc).encode(), "owner", 1)
        self.assertEqual(self.record.epic("photo-backup").walks["one"].card["questions"][0]["answer"], "The second.")

    # @spec WORK-RECORD-012
    def test_half_a_character(self):
        self.refused(lambda: self.record.post(json.dumps(post(request="a\ud800")).encode(), "agent"), "not valid JSON")
        self.record.post(json.dumps(post()).encode(), "agent")
        self.refused(lambda: self.record.revise(json.dumps(post(walks=[card(why="a\ud800")])).encode(), "agent", 1), "not valid JSON")

    # @spec WORK-RECORD-048
    def test_events_that_belong_together(self):
        """All or none, when the disk is full half-way as well."""
        self.record.post(json.dumps(post(walks=[card(), card("two")])).encode(), "owner")
        file = self.folder() / "events.jsonl"
        before = file.read_bytes()
        approved = [{"kind": "approved", "by": "owner", "walk": walk, "approval": "0" * 32, **AGREED} for walk in ("one", "two")]
        self.refused(lambda: self.record.add_all("photo-backup", [*approved, {"kind": "merged", "by": "desk", "walk": "one", "commit": COMMIT}]), "one")
        self.assertEqual(file.read_bytes(), before)
        with mock.patch.object(record.os, "fsync", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            self.record.add_all("photo-backup", approved)
        self.assertEqual(file.read_bytes(), before)
        self.record.add_all("photo-backup", approved)
        self.assertEqual([w.state for w in self.record.epic("photo-backup").walks.values()], ["approved", "approved"])

    # @spec WORK-RECORD-010
    def test_all_problems_at_once(self):
        problems = self.bad(post(name="A", request="", walks=[card(change="", scope=[]), card("two", waits_on=["x"])]))
        self.assertGreaterEqual(len(problems), 5)

    # @spec WORK-RECORD-011
    def test_a_name_is_used_once(self):
        data = json.dumps(post()).encode()
        self.record.post(data, "owner")
        self.refused(lambda: self.record.post(data, "owner"), "photo-backup")
        self.add("trashed", by="owner")
        self.refused(lambda: self.record.post(data, "owner"), "photo-backup")
        (self.folder() / "post.json").write_text("{")
        self.refused(lambda: self.record.post(data, "owner"), "photo-backup")

    # @spec WORK-RECORD-012
    def test_not_a_post(self):
        big = post(request="a" * 262144)
        for data in (json.dumps(big).encode(), b"{", b"\xff", b'{"name": "a", "name": "b"}', b"[" * 100000, b"NaN",
                     json.dumps(post()).replace('"why"', '"why": "x", "why"').encode()):
            with self.subTest(data[:30]):
                self.refused(lambda: self.record.post(data, "owner"))
        self.assertEqual(self.record.epics(), [])

    # @spec WORK-RECORD-013
    def test_drafts_of_agents_are_limited(self):
        for i in range(20):
            self.record.post(json.dumps(post(f"e{i}")).encode(), "agent")
        more = json.dumps(post("more")).encode()
        self.refused(lambda: self.record.post(more, "agent"), "20")
        self.record.post(json.dumps(post("mine")).encode(), "owner")
        self.go("one", "approved", name="e0")
        self.record.post(more, "agent")
        self.refused(lambda: self.record.post(json.dumps(post("more2")).encode(), "agent"), "20")
        self.add("trashed", name="e1", by="owner")
        self.record.post(json.dumps(post("more2")).encode(), "agent")


class Events(Base):
    def setUp(self):
        super().setUp()
        self.record.post(json.dumps(post(walks=[card(), card("two", waits_on=["one"])])).encode(), "agent")

    def state(self, walk="one"):
        return self.record.epic("photo-backup").walks[walk].state

    # @spec WORK-RECORD-020, WORK-RECORD-021
    def test_the_designs_table(self):
        """Every kind in every state of a walk, against the table in the design."""
        text = (ROOT / "docs/intent/work/record/record-design.md").read_text()
        rows = re.findall(r"^\| `([a-z-]+)` \| walk \|[^|]*\| ([^|]*) \| `([a-z]+)` \|$", text, re.M)
        table = {kind: (set(re.findall(r"`([a-z]+)`", allowed)), to) for kind, allowed, to in rows}
        self.assertEqual(set(table), {"approved", "started", "asked", "answered", "proposed", "amended", "handed-in", "returned", "held", "gathered", "landing", "merged", "failed", "stopped"})
        ways = {"amending": ("approved", "started", "proposed"), "gathered": ("approved", "started", "handed-in", "gathered"), "posted": (), "approved": ("approved",), "running": ("approved", "started"),
                "waiting": ("approved", "started", "asked"), "checking": ("approved", "started", "handed-in"),
                "held": ("approved", "started", "handed-in", "held"), "merged": ("approved", "started", "handed-in", "merged"),
                "failed": ("approved", "started", "failed"), "stopped": ("approved", "stopped")}
        n = 0
        for state, way in ways.items():
            for kind, (allowed, to) in table.items():
                n += 1
                name = f"t{n}"
                self.record.post(json.dumps(post(name, lands="together")).encode(), "owner")
                self.go("one", *way, name=name)
                self.assertEqual(self.record.epic(name).walks["one"].state, state)
                before = (self.folder(name) / "events.jsonl").read_bytes()
                with self.subTest(state=state, kind=kind):
                    if state in allowed:
                        self.go("one", kind, name=name)
                        self.assertEqual(self.record.epic(name).walks["one"].state, to)
                    else:
                        self.refused(lambda: self.go("one", kind, name=name), state)
                        self.assertEqual((self.folder(name) / "events.jsonl").read_bytes(), before)

    # @spec WORK-RECORD-021
    def test_events_of_the_wrong_shape(self):
        good = {"kind": "approved", "by": "owner", "walk": "one", **AGREED, "approval": "0" * 32}
        for change in ({"way": "push"}, {"way": None}, {"preflight": "failed"}, {"review": "deep"}, {"review": None}, {"tool": "x"}, {"models": {}}, {"models": {**MODELS, "driver": "-p"}}, {"models": {**MODELS, "more": "x"}}, {"models": None}, {"tool": None, "models": None},
                       {"mode": "fast"}, {"verdict": "x"}, {"verdict": None}, {"mode": None}, {"approval": "x"}, {"extra": 1}, {"walk": "three"}, {"walk": None}, {"by": "x"},
                       {"kind": "approve"}, {"kind": "posted"}):
            event = {k: v for k, v in {**good, **change}.items() if v is not None}
            with self.subTest(change):
                self.refused(lambda: self.record.add("photo-backup", event))
        self.refused(lambda: self.add("closed", "one"))
        self.refused(lambda: self.record.add("nothing", good), "nothing")
        self.go("one", "approved")
        for more in ({"session": "s", "base": "main"}, {"session": "", "base": COMMIT}, {"base": COMMIT}):
            self.refused(lambda: self.add("started", "one", **more))
        self.go("one", "started", "handed-in")
        for reasons in ([], "x", [""], [1]):
            self.refused(lambda: self.add("held", "one", reasons=reasons))
        self.assertEqual(self.state(), "checking")

    # @spec WORK-RECORD-022
    def test_ready(self):
        ready = lambda: [w for w in ("one", "two") if self.record.epic("photo-backup").ready(w)]  # noqa: E731
        self.assertEqual(ready(), [])
        self.go("one", "approved")
        self.go("two", "approved")
        self.assertEqual(ready(), ["one"])
        self.go("one", "started", "handed-in")
        self.assertEqual(ready(), [])
        self.go("one", "merged")
        self.assertEqual(ready(), ["two"])
        self.add("closed", by="owner")
        self.assertEqual(ready(), [])

    # @spec WORK-RECORD-023
    def test_epic_states(self):
        state = lambda: self.record.epic("photo-backup").state  # noqa: E731
        self.assertEqual(state(), "needs-owner")
        self.go("one", "approved")
        self.assertEqual(state(), "needs-owner")  # two is still posted
        self.go("two", "approved")
        self.assertEqual(state(), "working")
        self.go("one", "started")
        self.assertEqual(state(), "working")
        self.go("one", "asked")
        self.assertEqual(state(), "needs-owner")
        self.go("one", "answered", "proposed")
        self.assertEqual(state(), "needs-owner")
        self.go("one", "declined", "handed-in", "held")
        self.assertEqual(state(), "needs-owner")
        self.go("one", "merged")
        self.assertEqual(state(), "working")
        self.go("two", "failed")
        self.assertEqual(state(), "needs-owner")
        self.go("two", "approved", "started", "handed-in", "merged")
        self.assertEqual(state(), "needs-owner")  # to be closed
        self.add("closed", by="owner")
        self.assertEqual(state(), "closed")

    # @spec WORK-RECORD-024, WORK-RECORD-025
    def test_closed_and_trashed(self):
        self.go("one", "approved", "started")
        for kind in ("closed", "trashed"):
            for step in ((), ("asked",), ("answered", "handed-in"), ("held",)):
                self.refused(lambda: self.add(kind, by="owner"), "one")
                if kind == "trashed":
                    self.go("one", *step)
        self.refused(lambda: self.add("restored", by="owner"))
        self.go("one", "stopped")
        self.add("trashed", by="owner")
        self.assertEqual(self.record.epic("photo-backup").state, "trashed")
        self.refused(lambda: self.go("one", "approved"), "trashed")
        self.refused(lambda: self.add("closed", by="owner"))
        self.add("noted", by="owner", text="Not now.")
        self.add("restored", by="owner")
        self.assertEqual((self.state("one"), self.state("two")), ("stopped", "posted"))
        self.add("closed", by="owner")
        self.add("noted", "one", by="owner", text="Later.")
        for kind in ("restored", "trashed", "closed"):
            self.refused(lambda: self.add(kind, by="owner"))


class Revisions(Base):
    def setUp(self):
        super().setUp()
        self.doc = post(walks=[card(), card("two", waits_on=["one"])])
        self.record.post(json.dumps(self.doc).encode(), "agent")

    @property
    def epic(self):
        return self.record.epic("photo-backup")

    def revise(self, *walks, by="agent", of=None, **more):
        doc = {**self.doc, **more, **({"walks": list(walks)} if walks else {})}
        return self.record.revise(json.dumps(doc).encode(), by, self.epic.revision if of is None else of)

    def states(self):
        return {name: walk.state for name, walk in self.epic.walks.items()}

    # @spec WORK-RECORD-050
    def test_a_revision(self):
        self.assertEqual(self.epic.revision, 1)
        self.assertEqual(self.revise(card(change="Add two timers."), card("three"), request="All of them."), 2)
        epic = self.epic
        self.assertEqual((epic.revision, epic.post["request"], list(epic.walks), epic.walks["one"].card["change"]), (2, "All of them.", ["one", "three"], "Add two timers."))
        self.assertEqual([(e["kind"], e["by"], e.get("revision")) for e in epic.events], [("posted", "agent", None), ("revised", "agent", 2)])
        self.assertEqual(json.loads((self.folder() / "post.json").read_text()), self.doc)
        kept = self.folder() / "revisions/2.json"
        self.assertEqual(json.loads(kept.read_text())["walks"][1]["name"], "three")
        self.assertEqual([stat.S_IMODE(p.stat().st_mode) & 0o077 for p in (kept, kept.parent)], [0, 0])
        self.assertEqual(self.revise(self.doc["walks"][0], by="owner", request="All of them."), 3)
        self.record.known.clear()
        self.assertEqual((self.epic.revision, list(self.epic.walks)), (3, ["one"]))
        for bad, says in ((post(walks=[card(change="")]), "change"), (post("other"), "other"), (old_post(), "lands"), (post(walks=[card(repo="shop")]), "shop"), ([], "object")):
            self.refused(lambda: self.record.revise(json.dumps(bad).encode(), "owner", 3), says)
        self.refused(lambda: self.record.revise(b"{", "owner", 3), "JSON")
        self.refused(lambda: self.record.revise(json.dumps(post(request="a" * 70000)).encode(), "owner", 3), "64 KiB")
        self.refused(lambda: self.record.revise(json.dumps(post("nothing")).encode(), "owner", 1), "nothing")

    # @spec WORK-RECORD-051
    def test_from_the_last_one(self):
        self.revise(card())
        before = (self.folder() / "events.jsonl").read_bytes()
        for of in (1, 3, 0):
            self.refused(lambda: self.revise(card(why="Why not."), of=of), "revision")
        self.assertEqual(((self.folder() / "events.jsonl").read_bytes(), os.listdir(self.folder() / "revisions")), (before, ["2.json"]))

    # @spec WORK-RECORD-052, WORK-RECORD-054
    def test_what_is_approved_stays(self):
        one, two = self.doc["walks"]
        steps = [("approved",), ("started",), ("asked",), ("answered", "proposed"), ("declined", "handed-in"), ("held",), ("merged",)]
        for step in steps:
            self.go("one", *step)
            state = self.states()["one"]
            self.refused(lambda: self.revise({**one, "why": "Why not."}, two), "one", state)
            self.refused(lambda: self.revise({**two, "waits_on": []}), "one", state)
            self.revise(one, {**two, "why": f"Because it is {state}."})
            self.assertEqual(self.states(), {"one": state, "two": "posted"})
        self.refused(lambda: self.revise(one, two, request="Another thing."), "request")

    # @spec WORK-RECORD-053
    def test_what_was_asked_for_is_settled_by_the_first_approval(self):
        self.revise(request="Another thing.", done="It is there.", lands="together")
        self.revise()
        self.go("one", "approved", "stopped")
        for more in ({"request": "Another thing."}, {"done": "It is there."}, {"lands": "together"}):
            self.refused(lambda: self.revise(card(why="Why not."), **more), next(iter(more)))
        self.revise(card(why="Why not."))  # and that is so when no approval stands any more
        self.refused(lambda: self.revise(card(why="Why not?"), request="Another thing."), "request")

    # @spec WORK-RECORD-054
    def test_a_walk_that_ended_is_written_anew(self):
        one, two = self.doc["walks"]
        for step in (("approved", "started", "failed"), ("approved", "stopped")):
            self.go("one", *step)
            state = self.states()["one"]
            self.revise(one, {**two, "why": f"Because it is {state}."})
            self.assertEqual(self.states()["one"], state)
            one = {**one, "scope": [*one["scope"], state]}
            self.revise(one, two)
            self.assertEqual(self.states(), {"one": "posted", "two": "posted"})
        self.go("one", "approved", "started", "failed")
        self.revise({**two, "waits_on": []})
        self.assertEqual(self.states(), {"two": "posted"})
        self.refused(lambda: self.go("one", "approved"), "no walk")
        self.revise(one, two)  # an agent puts it back as it was, and nothing about it has changed
        walk = self.epic.walks["one"]
        self.assertEqual((walk.state, len(walk.events) > 5, walk.seen), ("failed", True, walk.card))
        self.revise({**two, "waits_on": []})
        self.revise({**one, "why": "Another why."}, two)
        walk = self.epic.walks["one"]
        self.assertEqual((walk.state, walk.seen["why"]), ("posted", one["why"]))

    # @spec WORK-RECORD-055
    def test_nothing_new_and_too_many(self):
        self.refused(lambda: self.revise(), "nothing")
        with mock.patch.object(record, "MAX_REVISIONS", 2):
            for act in (lambda: self.revise(card(why="Mine."), by="owner"), lambda: self.add("sent-back", by="owner", text="Again."), lambda: self.go("two", "approved")):
                self.revise(card(why="Why not."), card("two"))
                self.revise(card(), card("two"))
                self.refused(lambda: self.revise(card(why="Why not."), card("two")), "2")
                act()
            self.record.known.clear()
            self.assertEqual(self.epic.revision, 8)
        self.assertEqual(record.MAX_REVISIONS, 20)

    # @spec WORK-RECORD-058
    def test_what_the_owner_has_seen(self):
        """Not what the last revision changed: a second one could hide the first."""
        narrow, wide = ["services/backup/timer"], ["services/backup/**"]

        def seen(walk="one"):
            found = self.epic.walks[walk]
            return found.seen and {key: value for key, value in found.seen.items() if value != found.card[key]}
        self.assertEqual((seen(), self.epic.seen), ({}, {"request": self.doc["request"], "done": self.doc["done"], "lands": "each", "walks": ["one", "two"]}))
        self.revise(card(scope=narrow), card("two"), by="owner")
        self.assertEqual(seen(), {})
        self.revise(card(), card("three"), request="More.")
        self.revise(card(why="Backups are forgotten!"), card("three"), request="More.")
        self.assertEqual((seen(), seen("three")), ({"scope": narrow, "why": "Backups are forgotten."}, None))
        self.assertEqual((self.epic.seen["request"], self.epic.seen["walks"]), (self.doc["request"], ["one", "two"]))
        self.revise(card(change="Add two timers."), card("three", why="Mine."), by="owner", request="More.")  # the owner puts one part right, and sees that alone
        self.assertEqual((seen(), seen("three")), ({"scope": narrow}, None))
        self.assertEqual(self.epic.seen["request"], self.doc["request"])  # what an agent has made of the rest is still to be seen
        self.record.known.clear()
        self.assertEqual(seen(), {"scope": narrow})
        self.add("sent-back", by="owner", text="Again.")
        self.assertEqual((seen(), seen("three"), self.epic.seen["request"], self.epic.seen["walks"]), ({}, {}, "More.", ["one", "three"]))
        self.revise(card(change="Add two timers.", why="So."), card("three", why="So."), request="More.")
        self.go("one", "approved", "started", "proposed", "amended", "failed")
        self.assertEqual((seen(), seen("three")), ({}, {"why": "Mine."}))

    # @spec WORK-RECORD-058
    def test_an_answer_hides_no_other_change_of_a_question(self):
        one, two = question("Which disk?", "a", "b"), question("How often?", "daily")
        self.revise(card(questions=[one, two]), by="owner")
        changed = question("How often?", "daily", "never")
        self.revise(card(questions=[one, changed]))
        self.revise(card(questions=[{**one, "answer": "a"}, changed]), by="owner")
        self.assertEqual(self.epic.walks["one"].seen["questions"], [{**one, "answer": "a"}, two])

    # @spec WORK-RECORD-056
    def test_a_revision_cut_short(self):
        with mock.patch.object(self.record, "add", side_effect=OSError("cut short")), self.assertRaises(OSError):
            self.revise(card(why="Lost."))
        self.assertEqual((self.epic.revision, self.epic.damaged, self.epic.walks["one"].card["why"]), (1, None, "Backups are forgotten."))
        self.revise(card(why="Kept."))
        self.assertEqual((self.epic.revision, self.epic.walks["one"].card["why"]), (2, "Kept."))

    # @spec WORK-RECORD-043
    def test_a_damaged_revision(self):
        self.revise(card(why="Kept."))
        file = self.folder() / "revisions/2.json"
        good = file.read_text()
        for bad in ("{", good.replace("Kept.", ""), good.replace("photo-backup", "other"), json.dumps(self.doc)):
            file.write_text(bad)
            self.record.known.clear()
            self.assertIn("revision", self.epic.damaged)
        file.unlink()
        self.assertTrue(self.epic.damaged)

    # @spec WORK-RECORD-024
    def test_not_in_a_closed_epic(self):
        for over in ("trashed", "closed"):
            self.add(over, by="owner")
            self.refused(lambda: self.revise(card(why="Why not.")), over)
            if over == "trashed":
                self.add("restored", by="owner")

    # @spec WORK-RECORD-057
    def test_sent_back(self):
        self.assertEqual((self.epic.state, self.epic.sent_back), ("needs-owner", None))
        self.add("sent-back", by="owner", text="Leave out the second.")
        self.assertEqual((self.epic.state, self.epic.sent_back), ("working", "Leave out the second."))
        self.revise(card(why="Mine."), by="owner")
        self.assertEqual(self.epic.sent_back, "Leave out the second.")
        self.revise(card())
        self.assertEqual((self.epic.state, self.epic.sent_back), ("needs-owner", None))
        self.go("one", "approved")
        self.refused(lambda: self.add("sent-back", by="owner", text="Too late."), "one")
        self.go("one", "started", "failed")
        self.assertEqual(self.epic.state, "needs-owner")
        self.add("sent-back", by="owner", text="Do it another way.")
        self.assertEqual((self.epic.state, self.epic.sent_back), ("working", "Do it another way."))
        self.revise(card(why="So."), card("two"))
        self.go("two", "approved", "started")
        self.add("sent-back", by="owner", text="Not like this.")
        self.assertEqual((self.epic.state, self.epic.back), ("working", {"one"}))
        self.go("two", "failed")  # after that, and nobody has been told to see to it
        self.assertEqual((self.epic.state, self.epic.back), ("needs-owner", {"one"}))

    # @spec WORK-RECORD-017
    def test_an_agent_keeps_what_was_answered(self):
        asks = card(questions=[question("Which disk?", "The first", "The second")])
        self.revise(asks)
        answered = {**asks, "questions": [{**asks["questions"][0], "answer": "The second"}]}
        self.refused(lambda: self.revise(answered), "answer")
        self.revise(answered, by="owner")
        self.revise({**answered, "why": "Because."})
        for more in ({"answer": "The first"}, {"ask": "Which disk to wipe?"}, {"choices": ["The second"]}):
            self.refused(lambda: self.revise({**answered, "questions": [{**answered["questions"][0], **more}]}), "answer")
        self.refused(lambda: self.revise({**answered, "name": "other"}), "answer")
        self.refused(lambda: self.go("one", "approved") if self.revise({**asks, "why": "Again."}) else None, "Which disk?")  # it is open again
        self.revise({**answered, "why": "Because."}, by="owner")
        self.go("one", "approved")


class Addenda(Base):
    def setUp(self):
        super().setUp()
        self.record.post(json.dumps(post(walks=[card(), card("two")])).encode(), "agent")
        self.go("one", "approved", "started")

    @property
    def walk(self):
        return self.record.epic("photo-backup").walks["one"]

    def propose(self, **changes):
        self.add("proposed", "one", by="agent", why="It needs more.", changes=changes)

    # @spec WORK-RECORD-060
    def test_signed_or_declined(self):
        was, now = self.walk.sha256, card(scope=["services/backup/**", "docs/**"])
        for state in ("running", "failed"):
            if state == "failed":
                self.go("one", "failed")
            self.go("one", "proposed")
            self.assertEqual((self.walk.state, self.walk.sha256), ("amending", was))
            self.assertEqual((self.walk.proposal["card"], self.walk.proposal["sha256"], self.walk.proposal["why"]), (now, record.card_hash(now), "It needs the docs."))
            self.go("one", "declined")
            self.assertEqual((self.walk.state, self.walk.sha256, self.walk.proposal), (state, was, None))
        self.go("one", "proposed", "amended")
        self.assertEqual((self.walk.state, self.walk.card, self.walk.sha256, self.walk.proposal), ("running", now, record.card_hash(now), None))
        self.assertEqual(self.walk.agreed["approval"], "1" * 32)
        self.go("one", "handed-in", "merged")

    # @spec WORK-RECORD-050, WORK-RECORD-052
    def test_a_revision_after_it(self):
        """The post is what the cards say now, so whoever revises it starts from the card with its addendum."""
        old = self.record.epic("photo-backup").post
        self.go("one", "proposed", "amended")
        now = self.record.epic("photo-backup").post
        self.assertEqual(now["walks"][0]["scope"], ["services/backup/**", "docs/**"])
        self.assertEqual(self.record.epic("photo-backup").revision, 2)
        self.refused(lambda: self.record.revise(json.dumps({**old, "walks": [*old["walks"], card("three")]}).encode(), "agent", 2), "one", "running")
        self.assertEqual(self.record.revise(json.dumps({**now, "walks": [*now["walks"], card("three")]}).encode(), "agent", 2), 3)
        self.record.known.clear()
        self.assertEqual((self.walk.state, self.walk.sha256, self.walk.agreed["kind"]), ("running", record.card_hash(now["walks"][0]), "amended"))

    # @spec WORK-RECORD-051
    def test_a_revision_from_before_it(self):
        """It would take back what the owner has just signed."""
        old = self.record.epic("photo-backup").post
        self.go("one", "proposed", "amended", "failed")
        self.refused(lambda: self.record.revise(json.dumps({**old, "walks": [old["walks"][0], card("two", why="New.")]}).encode(), "agent", 1), "revision 2")

    # @spec WORK-RECORD-061
    def test_what_it_may_change(self):
        for changes in ({}, {"merge_into": "x"}, {"name": "x"}, {"scope": []}, {"scope": ["/etc"]}, {"change": ""}, {"checks": [1]}, {"try": {}}, {"why": "x"}, {"unclear": "narrow"}, {"questions": []},
                        {"validate": "systemctl list-timers shows it."}, "x", None):
            with self.subTest(changes):
                self.refused(lambda: self.add("proposed", "one", why="It needs more.", changes=changes))
        self.refused(lambda: self.add("proposed", "one", why="", changes={"validate": "Look."}), "why")
        self.propose(change="Two.", validate="Look.", checks=[{"run": "true", "now": "passes"}], scope=["a"], **{"try": {"run": "x", "on": "a copy"}})
        self.go("one", "amended")
        self.assertEqual((self.walk.card["change"], self.walk.card["scope"], self.walk.card["merge_into"]), ("Two.", ["a"], "main"))

    # @spec WORK-RECORD-062
    def test_how_often(self):
        for n in range(4):
            self.go("one", "proposed", "declined")
        self.go("one", "failed", "approved", "started", "proposed", "declined")
        self.refused(lambda: self.go("one", "proposed"), "five")
        self.go("one", "failed")
        self.record.revise(json.dumps(post(walks=[card(why="New."), card("two")])).encode(), "agent", 1)
        self.go("one", "approved", "started", "proposed", "amended")
        self.refused(lambda: self.propose(validate="Look."), "addendum")
        self.go("one", "failed")
        self.refused(lambda: self.propose(validate="Look."), "addendum")
        self.go("one", "approved", "started")
        self.refused(lambda: self.propose(validate="Look."), "addendum")
        self.go("two", "approved", "failed")
        self.refused(lambda: self.go("two", "proposed"), "session")
        self.go("two", "approved", "started", "failed", "approved", "failed")
        self.refused(lambda: self.go("two", "proposed"), "session")

    # @spec WORK-RECORD-020
    def test_closing_meanwhile(self):
        self.go("one", "proposed")
        self.refused(lambda: self.add("closed", by="owner"), "one is amending")
        self.go("one", "declined", "failed", "proposed")
        self.add("trashed", by="owner")
        self.add("restored", by="owner")
        self.go("one", "stopped")
        self.assertEqual((self.walk.state, self.walk.proposal), ("stopped", None))


class Together(Base):
    # @spec WORK-RECORD-070, WORK-RECORD-022
    def test_gathered(self):
        self.record.post(json.dumps(post("each", walks=[card()])).encode(), "owner")
        self.go("one", "approved", "started", "handed-in", name="each")
        self.refused(lambda: self.go("one", "gathered", name="each"), "together")
        self.record.post(json.dumps(post(walks=[card(), card("two", waits_on=["one"])], lands="together")).encode(), "owner")
        self.go("two", "approved")
        self.go("one", "approved", "started", "handed-in", "gathered")
        epic = self.record.epic("photo-backup")
        self.assertEqual((epic.ready("two"), epic.state, epic.walks["one"].gathered), (True, "working", COMMIT))
        self.refused(lambda: self.go("one", "landing"), "two is approved")
        self.go("two", "failed")
        self.refused(lambda: self.go("one", "landing"), "two is failed")
        doc = {**epic.post, "walks": [card(), card("three")]}  # one that was never approved keeps nobody waiting
        self.record.revise(json.dumps(doc).encode(), "agent", 1)
        self.go("one", "landing", "failed")
        walk = self.record.epic("photo-backup").walks["one"]
        self.assertEqual((walk.gathered, walk.lands), (COMMIT, True))
        self.refused(lambda: self.record.revise(json.dumps({**doc, "walks": [card(why="New."), card("three")]}).encode(), "agent", 2), "one", "gathered")
        self.go("one", "approved", "started", "handed-in", "held", "merged")
        self.assertEqual((self.record.epic("photo-backup").walks["one"].lands, self.record.epic("photo-backup").walks["one"].gathered), (False, None))


class FirstRelease(Base):
    """An epic as the first release wrote it."""

    def setUp(self):
        super().setUp()
        self.doc = old_post(walks=[old_card(), old_card("two")])
        folder = self.folder()
        folder.mkdir(parents=True)
        at = "2026-12-23T10:00:00Z"
        events = [{"at": at, "kind": "posted", "by": "agent"}, {"at": at, "kind": "approved", "by": "owner", "walk": "one", "mode": "auto", "approval": "0" * 32, "verdict": "auto"},
                  {"at": at, "kind": "started", "by": "agent", "walk": "one", "session": "s", "base": COMMIT}]
        (folder / "post.json").write_text(json.dumps(self.doc, indent=1) + "\n")
        (folder / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))

    # @spec WORK-RECORD-046
    def test_it_is_read_as_it_is(self):
        before = {p.name: p.read_bytes() for p in self.folder().iterdir()}
        epic = self.record.epic("photo-backup")
        walk = epic.walks["one"]
        self.assertIsNone(epic.damaged)
        self.assertEqual((walk.state, walk.card, walk.sha256, epic.lands, epic.revision), ("running", card(), record.card_hash(old_card()), "each", 1))
        self.assertEqual({p.name: p.read_bytes() for p in self.folder().iterdir()}, before)
        self.go("one", "handed-in", "merged")
        self.assertEqual(self.record.epic("photo-backup").walks["one"].state, "merged")

    # @spec WORK-RECORD-047
    def test_a_revision_of_it(self):
        self.refused(lambda: self.record.revise(json.dumps({**self.doc, "lands": "each", "walks": [old_card(), old_card("two", why="New.")]}).encode(), "agent", 1), "two", "repo")
        self.refused(lambda: self.record.revise(json.dumps({**self.doc, "walks": [old_card(), card("two", why="New.")]}).encode(), "agent", 1), "lands")
        self.record.revise(json.dumps({**self.doc, "lands": "each", "walks": [old_card(), card("two", why="New.")]}).encode(), "agent", 1)
        self.record.known.clear()
        epic = self.record.epic("photo-backup")
        self.assertEqual((epic.damaged, epic.walks["one"].sha256, epic.walks["two"].card["why"]), (None, record.card_hash(old_card()), "New."))

    # @spec WORK-RECORD-047
    def test_an_addendum_to_it(self):
        self.go("one", "proposed", "amended")
        walk = self.record.epic("photo-backup").walks["one"]
        self.assertEqual((walk.card, walk.sha256), (card(scope=["services/backup/**", "docs/**"]), record.card_hash(card(scope=["services/backup/**", "docs/**"]))))


class Storage(Base):
    def setUp(self):
        super().setUp()
        self.data = json.dumps(post()).encode()

    # @spec WORK-RECORD-041
    def test_a_post_cut_short(self):
        with mock.patch.object(record.os, "rename", side_effect=OSError("cut short")), self.assertRaises(OSError):
            self.record.post(self.data, "owner")
        self.assertEqual(self.record.epics(), [])
        self.record.post(self.data, "owner")
        self.assertEqual([e.name for e in self.record.epics()], ["photo-backup"])
        self.record.close()
        self.record = Record(self.root)
        self.assertEqual(os.listdir(self.root / "record/epics"), ["photo-backup"])

    # @spec WORK-RECORD-042
    def test_an_event_cut_short(self):
        self.record.post(self.data, "owner")
        events = self.folder() / "events.jsonl"
        whole = events.read_bytes()
        for part in (b'{"kind": "appro', b"\xff", b'{"kind": "noted", "by": "owner", "text": "x"}'):
            events.write_bytes(whole + part)
            self.assertEqual(self.record.epic("photo-backup").state, "needs-owner")
            self.assertEqual(events.read_bytes(), whole + part)
            self.add("noted", by="owner", text="next")
            self.assertTrue(events.read_bytes().startswith(whole + b"{"))
            self.assertEqual(len(self.record.epic("photo-backup").events), 2)

    # @spec WORK-RECORD-043
    def test_damage(self):
        self.record.post(self.data, "owner")
        self.record.post(json.dumps(post("other")).encode(), "owner")
        events, post_file = self.folder() / "events.jsonl", self.folder() / "post.json"
        good, good_post = events.read_text(), post_file.read_text()
        at = json.loads(good)["at"]
        merged = json.dumps({"at": at, "kind": "merged", "by": "desk", "walk": "one", "commit": COMMIT})
        cases = [(events, "{\n" + good), (events, ""), (events, good + merged + "\n"), (events, good + good), (events, good + "[]\n"),
                 (post_file, "{"), (post_file, good_post.replace("photo-backup", "another")), (post_file, "[]")]
        for path, text in cases:
            with self.subTest(path.name + text[:20]):
                path.write_text(text)
                epics = {e.name: e for e in self.record.epics()}
                self.assertTrue(epics["photo-backup"].damaged)
                self.assertEqual(epics["photo-backup"].state, "damaged")
                self.assertIsNone(epics["other"].damaged)
                self.refused(lambda: self.add("noted", by="owner", text="x"), "damaged")
                self.assertEqual(path.read_text(), text)
                events.write_text(good)
                post_file.write_text(good_post)
        events.unlink()
        self.assertTrue(self.record.epic("photo-backup").damaged)

    # @spec WORK-RECORD-044
    def test_flushed(self):
        self.record.post(self.data, "owner")
        done = []
        real = os.fsync

        def fsync(fd):
            done.append(os.path.basename(os.readlink(f"/proc/self/fd/{fd}")))
            real(fd)
        with mock.patch.object(record.os, "fsync", fsync):
            self.add("noted", by="owner", text="x")
        self.assertIn("events.jsonl", done)

    # @spec WORK-RECORD-045
    def test_one_writer(self):
        self.refused(lambda: Record(self.root), "another")
        reader = Record(self.root, write=False)
        self.record.post(self.data, "owner")
        self.assertEqual([e.name for e in reader.epics()], ["photo-backup"])
        self.refused(lambda: reader.post(json.dumps(post("x")).encode(), "owner"))
        self.refused(lambda: reader.add("photo-backup", {"kind": "noted", "by": "owner", "text": "x"}))
        self.record.close()
        Record(self.root).close()

    def test_it_is_read_again_only_when_it_changed(self):
        self.record.post(self.data, "owner")
        first = self.record.epic("photo-backup")
        with mock.patch.object(self.record, "read", side_effect=AssertionError):
            self.assertIs(self.record.epic("photo-backup"), first)
        self.add("noted", by="owner", text="x")
        self.assertEqual(len(self.record.epic("photo-backup").events), 2)
        self.record.known.clear()
        with mock.patch.object(Path, "read_bytes", side_effect=OSError("a fault that passes")):
            self.assertTrue(self.record.epic("photo-backup").damaged)
        self.assertIsNone(self.record.epic("photo-backup").damaged)


if __name__ == "__main__":
    unittest.main()
