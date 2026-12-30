"""The trail back from a thing, over a real record, a real repo, real signatures and, where a change is applied, the real root helper."""
import contextlib
import io
import json
import os
import re
import time
import unittest
from unittest import mock

from lid_homelab import cli, config, why
from lid_homelab.merge import Lab
from lid_homelab.record import Record, Refused, card_hash
from tests import test_apply
from tests.test_record import card, post, repos
from tests.test_runner import PASSWORD


class Base(test_apply.Base):
    def setUp(self):
        super().setUp()
        self.places = {}
        self.uses = {}    # port: what listens there
        self.others = {}  # the repos that the config names beside the lab repo
        # Real terminals differ, and these tests look for whole sentences.
        self.wide = mock.patch.object(why.textwrap, "wrap", lambda line, *_, **more: [line])
        self.wide.start()
        self.addCleanup(self.wide.stop)

    def why(self, thing, record=None):
        with contextlib.closing(record or Record(self.state, write=False)) as rec:
            return why.Why(rec, {"lab": Lab(self.repo), **self.others}, lambda word: self.places.get(word, []), lambda port: self.uses.get(port, [])).ask(str(thing))

    def again(self):
        """The next walk starts from what the branch is now."""
        self.git(self.work, "pull", "-q", self.repo, "main")
        self.base = self.git(self.work, "rev-parse", "HEAD")

    def ship(self, epic, walk="one", **change):
        self.merged(self.change(at=f"changes/{epic}/{walk}", **change), walk, epic)
        self.assertEqual(self.state_of(walk, epic), "merged")
        self.again()

    def has(self, said, *parts):
        for part in parts:
            self.assertIn(part, said)


