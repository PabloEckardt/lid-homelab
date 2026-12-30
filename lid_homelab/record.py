"""The record: what was asked, approved and done. Every version of a post is kept, events only grow, states follow from them.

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
MAX_REVISIONS = 20  # by agents, between two acts of the owner
MAX_PROPOSED = 5
MAX_CHECKS, MAX_QUESTIONS, MAX_CHOICES, MAX_COMMAND = 10, 10, 6, 500
MAX_SCOPE, MAX_PATH = 100, 300
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
OLD_POST_KEYS = ("name", "request", "done", "walks")
OLD_CARD_KEYS = ("name", "waits_on", "change", "why", "validate", "scope", "merge_into")
LAB, MAIN = "lab", "main"  # the lab repo and the main machine, as cards name them
# What the first release did not have, and what it was then. In the order in which a card is read.
SINCE = {"repo": LAB, "machine": MAIN, "checks": [], "try": None, "unclear": "ask", "questions": []}
POST_KEYS, CARD_KEYS = (*OLD_POST_KEYS, "lands"), (*OLD_CARD_KEYS, *SINCE)
AMENDABLE = ("change", "validate", "checks", "try", "scope")
LANDS = ("each", "together")
UNCLEAR = ("ask", "narrow")
WHO = ("owner", "agent", "desk")
MODES = ("auto", "manual")
VERDICTS = (*MODES, "none")
REVIEWS = ("light", "standard", "precise", "security", "own")
TOOLS = ("claude-code",)
PREFLIGHTS, WAYS = ("none", "clear", "warned"), ("merge", "branch")
TO_AUTO = ("answer", "split", "add", "none")  # what would make a card `auto`
ROLES = ("driver", "reviewer", "worker", "final")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,99}")
BESIDE = ("noted", "judged", "advised", "tried")  # kinds of event that change nothing about a walk
MOST_SAID = 1000  # characters of what a check said that are kept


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


# @spec WORK-RECORD-002, WORK-RECORD-003, WORK-RECORD-004, WORK-RECORD-005, WORK-RECORD-006, WORK-RECORD-010, WORK-RECORD-015, WORK-RECORD-047
def post_problems(post, old=False, kept=()):
    """What is wrong with a post. old: whether it may be one of the first release; kept: the SHA-256 of cards that are there already, which may have any form
    that they had."""
    if not isinstance(post, dict):
        return ["a post is a JSON object"]
    old = old and set(post) == set(OLD_POST_KEYS)
    problems = key_problems(post, OLD_POST_KEYS if old else POST_KEYS, "the post")
    if "lands" in post and post["lands"] not in LANDS:
        problems.append(f"lands is {' or '.join(LANDS)}")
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
        problems += [f"{where}: {p}" for p in card_problems(card, old or kept and card_hash(card) in kept)]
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
    if not problems and post.get("lands") == "together" and len({tuple(filled(card)[key] for key in ("repo", "machine", "merge_into")) for card in walks}) > 1:
        problems.append("walks that land together have the same repo, machine and merge_into")
    return problems


def filled(card):
    """A card with what the first release left out, as it was then."""
    return {**SINCE, **card}


def key_problems(doc, keys, where):
    return ([f"{where} lacks {key}" for key in keys if key not in doc]
            + [f"{where} has a key that is not known: {key[:60]!r}" for key in doc if key not in keys])


# @spec WORK-RECORD-008, WORK-RECORD-009, WORK-RECORD-016
def card_problems(card, old=False):
    problems = key_problems(card, OLD_CARD_KEYS if old and set(card) == set(OLD_CARD_KEYS) else CARD_KEYS, "the card")
    if "name" in card and not is_name(card["name"]):
        problems.append("name: 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit")
    problems += [f"{key} {why}" for key in ("change", "why", "validate") if key in card and (why := text_problem(card[key]))]
    if "waits_on" in card and not (isinstance(card["waits_on"], list) and all(isinstance(w, str) for w in card["waits_on"])):
        problems.append("waits_on: a list of walks' names")
    if "scope" in card:
        scope = card["scope"]
        if not isinstance(scope, list) or not scope:
            problems.append("scope: a list of one or more paths")
        elif not old and (len(scope) > MAX_SCOPE or any(isinstance(path, str) and len(path) > MAX_PATH for path in scope)):
            problems.append(f"scope: at most {MAX_SCOPE} paths of up to {MAX_PATH} characters; name the folder that they are in, as folder/**")
        else:
            problems += [f"scope: {str(path)[:60]!r} is not a plain path in the repo; it may end in /**" for path in scope if not is_scope(path)]
    if "merge_into" in card and not is_branch(card["merge_into"]):
        problems.append("merge_into is not the name of a branch, or is one that walks use themselves")
    problems += [f"{key} is not the name of a {key}" for key in ("repo", "machine") if key in card and not is_name(card[key])]
    if "unclear" in card and card["unclear"] not in UNCLEAR:
        problems.append(f"unclear is {' or '.join(UNCLEAR)}")
    if "checks" in card and not (isinstance(card["checks"], list) and len(card["checks"]) <= MAX_CHECKS and all(map(is_check, card["checks"]))):
        problems.append(f'checks: a list of up to {MAX_CHECKS} of {{"run": a command, "now": "passes" or "fails"}}; a command is one line of up to {MAX_COMMAND} characters, with no blanks around it')
    if card.get("try") is not None and not is_try(card["try"]):
        problems.append('try: null, or {"run": a command, "on": what it works on, and why that is safe}')
    if "questions" in card:
        asked = card["questions"]
        if not (isinstance(asked, list) and len(asked) <= MAX_QUESTIONS and all(map(is_question, asked)) and len({q["ask"] for q in asked}) == len(asked)):
            problems.append(f'questions: a list of up to {MAX_QUESTIONS} different ones, each {{"ask": text, "choices": up to {MAX_CHOICES} texts, "answer": null}}; a question and a choice are one line of up to {MAX_COMMAND} characters, with no blanks around it')
    return problems


def is_line(value):
    return isinstance(value, str) and value == value.strip() and text_problem(value) is None and "\n" not in value and len(value) <= MAX_COMMAND


def is_check(value):
    return isinstance(value, dict) and set(value) == {"run", "now"} and value["now"] in ("passes", "fails") and is_line(value["run"])


def is_try(value):
    return isinstance(value, dict) and set(value) == {"run", "on"} and is_line(value["run"]) and text_problem(value["on"]) is None


def is_question(value):
    return (isinstance(value, dict) and set(value) == {"ask", "choices", "answer"} and is_line(value["ask"]) and isinstance(value["choices"], list)
            and len(value["choices"]) <= MAX_CHOICES and all(map(is_line, value["choices"]))
            and (value["answer"] is None or text_problem(value["answer"]) is None))


def answers(post):
    """{(walk, question, choices, answer)} of what has been answered in a post."""
    return {(card["name"], q["ask"], tuple(q["choices"]), q["answer"]) for card in post["walks"] for q in filled(card)["questions"] if q["answer"] is not None}


# @spec WORK-RECORD-017
def answer_problems(post, before=None):
    """An answer is the owner's word, and they give it on the page. An agent may only leave one where it is."""
    new = answers(post) - (answers(before) if before else set())
    return [f"walk {walk}: only the owner gives an answer; leave it null: {ask[:60]!r}" for walk, ask, _, _ in sorted(new)]


