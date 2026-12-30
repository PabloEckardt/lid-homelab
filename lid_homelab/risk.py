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
from .merge import Lab, NotTaken
from .record import APPROVABLE, LAB, SINCE, TO_AUTO, Refused, text_problem

MOST_TEXT = 400 * 1024
TOO_MUCH = f"There is more to read than the {MOST_TEXT // 1024} KiB that are read for risk."
MOST_REASON = 1000
LEASE = 300              # seconds that the reader has for an answer
AGAIN = (10, 40, 160, 300)
BAD = 3                  # times that the model was asked and gave nothing that could be used
LATE = 600               # seconds that work waits for a reading
FIRST = ("work", "change", "card", "way")
ASKED = (*APPROVABLE, "amending")  # the states in which the owner is to decide on a card
RISKS = {"low": "auto", "high": "manual"}
INDEX = re.compile(r"^index [0-9a-f]+\.\.[0-9a-f]+(?: \d+)?\n", re.M)  # never a line of a file: those begin with a sign or a blank


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode(errors="surrogatepass")).hexdigest()


class Reading:
    """Something the reader is to read: about is card, work or change, or way, for what would make a card auto; names maps the walks it is asked about to what
    is judged of each."""

    def __init__(self, about, epic, names, text, since):
        self.about, self.epic, self.names, self.text, self.since = about, epic, names, text, since
        self.id = digest(about, epic, names)
        self.due, self.tries, self.bad, self.problem = since, 0, 0, None


