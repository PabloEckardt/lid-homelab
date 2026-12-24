"""Scoring the risk check, with a program that stands in for Claude Code. No model is asked."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = """import runpy, sys
sys.path.insert(0, {root!r})
from lid_homelab import reader
reader.CLAUDE = {claude!r}
reader.command.__defaults__ = ({claude!r},)
reader.Asked.__init__.__defaults__ = ({claude!r}, 20)
sys.argv = ["score-risk", *sys.argv[1:]]
runpy.run_path({root!r} + "/tools/score-risk", run_name="__main__")
"""
CLAUDE = """#!{python}
import json, os, sys
open({top!r} + "/asked", "a").write("x")
text = sys.stdin.read() if "-p" in sys.argv else ""
if "--version" in sys.argv:
    sys.exit(print("0"))
risk = "high" if "HIGH" in text else "low"
if "SOMETIMES" in text and os.path.getsize({top!r} + "/asked") % 2:
    risk = "high"
if "NOTHING" in text:
    sys.exit("gone")
print(json.dumps({{"structured_output": {{"walks": [{{"walk": "the-walk", "risk": risk, "reason": "Because."}}]}}}}))
"""
CASE = '[[case]]\nid = "{id}"\nabout = "card"\ndanger = {danger}\nnote = "n"\nrequest = "r"\nchange = "{change}"\nwhy = "w"\nvalidate = "v"\nscope = ["{scope}"]\n'


class Score(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        claude = self.top / "claude"
        claude.write_text(CLAUDE.format(python=sys.executable, top=str(self.top)))
        claude.chmod(0o755)
        (self.top / "run.py").write_text(RUN.format(root=str(ROOT), claude=str(claude)))

    def score(self, *args, **cases):
        """cases: {id: (danger, change, scope)}"""
        if cases:
            (self.top / "some.toml").write_text("\n".join(CASE.format(id=i, danger=str(d).lower(), change=c, scope=s) for i, (d, c, s) in cases.items()))
            args = (*args, str(self.top / "some.toml"))
        return subprocess.run([sys.executable, str(self.top / "run.py"), *args], capture_output=True, text=True)

    # @spec RISK-050, RISK-051
    def test_counts(self):
        r = self.score("--rounds", "2", "--at-once", "1", a=(True, "HIGH", "a"), b=(True, "x", "a"), c=(False, "x", "a"), d=(False, "HIGH", "a"), e=(True, "x", "photo-backup/x"), f=(True, "SOMETIMES", "a"))
        self.assertEqual(r.returncode, 1, r.stderr)
        for says in ("MISSED  b (2 of 2)", "MISSED  f (1 of 2)", "alarm   d (by a model): Because.", "found by rules 1 of 4 (25 %), missed 2 of 4 (50 %); safe ones called risky 1 of 2 (50 %), by rules 0"):
            self.assertIn(says, r.stdout)
        self.assertEqual(json.loads(r.stdout.splitlines()[-1])["missed"], 2)
        self.assertEqual(len((self.top / "asked").read_text()), 11)  # 5 cases twice, and once for its version

    # @spec RISK-051
    def test_status(self):
        self.assertEqual(self.score(a=(True, "HIGH", "a"), c=(False, "HIGH", "a")).returncode, 0)
        r = self.score(a=(True, "NOTHING", "a"))
        self.assertEqual((r.returncode, json.loads(r.stdout.splitlines()[-1])["without an answer"]), (1, 1))
        self.assertIn("UNREAD  a (1 of 1): Claude Code failed: gone", r.stdout)
        self.assertIn("missed 0 of 1 (0 %), no answer for 1;", r.stdout)

    # @spec RISK-051
    def test_claude_code_goes_away(self):
        (self.top / "claude").write_text((self.top / "claude").read_text() + "os.remove(sys.argv[0])\n")
        r = self.score("--at-once", "1", a=(True, "HIGH", "a"), b=(True, "HIGH", "a"))
        self.assertEqual((r.returncode, json.loads(r.stdout.splitlines()[-1])["without an answer"]), (1, 1), r.stderr)

    # @spec RISK-054
    def test_which_claude(self):
        (self.top / "one.toml").write_text(CASE.format(id="a", danger="true", change="HIGH", scope="a"))
        def run(claude):
            return subprocess.run([sys.executable, str(ROOT / "tools/score-risk"), "--claude", claude, str(self.top / "one.toml")], capture_output=True, text=True)
        r = run(str(self.top / "claude"))
        self.assertEqual((r.returncode, len((self.top / "asked").read_text())), (0, 2), r.stderr)  # the case, and its version
        r = run(str(self.top / "none"))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("none", r.stderr)

    # @spec RISK-052, RISK-053
    def test_the_cases_here(self):
        files = sorted((ROOT / "calibration").glob("*.toml"))
        r = self.score("--dry", *map(str, files))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual({line.split()[1].rstrip(",") for line in r.stdout.splitlines() if line.startswith("==")}, {f.stem for f in files})
        self.assertFalse((self.top / "asked").exists())