def is_scope(path):
    if not isinstance(path, str) or "\n" in path or "\t" in path or text_problem(path):
        return False
    parts = path.split("/")
    if len(parts) > 1 and parts[-1] == "**":
        parts.pop()
    return all(part not in ("", ".", "..") and "*" not in part for part in parts)


def is_branch(name):
    """git check-ref-format's rules for a branch, and text that can be seen; walk/ is where the walks' own branches are, and refs/ would name something else."""
    if not isinstance(name, str) or not name or len(name) > 200 or name in ("@", "HEAD", "walk") or name.startswith(("walk/", "refs/")) or text_problem(name):
        return False
    if name[0] == "-" or name[-1] == "." or ".." in name or "@{" in name or re.search(r"[\s~^:?*\[\\\x00-\x20\x7f]", name):
        return False
    return all(part and part[0] != "." and not part.endswith(".lock") for part in name.split("/"))


# ---- Events ----

def is_text(value):
    return text_problem(value) is None


def is_commit(value):
    return isinstance(value, str) and COMMIT.fullmatch(value) is not None


def is_number(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{32}", value) is not None


def is_digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def is_end(value):
    """How a command ended: its status, or None when it ran out of time, and what it said last."""
    return (isinstance(value, dict) and set(value) == {"ended", "said"} and (value["ended"] is None or type(value["ended"]) is int and 0 <= value["ended"] <= 255)
            and isinstance(value["said"], str) and len(value["said"]) <= MOST_SAID and (value["said"] == "" or is_text(value["said"])))


# @spec WORK-PREFLIGHT-040
def are_numbers(value):
    """{prefix of a spec ID: [the first number, the last]}"""
    return isinstance(value, dict) and all(re.fullmatch(r"[A-Z][A-Z0-9-]{0,99}", prefix) and isinstance(both, list) and len(both) == 2 and all(type(n) is int for n in both) for prefix, both in value.items())


def is_choice_of_models(value):
    return isinstance(value, dict) and set(value) == set(ROLES) and all(isinstance(m, str) and MODEL.fullmatch(m) for m in value.values())


def is_skill(value):
    """Whether this can be the name of a skill in a repo."""
    return isinstance(value, str) and len(value) <= 64 and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value) is not None


