"""The page's server, over its real socket."""
import contextlib
import datetime
import getpass
import http.client
import io
import json
import os
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import approval, desk, page
from lid_homelab.record import card_hash
from tests import test_runner
from tests.test_record import MODELS, card, old_card, old_post, post, question, repos

HOST = "localhost:8765"
JSON = {"Host": HOST, "Origin": f"http://{HOST}", "Content-Type": "application/json"}
PASSWORD = test_runner.PASSWORD


class Base(test_runner.Base):
    owner = os.getuid()

    def begin(self):
        self.desk = desk.Desk(self.state, repos(self.repo), os.getuid(), 2 ** 31 - 7)
        self.record, self.runner = self.desk.record, self.desk.runner
        self.desk.listen(self.top / "desk.sock")
        self.path = self.top / "page.sock"
        page.serve(self.desk, self.path, self.owner, 8765, "Alex")

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: self.desk.end())

    def ask(self, method, path, body=None, headers=None):
        """(status, headers, body) of one request."""
        conn = http.client.HTTPConnection("x", timeout=10)
        conn.sock = socket.socket(socket.AF_UNIX)
        conn.sock.settimeout(10)
        conn.sock.connect(str(self.path))
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in (headers if headers is not None else JSON if method == "POST" else {"Host": HOST}).items():
                conn.putheader(k, v)
            data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
            if data is not None:
                conn.putheader("Content-Length", str(len(data)))
            with contextlib.suppress(BrokenPipeError):  # a refusal may come before all is sent
                conn.endheaders(data)
            r = conn.getresponse()
            return r.status, r.headers, r.read()
        finally:
            conn.close()

    def get(self, path):
        status, _, body = self.ask("GET", path)
        return status, json.loads(body)

    def do(self, action, **body):
        status, _, got = self.ask("POST", f"/api/{action}", body)
        return status, json.loads(got)

    def view(self):
        return self.get("/api/record")[1]["ok"]["view"]

    def about(self, walk="one", epic="photos"):
        return {"epic": epic, "walk": walk, "seen": len(self.record.epic(epic).walks[walk].events)}

    def run_walk(self, *kinds):
        """Post, approve and start the walk, then these events."""
        self.epic()
        self.started()
        for kind, more in kinds:
            self.runner.add("photos", "one", kind, **more)


