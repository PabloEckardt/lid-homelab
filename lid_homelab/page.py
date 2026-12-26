"""The owner's page: HTTP on a socket of the desk's, for the owner's account alone. ssh leads a browser to it.

Design: docs/intent/work/page/page-design.md
"""
import hashlib
import http.server
import json
import os
import re
import socket
import socketserver
import struct
import sys
import threading
import time
import traceback
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import wire
from .approval import WrongPassword, handed_in
from .merge import NotTaken, plain
from .record import BESIDE, MACHINE_BUSY, MACHINE_WAITS, MARKS, Refused, card_hash, marks, text_problem

SOCKET = "/run/lid-homelab/page.sock"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/view.js": ("view.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), **{f"/{name}.woff2": (f"{name}.woff2", "font/woff2") for name in ("inter", "jetbrains-mono", "space-grotesk")}}
MAX_BODY = 1024 * 1024
WAIT = 25
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; form-action 'none'; "
                               "frame-ancestors 'none'; base-uri 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Opener-Policy": "same-origin", "Cache-Control": "no-store",
}
WALK = {"epic": str, "walk": str}
# what the owner can do: {action: ({key: type}, what the desk then does)}
ACTIONS = {
    "set-password": ({"new": str}, lambda desk, a: desk.set_password(**a)),
    "change-password": ({"old": str, "new": str}, lambda desk, a: desk.change_password(**a)),
    "approve": ({"epic": str, "walks": dict, "password": str}, lambda desk, a: desk.approve(**a)),
    "accept": ({**WALK, "card": str, "commit": str, "tip": str, "tree": str, "password": str}, lambda desk, a: desk.accept(**a)),
    "apply": ({**WALK, "package": str, "password": str}, lambda desk, a: desk.apply(**a)),
    "undo": ({**WALK, "changed": list, "password": str}, lambda desk, a: desk.undo(**a)),
    "set-aside": ({**WALK, "seen": int}, lambda desk, a: desk.owner("set-aside", **a)),
    "answer": ({**WALK, "seen": int, "text": str}, lambda desk, a: desk.owner("answered", a["epic"], a["walk"], a["seen"], answer=a["text"])),
    "return": ({**WALK, "seen": int, "text": str}, lambda desk, a: desk.owner("returned", a["epic"], a["walk"], a["seen"], reason=a["text"])),
    "stop": ({**WALK, "seen": int}, lambda desk, a: desk.owner("stopped", **a)),
    "note": ({"epic": str, "walk": (str, type(None)), "text": str}, lambda desk, a: desk.note("owner", **a)),
    "close": ({"epic": str}, lambda desk, a: desk.owner("closed", **a)),
    "trash": ({"epic": str}, lambda desk, a: desk.owner("trashed", **a)),
    "restore": ({"epic": str}, lambda desk, a: desk.owner("restored", **a)),
}


# ---- What the page is told ----

# @spec WORK-PAGE-030
def waiting(epic, blocked, quiet):
    """[{walk, label, text}]: what waits for the owner in this epic."""
    if epic.damaged:
        return [{"walk": None, "label": "damaged", "text": epic.damaged}]
    if epic.over:
        return []
    found = []
    for walk in epic.walks.values():
        last = next((e for e in reversed(walk.events) if e["kind"] not in BESIDE), {})
        key = (epic.name, walk.name)
        label, text = {"posted": ("approve", ""), "waiting": ("question", last.get("question")), "held": ("look", "\n".join(last.get("reasons", []))),
                       "failed": ("failed", last.get("reason")), "stopped": ("stopped", "")}.get(walk.state, (None, None))
        if walk.state == "approved" and key in blocked:
            label, text = "cannot start", blocked[key]
        elif walk.state == "running" and key in quiet:
            label, text = "quiet", "Its session has not moved for a while. It may be waiting for an answer there."
        elif walk.state == "running" and next(e["mode"] for e in reversed(walk.events) if e["kind"] == "approved") == "manual":  # @spec WORK-PAGE-048
            label, text = "drive", "You guide this one. Open its session and work with the agent there."
        if walk.machine in MACHINE_WAITS:  # @spec APPLY-054
            label, text = walk.machine, last.get("reason", "")
        if label:
            found.append({"walk": walk.name, "label": label, "text": text})
    if all(w.state == "merged" and w.machine not in (*MACHINE_WAITS, *MACHINE_BUSY) for w in epic.walks.values()):
        found.append({"walk": None, "label": "close", "text": "Every walk is merged."})
    return found