RUNNING = ("running", "waiting", "checking", "held", "to-land")
APPROVABLE = ("posted", "failed", "stopped")
# What the owner chooses for a walk when they approve it, and may choose anew with an addendum.
CHOSEN = {"mode": lambda v: v in MODES, "verdict": lambda v: v in VERDICTS, "preflight": lambda v: v in PREFLIGHTS, "review": lambda v: v in REVIEWS,
          "tool": lambda v: v in TOOLS, "models": is_choice_of_models, "way": lambda v: v in WAYS}
CHOSEN_TOO = {"skill": is_skill}  # what is only there where the repo has it
OLD_CHOSEN = ("mode", "verdict")
BEFORE = None  # in place of a state: the one before the proposal
# kind: (what it adds, the walk's states it is allowed in, the state it gives)
WALK_EVENTS = {
    "approved": ({"approval": is_number, **CHOSEN}, APPROVABLE, "approved"),
    "started": ({"session": lambda v: is_text(v) and "\n" not in v and len(v) <= 200, "base": is_commit}, ("approved",), "running"),
    "asked": ({"question": is_text}, ("running",), "waiting"),
    "answered": ({"answer": is_text}, ("waiting",), "running"),
    "proposed": ({"why": is_text, "changes": lambda v: isinstance(v, dict)}, ("running", "failed"), "amending"),
    "amended": ({"approval": is_number, **CHOSEN}, ("amending",), "running"),
    "declined": ({"reason": is_text}, ("amending",), BEFORE),
    "handed-in": ({"commit": is_commit}, ("running",), "checking"),
    # @spec WORK-WAYS-030, WORK-WAYS-038
    "returned": ({"reason": is_text}, ("checking", "held", "to-land"), "running"),
    "held": ({"reasons": lambda v: isinstance(v, list) and v and all(map(is_text, v))}, ("checking",), "held"),
    "gathered": ({"commit": is_commit}, ("checking",), "gathered"),
    "landing": ({}, ("gathered",), "running"),
    "handed-over": ({"commit": is_commit, "branch": lambda v: is_text(v) and "\n" not in v and len(v) <= 200}, ("checking", "held"), "to-land"),
    "merged": ({"commit": is_commit}, ("checking", "held", "gathered", "to-land"), "merged"),
    "failed": ({"reason": is_text}, ("approved", "running", "waiting", "amending", "checking"), "failed"),
    "stopped": ({}, ("approved", "amending", *RUNNING), "stopped"),
}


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
EPIC_EVENTS = {"posted": {}, "revised": {"revision": lambda v: type(v) is int}, "sent-back": {"text": is_text}, "closed": {}, "trashed": {}, "restored": {}}
NOTE = {"text": is_text}
# @spec RISK-009
JUDGED = {"about": lambda v: v in ("card", "work", "change"), "of": is_digest, "verdict": lambda v: v in MODES,
          "reasons": lambda v: isinstance(v, list) and v and all(map(is_text, v)), "model": lambda v: v is None or is_text(v) and len(v) <= 200}
