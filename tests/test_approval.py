"""Approval, with the real ssh-keygen and throwaway keys."""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import approval
from lid_homelab.approval import Approval, WrongPassword
from lid_homelab.record import Record, Refused, card_hash
from tests.test_record import AGREED, MODELS, card, old_card, old_post, post, question

PASSWORD = "correct horse \\ 'battery\" é"
OTHER = "another password"
COMMIT, TIP, TREE = "b" * 40, "d" * 40, "e" * 40


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One key for all tests of a class, copied into each: making one is slow on purpose."""
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.made = Path(tmp.name)
        with Record(cls.made) as rec, mock.patch.object(approval, "ROUNDS", 1):
            Approval(rec).set_password(PASSWORD)

    def setUp(self):
        patch = mock.patch.object(approval, "ROUNDS", 1)
        patch.start()
        self.addCleanup(patch.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(self.made / "key", self.root / "key")
        self.record = Record(self.root)
        self.addCleanup(self.record.close)
        self.approval = Approval(self.record)
        self.cards = {c["name"]: c for c in (card(), card("two", change="Say so by mail."))}
        self.record.post(json.dumps(post(walks=list(self.cards.values()))).encode(), "agent")

    def chosen(self, **modes):
        asked = card_hash({key: post()[key] for key in ("request", "done")})
        return {walk: {**AGREED, "asked": asked, "card": card_hash(self.cards[walk]), "lands": "each", "mode": mode, "verdict": "none"} for walk, mode in modes.items()}

    def approve(self, password=PASSWORD, epic="photo-backup", **modes):
        return self.approval.approve(password, epic, self.chosen(**modes))

    def events(self):
        return [e["kind"] for e in self.record.epic("photo-backup").events]

    def files(self):
        folder = self.root / "record/epics/photo-backup/approvals"
        return sorted(os.listdir(folder)) if folder.exists() else []

    def add(self, kind, walk="one", **more):
        self.record.add("photo-backup", {"kind": kind, "by": "desk", "walk": walk, **more})

    def hold(self):
        self.approve(one="auto")
        self.add("started", session="s", base=COMMIT)
        self.add("handed-in", commit=COMMIT)
        self.add("held", reasons=["It changes .claude."])


class Key(Base):
    # @spec WORK-APPROVAL-001
    def test_made_and_private(self):
        folder = self.root / "key"
        self.assertEqual(stat.S_IMODE(os.stat(self.made / "key").st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(folder / "approval").st_mode), 0o600)
        r = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", folder / "approval"], capture_output=True)
        self.assertNotEqual(r.returncode, 0)  # it does not open without the password
        self.assertTrue(self.approval.has_key())
        self.assertTrue(self.approve(one="auto"))

    # @spec WORK-APPROVAL-002
    def test_set_once(self):
        before = (self.root / "key/approval").read_bytes()
        with self.assertRaises(Refused):
            self.approval.set_password(OTHER)
        self.assertEqual((self.root / "key/approval").read_bytes(), before)
        (self.root / "key/approval").unlink()
        with self.assertRaises(Refused):
            self.approval.set_password(OTHER)
        shutil.rmtree(self.root / "key")
        self.assertFalse(self.approval.has_key())
        with self.assertRaises(Refused):
            self.approve(one="auto")
        self.approval.set_password(OTHER)
        self.approve(OTHER, one="auto")

    # @spec WORK-APPROVAL-003
    def test_passwords_refused(self):
        shutil.rmtree(self.root / "key")
        for bad in ("", "short12", " " * 10, "a" * 201, "line\nend and more", "nul\0 and more", "esc\x1b and more", None, 12345678,
                    "half \ud800 a character"):
            with self.subTest(bad), self.assertRaises(Refused):
                self.approval.set_password(bad)
        self.assertFalse((self.root / "key").exists())

    # @spec WORK-APPROVAL-004
    def test_change(self):
        self.approve(one="auto")
        self.approval.change_password(PASSWORD, OTHER)
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")
        with self.assertRaises(WrongPassword):
            self.approve(two="auto")
        self.approve(OTHER, two="manual")
        self.assertEqual(self.approval.holds("photo-backup", "two"), "manual")
        self.assertEqual(sorted(os.listdir(self.root / "key")), ["approval", "approval.pub"])
        self.assertEqual(stat.S_IMODE(os.stat(self.root / "key/approval").st_mode), 0o600)

    # @spec WORK-APPROVAL-005, WORK-APPROVAL-007
    def test_a_change_that_fails(self):
        with self.assertRaises(WrongPassword):
            self.approval.change_password(OTHER, "a third password")
        with self.assertRaises(Refused):
            self.approval.change_password(PASSWORD, "short")
        with mock.patch.object(approval.os, "replace", side_effect=OSError("cut short")), self.assertRaises(OSError):
            self.approval.change_password(PASSWORD, OTHER)
        self.approve(one="auto")
        self.approval.change_password(PASSWORD, OTHER)  # what the failed one left is no hindrance
        self.approve(OTHER, two="auto")

    # @spec WORK-APPROVAL-006
    def test_where_the_password_does_not_go(self):
        seen = []
        real = subprocess.Popen

        class Popen(real):
            def __init__(self, args, **kw):
                seen.append(repr(args) + repr(kw.get("env")))
                super().__init__(args, **kw)
        with mock.patch.object(approval.subprocess, "Popen", Popen):
            self.approval.change_password(PASSWORD, OTHER)
            self.approve(OTHER, one="auto")
            with self.assertRaises(WrongPassword) as e:
                self.approve("a wrong password", two="auto")
        seen.append(str(e.exception))
        self.assertGreater(len(seen), 3)
        for top, _, files in os.walk(self.root):
            seen += [Path(top, f).read_text(errors="replace") for f in files]
        for text in seen:
            for password in (PASSWORD, OTHER, "a wrong password"):
                self.assertNotIn(password, text)
                self.assertNotIn(repr(password)[1:-1], text)

    # @spec WORK-APPROVAL-008
    def test_ssh_keygen_in_trouble(self):
        fake = self.root / "ssh-keygen"
        for script in ("exit 3", "echo 'no such thing' >&2; exit 1", "sleep 60"):
            fake.write_text(f"#!/bin/sh\n{script}\n")
            fake.chmod(0o755)
            with self.subTest(script), mock.patch.object(approval, "KEYGEN", str(fake)), mock.patch.object(approval, "LIMIT", 0.5), \
                 self.assertRaises(Refused) as e:
                self.approve(one="auto")
            self.assertNotIsInstance(e.exception, WrongPassword)
        with mock.patch.object(approval, "KEYGEN", "/nonexistent"), self.assertRaises(Refused):
            self.approve(one="auto")
        self.assertEqual((self.events(), self.files()), (["posted"], []))


    # @spec WORK-APPROVAL-008
    def test_a_public_key_that_was_swapped(self):
        foreign = self.root / "foreign"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", foreign], check=True)
        shutil.copy(f"{foreign}.pub", self.root / "key/approval.pub")
        with self.assertRaises(Refused):
            self.approve(one="auto")
        self.assertEqual((self.events(), self.files()), (["posted"], []))


class Approving(Base):
    # @spec WORK-APPROVAL-020
    def test_approve(self):
        name = self.approve(one="auto", two="manual")
        self.assertRegex(name, "^[0-9a-f]{32}$")
        self.assertEqual(self.files(), [f"{name}.json", f"{name}.sig"])
        said = json.loads((self.root / f"record/epics/photo-backup/approvals/{name}.json").read_text())
        self.assertEqual({k: said[k] for k in ("format", "kind", "id", "epic", "walks")},
                         {"format": 2, "kind": "approve", "id": name, "epic": "photo-backup", "walks": self.chosen(one="auto", two="manual")})
        got = [{k: v for k, v in e.items() if k != "at"} for e in self.record.epic("photo-backup").events[1:]]
        self.assertEqual(got, [{**AGREED, "kind": "approved", "by": "owner", "walk": walk, "mode": mode, "verdict": "none", "approval": name} for walk, mode in (("one", "auto"), ("two", "manual"))])
        self.assertEqual([self.approval.holds("photo-backup", w) for w in ("one", "two")], ["auto", "manual"])

    # @spec WORK-APPROVAL-007
    def test_a_wrong_password(self):
        with self.assertRaises(WrongPassword):
            self.approve(OTHER, one="auto")
        self.assertEqual((self.events(), self.files()), (["posted"], []))

    # @spec WORK-APPROVAL-021, WORK-APPROVAL-022
    def test_all_or_none(self):
        good = self.chosen(one="auto")
        other = {**good["one"], "card": card_hash({**self.cards["two"], "change": "x"})}
        two = self.chosen(two="auto")["two"]
        wrong = [{**good, "two": {**two, **more}} for more in ({"review": "deep"}, {"tool": "another"}, {"models": {**MODELS, "driver": "a b"}}, {"models": {"driver": "opus"}}, {"models": None},
                                                               {"lands": "together"}, {"asked": "0" * 64}, {"preflight": "passed"}, {"way": "push"}, {"more": 1})] + [{**good, "two": {k: v for k, v in two.items() if k != key}} for key in two]
        for chosen in (*wrong, {}, {**good, "three": good["one"]}, {**good, "two": {**self.chosen(two="auto")["two"], "mode": "fast"}},
                       {**good, "two": other}, {**good, "two": {"mode": "auto"}}, {"one": {**good["one"], "verdict": "auto"}}, {**good, "two": None}, None):
            with self.subTest(chosen), self.assertRaises(Refused):
                self.approval.approve(PASSWORD, "photo-backup", chosen)
        with self.assertRaises(Refused):
            self.approval.approve(PASSWORD, "nothing", good)
        self.assertEqual((self.events(), self.files()), (["posted"], []))
        self.approve(two="auto")
        with self.assertRaises(Refused):
            self.approve(one="auto", two="auto")
        self.assertEqual(self.events(), ["posted", "approved"])
        self.assertIsNone(self.approval.holds("photo-backup", "one"))

    # @spec WORK-APPROVAL-025
    def test_with_an_open_question(self):
        self.cards["one"] = card(questions=[question("Which disk?"), question("How often?", answer="Daily.")])
        self.record.revise(json.dumps(post(walks=list(self.cards.values()))).encode(), "owner", 1)
        with self.assertRaises(Refused) as e:
            self.approve(one="auto", two="auto")
        self.assertIn("Which disk?", str(e.exception))
        self.assertEqual(self.files(), [])
        self.approve(two="auto")

    # @spec WORK-APPROVAL-028
    def test_what_was_asked_is_signed(self):
        """An agent can write the request anew and leave every card as it is."""
        shown = self.chosen(one="auto", two="auto")
        self.record.revise(json.dumps(post(walks=list(self.cards.values()), done="Whatever.")).encode(), "agent", 1)
        with self.assertRaises(Refused) as e:
            self.approval.approve(PASSWORD, "photo-backup", shown)
        self.assertIn("asked", str(e.exception))
        asked = self.record.epic("photo-backup").asked
        self.assertEqual(asked, card_hash({"request": post()["request"], "done": "Whatever."}))
        self.approval.approve(PASSWORD, "photo-backup", {walk: {**choice, "asked": asked} for walk, choice in shown.items()})
        file = self.root / "record/epics/photo-backup/revisions/2.json"
        file.write_text(file.read_text().replace("Whatever.", "Something else."))
        self.assertIsNone(self.approval.holds("photo-backup", "one"))

    # @spec WORK-APPROVAL-030
    def test_a_card_that_was_changed_and_changed_back(self):
        self.approve(one="auto")
        self.add("failed", reason="It stopped.")
        for of, change in enumerate(("Something else.", self.cards["one"]["change"]), 1):
            self.record.revise(json.dumps(post(walks=[{**self.cards["one"], "change": change}, self.cards["two"]])).encode(), "agent", of)
        self.assertIsNone(self.approval.holds("photo-backup", "one"))

    # @spec WORK-APPROVAL-029
    def test_the_acceptance_of_a_landing_names_every_walk(self):
        self.hold()
        cards = {name: card_hash(c) for name, c in self.cards.items()}
        number = self.approval.accept(PASSWORD, "photo-backup", "one", cards["one"], COMMIT, TIP, TREE, {"two": cards["two"]})
        said = json.loads((self.root / f"record/epics/photo-backup/approvals/{number}.json").read_text())["walks"]
        self.assertEqual({name: s.pop("card") for name, s in said.items()}, cards)
        self.assertEqual(said["one"], said["two"])
        self.assertEqual(self.approval.accepted("photo-backup", "one"), {(TIP, TREE)})

    # @spec WORK-APPROVAL-026
    def test_what_lands_together_is_approved_whole(self):
        self.record.revise(json.dumps(post(walks=list(self.cards.values()), lands="together")).encode(), "owner", 1)

        def approve(lands, **modes):
            return self.approval.approve(PASSWORD, "photo-backup", {w: {**c, "lands": lands} for w, c in self.chosen(**modes).items()})
        for lands, modes in (("each", {"one": "auto", "two": "auto"}), ("together", {"one": "auto"})):
            with self.assertRaises(Refused) as e:
                approve(lands, **modes)
            self.assertIn("together", str(e.exception))
        self.assertEqual(self.files(), [])
        approve("together", one="auto", two="auto")
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")
        self.add("stopped")
        approve("together", one="auto")  # the other is not a draft any more

    def propose(self, **changes):
        self.add("proposed", why="It needs more.", changes=changes)
        walk = self.record.epic("photo-backup").walks["one"]
        return {**self.chosen(one="auto")["one"], "from": walk.sha256, "card": walk.proposal["sha256"]}

    # @spec WORK-APPROVAL-027, WORK-APPROVAL-034
    def test_an_addendum(self):
        first = self.approve(one="auto")
        self.add("started", session="s", base=COMMIT)
        good = self.propose(validate="Look.")
        before = (self.events(), self.files())
        for more in ({"from": "0" * 64}, {"asked": "0" * 64}, {"card": good["from"]}, {"verdict": "auto"}, {"lands": "together"}, {"mode": "fast"}, {"more": 1}):
            with self.subTest(more), self.assertRaises(Refused):
                self.approval.amend(PASSWORD, "photo-backup", "one", {**good, **more})
        with self.assertRaises(Refused):
            self.approval.amend(PASSWORD, "photo-backup", "two", good)
        with self.assertRaises(WrongPassword):
            self.approval.amend(OTHER, "photo-backup", "one", good)
        self.assertEqual((self.events(), self.files()), before)
        name = self.approval.amend(PASSWORD, "photo-backup", "one", {**good, "mode": "manual"})
        said = json.loads((self.root / f"record/epics/photo-backup/approvals/{name}.json").read_text())
        self.assertEqual((said["format"], said["kind"], said["walks"]), (2, "amend", {"one": {**good, "mode": "manual"}}))
        self.assertEqual((self.events()[-1], self.approval.holds("photo-backup", "one")), ("amended", "manual"))
        events = self.root / "record/epics/photo-backup/events.jsonl"
        kept = events.read_text()
        for one, other in ((f'"approval": "{name}"', f'"approval": "{first}"'), ('"validate": "Look."', '"validate": "Do not look."'), ('"mode": "manual"', '"mode": "auto"')):
            self.assertIn(one, kept)
            events.write_text(kept.replace(one, other))
            self.assertIsNone(self.approval.holds("photo-backup", "one"), one)
        events.write_text(kept)
        self.assertEqual(self.approval.holds("photo-backup", "one"), "manual")

    # @spec WORK-APPROVAL-023, WORK-APPROVAL-032
    def test_accept(self):
        self.hold()
        the_card = card_hash(self.cards["one"])
        self.assertEqual(self.approval.accepted("photo-backup", "one"), set())
        for walk, held, commit in (("one", the_card, "c" * 40), ("one", "0" * 64, COMMIT), ("two", card_hash(self.cards["two"]), COMMIT)):
            with self.assertRaises(Refused):
                self.approval.accept(PASSWORD, "photo-backup", walk, held, commit, TIP, TREE)
        with self.assertRaises(WrongPassword):
            self.approval.accept(OTHER, "photo-backup", "one", the_card, COMMIT, TIP, TREE)
        self.assertEqual(len(self.files()), 2)
        self.approval.accept(PASSWORD, "photo-backup", "one", the_card, COMMIT, TIP, TREE)
        self.assertEqual(self.approval.accepted("photo-backup", "one"), {(TIP, TREE)})
        self.assertEqual(self.approval.accepted("photo-backup", "two"), set())
        self.add("returned", reason="One more thing.")
        self.add("handed-in", commit="c" * 40)
        self.add("held", reasons=["It changes .claude."])
        self.assertEqual(self.approval.accepted("photo-backup", "one"), set())  # other work than was accepted

    # @spec WORK-APPROVAL-033
    def test_an_acceptance_ends_with_its_hold(self):
        self.hold()
        self.approval.accept(PASSWORD, "photo-backup", "one", card_hash(self.cards["one"]), COMMIT, TIP, TREE)
        self.add("noted", by="owner", text="x")
        self.assertEqual(self.approval.accepted("photo-backup", "one"), {(TIP, TREE)})
        self.add("returned", reason="No, do not do this.")
        self.add("handed-in", commit=COMMIT)
        self.assertEqual(self.approval.accepted("photo-backup", "one"), set())  # while it is checked
        self.add("held", reasons=["It changes .claude."])
        self.assertEqual(self.approval.accepted("photo-backup", "one"), set())  # and when the same work is held again


class Holding(Base):
    def folder(self, epic="photo-backup"):
        return self.root / "record/epics" / epic / "approvals"

    # @spec WORK-APPROVAL-030
    def test_holds_for_the_card_that_was_signed(self):
        self.assertIsNone(self.approval.holds("photo-backup", "one"))
        self.approve(one="auto")
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")
        self.assertIsNone(self.approval.holds("photo-backup", "two"))
        self.assertIsNone(self.approval.holds("photo-backup", "three"))
        self.assertIsNone(self.approval.holds("nothing", "one"))
        path = self.root / "record/epics/photo-backup/post.json"
        good = path.read_text()
        for was, now in (("Add a timer.", "Remove a timer."), ('"lands": "each"', '"lands": "together"'), (json.dumps(self.record.epic("photo-backup").post["request"]), '"Another thing."')):
            path.write_text(good.replace(was, now))
            self.assertNotEqual(path.read_text(), good)
            self.assertIsNone(self.approval.holds("photo-backup", "one"), was)

    # @spec WORK-APPROVAL-036
    def test_half_an_approval(self):
        """The machine went down while it was written: nothing starts on a part of what was signed."""
        events = self.root / "record/epics/photo-backup/events.jsonl"
        self.approve(one="auto", two="auto")
        good = events.read_text()
        self.assertEqual([self.approval.holds("photo-backup", w) for w in ("one", "two")], ["auto", "auto"])
        events.write_text("".join(good.splitlines(keepends=True)[:-1]))
        self.assertIsNone(self.approval.holds("photo-backup", "one"))
        self.add("failed", reason="Its approval does not hold.")
        self.approve(one="auto", two="auto")
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")

    # @spec WORK-APPROVAL-030
    def test_a_fault_that_passes(self):
        self.approve(one="auto")
        self.approval.checked.clear()
        with mock.patch.object(Approval, "ask_keygen", return_value=False):
            self.assertIsNone(self.approval.holds("photo-backup", "one"))
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")
        with mock.patch.object(Approval, "ask_keygen", side_effect=AssertionError("asked again")):
            self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")

    # @spec WORK-APPROVAL-030, WORK-APPROVAL-031
    def test_only_the_last_approval_holds(self):
        first = self.approve(one="auto")
        self.add("failed", reason="It stopped.")
        second = self.approve(one="manual")
        self.assertEqual(self.approval.holds("photo-backup", "one"), "manual")
        events = self.root / "record/epics/photo-backup/events.jsonl"
        good = events.read_text()
        events.write_text(good.replace(second, first))
        self.assertIsNone(self.approval.holds("photo-backup", "one"))  # the first said auto, the event says manual

    # @spec WORK-APPROVAL-031
    def test_altered_missing_and_foreign(self):
        name = self.approve(one="auto")
        said, sig = self.folder() / f"{name}.json", self.folder() / f"{name}.sig"
        good, good_sig = said.read_bytes(), sig.read_bytes()

        def signed(text, namespace="lid-homelab", key=self.root / "key/approval"):
            """A signature made outside this code; the key's password is taken off a copy first."""
            bare = self.root / "bare"
            shutil.copy(key, bare)
            subprocess.run(["ssh-keygen", "-q", "-p", "-P", PASSWORD if key == self.root / "key/approval" else "", "-N", "", "-f", bare],
                           check=True, capture_output=True)
            return subprocess.run(["ssh-keygen", "-Y", "sign", "-n", namespace, "-f", bare], input=text, check=True,
                                  capture_output=True).stdout
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")
        said.write_bytes(good)
        sig.write_bytes(signed(good))
        self.assertEqual(self.approval.holds("photo-backup", "one"), "auto")  # the helper signs as the code does
        foreign = self.root / "foreign"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", foreign], check=True)
        doc = json.loads(good)
        cases = {
            "altered": (good.replace(b'"auto"', b'"auto" '), good_sig), "no signature": (good, b""),
            "another key": (good, signed(good, key=foreign)), "another namespace": (good, signed(good, namespace="file")),
        }
        for what, change in (("another epic", {"epic": "other"}), ("another kind", {"kind": "accept"}), ("an addendum", {"kind": "amend"}), ("another id", {"id": "0" * 32}),
                             ("another format", {"format": 1}), ("a later format", {"format": 3}), ("another walk", {"walks": {"two": doc["walks"]["one"]}}),
                             ("one key more", {"more": 1}), ("no walks", {"walks": []})):
            text = json.dumps({**doc, **change}, sort_keys=True, separators=(",", ":")).encode()
            cases[what] = (text, signed(text))
        for what, (text, signature) in cases.items():
            with self.subTest(what):
                said.write_bytes(text)
                sig.write_bytes(signature)
                self.assertIsNone(self.approval.holds("photo-backup", "one"))
        said.write_bytes(good)
        sig.unlink()
        self.assertIsNone(self.approval.holds("photo-backup", "one"))
        sig.write_bytes(good_sig)
        said.unlink()
        self.assertIsNone(self.approval.holds("photo-backup", "one"))

    # @spec WORK-APPROVAL-031
    def test_copied_from_another_epic(self):
        self.record.post(json.dumps(post("other", walks=list(self.cards.values()))).encode(), "agent")
        name = self.approve(one="auto")
        shutil.copytree(self.folder(), self.folder("other"))
        self.record.add("other", {**AGREED, "kind": "approved", "by": "owner", "walk": "one", "approval": name, "verdict": "none"})
        self.assertIsNone(self.approval.holds("other", "one"))

    # @spec WORK-APPROVAL-035
    def test_a_statement_of_the_first_release(self):
        """It holds for a card and an event of that release, and lends nothing to one of today's form."""
        for name, cards, holds in (("old", [old_card()], "auto"), ("new", [card()], None)):
            self.record.post(json.dumps(post(name)).encode(), "owner")
            folder = self.root / "record/epics" / name
            if holds:
                (folder / "post.json").write_text(json.dumps(old_post(name)))
            walk = self.record.epic(name).walks["one"]
            number, said, _ = self.approval.sign_as(PASSWORD, name, "approve", 1, {"one": {"card": walk.sha256, "mode": "auto", "verdict": "none"}})
            self.assertEqual(json.loads(said)["format"], 1)
            event = {"kind": "approved", "by": "owner", "walk": "one", "mode": "auto", "verdict": "none", "approval": number}
            self.record.add(name, event)
            self.assertEqual(self.approval.holds(name, "one"), holds)
            if not holds:
                events = folder / "events.jsonl"
                events.write_text("\n".join([events.read_text().splitlines()[0], json.dumps({**AGREED, **event, "at": "2026-12-23T10:00:00Z"})]) + "\n")
                self.assertIsNone(self.approval.holds(name, "one"))


if __name__ == "__main__":
    unittest.main()
