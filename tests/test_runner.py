"""The desk's half of the runner, with real git and a real key, and no session."""
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import approval, merge, runner
from lid_homelab.approval import Approval
from lid_homelab.merge import Lab, Moved, NotTaken
from lid_homelab.record import Record, Refused, card_hash
from lid_homelab.risk import Risk
from lid_homelab.runner import Runner
from tests import test_merge
from tests.test_record import AGREED, card, post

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
        self.record = Record(self.state, repos=tuple(self.labs()))
        self.runner = Runner(self.record, Approval(self.record), self.labs())

    def labs(self):
        return {"lab": Lab(self.repo)}

    def restart(self):
        self.record.close()
        self.begin()
        self.runner.take_up()

    def epic(self, name="photos", *walks, lands="each", **modes):
        walks = walks or (card(scope=["services/**"]),)
        self.record.post(json.dumps(post(name, walks=list(walks), lands=lands)).encode(), "agent")
        self.approve(name, **(modes or {w["name"]: "auto" for w in walks}))

    def chosen(self, epic, walk, mode="auto", **more):
        """What the owner agrees to with a walk, as it stands now."""
        found = self.record.epic(epic)
        return {**AGREED, "card": found.walks[walk].in_question[1], "asked": found.asked, "lands": found.lands, "mode": mode, "verdict": self.verdict_on(epic, walk),
                "preflight": "none" if found.walks[walk].state == "amending" else self.runner.preflight.shows(found, found.walks[walk])["value"], **more}

    def approve(self, epic, **modes):
        self.runner.approval.approve(PASSWORD, epic, {w: self.chosen(epic, w, m) for w, m in modes.items()})

    def amend(self, epic="photos", walk="one", **changes):
        self.runner.add(epic, walk, "proposed", by="agent", why="It needs more.", changes=changes)
        self.runner.approval.amend(PASSWORD, epic, walk, self.chosen(epic, walk, **{"from": self.record.epic(epic).walks[walk].sha256}))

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
        self.runner.labs["lab"] = Lab(self.top / "nowhere")
        self.assertIn("nowhere", self.runner.offers()[1]["photos", "one"])
        self.assertEqual(self.state_of(), "approved")

    # @spec WORK-RUNNER-003, WORK-RUNNER-006
    def test_take_and_started(self):
        self.epic("photos", card(), card("two"), one="manual")
        with open(self.top / "b", "w+b") as f:
            got = self.runner.take("photos", "one", f)
            self.assertGreater(f.seek(0, 2), 0)
            self.assertEqual((got["card"], got["mode"], got["base"]), (card(), "manual", self.base))
            self.assertEqual((got["request"], got["done"], got["review"], got["models"], got["lands"], got["landing"]),
                             (post()["request"], post()["done"], "standard", AGREED["models"], "each", False))
            self.assertEqual(got["refs"], [{"ref": "refs/heads/main", "as": "desk/main"}])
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