def view(desk, name):
    """All that the page shows, but for changes."""
    runner = desk.runner
    kept = runner.offers()[1]
    epics = []
    for epic in desk.record.epics():
        walks = [{"name": w.name, "state": w.state, "card": w.card, "sha256": card_hash(w.card), "events": w.events, "commit": handed_in(w), "machine": w.machine,
                  "kept": kept.get((epic.name, w.name)), "quiet": w.state == "running" and (epic.name, w.name) in runner.quiet,
                  "risk": {"card": runner.risk.now(epic.name, w, "card"), "change": runner.risk.now(epic.name, w, "change"), "waits": runner.risk.problem(epic.name, w.name)}} for w in epic.walks.values()]
        epics.append({"name": epic.name, "state": epic.state, "over": epic.over, "damaged": epic.damaged, "walks": walks,
                      "request": epic.post and epic.post["request"], "done": epic.post and epic.post["done"], "events": epic.events,
                      "waiting": waiting(epic, runner.blocked, runner.quiet)})
    return {"owner": name, "start": desk.start, "password_set": desk.approval.has_key(), "epics": epics}


# @spec WORK-PAGE-010
def record(desk, name, mark):
    """The view and its mark, once the mark is another than the page has; or None after a while."""
    end = time.monotonic() + WAIT
    with desk.changed:
        while True:
            if desk.ending:
                raise Refused("the desk is ending")  # and the connection is closed, so the page notices
            now = view(desk, name)
            new = hashlib.sha256(json.dumps(now, sort_keys=True).encode()).hexdigest()
            if new != mark:
                return {"mark": new, "view": now}
            left = end - time.monotonic()
            if left <= 0:
                return None
            desk.changed.wait(left)


# @spec WORK-PAGE-012
def visible(text):
    """Text with a word in place of what cannot be seen: a character's number, or the length of a long gap."""
    def show(found):
        c = found[0]
        if len(c) > 1:
            return f"⟨{len(c)} blanks⟩"
        return f"⟨U+{ord(c):04X}⟩" if c == "\r" or unicodedata.category(c) == "Zs" or text_problem(f".{c}") else c
    text = re.sub(r"[ \t]{41,}|\r(?!\n)|[^\n\r\t -~]", show, text)
    # What chooses how an emoji looks shows nothing after anything else.
    text = re.sub("[\ufe0e\ufe0f]", lambda m: m[0] if m.start() and unicodedata.category(m.string[m.start() - 1]) == "So" else f"⟨U+{ord(m[0]):04X}⟩", text)
    if text.isascii():
        return text
    out, over = [], 0
    for c, n in zip(text, marks(text)):
        if n > MARKS:
            over += 1
            continue
        if over:
            out.append(f"⟨{over} more marks⟩")
            over = 0
        out.append(c)
    return "".join(out) + (f"⟨{over} more marks⟩" if over else "")


def changes(desk, epic, walk):
    with desk.one_look:
        got = desk.runner.look(epic, walk, lambda: desk.changed)
    return got | {"text": visible(got["text"]), "files": [plain(f, 200) for f in got["files"][:1000]], "count": len(got["files"])}


# @spec APPLY-010
def machine(desk, epic, walk):
    """All of a walk's package, as it can be seen."""
    got = desk.applier.look(epic, walk, lambda: desk.changed)
    return got | {name: visible(got[name]) for name in ("do", "check", "undo")} | {
        "touches": [visible(path) for path in got["touches"]],
        "files": [{"path": visible(path), "text": visible(file["text"]), "program": file["program"]} for path, file in sorted(got["files"].items())]}


