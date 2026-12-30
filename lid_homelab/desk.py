"""The desk: the owner's service that writes the record and answers the agent account over a socket.

Design: docs/intent/work/desk/desk-design.md
"""
import contextlib
import json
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
from .preflight import is_for_the_agent, read
from .record import APPROVABLE, MAIN, Record, Refused, is_name
from .runner import Runner

LINE_LIMIT, BUNDLE_LIMIT = 30, 600
MAX_OPEN = 32
DOORS = 12  # and of each other machine, which has that many doors
WAIT, WAIT_NEXT, WAIT_READ = 60, 15, 30
OWNER, AGENT, READER = "owner", "agent", "reader"
WALK = {"epic": str, "walk": str}
# verb: (who may ask, {key: type})
VERBS = {
    "post": ((OWNER, AGENT), {"post": str}),
    "revise": ((OWNER, AGENT), {"post": str, "of": int}),
    "show": ((OWNER, AGENT), {"epic": (str, type(None))}),
    "follow": ((OWNER, AGENT), {"epic": str, "after": int}),
    "next": ((AGENT,), {"sessions": list, "form": int}),
    "card": ((AGENT,), WALK),
    "take": ((AGENT,), WALK),
    "started": ((AGENT,), {**WALK, "session": str, "base": str}),
    "failed": ((AGENT,), {**WALK, "reason": str}),
    "ask": ((AGENT,), {**WALK, "question": str}),
    "amend": ((AGENT,), {**WALK, "why": str, "changes": dict}),
    "hand-in": ((AGENT,), {**WALK, "bundle": int}),
    "wait": ((AGENT,), WALK),
    "to-try": ((AGENT,), {}),
    "tried": ((AGENT,), {"id": str, "ends": list}),
    "untried": ((AGENT,), {"id": str, "problem": str}),
    "to-read": ((READER,), {}),
    "read": ((READER,), {"id": str, "found": list, "model": str}),
    "unread": ((READER,), {"id": str, "problem": str, "asked": str, "model": str}),
    "machines": ((OWNER, AGENT), {}),
    "note": ((OWNER,), {"epic": str, "walk": (str, type(None)), "text": str}),
}
# What may be asked by another machine; and what only a machine's hands ask, and no session.
ELSEWHERE = ("next", "take", "started", "failed", "card", "ask", "amend", "hand-in", "wait", "to-try", "tried", "untried")
BY_HANDS = ("next", "take", "started", "to-try", "tried", "untried")


