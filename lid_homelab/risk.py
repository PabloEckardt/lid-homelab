"""The desk's side of the risk check: what is to be judged, what the rules say of it, what the reader is asked, and the verdicts.

Every method is called with the desk's lock held. What is wanted of the reader is worked out from the record, so a restart loses nothing.
Design: docs/intent/risk/risk-design.md
"""
import hashlib
import json
import re
import sys
import time

from . import rules
from .apply import NEEDS, package_of
from .merge import NotTaken
from .record import Refused, card_hash, text_problem

MOST_TEXT = 400 * 1024
TOO_MUCH = f"There is more to read than the {MOST_TEXT // 1024} KiB that are read for risk."
MOST_REASON = 1000
LEASE = 300              # seconds that the reader has for an answer
AGAIN = (10, 40, 160, 300)
BAD = 3                  # times that the model was asked and gave nothing that could be used
LATE = 600               # seconds that work waits for a reading
FIRST = ("work", "change", "card")
APPROVABLE = ("posted", "failed", "stopped")
RISKS = {"low": "auto", "high": "manual"}
INDEX = re.compile(r"^index [0-9a-f]+\.\.[0-9a-f]+(?: \d+)?\n", re.M)  # never a line of a file: those begin with a sign or a blank


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode(errors="surrogatepass")).hexdigest()


class Reading:
    """Something the reader is to read: about is card, work or change; names maps the walks it is asked about to what is judged of each."""

    def __init__(self, about, epic, names, text, since):
        self.about, self.epic, self.names, self.text, self.since = about, epic, names, text, since
        self.id = digest(about, epic, names)
        self.due, self.tries, self.bad, self.problem = since, 0, 0, None


