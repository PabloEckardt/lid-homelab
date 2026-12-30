"""The page that a walk leaves about how it was done, and the reviews that it has to tell of."""
import contextlib
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import page, report, review
from tests import test_runner
from tests.test_runner import card

SKILL = Path(__file__).resolve().parents[1] / "plugin/skills/walk"


def written(*reviews, **parts):
    """A report as it should be, with these reviews; parts: what stands below a heading instead, by its first word in small letters."""
    reviews = reviews or review.REVIEWS["standard"]
    said = {"what": "A film was added.", "reviews": "| Review | Model | Found | Mended |\n|---|---|---|---|\n" + "\n".join(f"| {name} | opus | nothing | 0 |" for name in reviews),
            "tried": "`tests/run` passes.\nPlanted: a film left out; `test_films` failed.", "decided": "Nothing.", "left": "Nothing.", "not": "Nothing.", **parts}
    return "# one\n\n" + "\n\n".join(f"## {part}\n{said[part.split()[0].lower()]}" for part in report.PARTS) + "\n"


class Reviews(unittest.TestCase):
    # @spec WORK-REVIEW-010, WORK-REVIEW-011
    def test_which_reviews(self):
        """As the design's table has them."""
        design = (SKILL.parents[2] / "docs/intent/work/review/review-design.md").read_text()
        table = [[c.strip() for c in line.strip("|").split("|")] for line in design.split("## What each kind asks for")[1].split("\n## ")[0].splitlines() if line.startswith("|")]
        kinds = [cell.strip("`") for cell in table[0][2:]]
        self.assertEqual({*kinds, "own"}, set(review.KINDS))  # whose reviews no table can name
        for n, kind in enumerate(kinds, 2):
            self.assertEqual(review.reviews_of(kind), tuple(row[0].strip("`") for row in table[2:] if row[n] == "yes"), kind)
        self.assertEqual(review.reviews_of("light", ["standard"]), ("final", "whole"))
        self.assertEqual(review.reviews_of("standard", ["light", "security"]), ("design", "tests", "code", "final", "hostile", "whole"))
        self.assertEqual(review.reviews_of("standard", ["precise", "security"]), ("design", "tests", "code", "final", "edges", "hostile", "whole"))
        self.assertEqual([review.reviews_of(kind, ["light"]) for kind in ("security", "precise")], [(*review.REVIEWS["security"], "hostile", "whole"), (*review.REVIEWS["precise"], "edges", "whole")])

    # @spec WORK-SKILLS-009
    def test_the_skill_has_each(self):
        text = (SKILL / "reviews.md").read_text()
        heads = re.findall(r"^## (\w+)$", text.split("\n# The report\n")[0], re.M)
        self.assertEqual(sorted(heads), sorted({name for names in review.REVIEWS.values() for name in names} | {"whole"}))
        self.assertIn("## For every reviewer", text)

    # @spec WORK-SKILLS-010
    def test_the_example(self):
        """What the skill shows is what the desk takes."""
        example = re.search(r"```markdown\n(.*?)\n```", (SKILL / "reviews.md").read_text(), re.S)[1]

        class Tree:
            @staticmethod
            def git(*args):
                return 0, f"100644 blob x {len(example)}\tx".encode() if args[0] == "ls-tree" else example.encode()
        self.assertEqual(report.problems_of(Tree, "t", "photos", "nightly-timer", review.REVIEWS["standard"], True), [])
        self.assertEqual(len(report.problems_of(Tree, "t", "photos", "nightly-timer", review.REVIEWS["security"], True)), 2)

    # @spec WORK-REVIEW-012
    def test_fences(self):
        """As Markdown has them: a line that opens and closes one is none, and a longer one is not ended by a shorter."""
        for text, heads in (("```\n## a\n```\n## b", ["b"]), ("```tests/run``` passes\n## a\n## b", ["a", "b"]), ("````md\n```\n## a\n```\n````\n## b", ["b"]), ("~~~\n```\n## a\n~~~\n## b", ["b"]), ("```sh\n## a", [])):
            with self.subTest(text):
                self.assertEqual([head for head, _ in report.parts_of(text)][1:], heads)


