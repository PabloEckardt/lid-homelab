"""The desk: the owner's service that writes the record and answers the agent account over a socket.

Design: docs/intent/work/desk/desk-design.md
"""
import contextlib
import os
import pwd
import shlex
import shutil
import signal
import socket
import struct
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter
from pathlib import Path

from . import page, wire
from .apply import Applier
from .approval import Approval
from .merge import Lab, NotTaken, plain
from .record import Record, Refused, is_name
from .runner import Runner

LINE_LIMIT, BUNDLE_LIMIT = 30, 600
MAX_OPEN = 32
WAIT, WAIT_NEXT = 60, 15
OWNER, AGENT, READER = "owner", "agent", "reader"
WALK = {"epic": str, "walk": str}
# verb: (who may ask, {key: type})
VERBS = {
    "post": ((OWNER, AGENT), {"post": str}),
    "show": ((OWNER, AGENT), {"epic": (str, type(None))}),
    "next": ((AGENT,), {"sessions": list}),
    "take": ((AGENT,), WALK),
    "started": ((AGENT,), {**WALK, "session": str, "base": str}),
    "failed": ((AGENT,), {**WALK, "reason": str}),
    "ask": ((AGENT,), {**WALK, "question": str}),
    "hand-in": ((AGENT,), {**WALK, "bundle": int}),
    "wait": ((AGENT,), WALK),
    "to-read": ((READER,), {}),
    "read": ((READER,), {"id": str, "found": list, "model": str}),
    "unread": ((READER,), {"id": str, "problem": str, "asked": str, "model": str}),
    "note": ((OWNER,), {"epic": str, "walk": (str, type(None)), "text": str}),
}