class Risk:
    def __init__(self, record, lab, own=(), clock=time.monotonic):
        """own: this lab's accounts and folders that decide about agents."""
        self.record, self.lab, self.own, self.clock = record, lab, tuple(own), clock
        self.wanted = {}    # id: Reading
        self.packages = {}  # merge commit: its package, or None when it cannot be read
        self.owners = {}    # commit: the owner's rules there
        self.current = {}   # (epic, walk, about): what is judged there now, under the owner's present rules
        self.began = {}     # (epic, walk, how often it was handed in): since when its work has waited
        self.news = False   # whether something was judged that the page has not been told of

    # @spec RISK-009
    def judge(self, epic, walk, about, of, verdict, reasons, model=None):
        self.record.add(epic, {"kind": "judged", "by": "desk", "walk": walk, "about": about, "of": of, "verdict": verdict, "reasons": reasons, "model": model})
        self.news = True

    # @spec RISK-029
    def now(self, epic, walk, about):
        """The verdict on a walk's card or its change as they are now and under the owner's present rules, or None."""
        of = self.current.get((epic, walk.name, about))
        return walk.verdict(about, of) if of else None

    def problem(self, epic, walk):
        """Why a reading about this walk has not come yet: a reason, "" when it is only on its way, or None when none is wanted."""
        found = [r for r in self.wanted.values() if r.epic == epic and walk in r.names]
        return (found[0].problem or "") if found else None

    # ---- What is judged ----

    @staticmethod
    def rules_at(lab, commit):
        """The owner's own rules for agents, or "" where the lab repo has none yet. NotTaken when they are there and cannot be read."""
        _, out = lab.git("cat-file", "--batch", "--follow-symlinks", data=f"{commit}:AGENTS.md\n".encode(), most=MOST_TEXT + 200)
        head, _, text = out.partition(b"\n")
        if found := re.fullmatch(rb"[0-9a-f]+ blob (\d+)", head):
            return text[:int(found[1])].decode(errors="replace")
        if head.endswith(b" missing") and not lab.git("ls-tree", commit, "--", "AGENTS.md")[1]:
            return ""
        raise NotTaken("AGENTS.md, which holds the owner's rules, cannot be read")

    def rules_now(self):
        """What gives the owner's rules on a branch. An agent can name any number of branches, so git is asked once for all that there are."""
        out = self.lab.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")[1]
        tips = {name.removeprefix("refs/heads/"): commit for commit, name in (line.split(" ", 1) for line in out.decode(errors="replace").splitlines())}
        self.owners = {commit: text for commit, text in self.owners.items() if commit in tips.values()}

        def on(branch):
            commit = tips.get(branch)
            if commit and commit not in self.owners:
                self.owners[commit] = self.rules_at(self.lab, commit)
            return self.owners[commit] if commit else ""
        return on

    def want(self, about, epic, names, owners, body, since=None):
        """Have these walks read, unless they are wanted already; or judge them, where the text is too much for anybody."""
        reading = Reading(about, epic.name, names, text_of(epic, names, owners, body), self.clock() if since is None else since)
        if len(reading.text.encode(errors="replace")) > MOST_TEXT:  # @spec RISK-015
            for name, of in names.items():
                self.judge(epic.name, name, about, of, "manual", [TOO_MUCH])
            return None
        return self.wanted.setdefault(reading.id, reading)

    # @spec RISK-001, RISK-004, RISK-021, RISK-028
    def sweep(self):
        """See to it that every card that can be approved and every change that can be applied has a verdict, or that it is wanted."""
        still = set()
        if not self.lab.is_there():  # such as on a disk that is not mounted yet: nobody knows the owner's rules then  @spec RISK-029
            self.wanted, self.current = {}, {}
            return
        try:
            rules_on, epics = self.rules_now(), self.record.epics()
        except (NotTaken, OSError) as e:
            print(f"nothing can be judged for risk now: {e}", file=sys.stderr)
            return
        for epic in epics:
            if epic.damaged or epic.over == "trashed":
                continue
            still |= {r.id for r in self.wanted.values() if r.about == "work" and r.epic == epic.name and not epic.over
                      and all(epic.walks[name].state == "checking" for name in r.names)}
            try:
                if not epic.over:
                    still |= self.cards(epic, rules_on)
                for walk in epic.walks.values():
                    if walk.machine in NEEDS:
                        still |= self.change(epic, walk, rules_on)
            except (NotTaken, Refused) as e:  # what was wanted still is, the rest is tried again, and other epics are seen to
                still |= {r.id for r in self.wanted.values() if r.epic == epic.name}
                print(f"the risk of {epic.name} cannot be judged now: {e}", file=sys.stderr)
        self.wanted = {i: r for i, r in self.wanted.items() if i in still}
        checking = {(e.name, w.name) for e in epics for w in e.walks.values() if w.state == "checking"}
        self.began = {key: since for key, since in self.began.items() if key[:2] in checking}

    def cards(self, epic, rules_on):
        asked = {}
        for walk in epic.walks.values():
            if walk.state not in APPROVABLE:
                continue
            into = walk.card["merge_into"]
            of = digest(epic.post["request"], epic.post["done"], card_hash(walk.card), rules_on(into))
            self.current[epic.name, walk.name, "card"] = of
            if walk.verdict("card", of):
                continue
            if found := rules.of_card(walk.card, self.own):
                self.judge(epic.name, walk.name, "card", of, "manual", found)
            else:
                asked.setdefault(into, {})[walk.name] = of
        return {r.id for into, names in asked.items() if (r := self.want("card", epic, names, rules_on(into), None))}

    def change(self, epic, walk, rules_on):
        commit = next(e["commit"] for e in walk.events if e["kind"] == "merged")
        if commit not in self.packages:
            try:
                self.packages[commit] = package_of(self.lab, epic.name, walk)
            except Refused:
                self.packages[commit] = None  # the page says what is wrong with it, and it cannot be applied
        package, owners = self.packages[commit], rules_on(walk.card["merge_into"])
        if package is None:
            return set()
        of = digest(package, owners)
        self.current[epic.name, walk.name, "change"] = of
        if walk.verdict("change", of):
            return set()
        change = json.loads(package)
        if found := rules.of_change(change, self.own):
            self.judge(epic.name, walk.name, "change", of, "manual", found)
            return set()
        reading = self.want("change", epic, {walk.name: of}, owners, scripts_of(change))
        return {reading.id} if reading else set()

    def subject(self, lab, walk, diff):
        """What is judged of work, and the owner's rules with it."""
        owners = self.rules_at(lab, f"refs/heads/{walk.card['merge_into']}")
        # git names the whole file's contents too, which others may have changed elsewhere; in bytes that are no text it is what tells two apart.
        same = diff if "\ufffd" in diff else INDEX.sub("", diff)
        return digest(card_hash(walk.card), same, owners), owners

    def standing(self, lab, walk, diff, cut):
        """What is known against this work now, for the owner to see. Asks for nothing, and is done without the desk's lock."""
        try:
            known = walk.verdict("work", self.subject(lab, walk, diff)[0])
        except NotTaken as e:  # the owner can see the work all the same
            return [*self.found_in_work(diff, cut), f"Its risk cannot be told: {e}."]
        return self.found_in_work(diff, cut) or (known["reasons"] if known and known["verdict"] == "manual" else [])

    # @spec RISK-003, RISK-012, RISK-015
    def found_in_work(self, diff, cut):
        # Looking takes time under the desk's lock, and what is more than this is for the owner in any case.
        found = rules.of_work(diff[:MOST_TEXT], self.own)
        return found + (["It changes more than can be shown at once."] if cut else [TOO_MUCH] if len(diff) > MOST_TEXT else [])

    # @spec RISK-002, RISK-005, RISK-006, RISK-008, RISK-025
    def work(self, epic, walk, diff, cut, held):
        """Reasons to hold work for its risk; [] when there is none; None while it is being read. held: whether another reason holds it."""
        of, owners = self.subject(self.lab, walk, diff)
        before = walk.verdict("work", of)
        if found := self.found_in_work(diff, cut):
            if not before:
                self.judge(epic.name, walk.name, "work", of, "manual", found)
            return found
        if not before and held:
            return []
        if not before:
            # The branch may have moved, and this then is another reading. The session has waited since it handed the work in.
            since = self.began.setdefault((epic.name, walk.name, sum(e["kind"] == "handed-in" for e in walk.events)), self.clock())
            reading = self.want("work", epic, {walk.name: of}, owners, [("the diff", diff)], since)
            if reading and self.clock() - reading.since < LATE:
                return None
            if reading:
                self.wanted = {i: r for i, r in self.wanted.items() if not (r.about == "work" and r.epic == epic.name and walk.name in r.names)}
                return ["Its risk could not be read" + (f": {reading.problem}" if reading.problem else " in time.")]
            before = self.record.epic(epic.name).walks[walk.name].verdict("work", of)  # just judged: it is too much to read
        return [] if before["verdict"] == "auto" else before["reasons"]

    def waits(self, epic, walk):
        """Whether the work of this walk is to be left alone, because its reading is on its way."""
        return any(r.about == "work" and r.epic == epic and walk in r.names and self.clock() - r.since < LATE for r in self.wanted.values())

    # ---- The reader ----

    # @spec RISK-024, RISK-027
    def offer(self):
        """The next thing to read, or None."""
        self.sweep()
        now = self.clock()
        due = [r for r in self.wanted.values() if r.due <= now]
        if not due:
            return None
        reading = min(due, key=lambda r: (FIRST.index(r.about), r.since))
        reading.due = now + LEASE
        return {"id": reading.id, "about": reading.about, "walks": list(reading.names), "text": reading.text}

    def wait_for(self, reading, problem):
        reading.problem = problem
        reading.due = self.clock() + AGAIN[min(reading.tries, len(AGAIN) - 1)]
        reading.tries += 1

    # @spec RISK-006, RISK-022, RISK-023, RISK-026
    def read(self, number, found, model):
        """Take an answer: found is a list of {walk, risk, reason}."""
        reading = self.wanted.get(number)
        if reading is None:
            raise Refused("nobody waits for this reading any more")
        why = answer_problem(found, reading.names)
        if why:
            self.useless(reading, f"The model's answer could not be used: {why}.", model)
            raise Refused(f"this answer cannot be used: {why}")
        del self.wanted[number]
        for one in found:
            self.judge(reading.epic, one["walk"], reading.about, reading.names[one["walk"]], RISKS[one["risk"]], [one["reason"]], model)

    # @spec RISK-023
    def useless(self, reading, problem, model):
        """The model was asked, which costs the owner, and it was for nothing."""
        reading.bad += 1
        if reading.bad < BAD:
            return self.wait_for(reading, problem)
        del self.wanted[reading.id]
        for name, of in reading.names.items():
            self.judge(reading.epic, name, reading.about, of, "manual", [f"The model that reads for risk was asked {BAD} times and gave no answer that could be used. The last time: {problem}"], model)

    # @spec RISK-024
    def unread(self, number, problem, asked, model):
        """There is no answer. asked: whether the model was asked at all, as far as the reader can tell."""
        if reading := self.wanted.get(number):
            self.useless(reading, problem, model) if asked else self.wait_for(reading, problem)