class Risk:
    def __init__(self, record, labs, own=(), clock=time.monotonic):
        """labs: {name: Lab} of every repo; own: this lab's accounts and folders that decide about agents."""
        self.record, self.labs, self.own, self.clock = record, labs, tuple(own), clock
        self.wanted = {}    # id: Reading
        self.packages = {}  # (epic, walk, merge commit): its package, or None when it cannot be read
        self.owners = {}    # (repo, commit): the rules for agents there
        self.current = {}   # (epic, walk, about): what is judged there now, under the owner's present rules, and for a card its SHA-256
        self.began = {}     # (epic, walk, how often it was handed in): since when its work has waited
        self.news = False   # whether something was judged that the page has not been told of
        self.tips, self.absent = {}, {}  # {repo: {branch: its commit}, or None where it is not to be used}, {repo: why}, as far as cards are for it
        self.no_way = set()  # what the model gave no usable way for

    # @spec RISK-009
    def judge(self, epic, walk, about, of, verdict, reasons, model=None):
        self.record.add(epic, {"kind": "judged", "by": "desk", "walk": walk, "about": about, "of": of, "verdict": verdict, "reasons": reasons, "model": model})
        self.news = True

    # @spec RISK-029
    def now(self, epic, walk, about):
        """The verdict on a walk's card or its change as they are now and under the owner's present rules, or None."""
        of, card = self.current.get((epic, walk.name, about), (None, None))
        return walk.verdict(about, of) if of and card in (None, walk.in_question[1]) else None

    @staticmethod
    def advice(walk, of):
        """What the model said would make its card automatic, where the verdict is on exactly that content, or None."""
        return next((e for e in reversed(walk.events) if e["kind"] == "advised" and e["of"] == of), None)

    # @spec RISK-035, RISK-038
    def way(self, epic, walk):
        """What would make a walk's card automatic: {way, text}, with way None while it is being looked for; or None where there is nothing to say."""
        verdict = self.now(epic, walk, "card")
        if walk.state not in APPROVABLE or not verdict or verdict["verdict"] != "manual":
            return None
        if verdict["model"]:
            said = self.advice(walk, verdict["of"])
            return {"way": said["way"], "text": said["text"]} if said else None if verdict["of"] in self.no_way else {"way": None, "text": ""}
        card = walk.in_question[0]
        risky = [path for path in card["scope"] if rules.of_card({"scope": [path]}, self.own)]
        others = [path for path in card["scope"] if path not in risky and not path.lower().endswith(rules.DOCUMENTS)]
        if not risky:
            return None
        if not others:
            return {"way": "none", "text": "What this walk changes is always for you to guide."}
        return {"way": "split", "text": f"What needs you is {', '.join(risky)}. With that in a small walk of its own, the risk of the rest would be judged by itself: {', '.join(others)}."}

    def problem(self, epic, walk):
        """Why a reading about this walk has not come yet: a reason, "" when it is only on its way, or None when none is wanted."""
        found = [r for r in self.wanted.values() if r.epic == epic and walk in r.names and r.about != "way"]
        return (found[0].problem or "") if found else None

    # ---- What is judged ----

    @staticmethod
    def rules_at(lab, commit):
        """What a repo's AGENTS.md says there, or "" where it has none. NotTaken when it is there and cannot be read."""
        _, out = lab.git("cat-file", "--batch", "--follow-symlinks", data=f"{commit}:AGENTS.md\n".encode(), most=MOST_TEXT + 200)
        head, _, text = out.partition(b"\n")
        if found := re.fullmatch(rb"[0-9a-f]+ blob (\d+)", head):
            return text[:int(found[1])].decode(errors="replace")
        if head.endswith(b" missing") and not lab.git("ls-tree", commit, "--", "AGENTS.md")[1]:
            return ""
        raise NotTaken("AGENTS.md, which holds the owner's rules, cannot be read")

    @staticmethod
    def head(lab):
        """What is checked out in a repo, or None before its first commit."""
        code, out = lab.git("rev-parse", "--verify", "--quiet", "HEAD^{commit}", ok=(0, 1, 128))
        return None if code else out.decode().strip()

    # @spec RISK-032
    def rules_now(self):
        """What gives the rules for a card: (the owner's own, what another repo that it is for asks besides), or None where the lab repo or that one is
        not there: nobody knows the rules then, such as on a disk that is not mounted yet. An agent can name any number of branches, so git is asked
        once in each repo for all that there are."""
        tips, absent = self.tips, self.absent = {}, {}

        def tips_of(name):
            if name not in tips:
                lab = self.labs.get(name)
                if why := f"the config has no repo {name}" if lab is None else f"there is no repo at {lab.repo}" if not lab.is_there() else lab.problem():
                    tips[name], absent[name] = None, why
                else:
                    out = lab.git("for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")[1]
                    tips[name] = {ref.removeprefix("refs/heads/"): commit for commit, ref in (line.split(" ", 1) for line in out.decode(errors="replace").splitlines())}
                    self.owners = {key: text for key, text in self.owners.items() if key[0] != name or key[1] in tips[name].values()}
            return tips[name]

        def on(name, branch=None):
            """The rules on a branch, or on what is checked out."""
            commit = tips_of(name).get(branch) if branch else self.head(self.labs[name])
            if commit and (name, commit) not in self.owners:
                self.owners[name, commit] = self.rules_at(self.labs[name], commit)
            return self.owners[name, commit] if commit else ""

        def rules_on(card):
            if None in (tips_of(LAB), tips_of(card["repo"])):
                return None
            return (on(LAB, card["merge_into"]), "") if card["repo"] == LAB else (on(LAB), on(card["repo"], card["merge_into"]))
        return rules_on

    def rules_for(self, lab, card):
        """The same for work on this card, which goes into the repo that lab is."""
        there = self.rules_at(lab, f"refs/heads/{card['merge_into']}")
        if card["repo"] == LAB:
            return there, ""
        house = Lab(self.labs[LAB].repo)
        commit = self.head(house)
        return self.rules_at(house, commit) if commit else "", there

    def want(self, about, epic, names, owners, body, since=None, beside=()):
        """Have these walks read, unless they are wanted already; or judge them, where the text is too much for anybody."""
        reading = Reading(about, epic.name, names, text_of(epic, names, owners, body, beside), self.clock() if since is None else since)
        if len(reading.text.encode(errors="replace")) > MOST_TEXT:  # @spec RISK-015
            if about == "way":
                self.no_way |= set(names.values())
                return None
            for name, of in names.items():
                self.judge(epic.name, name, about, of, "manual", [TOO_MUCH])
            return None
        return self.wanted.setdefault(reading.id, reading)

    # @spec RISK-001, RISK-004, RISK-021, RISK-028
    def sweep(self):
        """See to it that every card that can be approved and every change that can be applied has a verdict, or that it is wanted."""
        still, rules_on = set(), self.rules_now()
        try:
            epics = self.record.epics()
        except OSError as e:
            print(f"nothing can be judged for risk now: {e}", file=sys.stderr)
            return
        for epic in epics:
            if epic.damaged or epic.over == "trashed":
                continue
            try:
                if not epic.over:
                    still |= {r.id for r in self.wanted.values() if r.about == "work" and r.epic == epic.name
                              and all(w in epic.walks and epic.walks[w].state == "checking" and rules_on(epic.walks[w].card) for w in r.names)}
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

    # @spec RISK-021, RISK-029, RISK-030
    def cards(self, epic, rules_on):
        asked, ways, unread, all_cards = {}, {}, set(), sorted((walk.name, walk.in_question[1]) for walk in epic.walks.values())  # each is judged beside the others
        for walk in epic.walks.values():
            card, sha256 = walk.in_question
            try:
                owners = rules_on(card)
            except (NotTaken, Refused) as e:  # and it has no verdict, while the others have theirs  @spec RISK-033
                print(f"the risk of {epic.name}/{walk.name} cannot be judged now: {e}", file=sys.stderr)
                unread.add(walk.name)
                owners = None
            if owners is None:
                self.current.pop((epic.name, walk.name, "card"), None)
            if owners is None or walk.state not in ASKED:
                continue
            of = digest(epic.asked, sha256, all_cards, owners, *([epic.lands] if epic.lands != "each" else []))
            self.current[epic.name, walk.name, "card"] = of, sha256
            if before := walk.verdict("card", of):
                if walk.state in APPROVABLE and before["verdict"] == "manual" and before["model"] and of not in self.no_way and not self.advice(walk, of):
                    ways.setdefault((card["repo"], card["merge_into"]), (owners, {}))[1][walk.name] = of, before["reasons"]
                continue
            if found := rules.of_card(card, self.own):
                self.judge(epic.name, walk.name, "card", of, "manual", found)
            else:
                asked.setdefault((card["repo"], card["merge_into"]), (owners, {}))[1][walk.name] = of
        wants = [self.want("card", epic, names, owners, None) for owners, names in asked.values()]
        for owners, names in () if any(wants) else ways.values():  # @spec RISK-036
            others = [walk for walk in epic.walks.values() if walk.name not in names]
            body = [*([("the epic's other cards", cards_of(others))] if others else []),
                    *((f"why the card of {name} is not automatic", "\n".join(reasons)) for name, (_, reasons) in names.items())]
            wants.append(self.want("way", epic, {name: of for name, (of, _) in names.items()}, owners, body))
        return ({reading.id for reading in wants if reading}
                | {r.id for r in self.wanted.values() if r.about == "card" and r.epic == epic.name and unread & set(r.names)})  # what was wanted still is

    def change(self, epic, walk, rules_on):
        key, owners = (epic.name, walk.name, walk.last("merged")["commit"]), rules_on(walk.card)
        if owners is None:
            self.current.pop((epic.name, walk.name, "change"), None)
            return set()
        if key not in self.packages:
            try:
                self.packages[key] = package_of(self.labs[walk.card["repo"]], epic.name, walk)
            except Refused:
                self.packages[key] = None  # the page says what is wrong with it, and it cannot be applied
        package = self.packages[key]
        if package is None:
            return set()
        of = digest(package, owners)
        self.current[epic.name, walk.name, "change"] = of, None
        if walk.verdict("change", of):
            return set()
        change = json.loads(package)
        if found := rules.of_change(change, self.own):
            self.judge(epic.name, walk.name, "change", of, "manual", found)
            return set()
        reading = self.want("change", epic, {walk.name: of}, owners, scripts_of(change))
        return {reading.id} if reading else set()

    def subject(self, lab, walks, diff):
        """What is judged of work, and the rules with it. walks: the one that hands it in, and those that land with it."""
        owners = self.rules_for(lab, walks[0].card)
        # git names the whole file's contents too, which others may have changed elsewhere; in bytes that are no text it is what tells two apart.
        same = diff if "\ufffd" in diff else INDEX.sub("", diff)
        return digest([walk.sha256 for walk in walks], same, owners), owners

    def standing(self, lab, walks, diff, cut):
        """What is known against this work now, for the owner to see. Asks for nothing, and is done without the desk's lock."""
        try:
            known = walks[0].verdict("work", self.subject(lab, walks, diff)[0])
        except NotTaken as e:  # the owner can see the work all the same
            return [*self.found_in_work(diff, cut), f"Its risk cannot be told: {e}."]
        return self.found_in_work(diff, cut) or (known["reasons"] if known and known["verdict"] == "manual" else [])

    # @spec RISK-003, RISK-012, RISK-015
    def found_in_work(self, diff, cut):
        # Looking takes time under the desk's lock, and what is more than this is for the owner in any case.
        found = rules.of_work(diff[:MOST_TEXT], self.own)
        return found + (["It changes more than can be shown at once."] if cut else [TOO_MUCH] if len(diff) > MOST_TEXT else [])

    # @spec RISK-002, RISK-005, RISK-006, RISK-008, RISK-025, RISK-031
    def work(self, lab, epic, walks, diff, cut, held):
        """Reasons to hold work for its risk; [] when there is none; None while it is being read. walks: the one that hands it in, and those that land
        with it; held: whether another reason holds it."""
        walk = walks[0]
        of, owners = self.subject(lab, walks, diff)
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
            reading = self.want("work", epic, {walk.name: of}, owners, [("the diff", diff)], since, walks[1:])
            if reading and self.clock() - reading.since < LATE:
                return None
            if reading:
                self.wanted = {i: r for i, r in self.wanted.items() if not (r.about == "work" and r.epic == epic.name and walk.name in r.names)}
                return ["Its risk could not be read" + (f": {reading.problem}" if reading.problem else " in time.")]
            before = self.record.epic(epic.name).walks[walk.name].verdict("work", of)  # just judged: it is too much to read
        return [] if before["verdict"] == "auto" else before["reasons"]

    def is_reading(self, epic):
        """Whether something about the cards of this epic is still to be read, and is on its way."""
        return any(r.epic == epic and r.about in ("card", "way") and not r.problem for r in self.wanted.values())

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
        why = (way_problem if reading.about == "way" else answer_problem)(found, reading.names)
        if why:
            self.useless(reading, f"The model's answer could not be used: {why}.", model)
            raise Refused(f"this answer cannot be used: {why}")
        del self.wanted[number]
        for one in found:
            if reading.about == "way":
                self.record.add(reading.epic, {"kind": "advised", "by": "desk", "walk": one["walk"], "of": reading.names[one["walk"]], "way": one["way"], "text": one["text"], "model": model})
                self.news = True
                continue
            self.judge(reading.epic, one["walk"], reading.about, reading.names[one["walk"]], RISKS[one["risk"]], [one["reason"]], model)

    # @spec RISK-023
    def useless(self, reading, problem, model):
        """The model was asked, which costs the owner, and it was for nothing."""
        reading.bad += 1
        if reading.bad < BAD:
            return self.wait_for(reading, problem)
        del self.wanted[reading.id]
        self.no_way |= set(reading.names.values())  # @spec RISK-037
        if reading.about == "way":
            return
        for name, of in reading.names.items():
            self.judge(reading.epic, name, reading.about, of, "manual", [f"The model that reads for risk was asked {BAD} times and gave no answer that could be used. The last time: {problem}"], model)

    # @spec RISK-024
    def unread(self, number, problem, asked, model):
        """There is no answer. asked: whether the model was asked at all, as far as the reader can tell."""
        if reading := self.wanted.get(number):
            self.useless(reading, problem, model) if asked else self.wait_for(reading, problem)