class Repos(Base):
    """Walks of the lab and of another repo."""

    def labs(self):
        return {"lab": Lab(self.repo), "shop": Lab(self.top / "shop")}

    def setUp(self):
        super().setUp()
        self.git(self.top, "clone", "-q", "lab", "shop")
        self.commit(self.top / "shop", {"web/a": "1\n"})

    # @spec WORK-RUNNER-010
    def test_a_walk_of_another_repo(self):
        self.epic("photos", card(repo="shop", scope=["web/**"]), card("two", scope=["web/**"]))
        lab = self.git(self.repo, "rev-parse", "main")
        self.assertEqual(self.runner.offers(), ([("photos", "one"), ("photos", "two")], {}))  # the same paths in two repos do not overlap
        with open(self.top / "b", "w+b") as f:
            base = self.runner.take("photos", "one", f)["base"]
        self.assertEqual(base, self.git(self.top / "shop", "rev-parse", "main"))
        with self.assertRaises(Refused):
            self.runner.started("photos", "one", "s", "0" * 40)
        self.runner.started("photos", "one", "s", base)
        shutil.rmtree(self.work)
        self.git(self.top, "clone", "-q", "shop", "work")
        self.git(self.work, "switch", "-q", "-c", "walk/one")
        self.hand({"web/b": "x\n"})
        self.assertEqual((self.state_of(), self.git(self.repo, "rev-parse", "main"), (self.top / "shop/web/b").read_text()), ("merged", lab, "x\n"))
        self.assertEqual(self.runner.look("photos", "one")["files"], ["web/b"])

    # @spec WORK-RUNNER-004
    def test_a_repo_or_a_machine_that_the_config_has_no_more(self):
        self.epic("photos", card(repo="shop"))
        shutil.move(self.top / "shop", self.top / "away")
        self.assertIn("shop", self.runner.offers()[1]["photos", "one"])
        self.runner.labs = {"lab": Lab(self.repo)}
        self.assertIn("config has no repo shop", self.runner.offers()[1]["photos", "one"])
        self.runner.labs = self.labs()
        self.record.machines = ("other",)
        self.assertIn("config has no machine main", self.runner.offers()[1]["photos", "one"])
        self.assertEqual(self.state_of(), "approved")


    # @spec WORK-RUNNER-012
    def test_a_repo_that_others_can_write_to(self):
        """git would run what they put into its settings, as the owner."""
        shop, others = self.top / "shop", {"lidagent": (4242, {4242, os.getgid()}), "lidreader": (4343, {4343})}
        self.epic("photos", card(repo="shop"))
        self.runner.labs["shop"] = Lab(shop, others=others)
        kept = lambda: self.runner.offers()[1].get(("photos", "one"))  # noqa: E731
        os.chmod(self.top, 0o755)
        os.chmod(shop, 0o755)
        root = mock.patch.object(merge, "ROOT", os.stat("/").st_uid)  # where these tests run, it may go by another number
        root.start()
        self.addCleanup(root.stop)
        self.assertIsNone(kept())
        for path in (shop, shop / ".git", shop / ".git/config", shop / ".git/objects", self.top):
            mode = path.stat().st_mode
            for more, who in ((0o002, "lidagent"), (0o020, "lidagent")):
                path.chmod(mode | more)
                self.assertIn(f"{who} can write to {path}", kept() or "", oct(more))
                path.chmod(mode)
        self.runner.labs["shop"] = Lab(shop, others={"lidreader": (4343, {4343})})
        (shop / ".git").chmod(0o775)  # as Fedora makes folders, for a group that has nobody else in it
        self.assertIsNone(kept())
        # What is on the way: a link in a folder of theirs, and another worktree
        others = {"lidagent": (4242, {4242})}
        (self.top / "theirs").mkdir(mode=0o755)
        (self.top / "theirs/link").symlink_to(shop)
        (self.top / "link").symlink_to("theirs/link")
        self.runner.labs["shop"] = Lab(self.top / "link", others=others)
        self.assertIsNone(kept())
        (self.top / "theirs").chmod(0o777)
        self.assertIn(f"lidagent can write to {self.top}/theirs", kept())
        self.runner.labs["shop"] = Lab(shop, others=others)
        self.assertIsNone(kept())
        self.git(shop, "worktree", "add", "-q", self.top / "theirs/tree", "-b", "beside")
        self.assertIn(f"lidagent can write to {self.top}/theirs", kept())
        self.git(shop, "worktree", "remove", self.top / "theirs/tree")
        shutil.move(shop / ".git", self.top / "elsewhere")
        (shop / ".git").write_text(f"gitdir: {self.top}/elsewhere\n")
        (self.top / "elsewhere").chmod(0o777)
        self.assertIn(f"can write to {self.top}/elsewhere", kept())
        with mock.patch.object(os, "getuid", return_value=os.getuid() + 1):
            self.assertIn("belongs to another account", kept())
        for ask in (lambda: self.runner.take("photos", "one", None), lambda: self.runner.started("photos", "one", "s", self.base)):
            with self.assertRaises((NotTaken, Refused)):
                ask()