class Desk:
    def __init__(self, state, lab, owner, agent, reader=None, own=()):
        """owner, agent and reader are the accounts' numbers; own is what else decides here (Risk)."""
        self.state = Path(state)
        self.record = Record(state)
        self.approval = Approval(self.record)
        self.runner = Runner(self.record, self.approval, Lab(lab), own)
        self.applier = Applier(self.runner)
        self.who = {agent: AGENT, owner: OWNER, **({} if reader is None else {reader: READER})}  # None is every stranger
        self.changed = threading.Condition(threading.RLock())  # held for every change and every reading
        self.ending = False
        self.page = None
        self.start = ""  # the command with which the owner starts an agent, for the page to show
        self.open, self.counting = Counter(), threading.Lock()
        # What git takes long for is done one at a time of each kind, and without holding up the rest.
        self.one_hand_in, self.one_take, self.one_look = threading.Lock(), threading.Lock(), threading.Lock()
        for left in self.state.glob(".bundle-*"):
            shutil.rmtree(left, ignore_errors=True)

    @contextlib.contextmanager
    def change(self):
        with self.changed:
            if self.ending:
                raise Refused("the desk is ending; ask again shortly")
            try:
                yield
                self.see_to_risk()
            finally:
                self.changed.notify_all()

    # @spec RISK-001, RISK-004
    def see_to_risk(self):
        """Whatever has just changed may be there to judge. It is done already, so no fault in this undoes it."""
        try:
            self.runner.risk.sweep()
        except (Refused, OSError) as e:
            print(f"what is to be judged for risk cannot be told now: {e}", file=sys.stderr)

    # @spec WORK-DESK-009, WORK-DESK-010
    def until(self, look, seconds):
        """What look() gives as soon as it gives something, or None after so many seconds."""
        end = time.monotonic() + seconds
        with self.changed:
            while True:
                got = look()
                if self.runner.risk.news:  # looking can judge something, which others wait to hear of
                    self.runner.risk.news = False
                    self.changed.notify_all()
                if got or self.ending or (left := end - time.monotonic()) <= 0:
                    return got
                self.changed.wait(left)

    # ---- The verbs ----

    def post(self, who, post):
        with self.change():
            return {"epic": self.record.post(post.encode(errors="surrogatepass"), who)}

    def show(self, who, epic):
        with self.changed:
            kept = self.runner.offers()[1]
            epics = [self.record.sound(epic)] if epic is not None else self.record.epics()
            return {"epics": [self.shown(e, kept) for e in epics]}

    def shown(self, epic, kept):
        walks = [{"name": w.name, "state": w.state, "quiet": (epic.name, w.name) in self.runner.quiet, "kept": kept.get((epic.name, w.name))}
                 for w in epic.walks.values()]
        return {"name": epic.name, "state": epic.state, "damaged": epic.damaged, "post": epic.post, "events": epic.events, "walks": walks}

    # @spec WORK-RUNNER-029
    def next(self, who, sessions):
        live = {}
        for s in sessions:
            if (not isinstance(s, dict) or set(s) != {"epic", "walk", "still"} or not is_name(s["epic"]) or not is_name(s["walk"])
                    or type(s["still"]) not in (int, float)):
                raise Refused("sessions: a list of objects with epic, walk and still")
            live[s["epic"], s["walk"]] = s["still"]
        return {"jobs": self.until(lambda: self.runner.jobs(live), WAIT_NEXT) or []}

    def take(self, who, epic, walk, out):
        with self.one_take:
            return self.runner.take(epic, walk, out, self.change)

    def started(self, who, epic, walk, session, base):
        with self.change():
            self.runner.started(epic, walk, session, base)
        return {}

    def failed(self, who, epic, walk, reason):
        with self.change():
            self.runner.add(epic, walk, "failed", by=who, reason=reason)
        return {}

    def ask(self, who, epic, walk, question):
        with self.change():
            self.runner.add(epic, walk, "asked", by=who, question=question)
        return {}

    def hand_in(self, who, epic, walk, bundle):
        with self.one_hand_in:
            self.runner.hand_in(epic, walk, bundle, self.change)
        return {}

    def wait(self, who, epic, walk):
        """The news for a walk's session. The caller marks it as told once it has been sent."""
        key = (epic, walk)

        def look():
            found = self.runner.walk(epic, walk)[1]
            news = self.runner.news(found)
            if news is None and found.state not in ("waiting", "checking"):
                raise Refused(f"{walk} is {found.state}, and nothing is being waited for")
            return news and {"news": news, "events": len(found.events)}
        with self.changed:
            self.runner.walk(epic, walk)
            self.runner.waiting[key] = self.runner.waiting.get(key, 0) + 1
        try:
            return self.until(look, WAIT) or {"news": None}
        finally:
            with self.changed:
                self.runner.waiting[key] -= 1
                if not self.runner.waiting[key]:
                    del self.runner.waiting[key]

    def note(self, who, epic, walk, text):
        with self.change():
            self.record.add(epic, {"kind": "noted", "by": who, "text": text, **({} if walk is None else {"walk": walk})})
        return {}

    # @spec RISK-042
    def to_read(self, who):
        return {"reading": self.until(self.runner.risk.offer, WAIT_NEXT)}

    def read(self, who, id, found, model):
        with self.change():
            self.runner.risk.read(id, found, plain(model).strip() or "unknown")
            self.runner.take_up()
        return {}

    def unread(self, who, id, problem, asked, model):
        with self.change():
            self.runner.risk.unread(id, plain(problem, 500).strip() or "The reader gave no reason.", asked == "yes", plain(model).strip() or "unknown")
            self.runner.take_up()
        return {}

    # @spec WORK-DESK-018
    def take_up(self):
        """Finish what a stop cut short. The desk answers meanwhile, and no fault in this ends it."""
        try:
            with self.change():
                self.runner.take_up()
        except Exception:
            traceback.print_exc(file=sys.stderr)

    # ---- What the owner does on the page ----

    # @spec WORK-PAGE-020, WORK-PAGE-021
    def owner(self, kind, epic, walk=None, seen=None, **more):
        """One event by the owner. `seen` is how many events the walk had on the owner's page."""
        with self.change():
            if walk is not None and seen != len(self.runner.walk(epic, walk)[1].events):
                raise Refused("something has happened since your page showed this; look again")
            self.record.add(epic, {"kind": kind, "by": OWNER, **({} if walk is None else {"walk": walk}), **more})

    def set_password(self, new):
        with self.change():
            self.approval.set_password(new)

    def change_password(self, old, new):
        with self.change():
            self.approval.change_password(old, new)

    def approve(self, epic, walks, password):
        with self.change():
            self.runner.risk.sweep()  # the owner may have changed their rules a moment ago
            self.approval.approve(password, epic, walks)

    def accept(self, epic, walk, card, commit, tip, tree, password):
        with self.change():
            self.runner.accept(password, epic, walk, card, commit, tip, tree)

    # @spec APPLY-012
    def apply(self, epic, walk, package, password):
        with self.change():
            self.applier.apply(password, epic, walk, package)

    # @spec APPLY-040
    def undo(self, epic, walk, changed, password):
        with self.change():
            self.applier.undo(password, epic, walk, changed)

    # @spec APPLY-050
    def watch(self):
        """Follow what the root helper carries out, for as long as the desk runs."""
        said = None
        while not self.ending:
            with self.changed:
                if not self.applier.pending():
                    self.changed.wait(5)
                    continue
            try:
                with self.change():
                    self.applier.settle()
                said = None
            except (Refused, wire.Broken) as e:
                if str(e) != said and not self.ending:
                    said = str(e)
                    print(f"what is under way on the machine cannot be followed: {said}", file=sys.stderr)
            except Exception:
                traceback.print_exc(file=sys.stderr)
            time.sleep(1)

    # ---- The socket ----

    # @spec WORK-DESK-001, WORK-DESK-002, WORK-DESK-003, WORK-DESK-004, WORK-DESK-005, WORK-DESK-006, WORK-DESK-014
    def serve(self, conn, uid):
        """Answer the one request of a connection."""
        with contextlib.suppress(wire.Broken), contextlib.ExitStack() as after:
            try:
                doc, rest = wire.read_line(conn, LINE_LIMIT)
            except wire.Broken as e:
                return wire.send(conn, {"refused": [str(e)]}, limit=5)
            try:
                verb, who = doc.pop("verb", None), self.who.get(uid)
                allowed, keys = VERBS.get(verb, ((), {})) if isinstance(verb, str) else ((), {})
                if who not in allowed:
                    raise Refused("your account may not ask that of the desk")
                if set(doc) != set(keys) or not all(isinstance(doc[k], t) and type(doc[k]) is not bool for k, t in keys.items()):
                    raise Refused(f"{verb} takes {', '.join(keys)}")
                out = None
                if verb in ("hand-in", "take"):
                    tmp = after.enter_context(tempfile.TemporaryDirectory(prefix=".bundle-", dir=self.state))
                if verb == "hand-in":
                    if not 0 < doc["bundle"] <= wire.MAX_BUNDLE:
                        raise Refused("a bundle is at most 512 MiB")
                    path = Path(tmp) / "in"
                    with open(path, "wb") as f:
                        wire.read_bundle(conn, rest, doc["bundle"], f, BUNDLE_LIMIT)
                    doc["bundle"] = path
                elif verb == "take":
                    out = doc["out"] = open(Path(tmp) / "out", "w+b")
                with out or contextlib.nullcontext():
                    got = getattr(self, verb.replace("-", "_"))(who, **doc)
                    wire.send(conn, {"ok": got}, out)
                if verb == "wait" and got["news"]:
                    with self.changed:
                        self.runner.told[doc["epic"], doc["walk"]] = got["events"]
            except Refused as e:
                wire.send(conn, {"refused": e.problems}, limit=5)
            except NotTaken as e:
                wire.send(conn, {"refused": [str(e)]}, limit=5)
            except wire.Broken:
                raise
            except Exception:
                traceback.print_exc(file=sys.stderr)
                wire.send(conn, {"refused": ["the desk failed; its log says how"]}, limit=5)

    # @spec WORK-DESK-007
    def connection(self, conn, uid):
        try:
            with conn:
                self.serve(conn, uid)
        finally:
            with self.counting:
                self.open[uid] -= 1

    def admit(self, conn):
        """Start a thread for a connection, unless its account has too many already. Never waits for the desk's lock."""
        uid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1]
        uid = uid if uid in self.who else None  # all strangers count as one
        with self.counting:
            full = self.open[uid] >= MAX_OPEN
            self.open[uid] += not full
        if full:
            with conn, contextlib.suppress(wire.Broken):
                wire.send(conn, {"refused": [f"{MAX_OPEN} requests of your account are open; end some first"]}, limit=0.1)
            return
        try:
            threading.Thread(target=self.connection, args=(conn, uid), daemon=True).start()
        except RuntimeError:  # no more threads
            conn.close()
            with self.counting:
                self.open[uid] -= 1

    def listen(self, path):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(path))
        os.chmod(path, 0o666)  # the desk judges who asks; the folder keeps others from putting a socket in its place
        self.listener.listen(64)

    # @spec WORK-DESK-017
    def run(self):
        while True:
            try:
                self.admit(self.listener.accept()[0])
            except OSError as e:
                if self.ending:
                    return
                print(f"a connection could not be taken: {e}", file=sys.stderr)
                time.sleep(0.1)  # out of files, perhaps; some will be free again

    # @spec WORK-DESK-013
    def end(self):
        """Let the change under way finish, take no more, and let go of the record."""
        with self.changed:
            self.ending = True
            self.changed.notify_all()
            self.record.close()
        if self.page:
            self.page.shutdown()
            self.page.server_close()
        with contextlib.suppress(OSError):
            self.listener.shutdown(socket.SHUT_RDWR)
        self.listener.close()