class Guards(Base):
    # @spec WORK-PAGE-002, WORK-PAGE-003
    def test_other_web_pages(self):
        self.epic()
        for host in ("evil.example:8765", "localhost", "localhost:80", "127.0.0.1", "LOCALHOST:8765.evil.example", ""):
            for method, path in (("GET", "/"), ("GET", "/api/record"), ("POST", "/api/trash")):
                with self.subTest(host=host, path=path):
                    self.assertEqual(self.ask(method, path, {"epic": "photos"}, {**JSON, "Host": host})[0], 403)
        self.assertEqual(self.ask("GET", "/", headers={})[0], 403)
        for change in ({"Origin": "http://evil.example"}, {"Origin": "null"}, {"Origin": "https://localhost:8765"}, {"Origin": "http://127.0.0.1:8765"},
                       {"Origin": None}, {"Content-Type": "text/plain"}, {"Content-Type": "application/x-www-form-urlencoded"}, {"Content-Type": None}):
            headers = {k: v for k, v in {**JSON, **change}.items() if v is not None}
            with self.subTest(change):
                self.assertEqual(self.ask("POST", "/api/trash", {"epic": "photos"}, headers)[0], 403)
        self.assertEqual(self.record.epic("photos").state, "working")
        for host in (HOST, "127.0.0.1:8765"):
            self.assertEqual(self.ask("POST", "/api/note", {"epic": "photos", "walk": None, "text": "x"}, {**JSON, "Host": host, "Origin": f"http://{host}"})[0], 200)

    # @spec WORK-PAGE-004
    def test_headers(self):
        for method, path in (("GET", "/"), ("GET", "/api/record"), ("GET", "/none"), ("POST", "/api/none")):
            headers = self.ask(method, path, {} if method == "POST" else None)[1]
            policy = headers["Content-Security-Policy"]
            for part in ("default-src 'none'", "script-src 'self';", "frame-ancestors 'none'", "form-action 'none'", "base-uri 'none'"):
                self.assertIn(part, policy)
            self.assertNotIn("unsafe", policy)
            self.assertIn("font-src 'self';", policy)
            self.assertEqual((headers["Cache-Control"], headers["X-Content-Type-Options"]), ("no-store", "nosniff"))
            self.assertIsNone(headers["Access-Control-Allow-Origin"])
            self.assertEqual(headers["Cross-Origin-Opener-Policy"], "same-origin")

    # @spec WORK-PAGE-047
    def test_nothing_is_loaded_from_elsewhere(self):
        for path in page.FILES:
            status, headers, body = self.ask("GET", path)
            if path.endswith(".woff2"):
                self.assertEqual((status, headers["Content-Type"], body[:4]), (200, "font/woff2", b"wOF2"))
            else:
                self.assertNotRegex(body.decode().replace("http://www.w3.org/2000/svg", ""), r'https?://|url\((?!"/[a-z])|@import')
        style = self.ask("GET", "/style.css")[2].decode()
        named = set(re.findall(r'url\("([^"]+)"\)', style))
        self.assertEqual(named, {p for p in page.FILES if p.endswith(".woff2")})
        self.assertEqual(len(named), 3)

    # @spec WORK-PAGE-005
    def test_paths(self):
        for path in ("/etc/passwd", "/../page.py", "/%2e%2e/page.py", "//etc/passwd", "/page_files/index.html", "/app.js/..", "/api", "/api/"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        for path in ("/api/", "/approve", "/api/owner", "/api/end", "/api/approve/x"):
            self.assertEqual(self.ask("POST", path, {})[0], 404, path)
        for path in page.FILES:
            self.assertEqual(self.ask("GET", path)[0], 200, path)

    # @spec WORK-PAGE-006
    def test_bodies(self):
        self.epic()
        for body in (b"", b"x", b"[]", b"\xff", b"[" * 100000, {}, {"epic": 1}, {"epic": "photos", "more": 1}):
            self.assertEqual(self.ask("POST", "/api/trash", body)[0], 400, body)
        self.assertEqual(self.do("answer", epic="photos", walk="one", seen=True, text="x")[0], 400)
        self.assertEqual(self.do("stop", epic="photos", walk="one", seen=1)[0], 400)
        for size in (str(page.MAX_BODY + 1), "-1", "x", "1" * 30):
            self.assertEqual(self.ask("POST", "/api/trash", None, {**JSON, "Content-Length": size})[0], 413, size)
        with mock.patch.object(page.Handler, "timeout", 0.3), socket.socket(socket.AF_UNIX) as s:
            s.settimeout(5)
            s.connect(str(self.path))
            s.sendall("".join(["POST /api/trash HTTP/1.1\r\n", *(f"{k}: {v}\r\n" for k, v in JSON.items()), "Content-Length: 20\r\n\r\n{"]).encode())
            self.assertEqual(s.recv(100), b"")
        self.assertEqual(self.record.epic("photos").over, None)
        self.assertEqual(self.ask("GET", "/")[0], 200)

    def test_a_fault_of_its_own(self):
        with mock.patch.object(page, "view", side_effect=RuntimeError("secret detail")), mock.patch("traceback.print_exc"):
            status, got = self.get("/api/record")
        self.assertEqual(status, 500)
        self.assertNotIn("secret", str(got))


    def serve_at(self, name):
        self.desk.page.shutdown()
        self.desk.page.server_close()
        self.path = self.top / name
        page.serve(self.desk, self.path, self.owner, 8765, "Alex")

    def labelled(self, label, put=None, on=True):
        """What setxattr was asked, and what the log says, when the page is served on a machine whose sockets have this label."""
        def read(path, name):
            self.assertEqual((path, name, path.is_socket()), (self.path, "security.selinux", True))
            if isinstance(label, Exception):
                raise label
            return label
        there = self.top / "enforce"
        there.touch()
        with mock.patch.object(page, "SELINUX", str(there if on else self.top / "none")), mock.patch("os.getxattr", read), \
                mock.patch("os.setxattr", side_effect=put) as asked, mock.patch("sys.stderr", io.StringIO()) as log:
            self.serve_at("other.sock")
        self.assertEqual(self.ask("GET", "/")[0], 200)
        return [call.args for call in asked.call_args_list], log.getvalue()

    # @spec WORK-PAGE-055
    def test_its_label_where_selinux_is_on(self):
        """sshd may connect to a socket of an account's own program, and tells these by the label."""
        for label, new in ((b"system_u:object_r:var_run_t:s0\0", b"system_u:object_r:user_tmp_t:s0\0"),
                           (b"unconfined_u:object_r:var_run_t:s0:c1,c2", b"unconfined_u:object_r:user_tmp_t:s0:c1,c2")):
            self.assertEqual(self.labelled(label), ([(self.path, "security.selinux", new)], ""))
        self.assertEqual(self.labelled(b"a:b:c:s0", on=False), ([], ""))

    # @spec WORK-PAGE-055
    def test_a_label_that_cannot_be_set(self):
        for label, put in ((b"a:b:c:s0", PermissionError(13, "no")), (OSError(61, "no data"), None), (b"a:b:c", None), (b"\xff:b:c:s0", None)):
            self.assertIn("SELinux may keep ssh from the page", self.labelled(label, put)[1])


class Stranger(Base):
    owner = os.getuid() + 1

    # @spec WORK-PAGE-001
    def test_another_account(self):
        for method, path in (("GET", "/"), ("GET", "/api/record"), ("POST", "/api/trash")):
            with self.assertRaises((http.client.HTTPException, OSError)):
                self.ask(method, path, {} if method == "POST" else None)


class Showing(Base):
    # @spec WORK-PAGE-010
    def test_the_record_and_its_mark(self):
        self.epic()
        first = self.get("/api/record")[1]["ok"]
        self.assertEqual((first["view"]["owner"], first["view"]["password_set"]), ("Alex", True))
        walk = first["view"]["epics"][0]["walks"][0]
        self.assertEqual((walk["sha256"], walk["state"], walk["commit"]), (card_hash(walk["card"]), "approved", None))
        with mock.patch.object(page, "WAIT", 0.2):
            self.assertEqual(self.get(f"/api/record?mark={first['mark']}"), (200, {"ok": None}))
        got = []
        t = threading.Thread(target=lambda: got.append((self.get(f"/api/record?mark={first['mark']}")[1]["ok"], time.monotonic())))
        t.start()
        time.sleep(0.2)
        self.assertEqual(got, [])
        now = time.monotonic()
        self.do("note", epic="photos", walk=None, text="Later.")
        t.join(5)
        self.assertLess(got[0][1] - now, 1)
        self.assertNotEqual(got[0][0]["mark"], first["mark"])

    # @spec WORK-PAGE-033
    def test_a_desk_that_ends(self):
        mark, got = self.get("/api/record")[1]["ok"]["mark"], []
        t = threading.Thread(target=lambda: got.append(self.ask("GET", f"/api/record?mark={mark}")))
        t.start()
        time.sleep(0.2)
        self.desk.end()
        t.join(5)
        self.assertEqual((got[0][0], got[0][1]["Connection"]), (409, "close"))
        self.begin()

    # @spec WORK-PAGE-030
    def test_what_waits(self):
        def waits():
            return [(e["name"], w["walk"], w["label"], w["text"]) for e in self.view()["epics"] for w in e["waiting"]]
        self.record.post(json.dumps(post("photos", walks=[card(scope=["services/**"])])).encode(), "agent")
        self.assertEqual(waits(), [("photos", "one", "approve", "")])
        self.approve("photos", one="auto")
        self.assertEqual(waits(), [])
        self.started()
        self.assertEqual(waits(), [])
        self.runner.quiet = {("photos", "one")}
        self.assertEqual(waits()[0][2], "quiet")
        self.runner.quiet = set()
        for kind, more, want in (("asked", {"question": "Which?"}, [("photos", "one", "question", "Which?")]), ("answered", {"answer": "x"}, []),
                                 ("handed-in", {"commit": self.base}, []), ("held", {"reasons": ["a", "b"]}, [("photos", "one", "look", "a\nb")]),
                                 ("merged", {"commit": self.base}, [("photos", None, "close", "Every walk is merged.")])):
            self.runner.add("photos", "one", kind, **more)
            self.runner.add("photos", "one", "noted", text="x")
            self.assertEqual(waits(), want, kind)
        self.do("close", epic="photos")
        self.assertEqual(waits(), [])
        # @spec WORK-PAGE-048
        self.epic("films", card("one"), one="manual")
        self.started("one", "films")
        self.assertEqual([w[:3] for w in waits()], [("films", "one", "drive")])
        self.runner.add("films", "one", "stopped")
        self.assertEqual([w[:3] for w in waits()], [("films", "one", "stopped")])
        self.do("trash", epic="films")
        self.epic("mail", card("two", merge_into="gone"))
        self.assertEqual(waits()[0][:3], ("mail", "two", "cannot start"))
        # @spec WORK-PAGE-070, WORK-RECORD-057
        self.do("send-back", epic="mail", of=1, text="Later.")
        self.record.post(json.dumps(post("drafts")).encode(), "agent")
        self.do("send-back", epic="drafts", of=1, text="Twice a day.")
        self.assertEqual([w for w in waits() if w[0] == "drafts"], [])
        self.assertEqual([(e["state"], e["sent_back"], e["back"]) for e in self.view()["epics"] if e["name"] == "drafts"], [("working", "Twice a day.", ["one"])])
        (self.state / "record/epics/photos/post.json").write_text("{")
        self.assertIn(("photos", None, "damaged"), [w[:3] for w in waits()])

    # @spec WORK-PAGE-011, WORK-PAGE-012, WORK-PAGE-013
    def test_changes(self):
        self.epic("photos", card(scope=["services/**"]), one="manual")
        self.started()
        self.assertEqual(self.get("/api/changes?epic=photos&walk=one")[0], 409)
        for kind in ("diff.evil.command", "diff.evil.textconv", "diff.external"):
            self.git(self.repo, "config", kind, f"touch {self.top}/ran; cat")
        self.commit(self.repo, {".gitattributes": "* diff=evil\n", "README": "newer\n"})
        self.hand({"services/b": "a\u202eb\rc\r\nd\x1b[2J\u200b\n<b>é</b>\n"})
        status, got = self.get("/api/changes?epic=photos&walk=one")
        self.assertEqual((status, got["ok"]["cut"], got["ok"]["commit"]), (200, False, approval.handed_in(self.record.epic("photos").walks["one"])))
        text = got["ok"]["text"]
        self.assertIn("+a⟨U+202E⟩b⟨U+000D⟩c\r\n+d⟨U+001B⟩[2J⟨U+200B⟩\n+<b>é</b>\n", text)
        self.assertEqual(got["ok"]["files"], ["services/b"])
        self.assertIn(f"diff {got['ok']['tip']} {got['ok']['tree']}", got["ok"]["command"])
        for hidden, seen in (("echo ok" + " " * 3000 + "; evil", "echo ok⟨3000 blanks⟩; evil"), ("a\u00a0b\u2003c", "a⟨U+00A0⟩b⟨U+2003⟩c"),
                             ("a" + "\u0301" * 9, "a" + "\u0301" * 4 + "⟨5 more marks⟩"), ("x\u0e01" + "\u0e49" * 60 + "y", "x\u0e01" + "\u0e49" * 4 + "⟨56 more marks⟩y"), ("\tx  y", "\tx  y"), ("0\ufe0e\ufe0f \u2764\ufe0f", "0⟨U+FE0E⟩⟨U+FE0F⟩ \u2764\ufe0f"), ("\ufe0fa", "⟨U+FE0F⟩a")):
            self.assertEqual(page.visible(hidden), seen)
        self.assertNotIn("README", text)  # that one is the owner's
        self.accept()
        self.assertEqual(self.get("/api/changes?epic=photos&walk=one")[1]["ok"]["text"], text)
        text, cut, _ = self.runner.lab.diff("main^1", "main", limit=100)
        self.assertTrue(cut and text.endswith("\n") and len(text) <= 100)
        for query in ("", "?epic=photos", "?epic=../x&walk=one", "?epic=photos&walk=none"):
            self.assertEqual(self.get("/api/changes" + query)[0], 409, query)


class Drafts(Base):
    def draft(self, *walks, **more):
        self.record.post(json.dumps({**post("photos", walks=list(walks)), **more}).encode(), "agent")

    def seen(self):
        return self.view()["epics"][0]

    # @spec WORK-PAGE-060, WORK-PAGE-061, WORK-PAGE-067
    def test_a_revision_by_the_owner(self):
        asks = question("How often?", "Daily", "Weekly")
        self.draft(card(questions=[asks]), card("two"))
        epic = self.seen()
        self.assertEqual((epic["revision"], epic["settled"], epic["seen"], [w["seen"] for w in epic["walks"]], [w["fresh"] for w in epic["walks"]]), (1, False, None, [None, None], [False, False]))

        def made(epic, **changes):
            return {**{key: epic[key] for key in ("name", "request", "done", "lands")}, "walks": [w["posted"] or {**w["card"], **changes.get(w["name"], {})} for w in epic["walks"]]}
        answered = made(epic, one={"questions": [{**asks, "answer": "Daily"}]})
        self.assertEqual(self.do("revise", post=answered, of=1)[0], 200)
        # An agent's revision comes in between, and the page is told what the owner has not seen
        epic = self.seen()
        self.desk.revise("agent", json.dumps({**made(epic, one={"scope": ["services/**"]}), "walks": [*made(epic, one={"scope": ["services/**"]})["walks"][:1], card("three")], "done": "It is done."}), 2)
        status, got = self.do("revise", post=answered, of=2)
        self.assertEqual((status, "revision 3" in got["refused"][0]), (409, True))
        epic = self.seen()
        self.assertEqual((epic["seen"]["done"], epic["seen"]["walks"]), (post()["done"], ["one", "two"]))
        self.assertEqual([(w["name"], w["fresh"], w["seen"] and w["seen"]["scope"], w["card"]["questions"]) for w in epic["walks"]],
                         [("one", False, card()["scope"], [{**asks, "answer": "Daily"}]), ("three", True, None, [])])
        # @spec WORK-PAGE-074
        self.assertIn("revision 3", self.do("send-back", epic="photos", of=2, text="No.")[1]["refused"][0])
        self.assertEqual(self.do("send-back", epic="photos", of=3, text="No.")[0], 200)
        epic = self.seen()
        self.assertEqual((epic["seen"], [(w["fresh"], w["seen"]) for w in epic["walks"]]), (None, [(False, None), (False, None)]))

    def test_a_card_of_the_first_release(self):
        """It goes back as it was, or it would be another card."""
        self.draft(card())
        path = self.state / "record/epics/photos/post.json"
        path.write_text(json.dumps(old_post("photos")))
        walk, = self.seen()["walks"]
        self.assertEqual((walk["posted"], walk["card"], walk["sha256"]), (old_card(), card(), card_hash(old_card())))

    # @spec WORK-PAGE-063
    def test_what_is_proposed(self):
        self.desk.models = {**MODELS, "offered": ["opus"]}
        self.desk.repos["lab"]["precise"] = ["films/**"]
        self.draft(card(scope=["services/a"]), card("two", scope=["films/a"]), card("three", scope=["docs/x.md"]), card("four", scope=["etc/ssh/sshd_config"]))
        self.assertEqual([w["review"] for w in self.seen()["walks"]], [{"kind": "standard", "path": None}, {"kind": "precise", "path": "films/a"}, {"kind": "light", "path": None},
                                                                       {"kind": "security", "path": "etc/ssh/sshd_config"}])
        self.assertEqual((self.view()["models"], self.view()["repos"]), ({**MODELS, "offered": ["opus"]}, ["lab"]))

    # @spec WORK-PAGE-020, WORK-PAGE-021, WORK-PAGE-068
    def test_an_addendum(self):
        self.epic("photos", card(scope=["services/**"]))
        self.started()
        self.assertFalse(self.seen()["walks"][0]["amendable"])
        ask = {"why": "It needs the network.", "changes": {"scope": ["services/**", "etc/ssh/**"]}}
        self.runner.add("photos", "one", "proposed", by="agent", **ask)
        epic = self.seen()
        walk, old = epic["walks"][0], self.about()
        self.assertEqual((epic["waiting"], walk["review"]["kind"], walk["proposal"]["card"]["scope"], walk["card"]["scope"]),
                         ([{"walk": "one", "label": "addendum", "text": "It needs the network."}], "security", ask["changes"]["scope"], ["services/**"]))
        self.do("note", epic="photos", walk="one", text="x")
        self.assertEqual(self.do("decline", **old, text="No.")[0], 409)
        self.assertEqual(self.do("decline", **self.about(), text="No.")[0], 200)
        self.assertEqual((self.state_of(), self.last()["reason"], self.last()["by"]), ("running", "No.", "owner"))
        self.runner.add("photos", "one", "failed", reason="It cannot be done.")
        self.assertTrue(self.seen()["walks"][0]["amendable"])
        self.assertEqual(self.do("propose", epic="photos", walk="one", why="Then with it.", changes={"merge_into": "x"})[0], 409)
        self.assertEqual(self.do("propose", epic="photos", walk="one", **{**ask, "why": "Then with it."})[0], 200)
        epic = self.seen()
        walk = epic["walks"][0]
        choice = {"card": walk["proposal"]["sha256"], "from": walk["sha256"], "asked": epic["asked"], "lands": epic["lands"], **{key: walk["agreed"][key] for key in ("mode", "preflight", "tool", "models", "way")},
                  "review": "security", "verdict": (walk["risk"]["card"] or {"verdict": "none"})["verdict"]}
        self.assertTrue(self.do("sign", epic="photos", walk="one", choice=choice, password="not the password")[1]["wrong_password"])
        self.assertEqual(self.do("sign", epic="photos", walk="one", choice={**choice, "card": walk["sha256"]}, password=PASSWORD)[0], 409)
        self.assertEqual(self.state_of(), "amending")
        self.assertEqual(self.do("sign", epic="photos", walk="one", choice=choice, password=PASSWORD)[0], 200)
        self.assertEqual((self.state_of(), self.seen()["walks"][0]["amendable"]), ("running", False))

    # @spec WORK-PAGE-069, WORK-PAGE-073
    def test_work_that_does_not_land(self):
        self.epic("photos", card("one"), card("two", scope=["services/two"]), lands="together")
        for kind, more in (("started", {"session": "s", "base": self.base}), ("handed-in", {"commit": self.base}), ("gathered", {"commit": self.base})):
            self.runner.add("photos", "one", kind, **more)
        self.assertEqual((self.seen()["waiting"], [w["gathered"] for w in self.seen()["walks"]]), ([], [True, False]))
        with mock.patch.object(page, "LANDS_WITHIN", datetime.timedelta(seconds=-1)):
            got, = self.seen()["waiting"]
            self.assertEqual((got["walk"], got["label"], got["text"].endswith("It waits for: two.")), (None, "not landed", True))
            self.do("trash", epic="photos")
            self.assertEqual(self.seen()["waiting"], [])


class Acting(Base):
    def kinds(self):
        return [(e["kind"], e["by"]) for e in self.record.epic("photos").events][1:]

    # @spec WORK-PAGE-020, WORK-PAGE-022
    def test_approve(self):
        self.record.post(json.dumps(post("photos", walks=[card(scope=["services/**"])])).encode(), "agent")
        seen = self.view()["epics"][0]  # what the page itself has to go by
        walks = {"one": {"card": seen["walks"][0]["sha256"], "asked": seen["asked"], "lands": seen["lands"], "mode": "auto", "verdict": "none", "preflight": "none",
                         "review": seen["walks"][0]["review"]["kind"], "tool": "claude-code", "models": MODELS, "way": "merge"}}
        status, got = self.do("approve", epic="photos", walks=walks, of=1, password="not the password")
        self.assertEqual((status, got["wrong_password"], self.kinds()), (409, True, []))
        status, got = self.do("approve", epic="photos", walks={"one": {**walks["one"], "card": "0" * 64}}, of=1, password=PASSWORD)
        self.assertEqual((status, "wrong_password" in got, self.kinds()), (409, False, []))
        with self.desk.changed:
            self.assertEqual(self.runner.jobs({}), [])
        status, got = self.do("approve", epic="photos", walks=walks, of=2, password=PASSWORD)
        self.assertEqual((status, "revision 1" in got["refused"][0], self.kinds()), (409, True, []))
        self.assertEqual(self.do("approve", epic="photos", walks=walks, of=1, password=PASSWORD)[0], 200)
        self.assertEqual(self.kinds(), [("approved", "owner")])
        with self.desk.changed:
            self.assertEqual([j["do"] for j in self.runner.jobs({})], ["start"])

    # @spec WORK-PAGE-020, WORK-PAGE-021
    def test_answer_return_and_stop(self):
        self.run_walk(("asked", {"question": "Which?"}))
        old = self.about()
        self.do("note", epic="photos", walk="one", text="x")
        self.assertEqual(self.do("answer", **old, text="x")[0], 409)
        self.assertEqual(self.state_of(), "waiting")
        self.assertEqual(self.do("answer", **self.about(), text="hidden \u200b")[0], 409)
        self.assertEqual(self.do("answer", **self.about(), text="The second.")[0], 200)
        self.assertEqual((self.last()["answer"], self.last()["by"]), ("The second.", "owner"))
        self.hand({"services/.envrc": "x\n"})
        self.assertEqual(self.do("return", **self.about(), text="Leave it out.")[0], 200)
        self.assertEqual(self.state_of(), "running")
        self.assertEqual(self.do("stop", epic="photos", walk="one")[0], 200)
        self.assertEqual(self.state_of(), "stopped")
        for action, state in (("trash", "trashed"), ("restore", "needs-owner"), ("close", "closed")):
            self.assertEqual(self.do(action, epic="photos")[0], 200)
            self.assertEqual(self.record.epic("photos").state, state)

    # @spec WORK-PAGE-020
    def test_accept(self):
        self.run_walk()
        self.hand({"services/.envrc": "x\n"})
        walk = self.view()["epics"][0]["walks"][0]
        shown = self.get("/api/changes?epic=photos&walk=one")[1]["ok"]
        about = {"epic": "photos", "walk": "one", "card": walk["sha256"], "password": PASSWORD, "commit": walk["commit"], "tip": shown["tip"], "tree": shown["tree"]}
        for wrong in ({"commit": "0" * 40}, {"tree": "0" * 40}, {"tip": "0" * 40}, {"card": "0" * 64}):
            self.assertEqual(self.do("accept", **{**about, **wrong})[0], 409, wrong)
        self.assertEqual(self.do("accept", **about)[0], 200)
        self.assertEqual(self.state_of(), "merged")

    # @spec WORK-PAGE-020, WORK-PAGE-023
    def test_passwords(self):
        shutil.rmtree(self.state / "key")
        self.assertFalse(self.view()["password_set"])
        with mock.patch.object(approval, "ROUNDS", 1), mock.patch("sys.stderr") as log:
            self.assertEqual(self.do("set-password", new="short")[0], 409)
            self.assertEqual(self.do("set-password", new="the first one")[0], 200)
            self.assertEqual(self.do("set-password", new="the second one")[0], 409)
            self.assertTrue(self.do("change-password", old="wrong password", new="the second one")[1]["wrong_password"])
            self.assertEqual(self.do("change-password", old="the first one", new="the second one")[0], 200)
        self.assertEqual(log.write.call_count, 0)
        self.assertTrue(self.view()["password_set"])

    # @spec WORK-PAGE-036, WORK-PAGE-085, WORK-PAGE-086
    def test_how_to_reach_it(self):
        text = page.how_to_reach({"page.port": 9999, "owner.account": "alex"})
        command = [line.strip() for line in text.splitlines() if line.strip().startswith("ssh ")]
        self.assertEqual(len(command), 1, text)
        self.assertEqual(command[0], f"ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:9999:/run/lid-homelab/page.sock alex@{socket.gethostname()}")
        self.assertNotIn(" -f", command[0])
        self.assertIn("http://127.0.0.1:9999/", text)
        self.assertNotIn("localhost", text)
        self.assertIn("not on this machine", text)
        # What to make of an error that the port is in use.
        lowered = " ".join(text.lower().split())
        self.assertIn("in use", lowered)
        self.assertRegex(lowered, r"something on (that|the) computer")
        earlier = [s for s in re.split(r"(?<=[.:;])\s", lowered) if "earlier run" in s]
        self.assertEqual(len(earlier), 1, lowered)
        self.assertRegex(earlier[0], r"page[^.;]*(there through it|already)|already[^.;]*page")
        self.assertNotRegex(earlier[0], r"\bnot\b|n't")
        self.assertRegex(earlier[0], r"opens the page")  # a run whose connection has died holds the port too
        self.assertRegex(lowered, r"end(ing)? that program")
        self.assertRegex(lowered, r"run(ning)? the command again|run it again")
        # No other port is advised.
        self.assertEqual(set(re.findall(r"\b\d{4,5}\b", text.replace(socket.gethostname(), ""))) - {"9999"}, set())
        self.assertNotRegex(lowered, r"another port|different port|other port")

    # @spec WORK-PAGE-085
    def test_the_command_ends_when_its_port_is_taken(self):
        sshd = next((p for p in ("/usr/sbin/sshd", shutil.which("sshd")) if p and os.access(p, os.X_OK)), None)
        if not sshd or not shutil.which("ssh") or not shutil.which("ssh-keygen"):
            self.skipTest("no sshd found")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        user, wrap = getpass.getuser(), ""
        inside, outside, _ = Path("/proc/self/uid_map").read_text().splitlines()[0].split()
        if os.geteuid() == 0 and (inside, outside) != ("0", "0"):
            # tests/run makes this root of a namespace, and sshd run as root wants folders of the real root's.
            who = pwd.getpwuid(int(outside))
            user, wrap = who.pw_name, f"unshare --user --map-user={who.pw_uid} --map-group={who.pw_gid} "
        text = page.how_to_reach({"page.port": port, "owner.account": user})
        words = shlex.split(next(line for line in text.splitlines() if line.strip().startswith("ssh ")))
        options = [words[i + 1] for i, w in enumerate(words) if w == "-o"]
        forward = next(words[i + 1] for i, w in enumerate(words) if w == "-L")
        near = forward.split(":/")[0]
        self.assertEqual(near, f"127.0.0.1:{port}")
        tmp = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, tmp, True)
        keygen = lambda *a: subprocess.run(["ssh-keygen", "-q", "-N", "", *a], check=True)
        keygen("-t", "ed25519", "-f", f"{tmp}/host")
        keygen("-t", "ed25519", "-f", f"{tmp}/client")
        shutil.copy(f"{tmp}/client.pub", f"{tmp}/authorized")
        Path(f"{tmp}/sshd_config").write_text(
            f"HostKey {tmp}/host\nAuthorizedKeysFile {tmp}/authorized\nUsePAM no\nStrictModes no\nPidFile none\n")
        far = f"{tmp}/far.sock"
        server = socket.socket(socket.AF_UNIX)
        server.bind(far)
        server.listen()
        self.addCleanup(server.close)
        command = ["ssh", "-N", "-F", "/dev/null", "-i", f"{tmp}/client", "-o", "IdentitiesOnly=yes",
                   "-o", f"UserKnownHostsFile={tmp}/known", "-o", "StrictHostKeyChecking=no", "-o", "BatchMode=yes",
                   "-o", f"ProxyCommand={wrap}{sshd} -i -f {tmp}/sshd_config",
                   *[a for o in options for a in ("-o", o)], "-L", f"{near}:{far}", f"{user}@localhost"]
        env = {**{k: v for k, v in os.environ.items() if k != "SSH_AUTH_SOCK"}, "HOME": tmp}

        def run():
            proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.addCleanup(stop, proc)
            return proc

        def stop(proc):
            if proc.poll() is None:
                proc.kill()
            proc.communicate()

        # The port is free: the command stays up and the port answers.
        proc = run()
        deadline = time.time() + 2
        connected = False
        while time.time() < deadline:
            if not connected:
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
                    connected = True
                except OSError:
                    pass
            time.sleep(0.1)
        self.assertIsNone(proc.poll(), "the command ended with its port free")
        self.assertTrue(connected, "nothing listens on the port")
        stop(proc)
        # Another program holds the port on 127.0.0.1 alone: the command ends with an error.
        with socket.socket() as other:
            other.bind(("127.0.0.1", port))
            other.listen()
            proc = run()
            try:
                code = proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.fail("the command went on with its port taken")
            self.assertNotEqual(code, 0)


del test_runner


if __name__ == "__main__":
    unittest.main()