ADVISED = {"of": is_digest, "way": lambda v: v in TO_AUTO, "text": is_text, "model": JUDGED["model"]}
TRIED = {"of": is_digest, "commit": is_commit, "checks": lambda v: isinstance(v, list) and all(map(is_end, v)), "try": lambda v: v is None or is_end(v)}
ABOUT_A_CARD = {"judged": JUDGED, "advised": ADVISED, "tried": TRIED}  # what the package itself finds out about a walk
# What an event may have besides.
MORE = {"merged": {"change": lambda v: v is True, "landed": is_commit}, "started": {"numbers": are_numbers}, "approved": CHOSEN_TOO, "amended": CHOSEN_TOO}


class Walk:
    """card is the walk's card as it is now, with every key; sha256 is that of the card as it was posted or as an addendum has made it. agreed is the last
    event by which the owner approved this card, or None."""

    def __init__(self, card):
        self.name, self.state, self.events = card["name"], "posted", []
        self.machine = None    # how its change stands on the machine, once it is merged and has one
        self.signed = {}       # {approval: (the card it is for, as it was posted, and the SHA-256 of the one that it changed, or None)}
        self.gathered = None   # the commit that has its work among its epic's, once it is there
        self.lands = False     # whether it is the walk that lands its epic
        self.write_anew(card)
        self.seen = self.card  # as the owner last left it, or None for one that came after that

    def write_anew(self, card):
        self.posted, self.card, self.sha256, self.agreed = card, filled(card), card_hash(card), None
        self.proposal, self.before, self.proposed, self.amended, self.began = None, None, 0, False, False

    def last(self, kind):
        return next((e for e in reversed(self.events) if e["kind"] == kind), None)

    def verdict(self, about, of=None):
        """The last verdict on its card, its work or its change, or None; with `of`, the one on exactly that content."""
        return next((e for e in reversed(self.events) if e["kind"] == "judged" and e["about"] == about and of in (None, e["of"])), None)

    # @spec WORK-RECORD-061, WORK-RECORD-062
    def addendum_problem(self, changes):
        """Why this addendum cannot be proposed now, or None."""
        if self.amended:
            return f"{self.name} has had its addendum; what else it needs takes a new card"
        if self.proposed >= MAX_PROPOSED:
            return f"five addenda have been proposed for the card of {self.name}; what it needs takes a new card"
        if not self.began:
            return f"{self.name} has not begun a session since it was approved; revise its card instead"
        if other := [key for key in changes if key not in AMENDABLE]:
            return f"an addendum changes {', '.join(AMENDABLE)}, and not {other[0][:60]!r}"
        if not any(self.card[key] != value for key, value in changes.items()):
            return "it changes nothing on the card"
        problems = card_problems({**self.card, **changes})
        return "; ".join(problems) or None

    @property
    def in_question(self):
        """(the card that the owner is to decide on, its SHA-256): what an addendum would make of it, or the card as it is."""
        return (self.proposal["card"], self.proposal["sha256"]) if self.proposal else (self.card, self.sha256)

    def open_questions(self):
        return [q["ask"] for q in self.card["questions"] if q["answer"] is None]

    def take(self, event):
        kind = event["kind"]
        self.events.append(event)
        if kind == "merged":
            self.machine, self.lands, self.gathered = "to-apply" if event.get("change") else None, False, None
        if kind in MACHINE_EVENTS:
            self.machine = MACHINE_EVENTS[kind][2]
        if kind not in WALK_EVENTS:
            return
        if kind == "proposed":
            card = {**self.card, **event["changes"]}
            self.proposal, self.before, self.proposed = {"why": event["why"], "card": card, "sha256": card_hash(card)}, self.state, self.proposed + 1
        elif kind == "amended":
            before, (card, count) = self.sha256, (self.proposal["card"], self.proposed)
            self.write_anew(card)
            self.proposed, self.amended, self.began = count, True, True
            self.agreed, self.signed[event["approval"]], self.seen = event, (self.posted, before), self.card
        elif kind == "approved":
            self.agreed, self.signed[event["approval"]], self.began, self.seen = event, (self.posted, None), False, self.card
        elif kind == "started":
            self.began = True
        elif kind == "gathered":
            self.gathered = event["commit"]
        elif kind == "landing":
            self.lands = True
        self.state = WALK_EVENTS[kind][2] or self.before
        if self.state != "amending":
            self.proposal = None