class Handed(test_runner.Base):
    reports = True
    AT = "docs/walks/photos/one.md"

    def one(self, kind="standard", scope=("services/**",), **models):
        self.record.post(json.dumps(test_runner.post("photos", walks=[card(scope=list(scope))])).encode(), "agent")
        self.runner.approval.approve(test_runner.PASSWORD, "photos", {"one": self.chosen("photos", "one", review=kind, models={**test_runner.AGREED["models"], **models})})
        self.started()

    def back(self, text, *says):
        """That the work is returned with a report like this, and why."""
        self.hand({"services/a": "a\n", self.AT: text})
        self.assertEqual(self.last()["kind"], "returned", self.last())
        for s in says:
            self.assertIn(s, self.last()["reason"])
        self.assertIn("`reviews.md` of the skill walk", self.last()["reason"])

    # @spec WORK-REVIEW-012, WORK-REVIEW-013
    def test_a_report_is_part_of_the_work(self):
        self.one(reviewer="sonnet", final="haiku")
        told = self.runner.told_of("photos", "one")
        self.assertEqual((told["report"], told["review"], told["reviews"]), (self.AT, "standard", [{"review": name, "model": "haiku" if name == "final" else "sonnet"} for name in ("design", "tests", "code", "final")]))
        self.back(None if (self.work / self.AT).exists() else "", self.AT)
        (self.work / self.AT).unlink()
        self.hand({"services/a": "b\n"})
        self.assertIn(f"the walk's report is missing: {self.AT}", self.last()["reason"])
        self.hand({self.AT: written()})
        self.assertEqual(self.state_of(), "merged")
        self.assertEqual((self.repo / self.AT).read_text(), written())

    # @spec WORK-REVIEW-012
    def test_a_report_that_is_not_in_its_form(self):
        self.one()
        table = "| Review | Model | Found | Mended |\n|---|---|---|---|\n"
        for text, says in ((written().replace("## Decided", "## Choices"), "headings have to be"), (written().replace("## Left\nNothing.\n\n", ""), "headings"), (written() + "\n## Left\nMore.\n", "headings"),
                           (written(left=""), "nothing stands below `## Left`"), (written("tests", "final"), "for design, code"), (written(reviews=table + "| design | | nothing | 0 |"), "design, tests, code, final"),
                           (written(reviews="All four were made."), "has to stand a table"),
                           (written(reviews="| Review | Model | Mended | Found |\n|---|---|---|---|\n| design | opus | 0 | 3, all open |"), "`| Review | Model | Found | Mended |`"),
                           (written(reviews=table.splitlines()[0] + "\n| design | opus | nothing | 0 |"), "`|---|---|---|---|`"), (written(tried=f"Planted: a{' ' * 60}b"), "white-space"), (written().replace("| 0 |", "| 0 |\r", 1), "cannot be seen"),
                           (written().replace("| code | opus | nothing |", "| code | opus | 1 wrong: `ps | grep x` |"), "for code, or not as many as were asked for. One of its rows has not four cells"), (written(tried="It works."), "Planted:"), (written(tried="It works. Planted: x"), "Planted:"), (written(tried="Planted:"), "Planted:"),
                           ("x" * (report.MOST + 1), "at most 32 KiB"), (written(left="a\u202eb"), "cannot be seen"), (written().replace("## Left", "```\n## Left"), "headings")):
            with self.subTest(says):
                self.back(text, self.AT, says)
        # What says the same in another way is taken
        table = f"| Review | Model | Found {' ' * 60} | Mended |\n| :--- | --- | --- | ---: |\n"
        self.hand({self.AT: written(reviews=table + "\n".join(f"| `{name.title()}` | opus | 1 wrong: a \\| b {' ' * 50} | 1 |" for name in review.REVIEWS["standard"]), tried="```tests/run``` passes.\n- Planted: none, since no test can see it.", left="```\n## Not a heading\n```")})
        self.assertEqual(self.state_of(), "merged", self.last())

    # @spec WORK-REVIEW-012
    def test_a_link_is_no_report(self):
        self.one()
        self.hand({"services/a": written(), self.AT: ("link", "../../../services/a")})
        self.assertIn("report is missing", self.last()["reason"])

    # @spec WORK-REVIEW-010, WORK-REVIEW-012
    def test_a_light_walk(self):
        """One review, and no fault planted: there may be nothing that a test could see."""
        self.one("light")
        self.hand({"services/a": "a\n", self.AT: written("final", tried="I read it.")})
        self.assertEqual(self.state_of(), "merged", self.last())

    # @spec WORK-REVIEW-014
    def test_work_that_came_back(self):
        """What is changed after a review has been looked at by nobody, unless the report says so."""
        self.one()
        self.commit(self.repo, {"services/a": "mine\n"})
        self.hand({"services/a": "a\n", self.AT: written()})
        self.assertIn("conflict", self.last()["reason"])
        self.git(self.work, "fetch", "-q", str(self.repo), "main")
        self.git(self.work, "merge", "-q", "-X", "ours", "-m", "both", "FETCH_HEAD")
        self.hand({"services/a": "both\n"})
        self.assertEqual(self.last()["kind"], "returned")
        for again in range(2):  # and it is not taken for being handed in once more
            self.assertIn(f"{self.AT}: the work has changed since it was returned, and its report has not", self.last()["reason"])
            self.runner.hand_in("photos", "one", self.bundle())
        self.assertEqual(self.last()["kind"], "returned")
        self.hand({self.AT: written(decided="The branch had another services/a, and has both now. `code` looked at it: nothing.")})
        self.assertEqual(self.state_of(), "merged", self.last())

    # @spec WORK-REVIEW-014
    def test_the_same_work_again(self):
        """As when the desk could not check it, or when only the report was wrong."""
        self.one()
        self.hand({"services/a": "a\n", self.AT: written(left="")})
        self.assertEqual(self.last()["kind"], "returned")
        self.hand({self.AT: written()})
        self.assertEqual(self.state_of(), "merged", self.last())

    # @spec WORK-REVIEW-016
    def test_a_walk_from_before_there_were_kinds(self):
        self.one()
        self.record.close()
        events = self.state / "record/epics/photos/events.jsonl"
        kept = [json.loads(line) for line in events.read_text().splitlines()]
        events.write_text("".join(json.dumps({key: value for key, value in e.items() if key not in ("preflight", "review", "tool", "models", "way")}) + "\n" for e in kept))
        self.begin()
        with mock.patch.object(self.runner.approval, "holds", lambda *a: True):
            told = self.runner.told_of("photos", "one")
            self.assertEqual((told["review"], told["reviews"]), ("standard", [{"review": name, "model": None} for name in review.REVIEWS["standard"]]))
            self.hand({"services/a": "a\n"})
            self.assertEqual(self.state_of(), "merged", self.last())

    # @spec WORK-REVIEW-013
    def test_the_report_of_another_walk_is_out_of_scope(self):
        self.one()
        self.hand({self.AT: written(), "docs/walks/photos/two.md": "x"})
        self.assertIn("outside the card's scope: docs/walks/photos/two.md", self.last()["reason"])