class Machine(Base):
    # @spec WHY-010, WHY-021
    def test_a_file_that_a_change_made(self):
        self.ship("photos", do=f"echo new > '{self.etc}/old'")
        self.apply()
        self.settled()
        said = self.why(self.etc / "old")
        commit = self.record.epic("photos").walks["one"].last("merged")["commit"]
        self.has(said, f"Changes that touch {self.etc}/old, those that are applied first:", "photos/one\n", f"Its change touches {self.etc}/old.", ", posted by an agent:\n             │ Back up my photos every night.",
                 "  Change     │ Add a timer.", "  Because    │ Backups are forgotten.", "By you on 20", "to run without you, with a standard review.", f"git -C {self.repo} show --first-parent {commit[:12]}", "The change is applied.", "Applied on 20")
        self.assertNotIn("could not be checked", said)
        self.assertNotIn("Not searched", said)
        self.assertTrue(self.git(self.repo, "show", "--first-parent", commit[:12]))
        # A folder that holds it, a link to it, and something in a folder that is touched
        os.symlink(self.etc / "old", self.top / "link")
        for thing in (self.etc, self.top / "link", f"{self.etc}/x/../old", "/"):
            with self.subTest(str(thing)):
                self.assertIn("The change is applied.", self.why(thing))
        self.ship("mail", touches=["folder"])
        self.assertIn(f"Its change touches {self.etc}/folder.", self.why(self.etc / "folder/below/it"))
        self.assertIn("Nothing in the record", self.why(self.etc / "folder2"))

    # @spec WHY-024
    def test_a_change_that_is_not_applied(self):
        self.ship("photos", do=f"echo new > '{self.etc}/old'")
        none = "none of those is why it is there"
        self.assertTrue(self.why(self.etc / "old").startswith(f"No change that touches {self.etc}/old is applied now, so {none}"))
        self.assertIn("waits for you to apply it", self.why(self.etc / "old"))
        self.apply()
        self.settled()
        self.assertNotIn(none, self.why(self.etc / "old"))
        self.applier.undo(PASSWORD, "photos", "one", [])
        self.settled()
        said = self.why(self.etc / "old")
        self.assertTrue(said.startswith("No change that touches"))
        self.has(said, "The change was undone.", "Applied on 20", "Undone on 20")
        self.ship("mail", do="false")
        self.apply("one", "mail")
        self.settled()
        self.has(self.why("mail/one"), "was tried and taken back", "Taken back on 20", "│ do ended with status 1")

    # @spec WHY-011
    def test_a_service(self):
        self.places["films"] = [f"{self.etc}/films.service"]
        self.ship("photos", touches=["films.service"])
        self.has(self.why("films"), "No change that touches films is applied now", f"Its change touches {self.etc}/films.service.")
        self.assertIn("No change is known to touch service", self.why("service"))

    # @spec WHY-011
    def test_what_systemd_says(self):
        (self.top / "systemctl").write_text(f"#!/bin/sh\necho \"$*\" >> {self.top}/asked\nprintf 'FragmentPath=/run/systemd/generator/films.service\\nDropInPaths=/etc/a.conf /etc/b.conf\\nSourcePath=/etc/films.container\\n'\n")
        (self.top / "systemctl").chmod(0o755)
        (self.top / "films").write_text("#!/bin/sh\n")
        (self.top / "films").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{self.top}:{os.environ['PATH']}"}):
            self.assertEqual(why.places_of("films"), ["/run/systemd/generator/films.service", "/etc/a.conf", "/etc/b.conf", "/etc/films.container", f"{self.top}/films"])
            self.assertEqual((self.top / "asked").read_text(), "show -p FragmentPath,DropInPaths,SourcePath -- films\n")
            for odd in ("--host=x", "a b", "$(id)", ""):
                self.assertEqual(why.places_of(odd), [])
        with mock.patch.dict(os.environ, {"PATH": "/nonexistent"}):
            self.assertEqual(why.places_of("films"), [])

    # @spec WHY-014
    def test_a_port(self):
        self.ship("photos", do="true\npodman run -p 127.0.0.1:8096:8096 films")
        said = self.why("8096")
        self.has(said, "No change is known to touch 8096. What follows only names it", "Its change names it in do, line 2:\n             │ podman run -p 127.0.0.1:8096:8096 films")
        for part in ("809", "096"):
            self.assertIn("Nothing in the record", self.why(part))
        self.assertNotIn("mail", self.why(self.etc / "old"))
        # In a file that it uses; in the list; in the card; in the request
        self.ship("mail", uses=["services/mail.conf"], touches=["postbox"], **{"services/mail.conf": "a\nListen Imap\n"})
        self.assertIn("Its change names it in services/mail.conf, line 2:\n             │ Listen Imap", self.why("imap"))
        self.assertIn(f"Its change touches a file of this name, {self.etc}/postbox.", self.why("postbox"))
        self.assertIn("Its change names it in touches, line 1:", self.why("etc"))
        self.assertNotIn("mail/one", self.why(self.etc / "old"))
        self.ship("songs", do="echo old", touches=["songs"])
        said = self.why(self.etc / "old")
        self.has(said, "photos/one\n", "  songs/one (its change waits for you to apply it). Its change names it in do, line 1: echo old")
        self.record.add("photos", {"kind": "applying", "by": "owner", "walk": "one", "approval": "0" * 32, "package": "0" * 64})
        self.assertNotIn("songs/one", self.why(self.etc / "old"))  # it only names it, and one that may be there touches it
        self.has(self.why("timer"), "The card names it:\n             │ Add a timer.", "mail/one", "photos/one")
        self.assertIn("The epic's request names it:\n             │ Back up my photos", self.why("night"))
        # The last part of a path that nothing touches
        self.has(self.why("/usr/bin/podman"), "only names it", "line 2:\n             │ podman run")


    # @spec WHY-018, WHY-019
    def test_what_uses_a_port(self):
        self.ship("photos", touches=["films.service"], do="echo 8096")
        self.apply()
        self.settled()
        self.places = {"films.service": [f"{self.etc}/films.service"], "ssh.service": ["/usr/lib/systemd/system/ssh.service"]}
        nobody = "Nothing listens on port 8096 now"
        said = self.why("8096")
        self.has(said, "No change is known to touch 8096.", nobody)
        self.uses["8096"] = [("system", "films.service")]
        said = self.why("8096")
        self.assertTrue(said.startswith("Changes that touch films.service (which uses port 8096), those that are applied first:\n\nphotos/one\n"), said)
        self.has(said, f"Its change touches {self.etc}/films.service.")
        self.assertNotIn(nobody, said)
        self.uses["22"] = [("system", "ssh.service")]
        self.assertTrue(self.why("22").startswith("Nothing in the record is about ssh.service (which uses port 22)."))
        # Two of them; and one that only an account vouches for
        self.uses["8096"] = [("system", "ssh.service"), ("system", "films.service")]
        self.assertTrue(self.why("8096").startswith("Changes that touch ssh.service and films.service (which use port 8096), those"))
        self.uses["8096"] = [("account", "lidagent")]
        said = self.why("8096")
        self.has(said, "No change is known to touch 8096.", "What listens on port 8096 now is a program of the account lidagent, and no service of the machine.")
        # What is no port is not looked for
        with mock.patch.object(why, "users_of", side_effect=AssertionError):
            for thing in ("0", "65536", "08096", "8096x", "\u0668\u0660"):
                self.assertNotIn("port", self.why(thing))
        def unseen(port):
            raise why.Unseen("ss is not installed")
        with contextlib.closing(Record(self.state, write=False)) as rec:
            said = why.Why(rec, {"lab": Lab(self.repo), **self.others}, lambda word: [], unseen).ask("22")
        self.has(said, "not everything could be searched", "Not searched:", "what uses port 22: ss is not installed")

    # @spec WHY-018, WHY-019
    def test_what_ss_says(self):
        lines = ["tcp LISTEN 0 5 127.0.0.1:8096 0.0.0.0:* uid:990 ino:2 sk:2 cgroup:/system.slice/films.service <->",
                 "tcp LISTEN 0 5 [::1]:8096 [::]:* uid:990 ino:2 sk:2 cgroup:/system.slice/films.service/libpod-payload-1/system.slice/inner.service v6only:1 <->",
                 "tcp LISTEN 0 5 0.0.0.0:80961 0.0.0.0:* ino:2 sk:2 cgroup:/system.slice/other.service <->",
                 "udp UNCONN 0 5 0.0.0.0:8096 0.0.0.0:* uid:65534 ino:9 sk:9 cgroup:/user.slice/user-1001.slice/user@1001.service/app.slice/ssh.service <->"]
        units = [("films.socket", "/x", "", {"tcp 22", "tcp 8097"}), ("other.socket", "/x", "", {"udp 8097"})]
        with mock.patch.object(why.look, "run", lambda *command: "\n".join(lines) + "\n"), mock.patch.object(why.look, "units", lambda: units):
            self.assertEqual(why.users_of("8096"), [("system", "films.service"), ("account", why.pwd.getpwuid(65534).pw_name)])
            self.assertEqual(why.users_of("8097"), [])
            lines.append("tcp LISTEN 0 5 *:8097 *:* ino:10 sk:10 cgroup:/init.scope <->")
            self.assertEqual(why.users_of("8097"), [("system", "films.socket")])
            units.clear()
            self.assertEqual(why.users_of("8097"), [("account", "root")])

    # @spec WHY-024
    def test_what_may_still_be_there(self):
        """A change that broke has left something, also once it is set aside; one that is under way may have."""
        self.ship("photos")
        add = lambda kind, **more: self.record.add("photos", {"kind": kind, "by": "desk", "walk": "one", **more})  # noqa: E731
        begin = lambda: add("applying", approval="0" * 32, package="0" * 64)  # noqa: E731
        opens = lambda: self.why(self.etc / "old").split("\n")[0].split(" that")[0]  # noqa: E731
        steps = ((begin, "Changes"), (lambda: add("not-applied", reason="x"), "No change"), (begin, "Changes"), (lambda: add("rolled-back", reason="x"), "No change"),
                 (begin, "Changes"), (lambda: add("broken", reason="x"), "Changes"), (lambda: add("set-aside"), "Changes"), (begin, "Changes"), (lambda: add("not-applied", reason="x"), "Changes"),
                 (lambda: add("set-aside"), "Changes"), (begin, "Changes"), (lambda: add("applied"), "Changes"), (lambda: add("undoing", approval="1" * 32), "Changes"),
                 (lambda: add("undone"), "Changes"))
        for n, (act, says) in enumerate(steps):
            act()
            self.assertEqual(opens(), says, n)

    # @spec WHY-014, WHY-020
    def test_what_is_applied_comes_first(self):
        self.ship("real", do=f"echo 8096 > '{self.etc}/old'")
        self.apply(epic="real")
        self.settled()
        for epic in ("a", "b", "c"):
            self.ship(epic)
            self.record.post(json.dumps(post(f"draft{epic}", walks=[card(change="Open 8096.", scope=[f"{epic}/**"])])).encode(), "agent")
        self.record.post(json.dumps(post("p8096", walks=[card(scope=["z/**"])])).encode(), "agent")
        for thing in (self.etc / "old", "8096"):
            told = re.findall(r"^(\w+)/one$", self.why(thing), re.M)
            self.assertEqual(told, ["real"])
        # One that writes the path and does not list it
        self.ship("sly", do=f"echo x > '{self.etc}/other'; true {self.etc}/other", touches=["mine"])
        self.apply(epic="sly")
        self.settled()
        self.ship("late", touches=["other"])
        said = self.why(self.etc / "other")
        self.has(said, "No change that touches", "so none of those is why it is there. What comes first here only names it", "Its change names it in do, line 1:", "  late/one (its change waits")
        self.assertLess(said.index("sly/one\n"), said.index("late/one"))
        self.assertNotIn("sly/one", self.why(f"{self.etc}/oth"))
        self.apply(epic="late")
        self.settled()
        self.has(self.why(self.etc / "other"), "Changes that touch", "late/one\n", "  sly/one (its change is applied). Its change names it in do")
        # Merged, and only posted
        self.assertNotRegex(self.why("backups"), r"(?m)^(draft|p8096)")
        self.epic("songs", card(change="Sing.", scope=["songs/**"]))
        self.started(epic="songs")
        self.hand({"songs/a": "x\n"}, epic="songs")
        self.record.post(json.dumps(post("louder", walks=[card(change="Sing!", scope=["songs/**"])])).encode(), "agent")
        self.has(self.why("sing"), "\nsongs/one\n", "  louder/one (posted). The card names it: Sing!")

    # @spec WHY-011
    def test_a_unit_that_is_gone(self):
        self.ship("photos", touches=["films.service", "songs.conf"])
        self.assertIn(f"Its change touches {self.etc}/films.service.", self.why("films"))
        self.assertIn("No change is known to touch songs", self.why("songs"))
        self.assertIn(f"Its change touches {self.etc}/films.service.", self.why("films.service"))

    # @spec WHY-014
    def test_others_that_have_to_do_with_a_service(self):
        """They do not hide the one that installs it."""
        self.ship("server", do=f"true podman run films", touches=["quadlet"])
        self.apply(epic="server")
        self.settled()
        self.places["films"] = [f"{self.etc}/films.service.d/limits.conf"]
        self.ship("limits", touches=["films.service.d"])
        self.apply(epic="limits")
        self.settled()
        self.has(self.why("films"), "Changes that touch films", "limits/one\n", "  server/one (its change is applied). Its change names it in do, line 1: true podman run films")
        self.places.clear()
        self.ship("proxy", touches=["films"])
        self.apply(epic="proxy")
        self.settled()
        self.has(self.why("films"), "No change is known to touch films. What follows only names it", f"Its change touches a file of this name, {self.etc}/films.", "proxy/one\n", "server/one\n")
        self.epic("notes", card(scope=["films/**"]))
        self.started(epic="notes")
        self.hand({"films/README": "x\n"}, epic="notes")
        self.has(self.why("films"), "These merges changed films in the lab repo, the last first:\n\nnotes/one\n", "  proxy/one (", "  server/one (")

    # @spec WHY-010, WHY-012
    def test_a_link_into_the_lab_repo(self):
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/films/run": "x\n"})
        os.symlink(self.repo / "services/films/run", self.etc / "films")
        for thing in (self.etc / "films", f"/{self.repo}/services/films/run"):
            self.assertIn("Its merge changed services/films/run in the lab repo.", self.why(thing))


