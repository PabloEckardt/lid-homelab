"""The record: what was asked, approved and done. Posts never change, events only grow, states follow from them.

Design: docs/intent/work/record/record-design.md
"""
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

MAX_POST = 64 * 1024
MAX_WALKS = 30
MAX_DRAFTS = 20
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
POST_KEYS = ("name", "request", "done", "walks")
CARD_KEYS = ("name", "waits_on", "change", "why", "validate", "scope", "merge_into")
WHO = ("owner", "agent", "desk")
MODES = ("auto", "manual")
VERDICTS = (*MODES, "none")
BESIDE = ("noted", "judged")  # kinds of event that change nothing about a walk


class Refused(Exception):
    """What the record does not accept; `problems` says why, one string each."""

    def __init__(self, *problems):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


# ---- Text the owner can see all of ----

# Letters and symbols that show nothing, beside the categories of characters that never do.
UNSEEN = set("\u115f\u1160\u3164\uffa0\u2800\u034f\u17b4\u17b5\U0001d159\U00016fe4\U0001107f")
MARKS = 4
VARIATION = re.compile("[\u180b-\u180f\ufe00-\ufe0d\U000e0100-\U000e01ef]")  # the two left out choose how an emoji looks


def marks(text):
    """For each character of text, how many marks in a row it ends. Marks stand on the letter before them and can be piled high."""
    n = 0
    for c in text:
        n = n + 1 if c > "\u02ff" and unicodedata.category(c) in ("Mn", "Me") else 0
        yield n


# @spec WORK-RECORD-007
def text_problem(text):
    """Why this text is refused, or None."""
    if not isinstance(text, str):
        return "is not text"
    if not text.strip():
        return "is blank"
    for c in text:
        if c not in "\n\t" and unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") or c in UNSEEN or VARIATION.match(c):
            return f"holds a character that cannot be seen (U+{ord(c):04X})"
    if any(n > MARKS for n in marks(text)):
        return "has more than four marks on one letter"
    blank = 0
    for number, line in enumerate(text.split("\n"), 1):
        blank = 0 if line.strip() else blank + 1
        if blank > 2:
            return f"has more than two blank lines in a row (line {number})"
        rest = line.lstrip()
        if len(line[:len(line) - len(rest)].expandtabs(8)) > 80:
            return f"has an indent wider than 80 (line {number})"
        if re.search(r"\s{41}", rest):
            return f"has more than 40 white-space characters in a row (line {number})"
    return None


# ---- A post ----