class Addenda(Base):
    def setUp(self):
        super().setUp()
        self.epic("photos", card(scope=["services/b"]))
        self.started()

    # @spec WORK-RUNNER-034
    def test_work_is_judged_by_the_new_card(self):
        self.hand({"services/b": "x\n", "docs/b.md": "x\n"})
        self.assertIn("docs/b.md", self.last()["reason"])
        self.amend(scope=["services/b", "docs/**"])
        self.assertEqual(self.runner.told_of("photos", "one")["card"]["scope"], ["services/b", "docs/**"])
        self.assertEqual(self.runner.news(self.record.epic("photos").walks["one"])["what"], "amended")
        self.hand({})
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-033
    def test_news(self):
        news = lambda: self.runner.news(self.record.epic("photos").walks["one"])  # noqa: E731
        self.runner.add("photos", "one", "proposed", by="agent", why="It needs the docs.", changes={"scope": ["docs/**"]})
        self.assertIsNone(news())
        self.runner.add("photos", "one", "declined", by="owner", reason="Leave the docs.")
        self.assertEqual(news(), {"what": "declined", "said": "Leave the docs."})

    # @spec WORK-RUNNER-035
    def test_a_walk_that_had_failed(self):
        self.runner.add("photos", "one", "failed", by="agent", reason="The docs are not in its scope.")
        self.assertEqual(self.runner.jobs({}), [])
        self.amend(scope=["services/b", "docs/**"])
        self.assertEqual(self.runner.jobs({}), [{"do": "resume", "epic": "photos", "walk": "one", "session": "session-1", "news": True, "model": "opus", "mode": "auto"}])
        self.hand({"docs/b.md": "x\n"})
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-080
    def test_another_model_and_another_mode(self):
        key = ("photos", "one")
        self.runner.add(*key, "proposed", by="agent", why="It needs the docs.", changes={"scope": ["docs/**"]})
        models = {**AGREED["models"], "driver": "haiku"}
        self.runner.approval.amend(PASSWORD, *key, self.chosen(*key, mode="manual", models=models, **{"from": self.record.epic("photos").walks["one"].sha256}))
        self.assertEqual(self.runner.news(self.record.epic("photos").walks["one"]), {"what": "amended", "said": "manual"})
        self.assertEqual(self.runner.jobs({key: 0}, {key: "haiku"}), [])
        self.assertEqual(self.runner.jobs({key: 0}, {}), [])  # one that an earlier release opened
        self.assertEqual([(j["do"], j["model"], j["mode"]) for j in self.runner.jobs({key: 0}, {key: "opus"})], [("resume", "haiku", "manual")])

    # @spec WORK-RUNNER-058
    def test_many_hand_ins_before_it(self):
        with mock.patch.object(runner, "HAND_INS", 2):
            for n in range(2):
                self.hand({"docs/b.md": f"{n}\n"})
            with self.assertRaisesRegex(Refused, "handed in work 2 times"):
                self.hand({"docs/b.md": "2\n"})
            self.amend(scope=["services/b", "docs/**"])
            self.hand({"docs/b.md": "3\n"})
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-RUNNER-001
    def test_what_is_under_way(self):
        """An amending walk that ran holds its place and its files; one that had failed does not."""
        self.epic("mail", card(scope=["services/b"]), card("two", scope=["x"]), card("three", scope=["y"]), card("four", scope=["z"]))
        for failed, offered in ((False, ["two", "three"]), (True, ["one", "two", "three"])):
            if failed:
                self.runner.add("photos", "one", "declined", by="owner", reason="No.")
                self.runner.add("photos", "one", "failed", by="agent", reason="x")
            self.runner.add("photos", "one", "proposed", by="agent", why="It needs more.", changes={"scope": ["w"]})
            self.assertEqual([walk for _, walk in self.runner.offers()[0]], offered)

    # @spec WORK-RUNNER-037
    def test_an_addendum_that_nobody_signed(self):
        """An event in the record alone widens nothing."""
        self.amend(scope=["services/b", "docs/**"])
        events = self.state / "record/epics/photos/events.jsonl"
        events.write_text(events.read_text().replace('"docs/**"', '"README"'))
        self.hand({"README": "x\n"})
        self.assertEqual(self.state_of(), "held")
        self.assertIn("approval of one does not hold", " ".join(self.last()["reasons"]))
        self.accept()
        self.assertEqual(self.state_of(), "merged")