class Shown(test_runner.Base):
    # @spec WORK-PAGE-082
    def test_all_that_it_says(self):
        """Whatever its form, nothing that a report says is left out of what the owner is shown."""
        plain = "| Review | Model | Mended | Found |\n|---|---|---|---|\n| final | opus | 0 | 3 holes, all open |"  # under the page's headings this would be a lie
        commit = self.commit(self.repo, {"docs/walks/photos/one.md": written(reviews=plain).replace("# one", "# one, which must not be merged")})
        got = report.shown(self.runner.labs["lab"], commit, "photos", "one")
        self.assertEqual((got["reviews"], got["parts"][0], got["parts"][2]), ([], ("", "one, which must not be merged"), ("Reviews", plain)))
        text = written(reviews="First.\n| Review | Model | Found | Mended |\n|---|---|---|---|\n| design | opus | nothing | 0 |\n| tests | opus |\n\nThe last found more.\n| a | b | c | d |")
        text = text.replace("# one\n", "# one\nAbove it all.\n") + "\n## Reviews\nAnd again.\n"
        commit = self.commit(self.repo, {"docs/walks/photos/one.md": text})
        got = report.shown(self.runner.labs["lab"], commit, "photos", "one")
        self.assertEqual(got["reviews"], [("design", "opus", "nothing", "0")])
        self.assertEqual(got["parts"][0], ("", "one\nAbove it all."))
        self.assertEqual([said for head, said in got["parts"] if head == "Reviews"], ["First.\n| tests | opus |\n\nThe last found more.\n| a | b | c | d |", "And again."])
        self.assertIsNone(report.shown(self.runner.labs["lab"], commit, "photos", "two"))