def card_hash(card):
    return hashlib.sha256(json.dumps(card, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def strict_json(data):
    def once(pairs):
        doc = dict(pairs)
        if len(doc) != len(pairs):
            raise ValueError("a key is there twice")
        return doc

    def number(word):
        raise ValueError(f"{word} is not JSON")
    return json.loads(data.decode("utf-8"), object_pairs_hook=once, parse_constant=number)


def is_name(value):
    return isinstance(value, str) and NAME.fullmatch(value) is not None


# @spec WORK-RECORD-002, WORK-RECORD-003, WORK-RECORD-004, WORK-RECORD-005, WORK-RECORD-006, WORK-RECORD-010
def post_problems(post):
    if not isinstance(post, dict):
        return ["a post is a JSON object"]
    problems = key_problems(post, POST_KEYS, "the post")
    if "name" in post and not is_name(post["name"]):
        problems.append("name: 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit")
    problems += [f"{key} {why}" for key in ("request", "done") if key in post and (why := text_problem(post[key]))]
    walks = post.get("walks", [])
    if not isinstance(walks, list) or "walks" in post and not 1 <= len(walks) <= MAX_WALKS:
        return problems + [f"walks: a list of 1 to {MAX_WALKS} cards"]
    waits = {}
    for number, card in enumerate(walks, 1):
        if not isinstance(card, dict):
            problems.append(f"walk {number} is not a JSON object")
            continue
        named = is_name(card.get("name"))
        where = f"walk {card['name']}" if named else f"walk {number}"
        problems += [f"{where}: {p}" for p in card_problems(card)]
        if named:
            if card["name"] in waits:
                problems.append(f"{where}: another walk has this name")
            on = card.get("waits_on")
            waits[card["name"]] = [w for w in on if isinstance(w, str)] if isinstance(on, list) else []
    for name, on in waits.items():
        problems += [f"walk {name}: waits_on names {w[:60]!r}, which is no walk of this epic" for w in on if w not in waits]
        if name in on:
            problems.append(f"walk {name}: waits on itself")
        if len(set(on)) != len(on):
            problems.append(f"walk {name}: waits_on names a walk twice")
    left = {name: {w for w in on if w in waits and w != name} for name, on in waits.items()}
    while free := [name for name, on in left.items() if not on]:
        left = {name: on - set(free) for name, on in left.items() if name not in free}
    if left:
        problems.append(f"these walks wait on each other in a circle: {', '.join(left)}")
    return problems


def key_problems(doc, keys, where):
    return ([f"{where} lacks {key}" for key in keys if key not in doc]
            + [f"{where} has a key that is not known: {key[:60]!r}" for key in doc if key not in keys])


# @spec WORK-RECORD-008, WORK-RECORD-009
def card_problems(card):
    problems = key_problems(card, CARD_KEYS, "the card")
    if "name" in card and not is_name(card["name"]):
        problems.append("name: 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit")
    problems += [f"{key} {why}" for key in ("change", "why", "validate") if key in card and (why := text_problem(card[key]))]
    if "waits_on" in card and not (isinstance(card["waits_on"], list) and all(isinstance(w, str) for w in card["waits_on"])):
        problems.append("waits_on: a list of walks' names")
    if "scope" in card:
        scope = card["scope"]
        if not isinstance(scope, list) or not scope:
            problems.append("scope: a list of one or more paths")
        else:
            problems += [f"scope: {str(path)[:60]!r} is not a plain path in the repo; it may end in /**" for path in scope if not is_scope(path)]
    if "merge_into" in card and not is_branch(card["merge_into"]):
        problems.append("merge_into is not the name of a branch, or is one that walks use themselves")
    return problems


def is_scope(path):
    if not isinstance(path, str) or "\n" in path or "\t" in path or text_problem(path):
        return False
    parts = path.split("/")
    if len(parts) > 1 and parts[-1] == "**":
        parts.pop()
    return all(part not in ("", ".", "..") and "*" not in part for part in parts)


def is_branch(name):
    """git check-ref-format's rules for a branch, and text that can be seen; walk/ is where the walks' own branches are."""
    if not isinstance(name, str) or not name or len(name) > 200 or name in ("@", "HEAD", "walk") or name.startswith("walk/") or text_problem(name):
        return False
    if name[0] == "-" or name[-1] == "." or ".." in name or "@{" in name or re.search(r"[\s~^:?*\[\\\x00-\x20\x7f]", name):
        return False
    return all(part and part[0] != "." and not part.endswith(".lock") for part in name.split("/"))


# ---- Events ----

def is_text(value):
    return text_problem(value) is None


def is_commit(value):
    return isinstance(value, str) and COMMIT.fullmatch(value) is not None


RUNNING = ("running", "waiting", "checking", "held")
# kind: (what it adds, the walk's states it is allowed in, the state it gives)
WALK_EVENTS = {
    "approved": ({"mode": lambda v: v in MODES, "approval": lambda v: isinstance(v, str) and re.fullmatch("[0-9a-f]{32}", v),
                  "verdict": lambda v: v in VERDICTS},
                 ("posted", "failed", "stopped"), "approved"),
    "started": ({"session": lambda v: is_text(v) and "\n" not in v and len(v) <= 200, "base": is_commit}, ("approved",), "running"),
    "asked": ({"question": is_text}, ("running",), "waiting"),
    "answered": ({"answer": is_text}, ("waiting",), "running"),
    "handed-in": ({"commit": is_commit}, ("running",), "checking"),
    "returned": ({"reason": is_text}, ("checking", "held"), "running"),
    "held": ({"reasons": lambda v: isinstance(v, list) and v and all(map(is_text, v))}, ("checking",), "held"),
    "merged": ({"commit": is_commit}, ("checking", "held"), "merged"),
    "failed": ({"reason": is_text}, ("approved", "running", "waiting", "checking"), "failed"),
    "stopped": ({}, ("approved", *RUNNING), "stopped"),
}
def is_number(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value) is not None


# @spec APPLY-052
# What becomes of a merged walk's change on the machine. kind: (what it adds, the states on the machine it is allowed in, the state it gives)
MACHINE_EVENTS = {
    "applying": ({"approval": is_number, "package": lambda v: isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)},
                 ("to-apply", "set-aside", "rolled-back", "undone"), "applying"),
    "not-applied": ({"reason": is_text}, ("applying",), "to-apply"),
    "applied": ({}, ("applying",), "applied"),
    "rolled-back": ({"reason": is_text}, ("applying",), "rolled-back"),
    "undoing": ({"approval": is_number}, ("applied",), "undoing"),
    "not-undone": ({"reason": is_text}, ("undoing",), "applied"),
    "undone": ({}, ("undoing",), "undone"),
    "broken": ({"reason": is_text}, ("applying", "undoing"), "broken"),
    "set-aside": ({}, ("to-apply", "rolled-back", "broken"), "set-aside"),
}
MACHINE_WAITS, MACHINE_BUSY = ("to-apply", "rolled-back", "broken"), ("applying", "undoing")
EPIC_EVENTS = {"posted": {}, "closed": {}, "trashed": {}, "restored": {}}
NOTE = {"text": is_text}
# @spec RISK-009
JUDGED = {"about": lambda v: v in ("card", "work", "change"), "of": lambda v: isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v), "verdict": lambda v: v in MODES,
          "reasons": lambda v: isinstance(v, list) and v and all(map(is_text, v)), "model": lambda v: v is None or is_text(v) and len(v) <= 200}