class Repo(Base):
    # @spec WHY-012
    def test_a_merge_that_a_pull_has_put_aside(self):
        """The owner commits on another computer, pulls and pushes: the walk's merge is then the second parent of theirs."""
        away = self.top / "laptop"
        self.git(self.top, "clone", "-q", self.repo, away)
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/films/run": "x\n"})
        self.commit(away, {"mine": "x\n"})
        self.git(away, "pull", "-q", "--no-rebase", "--no-edit", "origin", "main")
        self.git(self.repo, "pull", "-q", away, "main")
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), self.git(away, "rev-parse", "HEAD"))
        said = self.why("services/films/run")
        self.has(said, "photos/one\n", "Its merge changed services/films/run")
        self.assertNotIn("outside of any walk", said)
        self.assertTrue(self.why("mine").startswith("No walk in the record changed mine."))

    # @spec WHY-032, WORK-WAYS-036
    def test_work_that_the_owner_lands(self):
        self.runner.ways = {"lab": {"landing": "make land"}}
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/films": "x\n"})
        self.assertEqual(self.state_of(), "to-land")
        self.has(self.why("photos/one"), "Its work is on the branch lid-homelab/photos/one, and waits for you to land it.")
        made = self.last()["commit"]
        self.commit(self.repo, {"services/films": "before\n"}, "of the owner's own")
        self.commit(self.repo, {"services/films": None}, "and taken out")
        self.git(self.repo, "merge", "-q", "--squash", made)
        self.git(self.repo, "commit", "-q", "-m", "squashed by the pipeline")
        self.runner.take_up()
        self.assertEqual(self.state_of(), "merged")
        self.git(self.repo, "branch", "-D", "lid-homelab/photos/one")
        said = self.why("services/films")
        self.has(said, "photos/one", "Its merge changed services/films", made[:12], "outside of any walk", "of the owner's own", "and taken out")
        self.assertNotIn("squashed by the pipeline", said)

    # @spec WHY-032
    def test_work_that_the_owner_says_has_landed(self):
        """Where the branch stood when they said so can be anybody's commit."""
        self.runner.ways = {"lab": {"landing": "make land"}}
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/films": "x\n"})
        self.commit(self.repo, {"services/films": "x, changed on the way\n"}, "squashed by the pipeline")
        self.commit(self.repo, {"services/films": "y\n"}, "a hotfix by somebody else")
        self.runner.landed("photos", "one", len(self.record.epic("photos").walks["one"].events))
        self.has(self.why("services/films"), "photos/one", "a hotfix by somebody else")

    # @spec WHY-015
    def test_a_walk_and_a_file_of_one_name(self):
        self.epic("services", card("films", scope=["x/**"]))
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/films": "x\n"})
        self.has(self.why("services/films"), "services/films\n  Found by   It is the walk of this name.", "Also:\n  photos/one (merged). Its merge changed services/films")
        for thing in ("photos/one/", "photos/"):
            self.assertIn("photos/one\n", self.why(thing))

    # @spec WHY-017
    def test_git_that_fails(self):
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.hand({"services/b": "x\n"})
        tip = self.commit(self.repo, {"services/b": "y\n"})
        path = self.repo / ".git/objects" / tip[:2] / tip[2:]
        path.rename(self.top / "away")
        said = self.why("services/a")
        self.has(said, "Nothing was found about services/a in the lab repo, but not everything could be searched.", "Not searched:\n  the history of the lab repo: git ")
        self.has(self.why("nothing"), "but not everything could be searched", "the lab repo's documents: git grep")
        self.assertIn("photos/one\n", self.why("services/b"))
        self.repo.rename(self.top / "old")
        self.git(self.top, "init", "-q", "-b", "main", "lab")
        self.assertNotIn("history", self.why("services/a"))
        self.assertNotIn("documents", self.why("nothing"))

    # @spec WHY-021
    def test_an_epic_that_is_over(self):
        self.record.post(json.dumps(post("photos")).encode(), "agent")
        self.assertIn("Approved   Not yet.", self.why("photos/one"))
        self.record.add("photos", {"kind": "trashed", "by": "owner"})
        self.has(self.why("photos/one"), "photos/one (its epic is trashed)\n", "Approved   No.")
        self.record.post(json.dumps(post("zebra")).encode(), "agent")
        with mock.patch.object(why, "FULL", 1):
            self.assertIn("  photos/one (posted, in a trashed epic). The card", self.why("backups"))

    # @spec WHY-012, WHY-013, WHY-031
    def test_a_file_of_the_lab_repo(self):
        self.epic("photos", card(scope=["services/**", "docs/**"]))
        self.started()
        self.hand({"services/films/run": "x\n", "docs/films.md": "Films.\n", "docs/walks/photos/one.md": "How it went.\n"})
        self.assertEqual(self.state_of(), "merged")
        inner = self.last()["commit"]
        mine = self.commit(self.repo, {"services/films/run": "y\n"}, "Epic: photos, tuned\n\nEpic: photos\nWalk: one")
        for thing in ("services/films/run", "services/films", "./services//films/", f"{self.repo}/services/films/run"):
            with self.subTest(thing):
                said = self.why(thing)
                self.has(said, "photos/one", "Its merge changed services/films", "Report     docs/walks/photos/one.md\n", "Documents  docs/films.md\n", "Changed in the lab repo outside of any walk:", f"{mine[:10]}  ", ": Epic: photos, tuned")
                self.assertNotIn(inner[:10], said.replace(f"--first-parent {inner[:12]}", ""))
                self.assertEqual(said.count("  a: "), 1)  # what the agent committed on its branch is the walk's
        self.assertNotIn("photos/one", self.why("README"))
        self.assertIn(": work", self.why("README"))
        self.assertIn("give its whole path", self.why("ssh/sshd_config"))
        for thing in ("services/film", "services/*", "../lab/README", "../other/x", ":(glob)services/**"):
            with self.subTest(thing):
                self.assertIn("Nothing in the record", self.why(thing))
        # On another branch than the one that is checked out
        self.git(self.repo, "checkout", "-q", "--orphan", "bare")
        self.commit(self.repo, {"README": "x\n"})
        self.assertIn("photos/one", self.why("docs/films.md"))

    # @spec WHY-015, WHY-020
    def test_by_name(self):
        for n in range(5):
            self.epic(f"e{n}", card("one", change=f"Change {n}.", scope=[f"s{n}/**"]), card("two", scope=[f"t{n}/**"]))
            time.sleep(0.01)
        self.has(self.why("e3/two"), "e3/two\n", "It is the walk of this name.", "The walk is approved, and nothing of it is merged.")
        self.assertNotIn("e3/one", self.why("e3/two"))
        said = self.why("e3")
        self.has(said, "e3/one\n", "e3/two\n", "It is a walk of the epic that has this name.")
        self.assertNotIn("e2", said)
        with mock.patch.object(why, "LINES", 4):
            said = self.why("timer")
        told = re.findall(r"^e\d/\w+$", said, re.M)
        self.assertEqual((len(told), len(re.findall(r"^  e\d/\w+ \(approved\)\. The card names it", said, re.M))), (3, 2))
        with mock.patch.object(why, "LINES", 1):
            self.assertIn("\n  and 1 more\n", self.why("timer"))

    # @spec WHY-020
    def test_the_last_first(self):
        with mock.patch("lid_homelab.record.now", side_effect=(f"2026-01-01T00:{n // 60:02}:{n % 60:02}Z" for n in range(1000))):
            for epic in ("b", "c", "a", "d"):
                self.ship(epic)
        said = self.why(self.etc / "old")
        self.assertEqual(re.findall(r"^(\w)/one$", said, re.M), ["d", "a", "c"])
        self.assertIn("\n  b/one (its change waits for you to apply it). Its change touches", said)

    # @spec WHY-016
    def test_nothing(self):
        self.commit(self.repo, {"docs/high-level-design.md": "# Lab\n\n- Jellyfin: films for the family.\n" + "jellyfin\n" * 9, "x.txt": "jellyfin\n"})
        said = self.why("jellyfin")
        self.has(said, "Nothing in the record is about jellyfin.", "it was there before, or it came another way", "docs/high-level-design.md:3: - Jellyfin: films for the family.")
        self.assertEqual(said.count("docs/high-level-design.md:"), 5)
        self.assertNotIn("x.txt", said)
        self.assertIn("docs/high-level-design.md:3", self.why("/opt/jellyfin"))
        self.assertNotIn("speaks of it", self.why("/opt/nothing"))

    # @spec WHY-017
    def test_what_is_not_searched(self):
        self.ship("photos")
        self.ship("mail")
        self.epic("films", card(scope=["x/**"]))
        events = self.state / "record/epics/films/events.jsonl"
        events.write_text("{}\n" + events.read_text())
        real = why.package_of

        def package(lab, epic, walk):
            if epic == "mail":
                raise Refused("the change cannot be read as it was merged")
            return real(lab, epic, walk)
        with mock.patch.object(why, "package_of", package):
            said = self.why(self.etc / "old")
        self.has(said, "photos/one", "Not searched:\n", "epic films, which is damaged: events.jsonl, line 1", "the change of mail/one: the change cannot be read")
        with mock.patch.object(why, "package_of", package), mock.patch.object(why, "LINES", 1):
            said = self.why("photos/one")
        self.assertIn("\n  and 1 more", said)
        self.assertNotIn("mail/one", said)
        with mock.patch.object(why, "MOST_COMMITS", 1):
            self.assertIn("before its last 1 commits", self.why("changes/photos"))
        self.repo.rename(self.top / "away")
        self.has(self.why("photos/one"), "Back up my photos", "there is no repo at", "The change waits for you")
        said = self.why("services/a")
        self.has(said, "Nothing was found about services/a in the lab repo, but not everything could be searched.", "there is no repo at")
        self.assertNotIn("it was there before", said)


