"""The owner's page: HTTP on a socket of the desk's, for the owner's account alone. ssh leads a browser to it.

Design: docs/intent/work/page/page-design.md
"""
import datetime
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
from .config import LISTS
from .merge import NotTaken, plain
from .record import APPROVABLE, BESIDE, MACHINE_BUSY, MACHINE_WAITS, MARKS, MAX_PROPOSED, Refused, marks, text_problem
from .review import propose

SOCKET = "/run/lid-homelab/page.sock"
SELINUX = "/sys/fs/selinux/enforce"  # there while SELinux is on, and not in a container
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/view.js": ("view.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), **{f"/{name}.woff2": (f"{name}.woff2", "font/woff2") for name in ("inter", "jetbrains-mono", "space-grotesk")}}
MAX_BODY = 1024 * 1024
WAIT = 25
LANDS_WITHIN = datetime.timedelta(days=2)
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
    "approve": ({"epic": str, "walks": dict, "of": int, "password": str}, lambda desk, a: desk.approve(**a)),
    "accept": ({**WALK, "card": str, "commit": str, "tip": str, "tree": str, "password": str}, lambda desk, a: desk.accept(**a)),
    "apply": ({**WALK, "package": str, "password": str}, lambda desk, a: desk.apply(**a)),
    "undo": ({**WALK, "changed": list, "password": str}, lambda desk, a: desk.undo(**a)),
    "set-aside": ({**WALK, "seen": int}, lambda desk, a: desk.owner("set-aside", **a)),
    "answer": ({**WALK, "seen": int, "text": str}, lambda desk, a: desk.owner("answered", a["epic"], a["walk"], a["seen"], answer=a["text"])),
    "return": ({**WALK, "seen": int, "text": str}, lambda desk, a: desk.owner("returned", a["epic"], a["walk"], a["seen"], reason=a["text"])),
    "landed": ({**WALK, "seen": int}, lambda desk, a: desk.landed(**a)),
    "stop": (WALK, lambda desk, a: desk.owner("stopped", **a)),
    "revise": ({"post": dict, "of": int}, lambda desk, a: desk.write_anew("owner", json.dumps(a["post"]), a["of"])),
    "send-back": ({"epic": str, "of": int, "text": str}, lambda desk, a: desk.owner("sent-back", **a)),
    "propose": ({**WALK, "why": str, "changes": dict}, lambda desk, a: desk.amend("owner", **a)),
    "decline": ({**WALK, "seen": int, "text": str}, lambda desk, a: desk.owner("declined", a["epic"], a["walk"], a["seen"], reason=a["text"])),
    "sign": ({**WALK, "choice": dict, "password": str}, lambda desk, a: desk.sign_addendum(**a)),
    "note": ({"epic": str, "walk": (str, type(None)), "text": str}, lambda desk, a: desk.note("owner", **a)),
    "close": ({"epic": str}, lambda desk, a: desk.owner("closed", **a)),
    "trash": ({"epic": str}, lambda desk, a: desk.owner("trashed", **a)),
    "restore": ({"epic": str}, lambda desk, a: desk.owner("restored", **a)),
}


NO_LISTS = dict.fromkeys(LISTS, ())


# ---- What the page is told ----

# @spec WORK-PAGE-030
def waiting(epic, runner, kept=None):
    """[{walk, label, text}]: what waits for the owner in this epic. kept: why walks that are approved do not start yet, as the runner's offers have it."""
    if epic.damaged:
        return [{"walk": None, "label": "damaged", "text": epic.damaged}]
    if epic.over:
        return []
    found, kept = [], runner.offers()[1] if kept is None else kept
    for walk in epic.walks.values():
        last = next((e for e in reversed(walk.events) if e["kind"] not in BESIDE), {})
        key = (epic.name, walk.name)
        label, text = {"posted": ("approve", ""), "amending": ("addendum", last.get("why")), "waiting": ("question", last.get("question")), "held": ("look", "\n".join(last.get("reasons", []))),
                       "to-land": ("to land", walk.state == "to-land" and "\n".join(filter(None, runner.to_land(epic, walk).values()))),
                       "failed": ("failed", last.get("reason")), "stopped": ("stopped", "")}.get(walk.state, (None, None))
        waits = walk.state == "running" or epic.ready(walk.name) and key not in kept
        if walk.state == "approved" and key in runner.blocked:
            label, text = "cannot start", runner.blocked[key]
        elif waits and (away := runner.away(walk.card["machine"])):  # @spec WORK-RUNNER-084
            label, text = "no word", away
        elif walk.state == "running" and key in runner.quiet:
            label, text = "quiet", "Its session has not moved for a while. It may be waiting for an answer there."
        elif walk.state == "running" and walk.agreed["mode"] == "manual":  # @spec WORK-PAGE-048
            label, text = "drive", "You guide this one. Open its session and work with the agent there."
        if walk.name in epic.back:  # an agent has to write it anew first
            label = None
        if walk.machine in MACHINE_WAITS:  # @spec APPLY-054
            label, text = walk.machine, last.get("reason", "")
        if label:
            found.append({"walk": walk.name, "label": label, "text": text})
    if all(w.state == "merged" and w.machine not in (*MACHINE_WAITS, *MACHINE_BUSY) for w in epic.walks.values()):
        found.append({"walk": None, "label": "close", "text": "Every walk is merged."})
    if (since := gathered_since(epic)) and datetime.datetime.now(datetime.timezone.utc) - since > LANDS_WITHIN:  # @spec WORK-PAGE-069
        left = [walk.name for walk in epic.walks.values() if walk.state not in ("gathered", "merged") and (walk.signed or walk.gathered)]
        found.append({"walk": None, "label": "not landed", "text": "Work of this epic was finished more than two days ago and is still not on its branch, since its walks land together"
                                                                   + (f". It waits for: {', '.join(left)}." if left else ".")})
    return found