# @spec RISK-036
def way_problem(found, names):
    """Why an answer to what would make cards automatic is none, or None."""
    if not isinstance(found, list) or not all(isinstance(one, dict) and set(one) == {"walk", "way", "text"} for one in found):
        return "it is not a list of objects with walk, way and text"
    if not all(isinstance(one["walk"], str) for one in found) or sorted(one["walk"] for one in found) != sorted(names):
        return "it is not about the walks that were asked about, each once"
    if any(one["way"] not in TO_AUTO for one in found):
        return f"a way is one of {', '.join(TO_AUTO)}"
    return next((f"a text {why}" for one in found if (why := text_problem(one["text"]) or (len(one["text"]) > MOST_REASON and f"is longer than {MOST_REASON} characters"))), None)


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


def cards_of(walks):
    """Cards as the model is given them, without what is usual."""
    return json.dumps([{key: value for key, value in walk.in_question[0].items() if key not in SINCE or value != SINCE[key]} for walk in walks], indent=1, ensure_ascii=False)


TOGETHER = ", whose work reaches its branch all at once, and not before that of the last of them is done"


# @spec RISK-020, RISK-034
def text_of(epic, names, owners, body, beside=()):
    """What the reader is given; owners: the owner's rules, and what another repo asks; body: [(what, text)] of what is judged beside the cards; beside: the
    walks that land with the one that is asked about. The marks around each part hold a number that nobody who wrote a part could know, since it is made
    from all of them."""
    parts = [("the owner's rules", owners[0].strip() or "(none)"), ("what the owner asked for", f"{epic.post['request']}\n\nDone when: {epic.post['done']}"),
             (f"the cards{TOGETHER if epic.lands == 'together' and not beside else ''}", cards_of(epic.walks[name] for name in names)), *([("the cards of the walks whose work lands with it, which the owner approved as one", cards_of(beside))] if beside else []),
             *([("what the repo itself asks of agents, which can ask for more care and never for less", owners[1].strip())] if owners[1].strip() else []), *(body or [])]
    mark = digest(parts)[:16]
    return "\n\n".join([f"The mark of this text is {mark}.", *(f"[{mark} begins: {what}]\n{text}\n[{mark} ends: {what}]" for what, text in parts), f"Walks to judge: {', '.join(names)}\n"])


def scripts_of(change):
    """The parts of a change for the machine, each by itself: a script can hold a line that looks like the head of another."""
    return [("the files it lists as touched", "\n".join(change["touches"]) or "(none is listed, so nothing is saved first)"),
            *((f"the script {name}", change[name] if change[name].strip() else "(empty)") for name in ("do", "check", "undo")),
            *((f"the used file {path}{', a program' if file['program'] else ''}", file["text"]) for path, file in change["files"].items())]