class Repos(Base):
    # @spec WHY-028
    def test_another_repo(self):
        shop = self.top / "lab/shop"  # within the lab repo's own folder
        self.git(self.top, "clone", "-q", "lab", shop)
        self.commit(shop, {"services/till": "x\n"})
        self.record.repos = ("lab", "shop")
        self.runner.labs["shop"] = self.others["shop"] = Lab(shop)
        self.git(self.work, "pull", "-q", shop, "main")
        self.epic("photos", card(repo="shop", scope=["services/**", "docs/**"]))
        self.base = self.git(self.work, "rev-parse", "HEAD")
        self.started()
        self.hand({"services/films": "x\n", "docs/films.md": "x\n"})
        self.assertEqual(self.state_of(), "merged", self.last())
        said = self.why(shop / "services/films")
        self.has(said, "These merges changed services/films in the shop repo, the last first:", "Its merge changed services/films in the shop repo.", "into main of the shop repo. To see it:",
                 f"git -C {shop} show --first-parent", "Documents  docs/films.md")
        self.has(self.why(shop / "services/till"), "No walk in the record changed services/till in the shop repo.", "Changed in the shop repo outside of any walk:")
        self.has(self.why("services/films"), "Nothing in the record is about services/films in the lab repo.")
        self.others["shop"] = Lab(self.top / "gone")
        self.has(self.why("photos/one"), "Not searched:", "the shop repo and all changes that came with it, since there is no repo at")
        del self.others["shop"]
        self.has(self.why("photos/one"), "the shop repo, which the config does not name any more", "git -C shop show")

    # @spec WHY-029
    def test_walks_that_landed_together(self):
        self.epic("both", card("a", scope=["services/**", "docs/**"]), card("b", scope=["services/**", "docs/**"]), lands="together")
        ref = "refs/lid-homelab/epic/both"

        def hand(walk, files):
            if self.state_of(walk, "both") == "approved":
                with open(self.top / "out", "w+b") as f:
                    self.runner.take("both", walk, f)
                self.runner.started("both", walk, "s", self.base)
            self.git(self.work, "switch", "-q", "-C", f"walk/{walk}", self.base)
            self.git(self.work, "pull", "-q", "--no-rebase", self.repo, ref)
            self.commit(self.work, files)
            self.git(self.work, "bundle", "create", "-q", self.top / "in", f"walk/{walk}")
            self.runner.hand_in("both", walk, self.top / "in")
        self.commit(self.repo, {"mine": "x\n"})
        hand("a", {"services/one": "a\n", "docs/a.md": "a\n"})
        hand("b", {"services/two": "b\n", "docs/b.md": "b\n"})
        self.has(self.why("both/a"), "The walk is gathered, and nothing of it is merged.")
        with mock.patch.object(type(self.runner.risk), "work", lambda *a, **more: ["It opens a port."]):
            hand("b", {"services/one": "a, mended\n"})
        shown = self.runner.look("both", "b")
        self.runner.accept(PASSWORD, "both", "b", self.record.epic("both").walks["b"].sha256, shown["commit"], shown["tip"], shown["tree"])
        epic = self.record.epic("both")
        gathered = {walk: epic.walks[walk].last("gathered")["commit"][:12] for walk in "ab"}
        merge = epic.walks["a"].last("merged")["commit"][:12]
        for path, walks in (("services/one", ["a", "b"]), ("services/two", ["b"]), ("docs/a.md", ["a"]), ("mine", [])):
            with self.subTest(path):
                said = self.why(path)
                self.assertEqual(sorted(re.findall("^both/(.)$", said, re.M)), walks)
                self.assertEqual("outside of any walk" in said, path == "mine")
        a, b = self.why("both/a"), self.why("both/b")
        self.has(a, "together with b. To see it:", f"show --first-parent {gathered['a']}", "Documents  docs/a.md", "│ It opens a port.\n             You looked at the work and accepted it.\n")
        self.has(b, "together with a. To see it:", f"show --first-parent {gathered['b']}", f"show --first-parent {merge}", "Documents  docs/b.md", "│ It opens a port.\n             You looked at the work and accepted it.\n")
        self.assertNotIn(merge, a)
        self.assertNotIn("docs/a.md", b)


