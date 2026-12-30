"""Which kind of review a card's paths ask for."""
import time
import unittest

from lid_homelab import config, review
from tests.test_record import card

NONE = {"security": [], "precise": [], "light": []}


class Proposed(unittest.TestCase):
    def kind(self, *scope, own=(), **lists):
        return review.propose(card(scope=list(scope)), {**NONE, **lists}, own)

    # @spec WORK-REVIEW-001
    def test_by_what_the_rules_find(self):
        for path, kind in (("etc/sudoers.d/x", "security"), ("etc/ssh/sshd_config", "security"), ("etc/nftables.conf", "security"), ("files/etc/fstab", "precise"),
                           ("services/films/films.py", "standard"), ("services/films/**", "standard"), ("docs/intent/films/films-design.md", "light")):
            self.assertEqual(self.kind(path)[0], kind, path)
        self.assertEqual(self.kind("services/x", "etc/fstab", "etc/sudoers.d/x"), ("security", "etc/sudoers.d/x"))
        self.assertEqual(self.kind("srv/walks/x", own=["walks"])[0], "security")

    # @spec WORK-PAGE-075
    def test_a_card_made_to_be_slow(self):
        """The page asks for every draft each time that something has happened, with the desk's lock held."""
        scope = [f"{i}/{'apt install ' * 23}" for i in range(100)]
        self.kind(*scope)
        began = time.monotonic()
        for _ in range(20):
            self.kind(*scope)
        self.assertLess(time.monotonic() - began, 1)

    # @spec WORK-REVIEW-001
    def test_the_lists_of_the_config(self):
        """The lists are those that the config loader gives."""
        repo = config.parse(b'format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n[repos.shop]\npath = "/data/shop"\nsecurity = ["auth/**"]\n'
                            b'precise = ["db/**", "api/v1.json"]\nlight = ["notes/**"]\n').repos["shop"]
        for scope, got in ((["auth/login.py", "db/x"], ("security", "auth/login.py")), (["web/x", "api/v1.json"], ("precise", "api/v1.json")),
                           (["notes/x.toml", "README.md"], ("light", None)), (["notes/x.toml", "web/x"], ("standard", None))):
            self.assertEqual(review.propose(card(scope=scope), repo), got)

    # @spec WORK-REVIEW-002
    def test_a_folder_that_holds_a_listed_path(self):
        self.assertEqual(self.kind("api/**", precise=["api/v1.json"]), ("precise", "api/**"))
        self.assertEqual(self.kind("db/one/**", precise=["db/**"]), ("precise", "db/one/**"))
        self.assertEqual(self.kind("dbs/x", precise=["db/**"])[0], "standard")
        self.assertEqual(self.kind("db", precise=["db/**"])[0], "precise")
        self.assertEqual(self.kind("notes/**", light=["notes/one/**"])[0], "standard")
        self.assertEqual(self.kind("notes/one/**", light=["notes/**"])[0], "light")
        self.assertEqual(self.kind("docs/**")[0], "standard")  # it may hold more than documents

    # @spec WORK-REVIEW-003
    def test_files_that_tools_obey(self):
        for path in ("AGENTS.md", "docs/CLAUDE.md", ".github/workflows/x.yml", ".claude/**", "x/Jenkinsfile", ".envrc"):
            self.assertEqual(self.kind(path, light=["docs/**", "**"] if path.startswith("docs") else []), ("security", path))

    # @spec WORK-REVIEW-004
    def test_the_strictest_of_several(self):
        order = ("security", "precise", "standard", "light")
        self.assertEqual(set(order), set(review.KINDS))
        for n, kind in enumerate(order):
            self.assertEqual(review.strictest(reversed(order[n:])), kind)


if __name__ == "__main__":
    unittest.main()