def tell_systemd(word):
    """systemd counts the desk as started once it hears this, so what starts after it finds the socket there."""
    where = os.environ.get("NOTIFY_SOCKET")
    if where:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(word.encode(), "\0" + where[1:] if where[0] == "@" else where)


# @spec WORK-DESK-012, WORK-DESK-016
def main(config, path=wire.SOCKET, page_path=page.SOCKET):
    """Run the desk until it is told to stop."""
    owner, agent, reader = (pwd.getpwnam(config[key]).pw_uid for key in ("owner.account", "agent.account", "reader.account"))
    if os.getuid() != owner:
        raise Refused(f"the desk runs as {config['owner.account']}")
    os.umask(0o022)  # for the lab repo, whose files services read; what is the desk's own is made private by itself
    desk = Desk(config["paths.state"], config["paths.lab"], owner, agent, reader, [config[key] for key in ("agent.account", "reader.account", "paths.state")])
    desk.listen(path)
    desk.start = f"cd {shlex.quote(config['paths.lab'])} && sudo -u {shlex.quote(config['agent.account'])} -H /usr/bin/claude"  # @spec WORK-PAGE-049
    page.serve(desk, page_path, owner, config["page.port"], config["owner.name"])
    tell_systemd("READY=1")
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: threading.Thread(target=desk.end).start())
    threading.Thread(target=desk.take_up, daemon=True).start()
    threading.Thread(target=desk.watch, daemon=True).start()
    desk.run()
