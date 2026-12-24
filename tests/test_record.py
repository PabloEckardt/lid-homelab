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


def card(name="one", **more):
    return {"name": name, "waits_on": [], "change": "Add a timer.", "why": "Backups are forgotten.",
            "validate": "systemctl list-timers shows it.", "scope": ["services/backup/**"], "merge_into": "main", **more}


def post(name="photo-backup", walks=None, **more):
    return {"name": name, "request": "Back up my photos every night.", "done": "A copy from last night exists.",
            "walks": walks or [card()], **more}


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
        more = {"approved": {"mode": "auto", "approval": "0" * 32, "verdict": "auto"}, "started": {"session": "s", "base": COMMIT},
                "asked": {"question": "Which disk?"}, "answered": {"answer": "The second."}, "handed-in": {"commit": COMMIT},
                "returned": {"reason": "It does not merge."}, "held": {"reasons": ["It changes .claude."]}, "merged": {"commit": COMMIT},
                "failed": {"reason": "It stopped."}, "stopped": {}}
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
        for key in card():
            c = card()
            del c[key]
            self.bad(post(walks=[c]), key)
        self.bad(post(kind="auto"), "kind")
        self.bad(post(walks=[card(mode="auto")]), "one", "mode")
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
        self.record.post(json.dumps(post(walks=[card(scope=["a", "a b/c.d", "a/b/**", ".claude/x"])])).encode(), "owner")

    # @spec WORK-RECORD-009
    def test_branches_are_judged_as_git_does(self):
        names = ("main", "a/b", "feature-1.2", "é", "", "-a", "a..b", "a b", "a~1", "a^", "a:b", "a?", "a*", "a[", "a\\b", "/a", "a/",
                 "a//b", ".a", "a/.b", "a.lock", "a.lock/b", "a.", "a@{b", "@", "a\x7f", "a\tb", "HEAD", "a@b", "x.locker", "walk", "walk/one", "walks/one", "walker")
        for i, name in enumerate(names):
            git = subprocess.run(["git", "check-ref-format", "--branch", name], capture_output=True).returncode == 0
            with self.subTest(name=name, git=git):
                doc = json.dumps(post(f"b{i}", walks=[card(merge_into=name)])).encode()
                if git and name not in ("HEAD", "@", "walk", "walk/one"):  # the first two mean the commit that is checked out
                    self.record.post(doc, "owner")
                else:
                    self.refused(lambda: self.record.post(doc, "owner"), "merge_into")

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
        self.assertEqual(len(table), 10)
        ways = {"posted": (), "approved": ("approved",), "running": ("approved", "started"),
                "waiting": ("approved", "started", "asked"), "checking": ("approved", "started", "handed-in"),
                "held": ("approved", "started", "handed-in", "held"), "merged": ("approved", "started", "handed-in", "merged"),
                "failed": ("approved", "failed"), "stopped": ("approved", "stopped")}
        n = 0
        for state, way in ways.items():
            for kind, (allowed, to) in table.items():
                n += 1
                name = f"t{n}"
                self.record.post(json.dumps(post(name)).encode(), "owner")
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
        good = {"kind": "approved", "by": "owner", "walk": "one", "mode": "auto", "approval": "0" * 32, "verdict": "none"}
        for change in ({"mode": "fast"}, {"verdict": "x"}, {"verdict": None}, {"mode": None}, {"approval": "x"}, {"extra": 1}, {"walk": "three"}, {"walk": None}, {"by": "x"},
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
        self.go("one", "answered", "handed-in", "held")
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