class Together(Base):
    """Three walks that land as one, each in a folder of its own as the hands make it."""

    def setUp(self):
        super().setUp()
        self.epic("photos", card("a", scope=["services/a"]), card("b", scope=["services/b"], waits_on=["a"]), card("c", scope=["services/c"]), lands="together")
        self.main = self.git(self.repo, "rev-parse", "main")

    def tree(self, walk):
        return self.top / f"tree-{walk}"

    def fetch(self, walk):
        """What the hands and a session's refresh do. Returns what the desk told."""
        with open(self.top / "b", "w+b") as f:
            got = self.runner.take("photos", walk, f)
        self.tree(walk).mkdir(exist_ok=True)
        self.git(self.tree(walk), "init", "-q")
        self.git(self.tree(walk), "fetch", "-q", self.top / "b", *(f"+{r['ref']}:refs/remotes/{r['as']}" for r in got["refs"]))
        return got

    def begin_walk(self, walk):
        shutil.rmtree(self.tree(walk), ignore_errors=True)
        got = self.fetch(walk)
        self.git(self.tree(walk), "switch", "-q", "--no-track", "-c", f"walk/{walk}", f"refs/remotes/{got['refs'][0]['as']}")
        self.runner.started("photos", walk, f"session-{walk}", got["base"])
        return got

    def hand_walk(self, walk, files=None):
        if files is not None:
            self.commit(self.tree(walk), files, f"work of {walk}")
        self.git(self.tree(walk), "bundle", "create", "-q", self.top / "in", f"walk/{walk}")
        self.runner.hand_in("photos", walk, self.top / "in")

    def refresh(self, walk):
        for ref in self.fetch(walk)["refs"]:
            self.git(self.tree(walk), "merge", "-q", "--no-edit", f"refs/remotes/{ref['as']}")

    def gather(self, *walks):
        for walk in walks:
            self.begin_walk(walk)
            self.hand_walk(walk, {f"services/{walk}": f"{walk}\n"})

    def states(self):
        return {name: walk.state for name, walk in self.record.epic("photos").walks.items()}

    def offered(self):
        return [walk for _, walk in self.runner.offers()[0]]

    # @spec WORK-RUNNER-070, WORK-RUNNER-071, WORK-RUNNER-072, WORK-RUNNER-073, WORK-RUNNER-074, WORK-RUNNER-077
    def test_from_start_to_end(self):
        self.assertEqual(self.offered(), ["a"])
        got = self.begin_walk("a")
        self.assertEqual((got["base"], got["landing"], [r["as"] for r in got["refs"]]), (self.main, False, ["epic/gathered"]))
        self.assertEqual(self.offered(), [])
        self.hand_walk("a", {"services/a": "a\n"})
        self.assertEqual((self.states()["a"], self.git(self.repo, "rev-parse", "main"), (self.repo / "services/a").read_text()), ("gathered", self.main, "1\n2\n3\n"))
        self.assertEqual(self.offered(), ["b"])
        got = self.begin_walk("b")
        self.assertEqual((got["base"], (self.tree("b") / "services/a").read_text()), (self.last("a")["commit"], "a\n"))
        self.hand_walk("b", {"services/b": "b\n"})
        self.begin_walk("c")
        self.hand_walk("c", {"services/c": "c\n"})
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "running"})
        self.assertEqual((self.last("c")["kind"], self.runner.news(self.record.epic("photos").walks["c"])["what"]), ("landing", "landing"))
        self.commit(self.repo, {"README": "newer\n"})
        got = self.fetch("c")
        self.assertEqual((got["landing"], [r["as"] for r in got["refs"]], [c["name"] for c in got["with"]]), (True, ["epic/gathered", "desk/main"], ["a", "b"]))
        self.assertEqual(self.runner.news(self.record.epic("photos").walks["a"]), {"what": "gathered", "said": ""})
        self.assertEqual([(j["do"], j["walk"]) for j in self.runner.jobs({("photos", "a"): 60, ("photos", "b"): 5, ("photos", "c"): 0})], [("end", "a")])
        self.refresh("c")
        self.hand_walk("c", {"services/a": "a, mended\n"})  # what another card of these allows
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))
        made = self.git(self.repo, "rev-parse", "main")
        self.assertEqual({self.last(w)["commit"] for w in "abc"}, {made})
        self.assertEqual([(self.repo / "services" / w).read_text() for w in "abc"], ["a, mended\n", "b\n", "c\n"])
        self.assertEqual(self.git(self.repo, "rev-list", "--first-parent", "--count", f"{self.main}..main"), "2")
        self.assertEqual([e["walk"] for e in self.record.epic("photos").events if e["kind"] == "merged"], ["a", "b", "c"])
        for walk, files in (("a", ["services/a"]), ("c", ["services/a", "services/b", "services/c"])):
            self.assertEqual(self.runner.look("photos", walk)["files"], files)

    # @spec WORK-RUNNER-071
    def test_the_branch_moves_before_anything_is_gathered(self):
        self.begin_walk("a")
        newer = self.commit(self.repo, {"README": "newer\n"})
        self.refresh("a")
        self.assertEqual(self.git(self.tree("a"), "rev-parse", "walk/a"), newer)
        self.hand_walk("a", {"services/a": "a\n"})
        self.assertEqual(self.states()["a"], "gathered")

    # @spec WORK-RUNNER-072
    def test_what_is_returned_and_what_is_not_held(self):
        self.begin_walk("a")
        self.hand_walk("a", {"README": "x\n"})
        self.assertEqual((self.states()["a"], self.last("a")["kind"]), ("running", "returned"))
        self.commit(self.tree("a"), {"README": "lab\n"})
        self.runner.add("photos", "a", "stopped", by="owner")
        self.approve("photos", a="manual")
        self.begin_walk("a")
        self.hand_walk("a", {"services/a": "a\n"})
        self.assertEqual(self.states()["a"], "gathered")  # the owner looks once, when it all lands

    # @spec WORK-RUNNER-075, WORK-RUNNER-064
    def test_one_of_them_is_guided(self):
        self.runner.add("photos", "a", "stopped", by="owner")
        self.approve("photos", a="manual")
        self.gather("a", "b", "c")
        self.refresh("c")
        self.hand_walk("c")  # it adds nothing, and need not
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "held"})
        self.assertIn("you guide", self.last("c")["reasons"][0])
        shown = self.runner.look("photos", "c")
        self.assertEqual(shown["files"], ["services/a", "services/b", "services/c"])
        self.accept_landing("c")
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))
        said = [json.loads(p.read_text()) for p in (self.state / "record/epics/photos/approvals").glob("*.json")]
        self.assertEqual([sorted(one["walks"]) for one in said if one["kind"] == "accept"], [["a", "b", "c"]])

    # @spec WORK-RUNNER-075, WORK-RUNNER-076
    def test_what_the_landing_walk_may_not(self):
        self.gather("a", "b", "c")
        self.hand_walk("c")
        self.assertIn("lacks", self.last("c")["reason"])
        self.refresh("c")
        self.hand_walk("c", {"README": "x\n"})
        self.assertIn("README", self.last("c")["reason"])
        self.git(self.tree("c"), "reset", "-q", "--hard", "HEAD^")
        self.commit(self.repo, {"services/a": "mine\n"})
        self.hand_walk("c")
        self.assertIn("conflict", self.last("c")["reason"])
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "running"})

    # @spec WORK-RUNNER-074
    def test_a_landing_that_fails_and_is_approved_again(self):
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It does not work.")
        self.assertEqual(self.runner.jobs({}), [])
        self.approve("photos", c="auto")
        got = self.begin_walk("c")
        self.assertEqual((got["landing"], got["refs"][0]["as"], (self.tree("c") / "services/b").read_text()), (True, "epic/gathered", "b\n"))
        self.hand_walk("c")
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))

    # @spec WORK-RUNNER-073
    def test_a_walk_that_is_taken_out(self):
        self.gather("a", "b")
        self.begin_walk("c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It cannot be done.")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": epic.post["walks"][:2]}).encode(), "agent", 1)
        self.assertEqual([(j["do"], j["walk"]) for j in self.runner.jobs({})], [("resume", "b")])
        self.assertEqual((self.states(), self.last("b")["kind"]), ({"a": "gathered", "b": "running"}, "landing"))
        self.refresh("b")
        self.hand_walk("b")
        self.assertEqual(self.states(), {"a": "gathered", "b": "held"})  # the owner signed three
        self.assertIn("together with c", self.last("b")["reasons"][0])
        self.accept_landing("b")
        self.assertEqual(self.states(), {"a": "merged", "b": "merged"})

    def accept_landing(self, walk):
        shown = self.runner.look("photos", walk)
        self.runner.accept(PASSWORD, "photos", walk, self.record.epic("photos").walks[walk].sha256, shown["commit"], shown["tip"], shown["tree"])

    def add_walk(self, name):
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": [*epic.post["walks"], card(name, scope=[f"services/{name}"])]}).encode(), "agent", epic.revision)

    # @spec WORK-RUNNER-073
    def test_a_walk_that_nobody_approved_keeps_nobody_waiting(self):
        self.gather("a", "b")
        self.begin_walk("c")
        self.add_walk("d")
        self.hand_walk("c", {"services/c": "c\n"})
        self.assertEqual(self.last("c")["kind"], "landing")
        self.refresh("c")
        self.hand_walk("c")
        self.assertEqual(self.states(), {**dict.fromkeys("abc", "merged"), "d": "posted"})

    # @spec WORK-RUNNER-079
    def test_a_walk_that_is_approved_before_the_landing(self):
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It does not work.")
        self.add_walk("d")
        self.approve("photos", c="auto", d="auto")
        self.assertEqual(self.offered(), ["d"])
        self.begin_walk("d")
        self.hand_walk("d", {"services/d": "d\n"})
        self.assertEqual((self.states()["d"], self.offered()), ("gathered", ["c"]))
        self.assertEqual([c["name"] for c in self.begin_walk("c")["with"]], ["a", "b", "d"])
        self.refresh("c")
        self.hand_walk("c")
        self.assertEqual(self.states(), dict.fromkeys("abcd", "merged"))

    # @spec WORK-RUNNER-075
    def test_a_walk_that_is_taken_out_and_put_back(self):
        """An agent cannot take back that less lands than the owner signed."""
        self.gather("a", "b")
        self.begin_walk("c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It cannot be done.")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": epic.post["walks"][:2]}).encode(), "agent", 1)
        self.runner.jobs({})
        self.record.revise(json.dumps(epic.post).encode(), "agent", 2)
        self.assertEqual(self.states(), {"a": "gathered", "b": "running", "c": "failed"})
        self.refresh("b")
        self.hand_walk("b")
        self.assertEqual((self.states()["b"], "together with c, and the work of that is not in it" in self.last("b")["reasons"][0]), ("held", True))

    # @spec WORK-RUNNER-079
    def test_a_walk_that_was_approved_with_the_landing_one_and_fails(self):
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It does not work.")
        self.add_walk("d")
        self.approve("photos", c="auto", d="auto")
        self.begin_walk("d")
        self.runner.add("photos", "d", "failed", by="agent", reason="It cannot be done.")
        self.assertEqual((self.offered(), self.runner.offers()[1]["photos", "c"]), ([], "it lands its epic, once these are done: d"))
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": epic.post["walks"][:3]}).encode(), "agent", epic.revision)
        self.assertEqual(self.offered(), ["c"])
        self.begin_walk("c")
        self.hand_walk("c")
        self.assertEqual((self.states()["c"], "together with d" in self.last("c")["reasons"][0]), ("held", True))

    # @spec WORK-RUNNER-077
    def test_what_is_gathered_after_the_landing(self):
        """The desk stopped between the merge and writing it down, and another walk was gathered before it took that up."""
        self.gather("a", "b")
        self.runner.add("photos", "c", "failed", by="agent", reason="Later.")
        self.add_walk("d")
        self.approve("photos", c="auto", d="auto")
        self.runner.add("photos", "c", "stopped", by="owner")
        self.begin_walk("d")
        self.runner.add("photos", "d", "failed", by="agent", reason="Its card is too narrow.")
        with_d = self.record.epic("photos").post
        self.record.revise(json.dumps({**with_d, "walks": with_d["walks"][:3]}).encode(), "agent", self.record.epic("photos").revision)
        self.approve("photos", c="auto")
        self.begin_walk("c")
        self.hand_walk("c", {"services/c": "c\n"})
        self.refresh("c")
        self.hand_walk("c")
        self.assertIn("together with d", self.last("c")["reasons"][0])
        self.record.revise(json.dumps(with_d).encode(), "agent", self.record.epic("photos").revision)
        self.amend(walk="d", scope=["services/d", "services/e"])  # it goes on at once, whatever else is under way
        with mock.patch.object(self.runner, "write_merged", side_effect=OSError("stopped")), self.assertRaises(OSError):
            self.accept_landing("c")
        self.hand_walk("d", {"services/d": "d\n"})
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "held", "d": "gathered"})
        self.runner.take_up()
        self.assertEqual({w: s for w, s in self.states().items() if s == "merged"}, dict.fromkeys("abc", "merged"))
        self.assertNotIn("services/d", self.git(self.repo, "ls-tree", "-r", "--name-only", "main"))

    # @spec WORK-REVIEW-004
    def test_the_strictest_review(self):
        self.gather("a")
        self.assertEqual(self.begin_walk("b")["review"], "standard")
        self.runner.add("photos", "b", "failed", by="agent", reason="x")
        self.runner.approval.approve(PASSWORD, "photos", {"b": self.chosen("photos", "b", review="security")})
        self.assertEqual(self.begin_walk("b")["review"], "security")
        self.hand_walk("b", {"services/b": "b\n"})
        self.assertEqual(self.begin_walk("c")["review"], "standard")
        self.hand_walk("c", {"services/c": "c\n"})
        self.assertEqual(self.fetch("c")["review"], "security")

    # @spec WORK-RUNNER-075
    def test_the_change_of_every_walk_is_looked_at(self):
        """One walk's change uses a file that a later one takes away."""
        here = "changes/photos/a"
        self.begin_walk("a")
        self.hand_walk("a", {"services/a": "a\n", f"{here}/do": "true\n", f"{here}/check": "true\n", f"{here}/undo": "", f"{here}/change.toml": 'touches = []\nuses = ["services/a"]\n'})
        self.gather("b", "c")
        self.refresh("c")
        self.hand_walk("c", {"services/a": None})
        self.assertIn("there is no such file", self.last("c")["reason"])
        self.hand_walk("c", {"services/a": "again\n"})
        self.assertEqual([self.last(w).get("change") for w in "abc"], [True, None, None])

    # @spec WORK-RUNNER-054, WORK-RUNNER-057
    def test_a_fault_while_it_is_gathered(self):
        """Nothing that was only to be gathered is held: an acceptance would bring it to the branch by itself."""
        self.begin_walk("a")
        with mock.patch.object(self.runner.lab, "judge", side_effect=NotTaken("git status: it broke")):
            self.hand_walk("a", {"services/a": "a\n"})
        self.assertEqual((self.states()["a"], self.last("a")["kind"]), ("running", "returned"))
        self.assertIn("it broke", self.last("a")["reason"])
        with mock.patch.object(self.runner, "conclude", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.hand_walk("a")
        with mock.patch.object(self.runner, "conclude", side_effect=Refused("no")), mock.patch("sys.stderr"):
            self.runner.take_up()
        self.assertEqual((self.states()["a"], self.last("a")["kind"]), ("running", "returned"))
        self.hand_walk("a")
        self.assertEqual(self.states()["a"], "gathered")

    # @spec WORK-RUNNER-077
    def test_a_stop_while_accepted_work_lands(self):
        self.runner.add("photos", "a", "stopped", by="owner")
        self.approve("photos", a="manual")
        self.gather("a", "b", "c")
        self.refresh("c")
        self.hand_walk("c")
        self.runner.take_up()
        self.assertEqual(self.states()["c"], "held")
        real = self.runner.add

        def add(epic, walk, kind, **more):
            if kind == "merged" and walk == "b":
                raise KeyboardInterrupt
            return real(epic, walk, kind, **more)
        with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
            self.accept_landing("c")
        self.assertEqual(self.states(), {"a": "merged", "b": "gathered", "c": "held"})
        self.restart()
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))

    # @spec WORK-RUNNER-078
    def test_a_walk_that_is_added_after_the_landing(self):
        self.gather("a", "b", "c")
        self.refresh("c")
        self.hand_walk("c")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": [*epic.post["walks"], card("d", scope=["services/d"])]}).encode(), "agent", 1)
        self.approve("photos", d="auto")
        newer = self.commit(self.repo, {"README": "newer\n"})
        self.assertEqual(self.begin_walk("d")["base"], newer)
        self.hand_walk("d", {"services/d": "d\n"})
        self.refresh("d")
        self.hand_walk("d")
        self.assertEqual(self.states(), dict.fromkeys("abcd", "merged"))

    # @spec WORK-RUNNER-077
    def test_a_stop_while_it_lands(self):
        self.gather("a", "b", "c")
        self.refresh("c")
        real = self.runner.add

        def add(epic, walk, kind, **more):
            if kind == "merged" and walk != "a":
                raise KeyboardInterrupt
            return real(epic, walk, kind, **more)
        with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
            self.hand_walk("c")
        made = self.git(self.repo, "rev-parse", "main")
        self.assertEqual(self.states(), {"a": "merged", "b": "gathered", "c": "checking"})
        self.restart()
        self.assertEqual((self.states(), self.git(self.repo, "rev-parse", "main")), (dict.fromkeys("abc", "merged"), made))

    # @spec WORK-RUNNER-063, WORK-RUNNER-073
    def test_a_stop_while_it_is_gathered(self):
        self.gather("a", "b")
        self.begin_walk("c")
        real = self.runner.add
        for stop, state in (("gathered", "checking"), ("landing", "gathered")):
            def add(epic, walk, kind, **more):
                if kind == stop:
                    raise KeyboardInterrupt
                return real(epic, walk, kind, **more)
            with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
                self.hand_walk("c", {"services/c": "c\n"}) if stop == "gathered" else self.runner.take_up()
            self.assertEqual(self.states()["c"], state)
        self.restart()
        self.assertEqual((self.states()["c"], self.last("c")["kind"]), ("running", "landing"))
        self.assertEqual(self.git(self.repo, "rev-list", "--merges", "--count", "refs/lid-homelab/epic/photos"), "3")


    # @spec WORK-RUNNER-063, WORK-RUNNER-078
    def test_a_stop_while_the_first_is_gathered(self):
        self.begin_walk("a")
        real = self.runner.add

        def add(epic, walk, kind, **more):
            if kind == "gathered":
                raise KeyboardInterrupt
            return real(epic, walk, kind, **more)
        with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
            self.hand_walk("a", {"services/a": "a\n"})
        made = self.git(self.repo, "rev-parse", "refs/lid-homelab/epic/photos")
        self.assertNotEqual(made, self.main)
        self.restart()
        self.assertEqual((self.states()["a"], self.last("a")["commit"]), ("gathered", made))

    # @spec WORK-RECORD-022, WORK-RUNNER-079
    def test_a_new_walk_that_waits_on_the_landing_one(self):
        """The landing walk's work is there, whatever has become of the landing."""
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It does not work.")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": [*epic.post["walks"], card("d", scope=["services/d"], waits_on=["c"])]}).encode(), "agent", 1)
        self.approve("photos", c="auto", d="auto")
        self.assertEqual(self.offered(), ["d"])
        self.gather("d")
        self.assertEqual(self.offered(), ["c"])

    # @spec WORK-RUNNER-075
    def test_the_approval_of_one_that_lands_with_it(self):
        self.gather("a", "b", "c")
        self.refresh("c")
        with mock.patch.object(self.runner.approval, "holds", lambda epic, walk: "auto" if walk != "a" else None):
            self.hand_walk("c")
        self.assertEqual((self.states()["c"], "the approval of a does not hold" in self.last("c")["reasons"][0]), ("held", True))
        self.assertEqual(self.offered(), [])  # @spec WORK-RUNNER-070

    # @spec WORK-RUNNER-075
    def test_the_next_round(self):
        """What the owner has accepted once without a walk is not held for that again."""
        self.gather("a", "b")
        self.begin_walk("c")
        self.runner.add("photos", "c", "failed", by="agent", reason="It cannot be done.")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": epic.post["walks"][:2]}).encode(), "agent", 1)
        self.runner.jobs({})
        self.refresh("b")
        self.hand_walk("b")
        self.accept_landing("b")
        self.add_walk("d")
        self.approve("photos", d="auto")
        self.gather("d")
        self.refresh("d")
        self.hand_walk("d")
        self.assertEqual(self.states(), dict.fromkeys("abd", "merged"))

    def fail_and_take_out(self, name):
        self.runner.add("photos", name, "failed", by="agent", reason="It cannot be done.")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": [w for w in epic.post["walks"] if w["name"] != name]}).encode(), "agent", epic.revision)

    def land_without(self, last, *left):
        """The work of the walk that lands is held, for what was signed with it and is not in it."""
        self.runner.jobs({})
        self.refresh(last)
        self.hand_walk(last)
        self.assertEqual((self.states()[last], [r for r in self.last(last).get("reasons", []) if "approved it together" in r][0].split(" with ")[1].split(",")[0]), ("held", left[0]))

    # @spec WORK-RUNNER-075
    def test_what_was_signed_while_the_landing_before_was_under_way(self):
        self.gather("a", "b", "c")
        self.refresh("c")
        self.add_walk("d")
        self.add_walk("e")
        self.approve("photos", d="auto", e="auto")
        self.hand_walk("c")
        self.assertEqual(self.states(), {**dict.fromkeys("abc", "merged"), "d": "approved", "e": "approved"})
        self.gather("d")
        self.begin_walk("e")
        self.fail_and_take_out("e")
        self.land_without("d", "e")

    # @spec WORK-RUNNER-075
    def test_what_was_signed_by_an_addendum(self):
        self.gather("a", "b")
        self.begin_walk("c")
        with_c = self.record.epic("photos").post
        self.fail_and_take_out("c")
        self.land_without("b", "c")
        self.accept_landing("b")
        self.record.revise(json.dumps(with_c).encode(), "agent", 2)
        self.add_walk("d")
        self.approve("photos", d="auto")
        self.amend(walk="c", scope=["services/c", "services/x"])
        self.fail_and_take_out("c")
        self.gather("d")
        self.land_without("d", "c")

    # @spec WORK-RUNNER-075
    def test_a_landing_that_goes_on_with_an_addendum(self):
        self.gather("a", "b", "c")
        self.runner.add("photos", "c", "failed", by="agent", reason="Its card is too narrow.")
        self.add_walk("d")
        self.add_walk("e")
        self.approve("photos", d="auto", e="auto")
        self.gather("d")
        self.begin_walk("e")
        self.runner.add("photos", "e", "failed", by="agent", reason="It cannot be done.")
        self.amend(walk="c", scope=["services/c", "services/x"])
        self.land_without("c", "e")

    # @spec WORK-RUNNER-078
    def test_what_a_stop_leaves_in_the_gathering_ref(self):
        """The desk goes down after the merge that gathers and before it is written down, and the owner stops the walk before that is taken up."""
        self.gather("a")
        self.begin_walk("b")
        real = self.runner.add

        def add(epic, walk, kind, **more):
            if kind == "gathered":
                raise KeyboardInterrupt
            return real(epic, walk, kind, **more)
        with mock.patch.object(self.runner, "add", add), self.assertRaises(KeyboardInterrupt):
            self.hand_walk("b", {"services/b": "b\n"})
        self.record.close()
        self.begin()
        self.runner.add("photos", "b", "stopped", by="owner")
        epic = self.record.epic("photos")
        self.record.revise(json.dumps({**epic.post, "walks": [w for w in epic.post["walks"] if w["name"] != "b"]}).encode(), "agent", 1)
        self.gather("c")
        self.refresh("c")
        self.assertFalse((self.tree("c") / "services/b").exists())
        self.hand_walk("c")
        self.assertEqual((self.states()["c"], len(self.last("c")["reasons"])), ("held", 1), self.last("c"))
        self.accept_landing("c")
        self.assertEqual(self.states(), {"a": "merged", "c": "merged"})

    # @spec WORK-PAGE-011
    def test_what_is_shown_while_it_lands(self):
        self.gather("a", "b", "c")
        for state in ("running", "failed"):
            got = self.runner.look("photos", "c")
            self.assertEqual((self.states()["c"], got["files"], got["reasons"]), (state, ["services/c"], []))
            if state == "running":
                self.runner.add("photos", "c", "failed", by="agent", reason="It does not work.")
        self.approve("photos", c="manual")
        self.begin_walk("c")
        self.hand_walk("c")
        self.assertEqual((self.states()["c"], self.runner.look("photos", "c")["files"]), ("held", ["services/a", "services/b", "services/c"]))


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
        self.assertEqual(self.runner.jobs({}), [{"do": "resume", "epic": "photos", "walk": "one", "session": "session-1", "news": False, "model": "opus", "mode": "auto"}])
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
        self.runner.add(*key, "noted", by="owner", text="For myself.")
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

    # @spec WORK-RUNNER-058
    def test_a_walk_that_goes_round_in_a_circle(self):
        with mock.patch.object(runner, "HAND_INS", 3):
            for n in range(3):
                self.hand({"README": f"{n}\n"})
                self.assertEqual(self.state_of(), "running")
            with self.assertRaisesRegex(Refused, "3 times"):
                self.hand({"README": "x\n"})
        self.assertEqual((self.state_of(), runner.HAND_INS), ("failed", 50))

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