def gathered_since(epic):
    """When the first of the work was gathered that has not landed yet, or None."""
    return next((datetime.datetime.strptime(e["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc) for e in epic.events
                 if e["kind"] == "gathered" and e["walk"] in epic.walks and epic.walks[e["walk"]].gathered), None)


def walk_view(desk, epic, walk, kept):
    """A walk as the page has it. posted: its card as a new version of the post has to hold it, where that is another than `card`."""
    risk, quiet = desk.runner.risk, walk.state == "running" and (epic.name, walk.name) in desk.runner.quiet
    got = {"name": walk.name, "state": walk.state, "card": walk.card, "sha256": walk.sha256, "events": walk.events, "commit": handed_in(walk), "machine": walk.machine, "kept": kept, "quiet": quiet,
           "posted": None if walk.posted == walk.card else walk.posted, "gathered": walk.gathered is not None, "lands": walk.lands,
           "risk": {"card": risk.now(epic.name, walk, "card"), "change": risk.now(epic.name, walk, "change"), "waits": risk.problem(epic.name, walk.name), "way": risk.way(epic.name, walk)}}
    # @spec WORK-PAGE-067
    got |= {"fresh": walk.seen is None, "seen": None if walk.seen in (None, walk.card) else walk.seen, "agreed": walk.agreed, "proposal": walk.proposal,
            "amendable": walk.state == "failed" and walk.began and not walk.amended and walk.proposed < MAX_PROPOSED}
    if walk.state == "amending":
        got["before"] = walk.before
    if walk.state == "to-land":
        got["landing"] = desk.runner.to_land(epic, walk)
    whole = desk.runner.landing(epic, walk) if walk.agreed else [walk]
    got["over"] = desk.runner.hands_over(whole)
    if walk.state in (*APPROVABLE, "amending") and not epic.over:  # @spec WORK-PAGE-063
        card = walk.in_question[0]
        got["preflight"] = desk.runner.preflight.shows(epic, walk) if walk.state in APPROVABLE else None
        got["way"] = desk.runner.signed_way(card)  # @spec WORK-WAYS-040
        got["over"] = got["way"]["way"] == "branch" or desk.runner.hands_over(whole[1:])
        got["review"] = dict(zip(("kind", "path"), propose(card, desk.repos.get(card["repo"], NO_LISTS), desk.own)))
    return got


def view(desk, name):
    """All that the page shows, but for changes."""
    runner = desk.runner
    kept = runner.offers()[1]
    epics = []
    for epic in desk.record.epics():
        got = {"name": epic.name, "state": epic.state, "over": epic.over, "damaged": epic.damaged, "events": epic.events, "waiting": waiting(epic, runner, kept),
               "walks": [walk_view(desk, epic, w, kept.get((epic.name, w.name))) for w in epic.walks.values()]}
        if epic.post:
            now = epic.terms()
            got |= {"request": epic.post["request"], "done": epic.post["done"], "lands": epic.lands, "asked": epic.asked, "revision": epic.revision, "sent_back": epic.sent_back, "back": sorted(epic.back),
                    "settled": any(w.signed for w in epic.all.values()), "together": runner.preflight.together(epic), "seen": None if epic.seen == now else epic.seen}
        epics.append(got)
    return {"owner": name, "start": desk.start, "password_set": desk.approval.has_key(), "epics": epics, "models": desk.models, "repos": list(desk.repos), "machines": list(desk.record.machines)}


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
    return got | {"text": visible(got["text"]), "files": [plain(f, 200) for f in got["files"][:1000]], "count": len(got["files"]),
                  "reports": [{**told, "parts": [[visible(head), visible(said)] for head, said in told["parts"]], "reviews": [[visible(cell) for cell in row] for row in told["reviews"]]}
                              for told in got["reports"]]}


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


# @spec WORK-PAGE-055
def label(path):
    """With SELinux on, sshd may connect to a socket that is labelled as one of an account's own programs, and not to one of the desk as a service."""
    if not os.path.exists(SELINUX):
        return
    try:
        user, role, _, rest = os.getxattr(path, "security.selinux").decode().split(":", 3)
        os.setxattr(path, "security.selinux", f"{user}:{role}:user_tmp_t:{rest}".encode())
    except (OSError, ValueError) as e:
        print(f"SELinux may keep ssh from the page, whose socket could not be labelled for it: {e}", file=sys.stderr)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, desk, path, owner, port, owner_name):
        self.desk, self.owner, self.owner_name = desk, owner, owner_name
        self.hosts = (f"localhost:{port}", f"127.0.0.1:{port}")
        super().__init__(str(path), Handler)
        os.chmod(path, 0o666)  # who connects is judged below
        label(path)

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


# @spec WORK-PAGE-036, WORK-PAGE-085, WORK-PAGE-086
def how_to_reach(config):
    port, account = config["page.port"], config["owner.account"]
    return (f"On the computer you sit at, not on this machine, run this and leave it running:\n"
            f"  ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:{port}:{SOCKET} {account}@{socket.gethostname()}\n"
            f"Then open http://127.0.0.1:{port}/ in its browser.\n"
            f"Run on this machine, it would open the page to every account here, the agents' among them.\n"
            f"If ssh stops and says the port is in use, something on that computer has it already. "
            f"If that is an earlier run of this command and the address above opens the page, the page is there through it. "
            f"Otherwise, end that program and run the command again.")