class Decisions(Base):
    # @spec WHY-030
    def test_an_addendum(self):
        self.epic()
        self.started()
        self.runner.add("photos", "one", "proposed", by="agent", why="It needs the docs.", changes={"scope": ["services/**", "docs/**"], "change": "Add a timer and say so."})
        self.runner.approval.amend(PASSWORD, "photos", "one", self.chosen("photos", "one", **{"from": self.record.epic("photos").walks["one"].sha256}))
        said = self.why("photos/one")
        self.has(said, "  Change     │ Add a timer and say so.", "you signed a change to its card: the files it may change, what it changes.", "It was needed because:\n             │ It needs the docs.")
        self.assertNotIn("could not be checked", said)
        for kind in ("approved", "amended"):
            path = self.state / f"record/epics/photos/approvals/{self.record.epic('photos').walks['one'].last(kind)['approval']}.sig"
            text = path.read_bytes()
            path.unlink()
            self.assertEqual(self.why("photos/one").count("signature could not be checked"), 1)
            path.write_bytes(text)
        # Approved again, it is that approval that counts
        self.runner.add("photos", "one", "stopped", by="owner")
        self.approve("photos", one="auto")
        self.assertNotIn("you signed a change", self.why("photos/one"))

    # @spec WHY-021
    def test_questions(self):
        self.epic()
        self.started()
        self.runner.add("photos", "one", "asked", by="agent", question="Which disk?")
        self.has(self.why("photos/one"), "Which disk?", "There was no answer.")
        self.runner.add("photos", "one", "answered", by="owner", answer="The second.")
        self.has(self.why("photos/one"), "  It asked   │ Which disk?\n  You said   │ The second.", "The walk is running")
        self.assertIn("A question of the agent names it:\n             │ Which disk?", self.why("disk"))
        self.assertIn("An answer of yours names it:\n             │ The second.", self.why("second"))
        self.runner.add("photos", "one", "asked", by="agent", question="And when?")
        self.runner.add("photos", "one", "stopped", by="owner")
        self.approve("photos", one="auto")
        self.started()
        self.runner.add("photos", "one", "asked", by="agent", question="Which time?")
        self.runner.add("photos", "one", "answered", by="owner", answer="At night.")
        self.has(self.why("photos/one"), "│ And when?\n             There was no answer.", "│ Which time?\n  You said   │ At night.")
        self.record.post(json.dumps(post("draft")).encode(), "owner")
        self.has(self.why("draft"), "posted by you", "Approved   Not yet.")

    # @spec WHY-022
    def test_what_the_owner_decided_against(self):
        self.record.post(json.dumps(post("photos", walks=[card(scope=["services/**"])])).encode(), "agent")
        walk = self.record.epic("photos").walks["one"]
        self.record.add("photos", {"kind": "judged", "by": "desk", "walk": "one", "about": "card", "of": "0" * 64, "verdict": "manual", "reasons": ["It can delete films."], "model": None})
        self.runner.approval.verdict_on = lambda epic, walk: walk.verdict("card")
        self.runner.approval.approve(PASSWORD, "photos", {"one": self.chosen("photos", "one", verdict="manual")})
        self.started()
        self.has(self.why("photos"), "with a standard review. The risk check had said manual:\n             │ It can delete films.")
        with mock.patch.object(type(self.runner.risk), "work", lambda *a, **more: ["It opens a port."]):
            self.hand({"services/b": "x\n"})
        self.assertEqual(self.state_of(), "held")
        self.assertNotIn("accepted", self.why("photos"))
        shown = self.runner.look("photos", "one")
        self.runner.accept(PASSWORD, "photos", "one", card_hash(walk.card), shown["commit"], shown["tip"], shown["tree"])
        self.has(self.why("photos"), "  Held       │ It opens a port.\n             You looked at the work and accepted it.\n")
        for path in (self.state / "record/epics/photos/approvals").glob("*.json"):
            if b'"accept"' in path.read_bytes():
                path.unlink()
        self.assertIn("accepted it. The signature could not be checked", self.why("photos"))
        self.repo.rename(self.top / "away")
        self.assertIn("accepted it. That could not be checked, since the lab repo could not be read.", self.why("photos"))

    # @spec WHY-022
    def test_work_that_was_held_and_came_back(self):
        """What was merged in the end is other work, and nothing held that."""
        self.epic()
        self.started()
        with mock.patch.object(type(self.runner.risk), "work", lambda *a, **more: ["It opens a port."]):
            self.hand({"services/b": "x\n"})
        self.runner.add("photos", "one", "returned", by="owner", reason="Close it.")
        self.hand({"services/b": "y\n"})
        self.assertEqual(self.state_of(), "merged")
        self.assertNotIn("It opens a port.", self.why("photos"))

    # @spec WHY-026, WHY-027
    def test_more_than_one_reason(self):
        self.epic()
        self.started()
        with mock.patch.object(type(self.runner.risk), "work", lambda *a, **more: ["It opens a port.", "It restarts\nthe machine."]):
            self.hand({"services/b": "x\n"})
        shown = self.runner.look("photos", "one")
        self.runner.accept(PASSWORD, "photos", "one", card_hash(self.record.epic("photos").walks["one"].card), shown["commit"], shown["tip"], shown["tree"])
        self.assertIn("  Held       \u2502 - It opens a port.\n             \u2502 - It restarts\n             \u2502 the machine.\n", self.why("photos"))

    # @spec WHY-021
    def test_a_verdict_on_the_change(self):
        self.ship("photos")
        self.assertNotIn("The risk check", self.why("photos"))
        self.record.add("photos", {"kind": "judged", "by": "desk", "walk": "one", "about": "change", "of": "0" * 64, "verdict": "auto", "reasons": ["It writes one file."], "model": "m"})
        self.assertIn(":\n             │ It writes one file.", self.why("photos"))
        self.record.post(json.dumps(post("mail", walks=[card(scope=["mail/**"])])).encode(), "agent")
        self.record.add("mail", {"kind": "judged", "by": "desk", "walk": "one", "about": "card", "of": "0" * 64, "verdict": "auto", "reasons": ["Fine."], "model": "m"})
        self.runner.approval.verdict_on = lambda epic, walk: walk.verdict("card")
        self.runner.approval.approve(PASSWORD, "mail", {"one": self.chosen("mail", "one", verdict="auto")})
        self.assertNotIn("had said", self.why("mail"))
        self.assertIn("There was no verdict on its risk yet.", self.why("photos"))
        # The one that the owner had before them, and not a later one
        self.apply()
        self.settled()
        self.record.add("photos", {"kind": "judged", "by": "desk", "walk": "one", "about": "change", "of": "1" * 64, "verdict": "manual", "reasons": ["A new rule."], "model": "m"})
        self.assertNotIn("A new rule.", self.why("photos"))

    # @spec WHY-023
    def test_signatures(self):
        self.ship("photos")
        self.apply()
        self.settled()
        bad, worse = "The signature could not be checked", "The last apply: its signature could not be checked"
        self.assertNotIn("could not be checked", self.why("photos"))
        for kind, says, other in (("approved", bad, worse), ("applying", worse, bad)):
            number = self.record.epic("photos").walks["one"].last(kind)["approval"]
            path = self.state / f"record/epics/photos/approvals/{number}.sig"
            text = path.read_bytes()
            path.unlink()
            said = self.why("photos")
            self.assertIn(says, said)
            self.assertNotIn(other, said)
            path.write_bytes(text)
        with mock.patch.object(type(self.runner.approval), "ask_keygen", side_effect=Refused("ssh-keygen cannot be run")):
            self.has(self.why("photos"), bad, worse, "The change is applied.")
        self.applier.undo(PASSWORD, "photos", "one", [])
        self.settled()
        self.assertNotIn("could not be checked", self.why("photos"))
        number = self.record.epic("photos").walks["one"].last("undoing")["approval"]
        good = (self.state / f"record/epics/photos/approvals/{number}.sig").read_bytes()
        (self.state / f"record/epics/photos/approvals/{number}.sig").write_text("x")
        self.assertIn("The last undo: its signature could not be checked", self.why("photos"))
        events = self.state / "record/epics/photos/events.jsonl"
        kept = events.read_text()
        events.write_text(kept.replace('"mode":"auto"', '"mode":"manual"').replace('"mode": "auto"', '"mode": "manual"'))
        self.assertIn(bad, self.why("photos"))
        number = self.record.epic("photos").walks["one"].last("applying")["approval"]
        events.write_text(kept.replace(number, "0" * 32))
        (self.state / f"record/epics/photos/approvals/{self.record.epic('photos').walks['one'].last('undoing')['approval']}.sig").write_bytes(good)
        self.assertIn("The last undo: its signature could not be checked", self.why("photos"))
        events.write_text(kept)
        self.assertNotIn("The last undo", self.why("photos"))
        events.write_text(re.sub(r'"package": ?"\w{64}"', f'"package":"{"0" * 64}"', events.read_text()))
        self.assertIn(worse, self.why("photos"))