class Desk:
    def __init__(self, state, repos, owner, agent, reader=None, own=(), others=None, models=None, machines=None):
        """repos, models: as the config has them; owner, agent and reader are the accounts' numbers; own is what else decides here (Risk), and others who
        must not write to a repo (Runner). machines: {name: its key} of the other machines."""
        self.state, self.repos, self.own, self.models = Path(state), repos, own, models or {}
        self.names = {key: name for name, key in (machines or {}).items()}  # of the other machines, by their keys
        self.record = Record(state, repos=tuple(repos), machines=(MAIN, *self.names.values()))
        self.approval = Approval(self.record)
        self.runner = Runner(self.record, self.approval, {name: Lab(repo["path"], others=others) for name, repo in repos.items()}, own, ways=repos)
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
            epic = self.record.post(post.encode(errors="surrogatepass"), who)
        return {"epic": epic, "preflight": self.found_in(epic)}

    # @spec WORK-DESK-024
    def found_in(self, name):
        """What the preflight shows of the drafts in an epic, once their repos have been read, or after a while."""
        self.until(lambda: not self.runner.preflight.is_unread(self.record.sound(name)), WAIT_READ)
        with self.changed:
            return self.drafts(self.record.sound(name))

    def drafts(self, epic):
        """{"walks": {walk: what the preflight shows of it}, "ways": {walk: what would make it automatic, as far as that is known}, "together": the walks that could
        land together}"""
        drafts = [] if epic.over or epic.damaged else [w for w in epic.walks.values() if w.state in APPROVABLE]
        ways = {w.name: way["text"] for w in drafts if (way := self.runner.risk.way(epic.name, w)) and way["way"] not in (None, "none")}
        return {"walks": {w.name: self.runner.preflight.shows(epic, w) for w in drafts}, "ways": ways, "together": self.runner.preflight.together(epic)}

    # @spec WORK-DESK-021, WORK-DESK-022
    def revise(self, who, post, of):
        """By the command. Agents have it on the owner's account too, so it is an agent's word whoever runs it."""
        got = self.write_anew(AGENT, post, of)
        return {**got, "preflight": self.found_in(json.loads(post)["name"])}

    def write_anew(self, by, post, of):
        with self.change():
            return {"revision": self.record.revise(post.encode(errors="surrogatepass"), by, of)}

    # @spec WORK-DESK-019
    def follow(self, who, epic, after):
        """The epic, once the owner has done something with it since so many events of it, or all of its drafts has been looked at and that tells of
        something for the agent."""
        def look():
            found = self.record.sound(epic)
            new = found.events[max(after, 0):]
            told = any(is_for_the_agent(e, found.walks[e["walk"]]) for e in new if e.get("walk") in found.walks)
            return self.shown(found, {}) if any(e["by"] == OWNER for e in new) or told and not self.is_looking(found) else None
        return {"epic": self.until(look, WAIT)}

    def is_looking(self, epic):
        """Whether something about the drafts of an epic is still to be read or tried."""
        return self.runner.risk.is_reading(epic.name) or self.runner.preflight.is_unread(epic) or self.runner.preflight.is_untried(epic)

    def show(self, who, epic):
        with self.changed:
            kept = self.runner.offers()[1]
            epics = [self.record.sound(epic)] if epic is not None else self.record.epics()
            return {"epics": [self.shown(e, kept) for e in epics]}

    def shown(self, epic, kept):
        found, risk = self.drafts(epic), self.runner.risk
        walks = [{"name": w.name, "state": w.state, "quiet": (epic.name, w.name) in self.runner.quiet, "kept": kept.get((epic.name, w.name)), "on": w.card["machine"],
                  **({"risk": risk.now(epic.name, w, "card"), "way": risk.way(epic.name, w), "preflight": found["walks"][w.name]} if w.name in found["walks"] else {})}
                 for w in epic.walks.values()]
        return {"name": epic.name, "state": epic.state, "damaged": epic.damaged, "post": epic.post, "revision": epic.revision, "events": epic.events, "walks": walks, "together": found["together"]}

    # @spec WORK-DESK-029
    def machines(self, who):
        with self.changed:
            runner = self.runner
            return {"machines": {name: {"heard": None if name not in runner.heard else round(runner.clock() - runner.heard[name]), "older": name in runner.older} for name in self.record.machines}}

    # @spec WORK-DESK-026, WORK-DESK-027, WORK-DESK-030
    def asker(self, who, verb, doc):
        """The machine that a request came from, which is taken out of it: a door has put the key there that opened it. Its walk, if it is about one, is that
        machine's own."""
        by_door = "machine" in doc
        key = doc.pop("machine", None)
        machine = (self.names.get(key) if isinstance(key, str) else None) if by_door else MAIN
        if by_door and (who != AGENT or verb not in ELSEWHERE):
            raise Refused("another machine may not ask that of the desk")
        if machine is None:
            raise Refused("the main machine does not know this machine; there: sudo lid-homelab machine add")
        if by_door and isinstance(doc.get("epic"), str) and "walk" in doc:
            with self.changed:
                epic = self.record.epic(doc["epic"])
            its = epic.walks.get(doc["walk"]) if epic and isinstance(doc["walk"], str) else None
            if not (epic and epic.damaged) and (its is None or its.card["machine"] != machine):
                raise Refused(f"the machine {machine} has no such walk")
        if who == AGENT and verb in BY_HANDS:
            form = doc.get("form") if verb == "next" else None
            with self.changed:
                if self.runner.hear(machine, form if verb != "next" or type(form) is int else 0):
                    self.changed.notify_all()
            if form != wire.FORM if verb == "next" else verb in ("take", "to-try") and machine in self.runner.older:
                raise Refused(f"{machine} has another version of lid-homelab than the main machine; run install.sh from the same version on both")
        return machine

    # @spec WORK-RUNNER-029
    def next(self, who, sessions, form, machine):
        live, models = {}, {}
        for s in sessions:
            if (not isinstance(s, dict) or set(s) - {"model"} != {"epic", "walk", "still"} or not is_name(s["epic"]) or not is_name(s["walk"])
                    or type(s["still"]) not in (int, float) or not isinstance(s.get("model"), (str, type(None)))):
                raise Refused("sessions: a list of objects with epic, walk, still and, where it is known, model")
            live[s["epic"], s["walk"]] = s["still"]
            if "model" in s:
                models[s["epic"], s["walk"]] = s["model"]
        return {"jobs": self.until(lambda: self.runner.jobs(live, models, machine), WAIT_NEXT) or []}

    # @spec WORK-RUNNER-034
    def card(self, who, epic, walk):
        with self.changed:
            return self.runner.told_of(epic, walk)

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

    # @spec WORK-RUNNER-036
    def amend(self, who, epic, walk, why, changes):
        with self.change():
            self.runner.add(epic, walk, "proposed", by=who, why=why, changes=changes)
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
            if news is None and found.state not in ("waiting", "amending", "checking"):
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

    # @spec WORK-DESK-023, WORK-PREFLIGHT-020
    def to_try(self, who, out, machine):
        """A card whose commands the hands are to try, with a bundle of its branch in `out`."""
        trial = self.until(lambda: self.runner.preflight.offer(machine), WAIT_NEXT)
        if trial:
            try:
                commit, = Lab(self.runner.labs[trial["repo"]].repo).give([trial["branch"]], out)
            except NotTaken as e:
                self.untried(who, trial["id"], str(e), machine)
                trial = None
            else:
                with self.changed:
                    self.runner.preflight.given(trial["id"], commit)
        return {"trial": trial}

    def tried(self, who, id, ends, machine):
        with self.change():
            self.runner.preflight.tried(id, ends, machine)
        return {}

    def untried(self, who, id, problem, machine):
        with self.change():
            self.runner.preflight.untried(id, problem, machine)
        return {}

    # @spec WORK-PREFLIGHT-001
    def look_ahead(self):
        """Read the repos of cards that are drafts, for as long as the desk runs. Only this thread waits for git."""
        while not self.ending:
            try:
                with self.changed:
                    wanted = None if self.ending else self.runner.preflight.to_read()
                    if not wanted:
                        self.changed.wait(5)
                        continue
                key, what = wanted
                try:
                    found = read(*what)
                except NotTaken as e:
                    found = {"design": False, "uses": [], "more": 0, "missing": [], "problem": str(e)}
                with self.changed:
                    self.runner.preflight.found[key] = found
                    self.changed.notify_all()
            except Exception:
                traceback.print_exc(file=sys.stderr)
                time.sleep(5)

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
    def owner(self, kind, epic, walk=None, seen=None, of=None, **more):
        """One event by the owner. On the owner's page the walk had `seen` events, and the epic was at revision `of`; None where that does not matter."""
        with self.change():
            self.is_at(epic, of)
            if walk is not None and seen is not None and seen != len(self.runner.walk(epic, walk)[1].events):
                raise Refused("something has happened since your page showed this; look again")
            self.record.add(epic, {"kind": kind, "by": OWNER, **({} if walk is None else {"walk": walk}), **more})

    # @spec WORK-WAYS-027
    def landed(self, epic, walk, seen):
        with self.change():
            self.runner.landed(epic, walk, seen)

    def set_password(self, new):
        with self.change():
            self.approval.set_password(new)

    def change_password(self, old, new):
        with self.change():
            self.approval.change_password(old, new)

    # @spec WORK-PAGE-074
    def is_at(self, epic, of):
        """Refused unless the epic is at the revision that the owner was shown, where one is named."""
        if of is not None and of != (now := self.record.sound(epic).revision):
            raise Refused(f"{epic} is at revision {now}, and your page showed revision {of}; look at what has changed")

    def approve(self, epic, walks, of, password):
        with self.change():
            self.is_at(epic, of)
            self.runner.risk.sweep()  # the owner may have changed their rules a moment ago
            self.approval.approve(password, epic, walks)

    def sign_addendum(self, epic, walk, choice, password):
        with self.change():
            self.runner.risk.sweep()
            self.approval.amend(password, epic, walk, choice)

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
    def serve(self, conn, uid, counted):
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
                if who == AGENT and isinstance(doc.get("machine"), str) and doc["machine"] in self.names:
                    self.count_with(doc["machine"], counted)
                machine = self.asker(who, verb, doc)
                if set(doc) != set(keys) or not all(isinstance(doc[k], t) and type(doc[k]) is not bool for k, t in keys.items()):
                    raise Refused(f"{verb} takes {', '.join(keys)}")
                if verb in ("next", "to-try", "tried", "untried"):
                    doc["machine"] = machine
                out = None
                if verb in ("hand-in", "take", "to-try"):
                    tmp = after.enter_context(tempfile.TemporaryDirectory(prefix=".bundle-", dir=self.state))
                if verb == "hand-in":
                    if not 0 < doc["bundle"] <= wire.MAX_BUNDLE:
                        raise Refused("a bundle is at most 512 MiB")
                    path = Path(tmp) / "in"
                    path.touch(0o600)
                    with open(path, "wb") as f:
                        wire.read_bundle(conn, rest, doc["bundle"], f, BUNDLE_LIMIT)
                    doc["bundle"] = path
                elif verb in ("take", "to-try"):
                    path = Path(tmp) / "out"
                    path.touch(0o600)
                    out = doc["out"] = open(path, "w+b")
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
        counted = [uid]
        try:
            with conn:
                self.serve(conn, uid, counted)
        finally:
            with self.counting:
                self.open[counted[0]] -= 1

    # @spec WORK-DESK-028
    def count_with(self, key, counted):
        """Count a connection with those of the machine whose key it holds, and not with the account's own, which every door comes in under."""
        with self.counting:
            if self.open[key] >= DOORS:
                raise Refused(f"{DOORS} requests of this machine are open; end some first")
            self.open[key] += 1
            self.open[counted[0]] -= 1
            counted[0] = key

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
    others = {account.pw_name: (account.pw_uid, set(os.getgrouplist(account.pw_name, account.pw_gid))) for account in map(pwd.getpwuid, (agent, reader))}
    if os.getuid() != owner:
        raise Refused(f"the desk runs as {config['owner.account']}")
    os.umask(0o022)  # for the lab repo, whose files services read; what is the desk's own is made private by itself
    desk = Desk(config["paths.state"], config.repos, owner, agent, reader, [config[key] for key in ("agent.account", "reader.account", "paths.state")], others,
                {key.removeprefix("models."): value for key, value in config.values.items() if key.startswith("models.")}, config.machines)
    desk.listen(path)
    desk.start = f"cd {shlex.quote(config['paths.lab'])} && sudo -u {shlex.quote(config['agent.account'])} -H /usr/bin/claude"  # @spec WORK-PAGE-049
    page.serve(desk, page_path, owner, config["page.port"], config["owner.name"])
    tell_systemd("READY=1")
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: threading.Thread(target=desk.end).start())
    threading.Thread(target=desk.take_up, daemon=True).start()
    threading.Thread(target=desk.watch, daemon=True).start()
    threading.Thread(target=desk.look_ahead, daemon=True).start()
    desk.run()
