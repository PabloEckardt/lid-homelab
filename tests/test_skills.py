"""What can be checked of the skills without asking a model."""
import argparse
import json
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import cli, hands
from lid_homelab.apply import change_of
from lid_homelab.merge import Lab
from lid_homelab.record import AMENDABLE, CARD_KEYS, POST_KEYS, Walk, post_problems
from tests import test_merge

PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
SKILLS = {path.parent.name: path.read_text(encoding="utf-8") for path in PLUGIN.glob("skills/*/SKILL.md")}


def commands():
    """{command: its first argument's choices, or None} of lid-homelab."""
    found = {}
    real = argparse.ArgumentParser.parse_args

    def look(parser, *args):
        for name, sub in parser._subparsers._group_actions[0].choices.items():
            found[name] = next((a.choices for a in sub._actions if not a.option_strings), None)
        return real(parser, ["config", "check", "--file", "/nonexistent"])
    with mock.patch.object(argparse.ArgumentParser, "parse_args", look), mock.patch("sys.stderr"):
        cli.main([])
    return found


class Skills(unittest.TestCase):
    # @spec WORK-SKILLS-002
    def test_form(self):
        self.assertEqual(set(SKILLS), {"change", "post", "walk"})
        for name, text in SKILLS.items():
            head = re.match(r"---\nname: (.*)\ndescription: (.*)\n---\n", text)
            self.assertEqual(head[1], name)
            self.assertRegex(head[2], r"Use when")
            self.assertLessEqual(len(head[2]), 1024)
            self.assertLess(len(re.sub(r"```.*?```", "", text, flags=re.S).split()), 700, name)
        self.assertEqual(json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())["name"], "lid-homelab")

    # @spec WORK-SKILLS-015
    def test_where_they_are_for(self):
        about = {name: re.search(r"^description: (.*)$", text, re.M)[1] for name, text in SKILLS.items()}
        self.assertIn("for the lab repo or one that `lid-homelab config show` lists, and for no other", about["post"])
        self.assertIn("Use when the folder you are in is a walk's folder below the lab's work folder, and in no other", about["walk"])
        shown = subprocess.run([PLUGIN.parent / "bin/lid-homelab", "config", "show", "--file", PLUGIN.parent / "config.example.toml"], capture_output=True, text=True).stdout
        self.assertRegex(shown, r"(?m)^repos\.shop\.path = ")  # it does list them

    def check_commands(self, text):
        known = commands()
        named = re.findall(r"lid-homelab ([a-z-]+)(?: ([a-z-]+))?", text)
        self.assertTrue(named)
        for command, more in named:
            self.assertIn(command, known)
            if command == "walk":
                self.assertIn(more, known["walk"])
        return {more for command, more in named if command == "walk"}

    # @spec WORK-SKILLS-003
    def test_commands(self):
        self.check_commands(SKILLS["post"])
        self.assertEqual(self.check_commands(SKILLS["walk"]), set(commands()["walk"]))

    # @spec WORK-SKILLS-004
    def test_the_example(self):
        post = json.loads(re.search(r"```json\n(.*?)```", SKILLS["post"], re.S)[1])
        self.assertEqual(post_problems(post), [])
        self.assertEqual((set(post), set(post["walks"][0])), (set(POST_KEYS), set(CARD_KEYS)))
        for key in (*POST_KEYS, *CARD_KEYS):
            self.assertIn(f"`{key}`" if key not in ("name", "walks") else key, SKILLS["post"])

    # @spec WORK-SKILLS-007
    def test_a_draft_and_an_addendum(self):
        for command in ("draft <epic> --wait", "draft <epic> --wait --after <event>", "revise <file> --of"):
            self.assertIn(f"lid-homelab {command}", SKILLS["post"])
        self.assertIn("lid-homelab walk amend <file>", SKILLS["walk"])
        said = json.loads(re.search(r"```json\n(.*?)```", SKILLS["walk"], re.S)[1])
        self.assertEqual(set(said), {"why", "changes"})
        walk = Walk(json.loads(re.search(r"```json\n(.*?)```", SKILLS["post"], re.S)[1])["walks"][0])
        walk.began = True
        self.assertIsNone(walk.addendum_problem(said["changes"]))
        named = re.search(r"It can change (.*?),? each given whole", SKILLS["walk"])[1]
        self.assertEqual(set(re.findall(r"`(\w+)`", named)), set(AMENDABLE))

    # @spec WORK-SKILLS-008
    def test_what_was_found_beforehand(self):
        said = next(line for line in SKILLS["post"].splitlines() if line.startswith("4. "))
        for part in ("one revision", "before the owner reads", "warning", "hint", "`to_make_it_auto`"):
            self.assertIn(part, said)
        self.assertIn("without a network", next(line for line in SKILLS["post"].splitlines() if line.startswith("- `checks`")))
        self.assertIn("New specs take the `numbers` that the card gives", SKILLS["walk"])

    # @spec WORK-SKILLS-012
    def test_where_a_walk_works(self):
        said = next(line for line in SKILLS["post"].splitlines() if line.startswith("- `machine`"))
        for part in ("lid-homelab machine list", "services here", "ships a change", "`main`"):
            self.assertIn(part, said)

    # @spec WORK-SKILLS-014
    def test_what_no_card_asks(self):
        said = next(line for line in SKILLS["post"].splitlines() if line.startswith("- `merge_into`"))
        for part in ("own skill", "pushing and landing stay the owner's", "ask nothing"):
            self.assertIn(part, said)

    # @spec WORK-SKILLS-009, WORK-SKILLS-011
    def test_the_reviews(self):
        """What each review looks for is tested in test_report.py, with what the desk asks of the report."""
        text = (PLUGIN / "skills/walk/reviews.md").read_text()
        everyone = text.split("## For every reviewer")[1].split("\n## ")[0]
        self.assertEqual(re.findall(r"^\d\. \*\*(.*?)\.\*\*", everyone, re.M), ["Wrong", "Blind", "Two readings", "A hole"])
        self.assertIn("would still pass if what it is there for were broken", everyone)
        auto = SKILLS["walk"].split("## In `auto` mode")[1].split("\n## ")[0]
        self.assertLess(auto.index("`reviews.md`"), auto.index("1. "))
        self.assertEqual([name for name in re.findall(r"`(\w+)`", "".join(re.findall(r"Reviews?: (.*)", auto)))], ["design", "specs", "edges", "tests", "code", "hostile", "final"])
        for limit in ("Three rounds", "two of `hostile`"):
            self.assertIn(limit, text)

    # @spec WORK-SKILLS-013
    def test_a_repo_with_its_own_way(self):
        text = (PLUGIN / "skills/walk/own-way.md").read_text()
        start = SKILLS["walk"].split("## The commands")[0]
        for part in ("`skill`", "`prepare`", "`own-way.md`"):
            self.assertIn(part, start)
        for part in (".claude/skills/<skill>/SKILL.md", ".git/info/exclude", "Push nothing", "nothing that lands", "*Not checked*", "*Decided*", "at least one made", "`own`", "Planted:"):
            self.assertIn(part, text)
        self.assertEqual(self.check_commands(text), {"ask"})
        self.assertLess(len(text.split()), 400)

    # @spec WORK-SKILLS-006
    def test_the_interview_comes_first(self):
        said = next(line for line in SKILLS["post"].splitlines() if "lid-homelab interview" in line)
        for part in ("no commit", "owner", "terminal", "`!`"):
            self.assertIn(part, said)

    # @spec WORK-SKILLS-005
    def test_prompts(self):
        for text in (hands.START, hands.CARD, hands.SKILL, hands.LANDS, hands.NEWS, hands.GO_ON):
            for name in re.findall(r"lid-homelab:([a-z-]+)", text):
                self.assertIn(name, SKILLS)
        self.check_commands(hands.CARD + hands.NEWS)