class Epic:
    """An epic as its post, its revisions and its events tell it. post is what it says now. `damaged` says why it cannot be read, or is None."""

    def __init__(self, name, post=None, damaged=None):
        self.name, self.post, self.damaged, self.events, self.over = name, post, damaged, [], None
        self.revision, self.sent_back = 1, None
        self.back = set()  # the walks that an agent has to write anew, since the owner sent the epic back
        self.all = {card["name"]: Walk(card) for card in post["walks"]} if post else {}  # those that a revision took out as well
        self.walks = dict(self.all)
        self.seen = self.terms() if post else None  # what the owner last left there

    @property
    def lands(self):
        return self.post.get("lands", "each")

    def terms(self):
        return {"request": self.post["request"], "done": self.post["done"], "lands": self.lands, "walks": list(self.walks)}

    @property
    def asked(self):
        """The SHA-256 of what the owner asked for, which they sign with each walk."""
        return card_hash({key: self.post[key] for key in ("request", "done")})

    # @spec WORK-RECORD-023
    @property
    def state(self):
        if self.damaged:
            return "damaged"
        if self.over:
            return self.over
        states, machine = ({getattr(walk, what) for walk in self.walks.values()} for what in ("state", "machine"))
        ready = {walk.state for walk in self.walks.values() if walk.name not in self.back}
        if {"waiting", "amending", "held", "to-land"} & states or set(APPROVABLE) & ready or set(MACHINE_WAITS) & machine:
            return "needs-owner"
        return "needs-owner" if states == {"merged"} and not set(MACHINE_BUSY) & machine else "working"

    # @spec WORK-RECORD-022
    def ready(self, name):
        walk = self.walks[name]
        return (not self.over and not self.damaged and walk.state == "approved"
                and all(self.walks[w].state == "merged" or self.walks[w].gathered for w in walk.card["waits_on"]))

    # @spec WORK-RECORD-052, WORK-RECORD-053, WORK-RECORD-055
    def revision_problems(self, post, by):
        """What is wrong with a post as this epic's next revision, whichever repos and machines the lab has."""
        problems = post_problems(post, kept={walk.sha256 for walk in self.walks.values()})
        if problems:
            return problems
        if post["name"] != self.name:
            return [f"it is of {post['name']}, and not of {self.name}"]
        since = max((n for n, e in enumerate(self.events) if e["by"] == "owner"), default=0)
        if by == "agent" and sum(e["kind"] == "revised" for e in self.events[since:] if e["by"] == "agent") >= MAX_REVISIONS:
            return [f"agents have revised {self.name} {MAX_REVISIONS} times since the owner last did something with it; talk with the owner about what is still wrong with it"]
        cards = {card["name"]: card for card in post["walks"]}
        if any(walk.signed for walk in self.all.values()):
            problems += [f"{key} was settled when the owner approved the first walk, and stays as it is" for key in ("request", "done", "lands")
                         if post[key] != (self.lands if key == "lands" else self.post[key])]
        for name, walk in self.walks.items():
            changes = name not in cards or card_hash(cards[name]) != walk.sha256
            if changes and (walk.state not in APPROVABLE or walk.gathered):
                problems.append(f"walk {name}: its card cannot change, since " + ("its work is gathered" if walk.gathered else f"the walk is {walk.state}"))
        if not problems and {**self.post, "lands": self.lands, "walks": [walk.sha256 for walk in self.walks.values()]} == {**post, "walks": [card_hash(card) for card in post["walks"]]}:
            problems.append(f"nothing in it differs from revision {self.revision}")
        return problems + (answer_problems(post, self.post) if by == "agent" else [])

    # @spec WORK-RECORD-020, WORK-RECORD-021, WORK-RECORD-024
    def problem(self, event, post=None):
        """Why this event cannot come next, or None. post: that of the revision, for a `revised` event."""
        kind, name = event.get("kind"), event.get("walk")
        if not isinstance(kind, str) or kind not in {*WALK_EVENTS, *MACHINE_EVENTS, *EPIC_EVENTS, *BESIDE}:
            return "there is no such kind of event"
        about_walk = kind in WALK_EVENTS or kind in MACHINE_EVENTS or kind in ABOUT_A_CARD or kind == "noted" and "walk" in event
        adds = WALK_EVENTS[kind][0] if kind in WALK_EVENTS else MACHINE_EVENTS[kind][0] if kind in MACHINE_EVENTS else {"noted": NOTE, **ABOUT_A_CARD}.get(kind) or EPIC_EVENTS[kind]
        if kind == "approved" and not set(event) & (set(CHOSEN) - set(OLD_CHOSEN)):  # @spec WORK-RECORD-046
            adds = {key: right for key, right in adds.items() if key == "approval" or key in OLD_CHOSEN}
        keys = {"at", "kind", "by", *adds, *(["walk"] if about_walk else [])}
        more = MORE.get(kind, {}) if "mode" not in event or "way" in event else {}  # an approval of the first release has nothing more
        if set(event) - {key for key, right in more.items() if key in event and right(event[key])} != keys:
            return f"a {kind} event has the keys {', '.join(sorted(keys))}"
        if event["by"] not in WHO or not isinstance(event["at"], str) or not AT.fullmatch(event["at"]):
            return "by or at is not right"
        for key, right in adds.items():
            if not right(event[key]):
                why = text_problem(event[key]) if right is is_text else None
                return f"{key} {why or 'is not right'}"
        if event.get("review") == "own" and "skill" not in event:
            return "only a repo with a skill of its own has the review `own`"
        if about_walk and (not isinstance(name, str) or name not in self.walks):
            return f"{self.name} has no walk of that name"
        if (kind == "posted") != (not self.events):
            return "posted comes first, and once"
        if kind in ("noted", "posted"):
            return None
        if kind in ABOUT_A_CARD:
            return f"{self.name} is trashed" if self.over == "trashed" else None
        if kind == "restored":
            return None if self.over == "trashed" else f"{self.name} is not trashed"
        if self.over and not (self.over == "closed" and kind in MACHINE_EVENTS):
            return f"{self.name} is {self.over}"
        if kind in MACHINE_EVENTS:
            state = self.walks[name].machine
            return None if state in MACHINE_EVENTS[kind][1] else f"{name} has no change" if state is None else f"the change of {name} is {state}, and {kind} does not follow that"
        if kind in WALK_EVENTS:
            walk = self.walks[name]
            if walk.state not in WALK_EVENTS[kind][1]:
                return f"{name} is {walk.state}, and {kind} does not follow that"
            if kind in ("gathered", "landing") and self.lands != "together":  # @spec WORK-RECORD-070
                return f"the walks of {self.name} do not land together"
            if kind == "landing" and (left := [w for w in self.walks.values() if w is not walk and w.signed and w.state not in ("gathered", "merged")]):
                return f"{self.name} cannot land yet: {left[0].name} is {left[0].state}"
            if kind == "approved" and (asked := walk.open_questions()):
                return f"{name} has an open question on its card: {asked[0]}"
            if kind == "proposed" and not (why := walk.addendum_problem(event["changes"])):
                walks = [{**w.card, **event["changes"]} if w is walk else w.posted for w in self.walks.values()]
                why = "the epic's post would be larger than 64 KiB with it" if len(json.dumps({**self.post, "walks": walks}, ensure_ascii=False).encode()) > MAX_POST else None
            return why if kind == "proposed" else None
        if kind == "revised":
            if event["revision"] != self.revision + 1:
                return f"{self.name} is at revision {self.revision}"
            return "; ".join(self.revision_problems(post, event["by"])) or None
        if kind == "sent-back":
            return None if any(walk.state in APPROVABLE for walk in self.walks.values()) else f"no walk of {self.name} can be written anew: " + ", ".join(f"{w.name} is {w.state}" for w in self.walks.values())
        busy = [f"{w.name} is {w.state}" for w in self.walks.values() if w.state in RUNNING or w.state == "amending" and w.before == "running"]
        busy += [f"the change of {w.name} is {w.machine}" for w in self.walks.values() if w.machine in MACHINE_BUSY]  # @spec APPLY-053
        return f"it cannot be {kind} yet: {', '.join(busy)}" if busy else None

    def take(self, event, post=None):
        self.events.append(event)
        kind = event["kind"]
        if "walk" in event:
            self.walks[event["walk"]].take(event)
            if kind in WALK_EVENTS:
                self.back.discard(event["walk"])
            if kind == "amended":
                self.post, self.revision = {**self.post, "walks": [walk.posted for walk in self.walks.values()]}, self.revision + 1
            if kind == "approved":
                self.seen = self.terms()
        if kind in ("closed", "trashed"):
            self.over = kind
        elif kind == "restored":
            self.over = None
        elif kind == "sent-back":
            self.sent_back, self.seen = event["text"], self.terms()
            self.back = {walk.name for walk in self.walks.values() if walk.state in APPROVABLE}
            for walk in self.walks.values():
                walk.seen = walk.card
        elif kind == "revised":
            self.revise(post, event)

    # @spec WORK-RECORD-050, WORK-RECORD-054, WORK-RECORD-057
    def revise(self, post, event):
        there, before, owner = self.walks, self.terms(), event["by"] == "owner"
        self.walks = {}
        for card in post["walks"]:
            name = card["name"]
            walk, known = self.all.get(name) or Walk(card), name in self.seen["walks"]
            self.walks[name] = self.all[name] = walk
            old = walk.card
            if card_hash(card) != walk.sha256:
                walk.write_anew(card)
                walk.state = "posted"
            if name not in there and not known:
                walk.seen = walk.card if owner else None
            elif owner and walk.seen:
                walk.seen = seen_with(walk.seen, old, walk.card)
        self.post, self.revision = post, event["revision"]
        if owner:
            now = self.terms()
            gone, more = ([name for name in one if name not in other] for one, other in ((before["walks"], now["walks"]), (now["walks"], before["walks"])))
            self.seen = {**{key: now[key] if now[key] != before[key] else self.seen[key] for key in ("request", "done", "lands")},
                         "walks": [name for name in self.seen["walks"] if name not in gone and name not in more] + more}
        else:
            self.sent_back, self.back = None, set()