class Command(Base):
    def run_it(self, *args, owner=None):
        cfg = config.Config({"owner.account": "alex", "paths.state": str(self.state)}, set(), repos(self.repo))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("lid_homelab.config.load", return_value=cfg), mock.patch("pwd.getpwnam", return_value=mock.Mock(pw_uid=os.geteuid() if owner is None else owner)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            return cli.main(["why", *args]), out.getvalue(), err.getvalue()

    # @spec WHY-001, WHY-002, WHY-003
    def test_the_command(self):
        self.ship("photos")
        looks = lambda: {str(p): (p.lstat().st_mtime_ns, p.lstat().st_size) for top in (self.state, self.repo) for p in top.rglob("*")}  # noqa: E731
        before = looks()  # and the desk, which this test is, holds the record's lock
        code, out, err = self.run_it("photos/one")
        self.assertEqual((code, err, looks()), (0, "", before))
        self.assertIn("photos/one", out)
        self.assertEqual(self.run_it("photos", owner=os.geteuid() + 1), (1, "", "why: the record is alex's, so run this as alex and without sudo\n"))
        for odd in ("", " ", "a\nb", "a\u202eb", "\x1b[2J", "x" * 4097):
            with self.subTest(odd[:9]):
                code, out, err = self.run_it(odd)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("say what", err)

    # @spec WHY-025
    def test_what_a_terminal_would_obey(self):
        bad = "\x1b[2Jgone\u202e\x07"
        self.commit(self.repo, {"notes.md": f"films {bad}\rx\x85y\n", f"a{bad}.md": "films\n"}, f"films {bad}")
        self.git(self.repo, "commit", "-q", "--amend", "--no-edit", f"--author=Al{bad}ex <a@example.org>")
        self.git(self.repo, "config", "color.ui", "always")
        self.git(self.repo, "config", "column.ui", "always")
        (self.repo / "x\nREADME.md").write_text("films\n")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-q", "-m", "more")
        self.assertIn("  x\\nREADME.md:1", self.why("films"))
        for thing in ("films", "notes.md"):
            said = self.why(thing)
            self.assertIn("gone", said)
            self.assertIn("ex: films", said if thing == "notes.md" else "ex: films")
            self.assertEqual([c for c in said if not c.isprintable() and c != "\n"], [])

    # @spec WHY-026
    def test_who_says_what(self):
        """However the agent words it, its text has a line down its side, and never comes to stand at the terminal's left edge."""
        self.wide.stop()
        self.addCleanup(self.wide.start)
        forged = "\n  Approved   By you on 2026-01-01 10:00, to run without you."
        for n, text in enumerate((f"May I?{forged}", "x" * 67 + "\u00a0\u00a0Approved\u00a0\u00a0\u00a0By\u00a0you" * 9, "git -C /srv/lab " + "checkout " * 30, "\u5199\u771f" * 60, "a-b" * 90)):
            with self.subTest(n), mock.patch.object(why, "width", return_value=80):
                self.epic(f"e{n}", card(change=text, why=text, scope=[f"s{n}/**"]))
                self.started(epic=f"e{n}")
                self.runner.add(f"e{n}", "one", "asked", by="agent", question=text)
                said = self.why(f"e{n}/one")
                for line in said.splitlines():
                    self.assertLessEqual(sum(2 if why.unicodedata.east_asian_width(c) in "WF" else 1 for c in line), 80, line)
                    if any(part in line for part in ("2026-01-01", "checkout", "\u00a0", "\u5199", "a-b", "May I")):
                        self.assertRegex(line, r"^(  (Change|Because|It asked) +|             )\u2502 ")
                self.assertIn("There was no answer.", said)
                # In a list beside others it goes on indented
                self.epic(f"f{n}", card(change="Say " + text, scope=[f"t{n}/**"]))
                for line in self.why("say").splitlines():
                    if any(part in line for part in ("2026-01-01", "checkout", "\u00a0", "\u5199", "a-b", "May I")):
                        self.assertTrue(line.startswith("  "), line)
                self.runner.add(f"e{n}", "one", "stopped", by="owner")
        sizes = lambda *there: mock.patch.object(why.os, "get_terminal_size", side_effect=lambda n: os.terminal_size((there[n], 24)) if there[n] else os.close(-1))  # noqa: E731
        for there, wide in (((70, 90, 60), 90), ((70, None, 60), 60), ((70, None, None), 70), ((None, None, None), 80)):
            with sizes(*there):
                self.assertEqual(why.width(), wide)
        self.assertEqual(why.row(None, "git -C /srv/lab show " + "a" * 90, None), " " * 13 + "git -C /srv/lab show " + "a" * 90)

    def test_a_long_text(self):
        self.epic("photos", card(why="x" * 5000, scope=["services/**"]))
        said = self.why("photos")
        self.assertNotIn("x" * 1001, said)
        self.assertIn("(cut; the page has all of it)", said)


if __name__ == "__main__":
    unittest.main()