def answer_problem(found, names):
    """Why an answer is none, or None."""
    if not isinstance(found, list) or not all(isinstance(one, dict) and set(one) == {"walk", "risk", "reason"} for one in found):
        return "it is not a list of objects with walk, risk and reason"
    if not all(isinstance(one["walk"], str) for one in found) or sorted(one["walk"] for one in found) != sorted(names):
        return "it is not about the walks that were asked about, each once"
    if any(one["risk"] not in ("low", "high") for one in found):
        return "a risk is low or high"
    for one in found:
        if why := text_problem(one["reason"]) or (len(one["reason"]) > MOST_REASON and f"is longer than {MOST_REASON} characters"):
            return f"a reason {why}"
    return None


# @spec RISK-020
def text_of(epic, names, owners, body):
    """What the reader is given; body: [(what, text)] of what is judged beside the cards. The marks around each part hold a number that nobody who
    wrote a part could know, since it is made from all of them."""
    parts = [("the owner's rules", owners.strip() or "(none)"), ("what the owner asked for", f"{epic.post['request']}\n\nDone when: {epic.post['done']}"),
             ("the cards", json.dumps([epic.walks[name].card for name in names], indent=1, ensure_ascii=False)), *(body or [])]
    mark = digest(parts)[:16]
    return "\n\n".join([f"The mark of this text is {mark}.", *(f"[{mark} begins: {what}]\n{text}\n[{mark} ends: {what}]" for what, text in parts), f"Walks to judge: {', '.join(names)}\n"])


def scripts_of(change):
    """The parts of a change for the machine, each by itself: a script can hold a line that looks like the head of another."""
    return [("the files it lists as touched", "\n".join(change["touches"]) or "(none is listed, so nothing is saved first)"),
            *((f"the script {name}", change[name] if change[name].strip() else "(empty)") for name in ("do", "check", "undo")),
            *((f"the used file {path}{', a program' if file['program'] else ''}", file["text"]) for path, file in change["files"].items())]