class Walk:
    def __init__(self, card):
        self.name, self.card, self.state, self.events = card["name"], card, "posted", []
        self.machine = None  # how its change stands on the machine, once it is merged and has one

    def last(self, kind):
        return next((e for e in reversed(self.events) if e["kind"] == kind), None)

    def verdict(self, about, of=None):
        """The last verdict on its card, its work or its change, or None; with `of`, the one on exactly that content."""
        return next((e for e in reversed(self.events) if e["kind"] == "judged" and e["about"] == about and of in (None, e["of"])), None)


class Epic:
    """An epic as its post and its events tell it. `damaged` says why it cannot be read, or is None."""

    def __init__(self, name, post=None, damaged=None):
        self.name, self.post, self.damaged, self.events, self.over = name, post, damaged, [], None
        self.walks = {card["name"]: Walk(card) for card in post["walks"]} if post else {}

    # @spec WORK-RECORD-023
    @property
    def state(self):
        if self.damaged:
            return "damaged"
        if self.over:
            return self.over
        states, machine = ({getattr(walk, what) for walk in self.walks.values()} for what in ("state", "machine"))
        if {"posted", "waiting", "held", "failed", "stopped"} & states or set(MACHINE_WAITS) & machine:
            return "needs-owner"
        return "needs-owner" if states == {"merged"} and not set(MACHINE_BUSY) & machine else "working"

    # @spec WORK-RECORD-022
    def ready(self, name):
        walk = self.walks[name]
        return (not self.over and not self.damaged and walk.state == "approved"
                and all(self.walks[w].state == "merged" for w in walk.card["waits_on"]))

    # @spec WORK-RECORD-020, WORK-RECORD-021, WORK-RECORD-024
    def problem(self, event):
        """Why this event cannot come next, or None."""
        kind, name = event.get("kind"), event.get("walk")
        if not isinstance(kind, str) or kind not in {*WALK_EVENTS, *MACHINE_EVENTS, *EPIC_EVENTS, *BESIDE}:
            return "there is no such kind of event"
        about_walk = kind in WALK_EVENTS or kind in MACHINE_EVENTS or kind == "judged" or kind == "noted" and "walk" in event
        adds = WALK_EVENTS[kind][0] if kind in WALK_EVENTS else MACHINE_EVENTS[kind][0] if kind in MACHINE_EVENTS else {"noted": NOTE, "judged": JUDGED}.get(kind) or EPIC_EVENTS[kind]
        keys = {"at", "kind", "by", *adds, *(["walk"] if about_walk else [])}
        if set(event) - ({"change"} if kind == "merged" and event.get("change") is True else set()) != keys:
            return f"a {kind} event has the keys {', '.join(sorted(keys))}"
        if event["by"] not in WHO or not isinstance(event["at"], str) or not AT.fullmatch(event["at"]):
            return "by or at is not right"
        for key, right in adds.items():
            if not right(event[key]):
                why = text_problem(event[key]) if right is is_text else None
                return f"{key} {why or 'is not right'}"
        if about_walk and (not isinstance(name, str) or name not in self.walks):
            return f"{self.name} has no walk of that name"
        if (kind == "posted") != (not self.events):
            return "posted comes first, and once"
        if kind in ("noted", "posted"):
            return None
        if kind == "judged":
            return f"{self.name} is trashed" if self.over == "trashed" else None
        if kind == "restored":
            return None if self.over == "trashed" else f"{self.name} is not trashed"
        if self.over and not (self.over == "closed" and kind in MACHINE_EVENTS):
            return f"{self.name} is {self.over}"
        if kind in MACHINE_EVENTS:
            state = self.walks[name].machine
            return None if state in MACHINE_EVENTS[kind][1] else f"{name} has no change" if state is None else f"the change of {name} is {state}, and {kind} does not follow that"
        if kind in WALK_EVENTS:
            state = self.walks[name].state
            return None if state in WALK_EVENTS[kind][1] else f"{name} is {state}, and {kind} does not follow that"
        busy = [f"{w.name} is {w.state}" for w in self.walks.values() if w.state in RUNNING]
        busy += [f"the change of {w.name} is {w.machine}" for w in self.walks.values() if w.machine in MACHINE_BUSY]  # @spec APPLY-053
        return f"it cannot be {kind} yet: {', '.join(busy)}" if busy else None

    def take(self, event):
        self.events.append(event)
        kind = event["kind"]
        if "walk" in event:
            self.walks[event["walk"]].events.append(event)
        if kind in WALK_EVENTS:
            self.walks[event["walk"]].state = WALK_EVENTS[kind][2]
            if event.get("change"):
                self.walks[event["walk"]].machine = "to-apply"
        elif kind in MACHINE_EVENTS:
            self.walks[event["walk"]].machine = MACHINE_EVENTS[kind][2]
        elif kind in ("closed", "trashed"):
            self.over = kind
        elif kind == "restored":
            self.over = None