# @spec WORK-RECORD-058
def seen_with(seen, old, new):
    """What the owner has seen of a card once they have made the old one the new one: they saw what they changed, and nothing else by that."""
    now = {key: new[key] if new[key] != old[key] else seen[key] for key in new}
    given, before = ({(q["ask"], tuple(q["choices"])): q["answer"] for q in card["questions"]} for card in (new, old))
    if given.keys() == before.keys():  # they have only answered
        now["questions"] = [{**q, "answer": given.get((q["ask"], tuple(q["choices"])), q["answer"])} for q in seen["questions"]]
    return now


# ---- The folder ----

class Record:
    """The record below the state folder. With write=True, the default, this process is its one writer until close(). repos and machines are the names that
    new cards may give."""

    # @spec WORK-RECORD-045
    def __init__(self, state, write=True, repos=(LAB,), machines=(MAIN,)):
        self.folder, self.repos, self.machines = Path(state) / "record", repos, machines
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
        post = self.parse(data)
        problems = post_problems(post)
        problems += [] if problems else self.unknown(post) + answer_problems(post)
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

    def parse(self, data):
        self.writing()
        if len(data) > MAX_POST:
            raise Refused("a post is at most 64 KiB")
        try:
            post = strict_json(data)
            json.dumps(post, ensure_ascii=False).encode()  # half of a character's pair is no text
            return post
        except (ValueError, RecursionError) as e:
            raise Refused(f"the post is not valid JSON: {e}") from None

    # @spec WORK-RECORD-014
    def unknown(self, post, kept=()):
        """The repos and machines of new cards that this lab does not have."""
        cards = [card for card in post["walks"] if card_hash(card) not in kept]
        how = {"repo": "The owner names them in /etc/lid-homelab/config.toml, and restarts the desk after that", "machine": "The owner adds one with lid-homelab machine invite, on this machine"}
        return [f"walk {card['name']}: this lab has no {key} {card[key]}; it has {', '.join(there)}. {how[key]}" for card in cards
                for key, there in (("repo", self.repos), ("machine", self.machines)) if card[key] not in there]

    # @spec WORK-RECORD-050, WORK-RECORD-051, WORK-RECORD-056
    def revise(self, data, by, of):
        """Give an epic a new version of its post, which was made from the revision `of`. Returns the new one's number."""
        post = self.parse(data)
        if not isinstance(post, dict) or not is_name(post.get("name")):
            raise Refused("a post is a JSON object, with the epic's name")
        epic = self.sound(post["name"])
        if of != epic.revision:
            raise Refused(f"{epic.name} is at revision {epic.revision}, and this was made from revision {of}; look at what has changed since, and make it from that")
        event = {"at": now(), "kind": "revised", "by": by, "revision": epic.revision + 1}
        if epic.over:
            raise Refused(f"{epic.name} is {epic.over}")
        problems = epic.revision_problems(post, by) or self.unknown(post, {walk.sha256 for walk in epic.walks.values()})
        if problems:
            raise Refused(*problems)
        folder = self.path(epic.name) / "revisions"
        folder.mkdir(mode=0o700, exist_ok=True)
        new = folder / f".new-{secrets.token_hex(8)}"
        write_new(new, (json.dumps(post, indent=1, ensure_ascii=False) + "\n").encode())
        os.replace(new, folder / f"{event['revision']}.json")
        flush_folder(folder)
        flush_folder(folder.parent)
        self.add(epic.name, event, post)
        return event["revision"]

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
            problems = post_problems(post, old=True)
            if problems or post["name"] != name:
                return Epic(name, damaged=f"post.json: {problems[0] if problems else 'it has another name'}")
            data = (self.path(name) / "events.jsonl").read_bytes()
        except (OSError, ValueError, RecursionError) as e:
            return Epic(name, damaged=f"it cannot be read: {e}")
        epic = Epic(name, post)
        for number, line in enumerate(data.split(b"\n")[:-1], 1):  # what follows the last line end was cut short
            event, revised = None, None
            try:
                event = strict_json(line)
                if isinstance(event, dict) and event.get("kind") == "revised":
                    revised = strict_json((self.path(name) / f"revisions/{int(event['revision'])}.json").read_bytes())
                why = epic.problem(event, revised) if isinstance(event, dict) else "it is not an object"
            except (ValueError, KeyError, TypeError, RecursionError, OSError) as e:
                why = str(e) or type(e).__name__
            if why:
                return Epic(name, damaged=f"events.jsonl, line {number}: {why}" + (" (the revision)" if isinstance(event, dict) and event.get("kind") == "revised" else ""))
            epic.take(event, revised)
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
    def add(self, name, event, post=None):
        """Write one event, given without its time. Returns it as written."""
        return self.add_all(name, [event], post)[0]

    # @spec WORK-RECORD-048
    def add_all(self, name, events, post=None):
        """Write events that do not bear on each other, all or none."""
        self.writing()
        epic = self.sound(name)
        events = [{"at": now(), **event} for event in events]
        for event in events:
            why = epic.problem(event, post)
            if why:
                raise Refused(why)
        fd = os.open(self.path(name) / "events.jsonl", os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW)
        with os.fdopen(fd, "r+b", buffering=0) as f:
            data = f.read()
            whole = data.rfind(b"\n") + 1
            f.seek(whole)
            f.truncate()
            try:
                left = memoryview(b"".join(map(line_of, events)))
                while left:
                    left = left[f.write(left):]
                os.fsync(f.fileno())
            except OSError:
                f.truncate(whole)
                raise
        return events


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