class Together(test_runner.Together):
    reports = True

    # @spec WORK-REVIEW-010, WORK-REVIEW-011, WORK-REVIEW-012, WORK-REVIEW-013, WORK-REVIEW-015
    def test_the_walk_that_lands(self):
        for walk in "abc":
            self.begin_walk(walk)
            self.hand_walk(walk, {f"services/{walk}": "x\n"})
            self.assertEqual(self.last(walk)["kind"], "returned")
            self.hand_walk(walk, {f"docs/walks/photos/{walk}.md": written()})
        self.assertEqual(self.states(), {"a": "gathered", "b": "gathered", "c": "running"})
        self.refresh("c")
        self.assertEqual([r["review"] for r in self.runner.told_of("photos", "c")["reviews"]], ["design", "tests", "code", "final", "whole"])
        self.hand_walk("c")
        self.assertIn("for whole", self.last("c")["reason"])
        # Nor may it touch what the others wrote
        self.git(self.tree("c"), "rm", "-q", "docs/walks/photos/a.md")
        self.hand_walk("c", {"docs/walks/photos/b.md": "Nobody looked at this.\n", "docs/walks/photos/c.md": written(*review.REVIEWS["standard"], "whole")})
        for other in "ab":
            self.assertIn(f"docs/walks/photos/{other}.md is the word of {other}", self.last("c")["reason"])
        gathered = self.git(self.repo, "rev-parse", "refs/lid-homelab/epic/photos")
        self.git(self.tree("c"), "checkout", "-q", gathered, "--", "docs/walks/photos/a.md", "docs/walks/photos/b.md")
        self.hand_walk("c", {"docs/walks/photos/c.md": written(*review.REVIEWS["standard"], "whole", left="It came back once.")})
        self.assertEqual(self.states(), dict.fromkeys("abc", "merged"))
        self.assertTrue((self.repo / "docs/walks/photos/a.md").exists())
        self.assertEqual([one["walk"] for one in self.runner.look("photos", "c")["reports"]], ["c", "a", "b"])  # as before it was merged

    # @spec WORK-REVIEW-011, WORK-REVIEW-012, WORK-PAGE-082
    def test_a_landing_of_several_kinds(self):
        """The one that lands is light, and a fault has to be planted all the same."""
        for walk, kind in (("a", "precise"), ("b", "security"), ("c", "light")):
            self.runner.add("photos", walk, "stopped", by="owner")
            self.runner.approval.approve(test_runner.PASSWORD, "photos", {walk: self.chosen("photos", walk, "manual" if walk == "a" else "auto", review=kind)})
        for walk, kind in (("a", "precise"), ("b", "security"), ("c", "light")):
            self.begin_walk(walk)
            self.hand_walk(walk, {f"services/{walk}": "x\n", f"docs/walks/photos/{walk}.md": written(*review.REVIEWS[kind], left=f"This is {walk}.", **({"tried": "I read it."} if walk == "c" else {}))})
        self.refresh("c")
        told = self.runner.told_of("photos", "c")
        self.assertEqual((told["review"], [r["review"] for r in told["reviews"]]), ("light", ["final", "edges", "hostile", "whole"]))
        self.hand_walk("c", {"docs/walks/photos/c.md": written("final", "edges", "hostile", "whole", tried="I read it.")})
        self.assertIn("Planted:", self.last("c")["reason"])
        self.hand_walk("c", {"docs/walks/photos/c.md": written("final", "edges", "hostile", "whole", left="This is c.")})
        self.assertEqual(self.states()["c"], "held", self.last("c"))
        shown = page.changes(mock.Mock(runner=self.runner, one_look=contextlib.nullcontext(), changed=contextlib.nullcontext()), "photos", "c")["reports"]
        self.assertEqual([(one["walk"], [said for head, said in one["parts"] if head == "Left"]) for one in shown], [(w, [f"This is {w}."]) for w in "cab"])


class Rewritten(test_runner.Together):
    reports = True

    def setUp(self):
        test_runner.Base.setUp(self)
        self.epic("photos", card("a", scope=["services/a"]), card("b", scope=["docs/**"], waits_on=["a"]), lands="together")

    # @spec WORK-REVIEW-015
    def test_a_walk_that_may_change_all_documents(self):
        a, b = (f"docs/walks/photos/{walk}.md" for walk in "ab")
        self.begin_walk("a")
        self.hand_walk("a", {"services/a": "x\n", a: written(left="A hole is still open.")})
        self.begin_walk("b")
        self.hand_walk("b", {a: written(), b: written(left="Something.")})
        self.assertEqual((self.states()["b"], self.last("b")["kind"]), ("running", "returned"))
        self.assertIn(f"{a} is the word of a", self.last("b")["reason"])
        self.git(self.tree("b"), "checkout", "-q", self.last("a")["commit"], "--", a)
        self.hand_walk("b", {b: written(left="It came back once.")})
        self.assertEqual(self.states()["b"], "running")  # to land
        self.assertEqual(self.last("b")["kind"], "landing")


# What these classes inherit is tested where it is written.
for base, own in ((test_runner.Base, Handed), (test_runner.Together, Together), (test_runner.Together, Rewritten)):
    for name in dir(base):
        if name.startswith("test_") and name not in vars(own):
            setattr(own, name, None)

if __name__ == "__main__":
    unittest.main()