if __name__ == "__main__":
    unittest.main()


class Example(test_merge.Base):
    # @spec APPLY-064
    def test_the_change_in_the_skill_is_sound(self):
        text = SKILLS["change"]
        parts = {name: re.search(rf"`{re.escape(name)}`[^`]*:\n\n```\w+\n(.*?)```", text, re.S)[1] for name in ("change.toml", "do", "check", "undo")}
        self.commit(self.work, {**{f"changes/films/serve/{name}": part for name, part in parts.items()}, "services/films/films.service": "[Service]\n"})
        change, problems = change_of(Lab(self.work), "HEAD", "films", "serve")
        self.assertEqual(problems, [])
        self.assertEqual((change["touches"], list(change["files"])), (["/etc/systemd/system/films.service"], ["services/films/films.service"]))
        for name in ("do", "check", "undo"):
            self.assertEqual(subprocess.run(["bash", "-n"], input=parts[name], text=True, capture_output=True).stderr, "")

    # @spec APPLY-065
    def test_a_folder_that_may_be_missing(self):
        about = next(line for line in SKILLS["change"].splitlines() if "folder" in line and "missing" in line)
        for words in ("`do` make it first with `mkdir -p`", "Name the file in `touches` and not the folder"):
            self.assertIn(words, about)
        self.assertNotIn("install -d", SKILLS["change"])  # it changes the mode of a folder that is there