# ---- HTTP ----

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "lid-homelab", ""
    timeout = 30

    def log_message(self, *args):
        pass

    def answer(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in {**HEADERS, "Content-Type": kind if kind.startswith("font/") else f"{kind}; charset=utf-8", "Content-Length": str(len(data))}.items():
            self.send_header(name, value)
        if status >= 400:
            self.close_connection = True  # what is left of the request is not read
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    # @spec WORK-PAGE-002
    def is_for_us(self):
        if self.headers.get_all("Host") in [[host] for host in self.server.hosts]:
            return True
        self.answer(403, {"refused": ["this address is not the page's; use the one that lid-homelab page prints"]})
        return False

    # @spec WORK-PAGE-005
    def do_GET(self):
        if not self.is_for_us():
            return
        url = urlsplit(self.path)
        asked = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in FILES:
            name, kind = FILES[url.path]
            self.answer(200, (Path(__file__).parent / "page_files" / name).read_bytes(), kind)
        elif url.path == "/api/record":
            self.carry_out(lambda: record(self.server.desk, self.server.owner_name, asked.get("mark")))
        elif url.path == "/api/changes":
            self.carry_out(lambda: changes(self.server.desk, asked.get("epic"), asked.get("walk")))
        elif url.path == "/api/machine":
            self.carry_out(lambda: machine(self.server.desk, asked.get("epic"), asked.get("walk")))
        elif url.path == "/api/output":
            self.carry_out(lambda: visible(self.server.desk.applier.output(asked.get("epic"), asked.get("walk"), lambda: self.server.desk.changed)))
        else:
            self.answer(404, {"refused": ["there is no such page"]})

    # @spec WORK-PAGE-003, WORK-PAGE-006
    def do_POST(self):
        if not self.is_for_us():
            return
        if self.headers.get("Origin") != f"http://{self.headers['Host']}" or self.headers.get("Content-Type") != "application/json":
            return self.answer(403, {"refused": ["this did not come from the page"]})
        action = ACTIONS.get(self.path.removeprefix("/api/")) if self.path.startswith("/api/") else None
        if action is None:
            return self.answer(404, {"refused": ["there is no such action"]})
        size = self.headers.get("Content-Length", "")
        if not re.fullmatch("[0-9]{1,9}", size) or int(size) > MAX_BODY:
            return self.answer(413, {"refused": ["that is too long"]})
        keys, act = action
        try:
            given = json.loads(self.rfile.read(int(size)))
        except (ValueError, RecursionError):
            given = None
        if not isinstance(given, dict) or set(given) != set(keys) or not all(isinstance(given[k], t) and type(given[k]) is not bool for k, t in keys.items()):
            return self.answer(400, {"refused": ["the request is not of the form this action takes"]})
        self.carry_out(lambda: act(self.server.desk, given))

    def carry_out(self, act):
        try:
            got = act()
        except WrongPassword as e:
            self.answer(409, {"refused": e.problems, "wrong_password": True})
        except Refused as e:
            self.answer(409, {"refused": e.problems})
        except (NotTaken, wire.Broken) as e:
            self.answer(409, {"refused": [str(e)]})
        except Exception:
            traceback.print_exc(file=sys.stderr)
            self.answer(500, {"refused": ["the desk failed; its log says how: journalctl -u lid-homelab-desk"]})
        else:
            self.answer(200, {"ok": got})


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, desk, path, owner, port, owner_name):
        self.desk, self.owner, self.owner_name = desk, owner, owner_name
        self.hosts = (f"localhost:{port}", f"127.0.0.1:{port}")
        super().__init__(str(path), Handler)
        os.chmod(path, 0o666)  # who connects is judged below

    # @spec WORK-PAGE-001
    def verify_request(self, request, address):
        return struct.unpack("3i", request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1] == self.owner

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # the browser went away
            super().handle_error(request, address)


def serve(desk, path, owner, port, owner_name):
    """Serve the page from a thread of its own, until the desk ends."""
    Path(path).unlink(missing_ok=True)
    desk.page = Server(desk, path, owner, port, owner_name)
    threading.Thread(target=desk.page.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()


# @spec WORK-PAGE-036
def how_to_reach(config):
    port, account = config["page.port"], config["owner.account"]
    return (f"On the computer you sit at, not on this machine, run this and leave it running:\n"
            f"  ssh -N -L {port}:{SOCKET} {account}@{socket.gethostname()}\n"
            f"Then open http://localhost:{port}/ in its browser.\n"
            f"Run on this machine, it would open the page to every account here, the agents' among them.")