# ---- The folder ----

class Record:
    """The record below the state folder. With write=True, the default, this process is its one writer until close()."""

    # @spec WORK-RECORD-045
    def __init__(self, state, write=True):
        self.folder = Path(state) / "record"
        self.known = {}  # name: (what its files looked like, the epic read from them)
        self.lock = None
        if write:
            for folder in (self.folder, self.folder / "epics"):
                folder.mkdir(mode=0o700, exist_ok=True)
            lock = os.open(self.folder / "lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(lock)
                raise Refused("another program is writing this record") from None
            self.lock = lock
            for left in (self.folder / "epics").glob(".new-*"):
                shutil.rmtree(left)

    def close(self):
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def path(self, name):
        return self.folder / "epics" / name

    def writing(self):
        if self.lock is None:
            raise Refused("the record was opened for reading only")

    # @spec WORK-RECORD-001, WORK-RECORD-011, WORK-RECORD-012, WORK-RECORD-013, WORK-RECORD-040, WORK-RECORD-041
    def post(self, data, by):
        self.writing()
        if len(data) > MAX_POST:
            raise Refused("a post is at most 64 KiB")
        try:
            post = strict_json(data)
        except (ValueError, RecursionError) as e:
            raise Refused(f"the post is not valid JSON: {e}") from None
        problems = post_problems(post)
        if problems:
            raise Refused(*problems)
        name = post["name"]
        if os.path.lexists(self.path(name)):
            raise Refused(f"there is an epic {name} already; a name is used once")
        if by == "agent" and sum(map(is_draft_of_agent, self.epics())) >= MAX_DRAFTS:
            raise Refused(f"{MAX_DRAFTS} epics posted by agents still wait for the owner; post no more until some are approved or trashed")
        event = {"at": now(), "kind": "posted", "by": by}
        why = Epic(name, post).problem(event)
        if why:
            raise Refused(why)
        new = self.folder / "epics" / f".new-{secrets.token_hex(8)}"
        new.mkdir(mode=0o700)
        write_new(new / "post.json", (json.dumps(post, indent=1, ensure_ascii=False) + "\n").encode())
        write_new(new / "events.jsonl", line_of(event))
        flush_folder(new)
        os.rename(new, self.path(name))
        flush_folder(self.folder / "epics")
        return name

    def names(self):
        try:
            return sorted(n for n in os.listdir(self.folder / "epics") if is_name(n))
        except FileNotFoundError:
            return []

    def epics(self):
        return [self.epic(name) for name in self.names()]

    # @spec WORK-RECORD-042, WORK-RECORD-043
    def epic(self, name):
        """The epic of this name, damaged or not, or None. It is shared by all who ask, and not to be changed."""
        if not is_name(name) or not os.path.lexists(self.path(name)):
            self.known.pop(name, None) if isinstance(name, str) else None
            return None
        looks = []
        for file in ("post.json", "events.jsonl"):
            try:
                info = os.stat(self.path(name) / file)
                looks.append((info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
            except OSError:
                looks.append(None)
        if name not in self.known or self.known[name][0] != looks:
            epic = self.read(name)
            if epic.damaged:
                self.known.pop(name, None)  # it may have been a fault in reading, which passes
                return epic
            self.known[name] = (looks, epic)
        return self.known[name][1]

    def read(self, name):
        try:
            post = strict_json((self.path(name) / "post.json").read_bytes())
            problems = post_problems(post)
            if problems or post["name"] != name:
                return Epic(name, damaged=f"post.json: {problems[0] if problems else 'it has another name'}")
            data = (self.path(name) / "events.jsonl").read_bytes()
        except (OSError, ValueError, RecursionError) as e:
            return Epic(name, damaged=f"it cannot be read: {e}")
        epic = Epic(name, post)
        for number, line in enumerate(data.split(b"\n")[:-1], 1):  # what follows the last line end was cut short
            try:
                event = strict_json(line)
                why = epic.problem(event) if isinstance(event, dict) else "it is not an object"
            except (ValueError, RecursionError) as e:
                why = str(e)
            if why:
                return Epic(name, damaged=f"events.jsonl, line {number}: {why}")
            epic.take(event)
        return epic if epic.events else Epic(name, damaged="events.jsonl holds no event")

    def sound(self, name):
        """The epic, when it can be acted on."""
        epic = self.epic(name)
        if epic is None:
            raise Refused(f"there is no epic {str(name)[:60]}")
        if epic.damaged:
            raise Refused(f"{name} is damaged: {epic.damaged}")
        return epic

    # @spec WORK-RECORD-020, WORK-RECORD-044
    def add(self, name, event):
        """Write one event, given without its time. Returns it as written."""
        self.writing()
        epic = self.sound(name)
        event = {"at": now(), **event}
        why = epic.problem(event)
        if why:
            raise Refused(why)
        fd = os.open(self.path(name) / "events.jsonl", os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(fd, "r+b") as f:
            data = f.read()
            f.seek(data.rfind(b"\n") + 1)
            f.truncate()
            f.write(line_of(event))
            f.flush()
            os.fsync(f.fileno())
        return event


def is_draft_of_agent(epic):
    return (not epic.damaged and not epic.over and epic.events[0]["by"] == "agent"
            and not any(e["kind"] == "approved" for e in epic.events))


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def line_of(event):
    return (json.dumps(event, ensure_ascii=False) + "\n").encode()


def write_new(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def flush_folder(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
