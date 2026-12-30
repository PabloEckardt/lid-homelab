"""The desk's half of the runner: what may start, what the hands do next, and what becomes of work handed in.

Every answer is worked out from the record, so nothing is lost when the desk is restarted.
Design: docs/intent/work/runner/runner-design.md
"""
import calendar
import collections
import contextlib
import shlex
import sys
import time

from . import report
from .apply import change_of, folder_of, problems_of
from .approval import handed_in
from .config import OWN_WAY
from .merge import Lab, Moved, NotTaken, full, gathering, overlaps
from .preflight import Preflight
from .record import BESIDE, LAB, MAIN, Refused
from .review import LAST, reviews_of
from .risk import Risk
from .wire import FORM

AT_ONCE = 3
STILL = 60      # seconds a screen stands still before its session is taken to be idle
QUIET = 600     # and before the owner is told
AWAY = 180      # seconds without a word from a machine's hands
DAY = 86400     # how long the branch of work that has landed is left there, for what lands it to be done with it
BUSY = ("running", "waiting", "checking")
TRIES = 3
HAND_INS = 50   # of a walk since it was started, or its card was last changed; one that needs more goes round in a circle


class Runner:
    """Every method but hand_in, take and look is called with the desk's lock held."""

    def __init__(self, record, approval, labs, own=(), clock=time.monotonic, ways=None):
        """labs: {name: Lab} of the repos that cards may name, and ways: {name: what the config says of its own way}. The machines that they may name are the record's."""
        self.record, self.approval, self.labs, self.risk = record, approval, labs, Risk(record, labs, own)
        self.ways = ways or {}
        self.preflight = Preflight(record, labs, lambda: (self.risk.tips, self.risk.absent), away=self.away, way_of=self.way_of)
        approval.way_on = self.signed_way
        approval.verdict_on = lambda epic, walk: self.risk.now(epic, walk, "card")
        approval.preflight_on = lambda epic, walk: self.preflight.shows(epic, walk)["value"]
        self.told = {}       # (epic, walk): how many of its events the session knew when it was last answered
        self.waiting = {}    # (epic, walk): how many commands wait on the desk now
        self.blocked = {}    # (epic, walk): what the owner has to put right before it can start
        self.quiet = set()   # walks whose session has shown nothing new for a while
        self.looked = {}     # (epic, walk): (the desk's merge, where its branch stood when it was looked for there), of work that the owner lands
        self.unseen = {}     # (epic, walk): why it cannot be looked for
        self.tidied = set()  # (branch, merge) of the desk's own branches that are gone, or are not the desk's any more
        self.clock = clock
        self.begun = clock()
        self.heard = {}      # {machine: when its hands last asked for anything}
        self.older = set()   # machines whose hands speak another form of requests

    @property
    def lab(self):
        """The lab repo."""
        return self.labs[LAB]

    # @spec WORK-RUNNER-010, WORK-RUNNER-012
    def lab_of(self, walk):
        """The repo that a walk is for. NotTaken when it is not to be used."""
        lab = self.labs.get(walk.card["repo"])
        why = f"the config has no repo {walk.card['repo']}" if lab is None else lab.problem()
        if why:
            raise NotTaken(why)
        return lab

    # ---- A repo's own way ----

    def way_of(self, card):
        """What the config says now of the own way of a card's repo, None for what it does not say."""
        return {key: self.ways.get(card["repo"], {}).get(key) for key in OWN_WAY}

    # @spec WORK-APPROVAL-037
    def signed_way(self, card):
        """What the owner signs of it."""
        way = self.way_of(card)
        return {"way": "branch" if way["landing"] else "merge", **({"skill": way["skill"]} if way["skill"] else {})}

    # @spec WORK-WAYS-020
    def hands_over(self, whole):
        """Whether the work of these walks is for the owner to land. The desk may always do less than was agreed to, and never more."""
        return any((w.agreed or {}).get("way") == "branch" or self.way_of(w.card)["landing"] for w in whole)

    # @spec WORK-WAYS-005, WORK-WAYS-006
    def skill_problem(self, lab, epic, walk):
        """Why a walk cannot start by the repo's skill that it was approved with, or None."""
        if not (skill := walk.agreed.get("skill")):
            return None
        into, folder = walk.card["merge_into"], f".claude/skills/{skill}"
        tip = lab.tip(into)
        start = self.last_gathered(epic) or tip
        if report.text_in(lab, start, f"{folder}/SKILL.md") is None:
            return f"it was approved with the skill {skill}, and {into} has no {folder}/SKILL.md"
        if walk.agreed["review"] == "own" and start != tip and report.blob(lab, start, folder) != report.blob(lab, lab.text("merge-base", start, tip), folder):
            return f"the gathered work of its epic has changed its skill, {folder}, which says how it is reviewed. Look at that change, and approve this walk with another kind of review"
        return None

    # @spec WORK-WAYS-025, WORK-WAYS-026, WORK-WAYS-029, WORK-WAYS-043
    def see_landed(self, epic, walk):
        """Look for work that the owner lands on the branch that it is for, once that has moved."""
        key, made = (epic.name, walk.name), walk.last("handed-over")["commit"]
        try:
            lab = self.lab_of(walk)
            tip = lab.tip(walk.card["merge_into"])
        except NotTaken as e:
            self.looked.pop(key, None)
            self.unseen[key] = str(e)
            return
        try:
            if self.looked.get(key) != (made, tip):
                self.looked[key] = made, tip  # first, so that what fails is not tried again and again, with everything waiting for it
                self.unseen.pop(key, None)
                if landed := lab.landed_at(made, tip, self.record.folder.parent):
                    self.write_merged(lab, epic, walk, made, landed)
        except Exception as e:  # one walk's work does not keep the others waiting
            self.unseen[key] = str(e) if isinstance(e, NotTaken) else f"{type(e).__name__}: {e}"

    # @spec WORK-WAYS-023, WORK-WAYS-024, WORK-WAYS-026
    def to_land(self, epic, walk):
        """What the owner has to know to land a walk's work: {"text", "how": what the config says of it, or None}."""
        event, into, key = walk.last("handed-over"), walk.card["merge_into"], (epic.name, walk.name)
        landing, lab = self.way_of(walk.card)["landing"], self.labs.get(walk.card["repo"])
        said = [f"Its work is on the branch {event['branch']}" + (f" of {lab.repo}" if lab else "") + f", for you to land on {into}."]
        said.append(f"This page sees by itself when {into} has it. Where it lands in another copy of the repo, pull {into} here afterwards.")
        if key in self.unseen:
            said.append(f"It cannot be looked for now: {self.unseen[key]}.")
        elif key in self.looked and self.moved(lab, *self.looked[key]):
            said.append(f"{into} has moved since, and the work was not found in it. If it has landed, and was changed on the way or since, say so here.")
        return {"text": "\n".join(said), "how": landing and landing.replace("{branch}", event["branch"])}

    @staticmethod
    def moved(lab, made, tip):
        """Whether a branch that stands at tip has moved since work was handed over by this merge."""
        return lab is not None and lab.text("rev-parse", "--verify", "--quiet", f"{made}^1", ok=(0, 1, 128)) != tip

    # @spec WORK-WAYS-027, WORK-WAYS-028
    def landed(self, name, walk, seen):
        """The owner says that work has landed, whatever the branch looks like."""
        epic, found = self.walk(name, walk)
        if seen != len(found.events):
            raise Refused("something has happened since your page showed this; look again")
        if found.state != "to-land":
            raise Refused(f"{walk} is {found.state}, and its work is not for you to land")
        lab, made, into = self.lab_of(found), found.last("handed-over")["commit"], found.card["merge_into"]
        tip = lab.tip(into)
        if not self.moved(lab, made, tip):
            raise Refused(f"{into} has not moved since the work was handed over. Where it has landed in another copy of the repo, pull {into} here first")
        self.write_merged(lab, epic, found, made, tip, by="owner")

    # @spec WORK-WAYS-031
    def tidy(self):
        """Remove the desk's own branches that nobody is to land any more."""
        for epic in self.record.epics():
            for walk in epic.all.values() if not epic.damaged else ():
                over = [e for e in walk.events if e["kind"] == "handed-over"]
                merged = walk.last("merged") if walk.state == "merged" else None
                if merged and calendar.timegm(time.strptime(merged["at"], "%Y-%m-%dT%H:%M:%SZ")) > time.time() - DAY:
                    continue
                for event in over[:-1] if walk.state == "to-land" else over:
                    key = event["branch"], event["commit"]
                    if key not in self.tidied:
                        with contextlib.suppress(NotTaken):
                            if self.lab_of(walk).drop(*key):
                                self.tidied.add(key)

    # ---- The machines ----

    def hear(self, machine, form=None):
        """Note that a machine's hands have asked for something, and in which form where they said so. Whether that changes what `away` says."""
        before = self.away(machine)
        self.heard[machine] = self.clock()
        if form is not None:
            (self.older.discard if form == FORM else self.older.add)(machine)
        return self.away(machine) != before

    # @spec WORK-RUNNER-084
    def away(self, machine):
        """Why a machine does nothing for its walks now, or None."""
        if machine not in self.record.machines:
            return f"the config has no machine {machine} any more. Add it again, or stop the walk"
        if machine in self.older:
            return f"{machine} has another version of lid-homelab than this machine. Run install.sh there from the same version as here"
        if self.clock() - self.heard.get(machine, self.begun) > AWAY:
            return (f"Nothing has been heard from {machine} for more than {AWAY // 60} minutes. Is it on, and does it reach this machine? Look there with: systemctl status lid-homelab-hands"
                    if machine != MAIN else f"The service that runs agents' sessions has asked for nothing for more than {AWAY // 60} minutes. Look at it with: systemctl status lid-homelab-hands")
        return None

    # ---- Walks that land together ----

    @staticmethod
    def gathers(epic, walk):
        """Whether finished work of this walk goes to what its epic has gathered, and not to its branch."""
        return epic.lands == "together" and not walk.lands

    @staticmethod
    def landing(epic, walk):
        """The walks whose work a walk brings to its branch: itself, and for the one that lands its epic all others whose work is gathered."""
        order = {e["walk"]: n for n, e in enumerate(epic.events) if e["kind"] == "gathered"}
        others = [w for w in epic.walks.values() if w.gathered and w is not walk] if walk.lands else []
        return [walk, *sorted(others, key=lambda w: order[w.name])]

    # @spec WORK-RUNNER-071, WORK-RUNNER-074
    @staticmethod
    def refs(epic, walk):
        """What a walk is given: first what it starts from, last what its work goes into."""
        into = walk.card["merge_into"]
        if epic.lands != "together":
            return [into]
        return [gathering(epic.name), *([into] if walk.lands else [])]

    # @spec WORK-RUNNER-073
    def land(self, name):
        """Have the walk that was gathered last land its epic, once nothing else is waited for."""
        epic = self.record.sound(name)
        left = [w for w in epic.walks.values() if w.state != "merged" and (w.signed or w.gathered)]
        if epic.lands == "together" and not epic.over and left and all(w.state == "gathered" for w in left):
            last = next(e["walk"] for e in reversed(epic.events) if e["kind"] == "gathered" and epic.walks.get(e["walk"]) in left)
            self.add(name, last, "landing")

    def walk(self, epic, name):
        found = self.record.sound(epic)
        if name not in found.walks:
            raise Refused(f"{epic} has no walk {str(name)[:60]}")
        return found, found.walks[name]

    def add(self, epic, walk, kind, by="desk", **more):
        return self.record.add(epic, {"kind": kind, "by": by, "walk": walk, **more})

    # ---- What may start ----

    # @spec WORK-RUNNER-001, WORK-RUNNER-002, WORK-RUNNER-004
    def offers(self):
        """([(epic, walk)] that may start now, {(epic, walk): why it cannot}). Fails walks whose approval does not hold."""
        epics = [e for e in self.record.epics() if not e.damaged and not e.over]
        under_way = [(e, w) for e in epics for w in e.walks.values() if w.state in BUSY or w.state == "amending" and w.before == "running"]
        busy = [(w.card["repo"], w.card["scope"]) for _, w in under_way]
        taken = {e.name for e, _ in under_way if e.lands == "together"} | {e.name for e in epics if e.lands == "together" and any(w.state == "held" for w in e.walks.values())}
        taken |= {e.name for e in epics if e.lands == "together" and any(w.state == "to-land" for w in e.walks.values())}
        away = [(w.card["repo"], part.card["scope"], f"{e.name}/{w.name}", w.card["merge_into"]) for e in epics for w in e.walks.values() if w.state == "to-land" for part in self.landing(e, w)]
        on = collections.Counter(w.card["machine"] for _, w in under_way)
        offered, kept, self.blocked = [], {}, {}
        for epic in epics:
            for walk in epic.walks.values():
                key = (epic.name, walk.name)
                if not epic.ready(walk.name):
                    continue
                if not self.approval.holds(*key):
                    self.add(*key, "failed", reason="Its approval does not hold: the card, the approval or the key is not the one that was signed.")
                    continue
                try:
                    if walk.card["machine"] not in self.record.machines:
                        raise NotTaken(f"the config has no machine {walk.card['machine']}")
                    lab = self.lab_of(walk)
                    lab.check_ready(walk.card["merge_into"])
                    if why := self.skill_problem(lab, epic, walk):
                        raise NotTaken(why)
                except NotTaken as e:
                    kept[key] = self.blocked[key] = str(e)
                    continue
                if epic.name in taken:  # @spec WORK-RUNNER-070
                    kept[key] = "the walks of this epic land together, and go one after another"
                elif walk.lands and (left := [w.name for w in epic.walks.values() if w is not walk and w.signed and w.state not in ("gathered", "merged")]):  # @spec WORK-RUNNER-079
                    kept[key] = f"it lands its epic, once these are done: {', '.join(left)}"
                elif on[walk.card["machine"]] >= AT_ONCE:  # @spec WORK-RUNNER-082
                    kept[key] = f"{AT_ONCE} walks are under way" + (f" on {walk.card['machine']}" if len(self.record.machines) > 1 else "")
                elif any(repo == walk.card["repo"] and overlaps(walk.card["scope"], scope) for repo, scope in busy):  # @spec WORK-RUNNER-083
                    kept[key] = "a walk under way changes the same files"
                elif there := next(((name, into) for repo, scope, name, into in away if repo == walk.card["repo"] and overlaps(walk.card["scope"], scope)), None):  # @spec WORK-WAYS-032
                    kept[key] = f"the work of {there[0]} changes the same files, and is not on {there[1]} yet"
                else:
                    offered.append(key)
                    busy.append((walk.card["repo"], walk.card["scope"]))
                    on[walk.card["machine"]] += 1
                    taken |= {epic.name} if epic.lands == "together" else set()
        return offered, kept

    # @spec WORK-RUNNER-034, WORK-REVIEW-016
    def told_of(self, epic, name):
        """What a session is told of its walk, as it is now."""
        found, walk = self.walk(epic, name)
        if not walk.agreed:
            raise Refused(f"{name} is {walk.state}, and nobody has approved it")
        # What the owner was shown when they approved it, and not what a later rule of theirs has made of it.
        before = walk.events[:walk.events.index(walk.agreed)]
        judged = next((e for e in reversed(before) if e["kind"] == "judged" and e["about"] == "card" and e["verdict"] == walk.agreed["verdict"]), None)
        whole = self.landing(found, walk)
        return {"card": walk.card, "request": found.post["request"], "done": found.post["done"], "mode": walk.agreed["mode"],
                "risk": judged and {"verdict": judged["verdict"], "reasons": judged["reasons"]},
                "skill": walk.agreed.get("skill"), "prepare": self.way_of(walk.card)["prepare"],  # @spec WORK-WAYS-003
                "review": walk.agreed.get("review", "standard"), "models": walk.agreed.get("models"),
                "reviews": [{"review": name, "model": (walk.agreed.get("models") or {}).get("final" if name in LAST else "reviewer")} for name in self.asks(walk, whole)],
                "report": report.path_of(epic, name), "lands": found.lands, "landing": walk.lands, "numbers": (walk.last("started") or {}).get("numbers", {}), "with": [w.card for w in whole[1:]]}

    @staticmethod
    def last_gathered(epic):
        """The commit with all that an epic has gathered and not landed, or None."""
        return next((e["commit"] for e in reversed(epic.events) if e["kind"] == "gathered" and e["walk"] in epic.walks and epic.walks[e["walk"]].gathered == e["commit"]), None)

    # @spec WORK-RUNNER-003
    def take(self, epic, name, file, change=contextlib.nullcontext):
        """Write what the walk starts from or merges with to file, which is done without the desk's lock. Returns what its session is told, and what
        is in the file."""
        with change():
            found, walk = self.walk(epic, name)
            if walk.state != "running" and not (found.ready(name) and self.approval.holds(epic, name)):
                raise Refused(f"{name} is {walk.state}, and may not be taken")
            told, lab = self.told_of(epic, name), self.lab_of(walk)
            refs = self.refs(found, walk)
            # Work that is being checked may be there already, where a stop came before that was written down.
            if found.lands == "together" and not any(w.state == "checking" for w in found.walks.values()):  # @spec WORK-RUNNER-078
                lab.follow(epic, self.last_gathered(found) or walk.card["merge_into"])
        commits = Lab(lab.repo).give(refs, file)
        return {**told, "base": commits[0], "refs": [{"ref": full(ref), "as": "epic/gathered" if ref == gathering(epic) else f"desk/{ref}"} for ref in refs]}

    # @spec WORK-RUNNER-006
    def started(self, epic, name, session, base):
        found, walk = self.walk(epic, name)
        if (epic, name) not in self.offers()[0]:
            raise Refused(f"{name} may not start now")
        lab = self.lab_of(walk)
        if not lab.has(self.refs(found, walk)[0], base):
            raise Refused(f"{str(base)[:64]} is not in what {name} was given to start from")
        got = self.preflight.numbers(found, walk, base)
        self.add(epic, name, "started", by="agent", session=session, base=base, **({"numbers": got} if got else {}))

    # ---- What the hands do next ----

    # @spec WORK-RUNNER-022, WORK-RUNNER-024, WORK-RUNNER-027, WORK-RUNNER-028, WORK-RUNNER-029, WORK-RUNNER-081, WORK-RUNNER-086
    def jobs(self, sessions, models=None, machine=MAIN):
        """What the hands of a machine are to do, given {(epic, walk): seconds its screen has stood still} for the sessions that are live there, and
        {(epic, walk): the model it was opened with}."""
        self.take_up()
        jobs, offered = [], self.offers()[0]
        walks = {(e.name, w.name): w for e in self.record.epics() if not e.damaged for w in e.walks.values()}
        damaged = {e.name for e in self.record.epics() if e.damaged}
        own = {key for key, walk in walks.items() if walk.card["machine"] == machine}
        self.quiet = {k for k in self.quiet if k in walks and k not in own} | {k for k, still in sessions.items() if k in own and walks[k].state == "running" and still >= QUIET and not self.waiting.get(k)}
        for key, still in sessions.items():
            state = walks[key].state if key in own else None
            if key[0] in damaged:
                continue  # what cannot be read is left as it is
            if state in (None, "posted", "approved", "stopped") or state in ("merged", "gathered", "failed", "to-land") and still >= STILL:
                jobs.append({"do": "end", "epic": key[0], "walk": key[1]})
        for key, walk in walks.items():
            if walk.state != "running" or key not in own:
                continue
            news, model = self.news(walk), (walk.agreed.get("models") or {}).get("driver")
            untold = news is not None and self.told.get(key, 0) < self.count(walk)
            other = key in (models or {}) and models[key] != model  # @spec WORK-RUNNER-080
            if key not in sessions or other or untold and sessions[key] >= STILL and not self.waiting.get(key):
                jobs.append({"do": "resume", "epic": key[0], "walk": key[1], "session": walk.last("started")["session"], "news": news is not None,
                             "model": model, "mode": walk.agreed["mode"]})
        return jobs + [{"do": "start", "epic": e, "walk": w} for e, w in offered if (e, w) in own and (e, w) not in sessions]

    @staticmethod
    def count(walk):
        """How many events a walk has, up to the last that its session is told of."""
        return max((n for n, e in enumerate(walk.events, 1) if e["kind"] not in BESIDE), default=0)

    # @spec WORK-RUNNER-020, WORK-RUNNER-021, WORK-RUNNER-033
    @staticmethod
    def news(walk):
        """What a waiting session is to be told, or None while there is nothing."""
        last = next((e for e in reversed(walk.events) if e["kind"] not in BESIDE), None)
        if last is None or last["kind"] in ("approved", "started", "asked", "proposed", "handed-in"):
            return None
        said = {"answered": last.get("answer"), "returned": last.get("reason"), "failed": last.get("reason"), "declined": last.get("reason"),
                "held": "\n".join(last.get("reasons", [])), "handed-over": last.get("branch"), "merged": last.get("commit"), "amended": last.get("mode")}
        return {"what": last["kind"], "said": said.get(last["kind"], "")}

    # ---- What becomes of work ----

    def running(self, epic, name):
        found, walk = self.walk(epic, name)
        if walk.state != "running":
            raise Refused(f"{name} is {walk.state}; work is handed in while a walk is running")
        return found, walk

    # @spec WORK-RUNNER-034, WORK-RUNNER-037, WORK-RUNNER-075, WORK-WAYS-008
    def terms(self, lab, epic, walk):
        """(what the walk's work is judged by, the names of the walks whose changes it brings, why it is held whatever is in it, what its report is held to)"""
        refs, whole = self.refs(epic, walk), self.landing(epic, walk)
        reasons = [f"the approval of {w.name} does not hold any more: the card, the approval or the key is not the one that was signed" for w in whole
                   if not self.approval.holds(epic.name, w.name)]
        if walk.lands and (left := self.left_behind(epic, walk, whole)):
            reasons.append(f"you approved it together with {', '.join(left)}, and the work of {'that is' if len(left) == 1 else 'those is'} not in it")
        scope = [path for w in whole for path in (*w.card["scope"], f"{folder_of(epic.name, w.name)}/**", report.path_of(epic.name, w.name))]  # @spec WORK-REVIEW-013
        return ({"base": walk.last("started")["base"], "scope": scope, "into": refs[-1], "mode": "manual" if (guided := [w.name for w in whole if w.agreed["mode"] == "manual"]) else "auto",
                 "guided": guided if walk.name not in guided else [], "gathered": lab.tip(refs[0]) if walk.lands else None, "moves": self.gathers(epic, walk) or not self.hands_over(whole), "before": [e["commit"] for e in reversed(walk.events) if e["kind"] == "handed-over"]}, [w.name for w in whole], reasons,
                {"reviews": self.asks(walk, whole), "plants": any(w.agreed.get("review", "standard") not in ("light", "own") for w in whole), "returned": self.returned(walk),
                 "others": {w.name: w.gathered for w in epic.walks.values() if w is not walk and w.gathered}} if "review" in walk.agreed else None)

    @staticmethod
    def returned(walk):
        """The commits that were returned since the walk began, the last one first."""
        commit, found = None, []
        for event in walk.events[walk.events.index(walk.last("started")):]:
            commit = event["commit"] if event["kind"] == "handed-in" else commit
            found += [commit] if event["kind"] == "returned" and commit not in (None, *found) else []
        return found[::-1]

    # @spec WORK-REVIEW-010, WORK-REVIEW-011, WORK-REVIEW-016
    @staticmethod
    def asks(walk, whole):
        """The names of the reviews that a walk gets, which lands these. One that was approved before there were kinds of review gets those of `standard`."""
        kind, *others = (w.agreed.get("review", "standard") for w in whole)
        return reviews_of(kind, others)

    @staticmethod
    def left_behind(epic, walk, whole):
        """The walks that the owner signed after the landing before this one began and before this one did, and whose work this one does not bring. What was
        signed before that and was missing then, the owner has accepted already."""
        def began(events, name):
            return max((n for n, e in enumerate(events) if e["kind"] in ("landing", "started", "amended") and e["walk"] == name), default=0)
        last = max((n for n, e in enumerate(epic.events) if e["kind"] == "merged"), default=0)  # by the walk that landed it, which is written down last
        since = began(epic.events[:last], epic.events[last]["walk"]) if last else 0
        approved = {e["walk"] for e in epic.events[since:began(epic.events, walk.name)] if e["kind"] in ("approved", "amended")}
        return [w.name for w in epic.all.values() if w.name in approved and w not in whole and w.state != "merged"]

    # @spec APPLY-001, APPLY-002
    @staticmethod
    def judge(lab, epic, terms, commit):
        """The lab's verdict, with the change of every walk whose work this is held to its form, and the report of the one that hands it in."""
        by, names, reasons, held_to = terms
        verdict = lab.judge(commit, **by)
        verdict.held = reasons + verdict.held
        for name in names if verdict.tree else ():
            verdict.returned += problems_of(lab, verdict.tree, epic, name)
        if verdict.tree and held_to:
            verdict.returned += report.problems_of(lab, verdict.tree, epic, names[0], held_to["reviews"], held_to["plants"])
            verdict.returned += report.left_as_it_was(lab, verdict.tree, epic, names[0], commit, held_to["returned"], held_to["others"])
        return verdict

    # @spec WORK-RUNNER-040, WORK-RUNNER-041, WORK-RUNNER-051, WORK-RUNNER-058
    def hand_in(self, epic, name, bundle, change=contextlib.nullcontext):
        """Judge a bundle, and merge, return, gather or hold its work. Only the parts under change(), the desk's lock, need the record to stand still."""
        with change():
            found, walk = self.running(epic, name)
            since = max(n for n, e in enumerate(walk.events) if e["kind"] in ("started", "amended"))
            if sum(e["kind"] == "handed-in" for e in walk.events[since:]) >= HAND_INS:
                why = f"It has handed in work {HAND_INS} times since it was started, and none was taken."
                self.add(epic, name, "failed", reason=why)
                raise Refused(why)
            lab = self.lab_of(walk)
            terms = self.terms(lab, found, walk)
        with lab.quarantine(bundle, name) as (seen, commit):
            verdict = self.judge(seen, epic, terms, commit)
        with change():
            if len(self.running(epic, name)[1].events) != len(walk.events):
                raise Refused(f"something else happened to {name} meanwhile; hand it in again")
            self.add(epic, name, "handed-in", by="agent", commit=commit)
            if verdict.returned:  # and nothing of it has reached the repo
                self.add(epic, name, "returned", reason="\n".join(verdict.returned))
                return
            self.settle(epic, name, bundle)

    # @spec WORK-RUNNER-054, WORK-RUNNER-057
    def give_back(self, epic, name, reasons):
        """Work that cannot go on: the owner is to look at it, or, where it was only to be gathered, its session is."""
        if self.gathers(*self.walk(epic, name)):
            self.add(epic, name, "returned", reason="\n".join([*reasons, "Look whether that is so, and hand it in again."]))
        else:
            self.add(epic, name, "held", reasons=reasons)

    # @spec WORK-RUNNER-054
    def settle(self, epic, name, bundle=None):
        """Bring a walk that is checking to an end: merged, gathered, returned or held."""
        try:
            if bundle:
                self.lab_of(self.walk(epic, name)[1]).take(bundle, epic, name)
            self.conclude(epic, name)
        except (Refused, OSError):  # the record itself: it is taken up again later
            raise
        except Exception as e:
            why = str(e) if isinstance(e, NotTaken) else type(e).__name__
            self.give_back(epic, name, [f"it could not be checked: {why}"])

    # @spec WORK-RUNNER-049, WORK-RUNNER-060, WORK-RUNNER-062, WORK-RUNNER-063, WORK-RUNNER-064, WORK-RUNNER-072
    def conclude(self, epic, name):
        """Merge, hand over, gather, return or hold the work of a walk that is checking, or held and accepted; or leave it, while its risk is read. Safe to do
        again after a stop."""
        found, walk = self.walk(epic, name)
        lab, commit = self.lab_of(walk), handed_in(walk)
        terms, gathers = self.terms(lab, found, walk), self.gathers(found, walk)
        into, base, signed = terms[0]["into"], terms[0]["base"], f"Epic: {epic}\nWalk: {name}\nApproval: {walk.agreed['approval']}\n"
        accepted, reasons, said = self.approval.accepted(epic, name), [], ""
        for _ in range(TRIES):
            made = lab.merged(commit, into, base, signed)
            put = None if made or terms[0]["moves"] else lab.handed_over(commit, epic, name, signed, self.handed(walk))
            if made is None and put is None:
                verdict = self.judge(lab, epic, terms, commit)
                if verdict.returned:
                    self.add(epic, name, "returned", reason="\n".join(verdict.returned))
                    return
                if gathers:
                    reasons = []
                elif (verdict.tip, verdict.tree) in accepted:
                    reasons = verdict.blocked
                elif walk.state == "held":  # the branch has moved since the owner signed, and what it would do now they have not seen
                    raise Refused("the branch has moved since you accepted this, so the merge would be another one; look at it again")
                else:  # @spec RISK-002, RISK-003
                    risky = self.risk.work(lab, found, self.landing(found, walk), *lab.diff(verdict.tip, verdict.tree)[:2], held=bool(verdict.held))
                    if risky is None:
                        return
                    reasons = [*verdict.held, *risky]
                if reasons:
                    break
                try:
                    if terms[0]["moves"]:
                        made = lab.merge(commit, into, verdict, self.message(found, walk) + signed)
                    else:
                        put = lab.hand_over(commit, verdict, self.message(found, walk) + signed, epic, name)
                except Moved as e:
                    said = str(e)
                    continue
            if put:
                self.add(epic, name, "handed-over", commit=put[0], branch=put[1])
            elif gathers:
                self.add(epic, name, "gathered", commit=made)
                self.land(epic)
            else:
                self.write_merged(lab, found, walk, made)
            return
        reasons = [*(reasons or [f"{into} or your checkout of it could not be moved to the merge"]), *([f"git says: {said}"] if said else [])]
        if walk.state == "checking":
            self.give_back(epic, name, reasons)
        else:
            raise Refused("it could not be merged yet", *reasons)

    @staticmethod
    def handed(walk):
        """The merges of a walk's work that were handed over."""
        return {e["commit"] for e in walk.events if e["kind"] == "handed-over"}

    def message(self, epic, walk):
        """What the merge says it brings, for git's log."""
        whole = self.landing(epic, walk)
        if len(whole) == 1:
            return f"Merge {epic.name}/{walk.name}\n\n{walk.card['change']}\n\n"
        return f"Land {epic.name}\n\n" + "".join(f"{w.name}: {w.card['change']}\n\n" for w in [*whole[1:], walk])

    # @spec APPLY-004, WORK-RUNNER-077
    def write_merged(self, lab, epic, walk, commit, landed=None, by="desk"):
        """commit: the desk's merge, and landed: the one by which the owner brought it to the branch, where they did. The walk that landed them is written last,
        so that a stop on the way leaves it to be found."""
        # Work can have been gathered after the merge, when a stop came between the two.
        others = [w for w in self.landing(epic, walk)[1:] if lab.git("merge-base", "--is-ancestor", w.gathered, commit, ok=(0, 1))[0] == 0]
        has = {w.name for w in [*others, walk] if change_of(lab, commit, epic.name, w.name)[0] is not None}
        events = [{"kind": "merged", "by": by, "walk": w.name, "commit": commit, **({"change": True} if w.name in has else {}), **({"landed": landed} if landed else {})} for w in [*others, walk]]
        if landed:  # in one step, since the owner's word cannot be found again after a stop
            self.record.add_all(epic.name, events)
        else:
            for event in events:
                self.add(epic.name, event.pop("walk"), event.pop("kind"), **event)

    # @spec WORK-RUNNER-063, WORK-RUNNER-077
    def take_up(self):
        """Finish the checks that a stop cut short, and those whose risk has been read or has been waited for long enough. With the desk's lock held no
        other walk is ever found checking."""
        for epic in self.record.epics():
            if epic.damaged or epic.over:
                continue
            for walk in list(epic.walks.values()):
                if walk.state == "to-land":
                    self.see_landed(epic, walk)
                if walk.state == "held" and self.approval.accepted(epic.name, walk.name):
                    with contextlib.suppress(NotTaken):
                        self.finish(epic, walk)
                if walk.state != "checking" or self.risk.waits(epic.name, walk.name):
                    continue
                try:
                    try:
                        lost = self.lab_of(walk).git("cat-file", "-e", f"{handed_in(walk)}^{{commit}}", ok=(0, 1, 128))[0]
                    except NotTaken as e:
                        self.give_back(epic.name, walk.name, [f"it could not be checked: {e}"])
                        continue
                    if lost:
                        self.add(epic.name, walk.name, "returned", reason="The desk was stopped before it had the work. Hand it in again.")
                    else:
                        self.settle(epic.name, walk.name)
                except Refused as e:  # one walk that cannot go on does not keep the others from it  @spec WORK-RUNNER-057
                    print(f"{epic.name}/{walk.name} cannot be settled: {e}", file=sys.stderr)
                    with contextlib.suppress(Refused):
                        self.give_back(epic.name, walk.name, ["It could not be settled, and the desk's log says why."])
            self.land(epic.name)
        self.tidy()
        self.risk.sweep()

    def finish(self, epic, walk):
        """Write down the merge of accepted work that was made just before a stop. One that was not made is the owner's to ask for again."""
        lab = self.lab_of(walk)
        signed = f"Epic: {epic.name}\nWalk: {walk.name}\nApproval: {walk.agreed['approval']}\n"
        if made := lab.merged(handed_in(walk), walk.card["merge_into"], walk.last("started")["base"], signed):
            self.write_merged(lab, epic, walk, made)
        elif put := lab.handed_over(handed_in(walk), epic.name, walk.name, signed, self.handed(walk)):
            self.add(epic.name, walk.name, "handed-over", commit=put[0], branch=put[1])

    # @spec WORK-RUNNER-064
    def accept(self, password, epic, name, card, commit, tip, tree):
        """Accept what the owner was shown, and merge it. It is refused when the merge would now be another one."""
        found, walk = self.walk(epic, name)
        if walk.state == "held" and commit == handed_in(walk):
            lab = self.lab_of(walk)
            verdict = self.judge(lab, epic, self.terms(lab, found, walk), commit)
            if not verdict.returned and (verdict.tip, verdict.tree) != (tip, tree):
                raise Refused("the branch has moved since your page showed this, so the merge would be another one; look at it again")
            if verdict.blocked:
                raise Refused("it cannot be merged yet", *verdict.blocked)
        self.approval.accept(password, epic, name, card, commit, tip, tree, {w.name: w.sha256 for w in self.landing(found, walk)[1:]})
        self.conclude(epic, name)

    # @spec WORK-PAGE-011
    # @spec WORK-WAYS-036
    def look(self, epic, name, change=contextlib.nullcontext):
        """What the owner is shown of handed-in work: what the merge does to the branch, or did, or, for a walk whose epic another one lands, what it
        brought to what is gathered. Done without the desk's lock."""
        with change():
            found, walk = self.walk(epic, name)
            commit = handed_in(walk)
            if commit is None:
                raise Refused(f"{name} has handed in nothing yet")
            lab, merged, gathered = Lab(self.lab_of(walk).repo), walk.last("merged") or walk.state == "to-land" and walk.last("handed-over"), walk.last("gathered")
            # While it lands its epic, what it gathered is shown until it has handed in the whole.
            alone = not walk.lands or walk.events.index(gathered) > walk.events.index(walk.last("handed-in"))
            made = gathered if gathered and (walk.gathered and alone or merged and not walk.last("landing")) else merged
            whole = self.landing(found, walk)
            if not made and not walk.agreed:
                raise Refused(f"the card of {name} has changed since it handed in work, so that work counts no more")
            terms = None if made else self.terms(lab, found, walk)
        if made:
            one, other, held = f"{made['commit']}^1", made["commit"], []
            whole = whole if walk.state == "to-land" else [walk, *(w for w in found.all.values() if w is not walk and made is merged and (w.last("merged") or {}).get("commit") == made["commit"])]
        else:
            verdict = self.judge(lab, epic, terms, commit)
            if verdict.tree is None:
                raise Refused("as the branch is now, this cannot be merged", *verdict.returned)
            one, other, held = verdict.tip, verdict.tree, [*(f"it would be returned: {why}" for why in verdict.returned), *verdict.held]
        text, cut, files = lab.diff(one, other)
        held += [] if made else self.risk.standing(lab, whole, text, cut)
        return {"commit": commit, "tip": one, "tree": other, "reasons": held, "text": text, "cut": cut, "files": files, "reports": [{"walk": w.name, **told} for w in whole if (told := report.shown(lab, other, epic, w.name))],
                "command": f"git -C {shlex.quote(str(lab.repo))} diff {one} {other}"}
