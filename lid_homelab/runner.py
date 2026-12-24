"""The desk's half of the runner: what may start, what the hands do next, and what becomes of work handed in.

Every answer is worked out from the record, so nothing is lost when the desk is restarted.
Design: docs/intent/work/runner/runner-design.md
"""
import contextlib
import shlex
import sys

from .apply import change_of, folder_of, problems_of
from .approval import handed_in
from .merge import Lab, Moved, NotTaken, overlaps
from .record import BESIDE, Refused
from .risk import Risk

AT_ONCE = 3
STILL = 60      # seconds a screen stands still before its session is taken to be idle
QUIET = 600     # and before the owner is told
BUSY = ("running", "waiting", "checking")
TRIES = 3


class Runner:
    """Every method but hand_in, take and look is called with the desk's lock held."""

    def __init__(self, record, approval, lab, own=()):
        self.record, self.approval, self.lab, self.risk = record, approval, lab, Risk(record, lab, own)
        approval.verdict_on = lambda epic, walk: self.risk.now(epic, walk, "card")
        self.told = {}       # (epic, walk): how many of its events the session knew when it was last answered
        self.waiting = {}    # (epic, walk): how many commands wait on the desk now
        self.blocked = {}    # (epic, walk): what the owner has to put right before it can start
        self.quiet = set()   # walks whose session has shown nothing new for a while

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
        busy = [w.card["scope"] for e in epics for w in e.walks.values() if w.state in BUSY]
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
                    self.lab.check_ready(walk.card["merge_into"])
                except NotTaken as e:
                    kept[key] = self.blocked[key] = str(e)
                    continue
                if len(busy) >= AT_ONCE:
                    kept[key] = f"{AT_ONCE} walks are under way"
                elif any(overlaps(walk.card["scope"], scope) for scope in busy):
                    kept[key] = "a walk under way changes the same files"
                else:
                    offered.append(key)
                    busy.append(walk.card["scope"])
        return offered, kept

    # @spec WORK-RUNNER-003
    def take(self, epic, name, file, change=contextlib.nullcontext):
        """Write the walk's branch to file, which is done without the desk's lock. Returns what a session is told of its walk."""
        with change():
            found, walk = self.walk(epic, name)
            if walk.state != "running" and not (found.ready(name) and self.approval.holds(epic, name)):
                raise Refused(f"{name} is {walk.state}, and may not be taken")
        base = Lab(self.lab.repo).give(walk.card["merge_into"], file)
        mode = walk.last("approved")["mode"]
        # What the owner was shown when they approved it, and not what a later rule of theirs has made of it.
        before = walk.events[:walk.events.index(walk.last("approved"))]
        judged = next((e for e in reversed(before) if e["kind"] == "judged" and e["about"] == "card" and e["verdict"] == walk.last("approved")["verdict"]), None)
        return {"card": walk.card, "request": found.post["request"], "done": found.post["done"], "mode": mode, "base": base,
                "risk": judged and {"verdict": judged["verdict"], "reasons": judged["reasons"]}}

    # @spec WORK-RUNNER-006
    def started(self, epic, name, session, base):
        found, walk = self.walk(epic, name)
        if (epic, name) not in self.offers()[0]:
            raise Refused(f"{name} may not start now")
        if not self.lab.has(walk.card["merge_into"], base):
            raise Refused(f"{str(base)[:64]} is not on {walk.card['merge_into']}")
        self.add(epic, name, "started", by="agent", session=session, base=base)

    # ---- What the hands do next ----

    # @spec WORK-RUNNER-022, WORK-RUNNER-024, WORK-RUNNER-027, WORK-RUNNER-028, WORK-RUNNER-029
    def jobs(self, sessions):
        """What to do, given {(epic, walk): seconds its screen has stood still} for the live sessions."""
        self.take_up()
        jobs, offered = [], self.offers()[0]
        walks = {(e.name, w.name): w for e in self.record.epics() if not e.damaged for w in e.walks.values()}
        damaged = {e.name for e in self.record.epics() if e.damaged}
        self.quiet = {k for k, still in sessions.items() if k in walks and walks[k].state == "running" and still >= QUIET and not self.waiting.get(k)}
        for key, still in sessions.items():
            state = walks[key].state if key in walks else None
            if key[0] in damaged:
                continue  # what cannot be read is left as it is
            if state in (None, "posted", "approved", "stopped") or state in ("merged", "failed") and still >= STILL:
                jobs.append({"do": "end", "epic": key[0], "walk": key[1]})
        for key, walk in walks.items():
            if walk.state != "running":
                continue
            news = self.news(walk)
            untold = news is not None and self.told.get(key, 0) < len(walk.events)
            if key not in sessions or untold and sessions[key] >= STILL and not self.waiting.get(key):
                session = [e for e in walk.events if e["kind"] == "started"][-1]["session"]
                jobs.append({"do": "resume", "epic": key[0], "walk": key[1], "session": session, "news": news is not None})
        return jobs + [{"do": "start", "epic": e, "walk": w} for e, w in offered if (e, w) not in sessions]

    # @spec WORK-RUNNER-020, WORK-RUNNER-021
    @staticmethod
    def news(walk):
        """What a waiting session is to be told, or None while there is nothing."""
        last = next((e for e in reversed(walk.events) if e["kind"] not in BESIDE), None)
        if last is None or last["kind"] in ("approved", "started", "asked", "handed-in"):
            return None
        said = {"answered": last.get("answer"), "returned": last.get("reason"), "failed": last.get("reason"),
                "held": "\n".join(last.get("reasons", [])), "merged": last.get("commit"), "stopped": ""}
        return {"what": last["kind"], "said": said[last["kind"]]}

    # ---- What becomes of work ----

    def running(self, epic, name):
        walk = self.walk(epic, name)[1]
        if walk.state != "running":
            raise Refused(f"{name} is {walk.state}; work is handed in while a walk is running")
        return walk

    def terms(self, walk):
        """What the walk's work is judged by."""
        started, approved = ([e for e in walk.events if e["kind"] == kind][-1] for kind in ("started", "approved"))
        return {"base": started["base"], "scope": walk.card["scope"], "into": walk.card["merge_into"], "mode": approved["mode"]}, approved

    # @spec APPLY-001, APPLY-002
    def judge(self, lab, epic, walk, commit):
        """The lab's verdict, with the walk's own change held to its form."""
        terms = self.terms(walk)[0]
        verdict = lab.judge(commit, **{**terms, "scope": [*terms["scope"], f"{folder_of(epic, walk.name)}/**"]})
        if verdict.tree:
            verdict.returned += problems_of(lab, verdict.tree, epic, walk.name)
        return verdict

    # @spec WORK-RUNNER-040, WORK-RUNNER-041, WORK-RUNNER-051
    def hand_in(self, epic, name, bundle, change=contextlib.nullcontext):
        """Judge a bundle, and merge, return or hold its work. Only the parts under change(), the desk's lock, need the record to stand still."""
        with change():
            walk = self.running(epic, name)
        with self.lab.quarantine(bundle, name) as (seen, commit):
            verdict = self.judge(seen, epic, walk, commit)
        with change():
            if len(self.running(epic, name).events) != len(walk.events):
                raise Refused(f"something else happened to {name} meanwhile; hand it in again")
            self.add(epic, name, "handed-in", by="agent", commit=commit)
            if verdict.returned:  # and nothing of it has reached the repo
                self.add(epic, name, "returned", reason="\n".join(verdict.returned))
                return
            self.settle(epic, name, bundle)

    # @spec WORK-RUNNER-054
    def settle(self, epic, name, bundle=None):
        """Bring a walk that is checking to an end: merged, returned or held. Work that cannot be checked is held."""
        try:
            if bundle:
                self.lab.take(bundle, epic, name)
            self.conclude(epic, name)
        except (Refused, OSError):  # the record itself: it is taken up again later
            raise
        except Exception as e:
            why = str(e) if isinstance(e, NotTaken) else type(e).__name__
            self.add(epic, name, "held", reasons=[f"it could not be checked: {why}"])

    # @spec WORK-RUNNER-049, WORK-RUNNER-060, WORK-RUNNER-062, WORK-RUNNER-063, WORK-RUNNER-064
    def conclude(self, epic, name):
        """Merge, return or hold the work of a walk that is checking, or held and accepted; or leave it, while its risk is read. Safe to do again
        after a stop."""
        found, walk = self.walk(epic, name)
        commit, (terms, approved) = handed_in(walk), self.terms(walk)
        signed = f"Epic: {epic}\nWalk: {name}\nApproval: {approved['approval']}\n"
        accepted, reasons, said = self.approval.accepted(epic, name), [], ""
        for _ in range(TRIES):
            made = self.lab.merged(commit, terms["into"], terms["base"], signed)
            if made is None:
                verdict = self.judge(self.lab, epic, walk, commit)
                if verdict.returned:
                    self.add(epic, name, "returned", reason="\n".join(verdict.returned))
                    return
                if (verdict.tip, verdict.tree) in accepted:
                    reasons = verdict.blocked
                elif walk.state == "held":  # the branch has moved since the owner signed, and what it would do now they have not seen
                    raise Refused("the branch has moved since you accepted this, so the merge would be another one; look at it again")
                else:  # @spec RISK-002, RISK-003
                    risky = self.risk.work(found, walk, *self.lab.diff(verdict.tip, verdict.tree)[:2], held=bool(verdict.held))
                    if risky is None:
                        return
                    reasons = [*verdict.held, *risky]
                if reasons:
                    break
                try:
                    made = self.lab.merge(commit, terms["into"], verdict, f"Merge {epic}/{name}\n\n{walk.card['change']}\n\n{signed}")
                except Moved as e:
                    said = str(e)
                    continue
            # @spec APPLY-004
            has = change_of(self.lab, made, epic, name)[0] is not None
            self.add(epic, name, "merged", commit=made, **({"change": True} if has else {}))
            return
        reasons = [*(reasons or [f"{terms['into']} or your checkout of it could not be moved to the merge"]), *([f"git says: {said}"] if said else [])]
        if walk.state == "checking":
            self.add(epic, name, "held", reasons=reasons)
        else:
            raise Refused("it could not be merged yet", *reasons)

    # @spec WORK-RUNNER-063
    def take_up(self):
        """Finish the checks that a stop cut short, and those whose risk has been read or has been waited for long enough. With the desk's lock held no
        other walk is ever found checking."""
        for epic in self.record.epics():
            for walk in epic.walks.values():
                if epic.damaged or epic.over or walk.state != "checking" or self.risk.waits(epic.name, walk.name):
                    continue
                try:
                    if self.lab.git("cat-file", "-e", f"{handed_in(walk)}^{{commit}}", ok=(0, 1, 128))[0]:
                        self.add(epic.name, walk.name, "returned", reason="The desk was stopped before it had the work. Hand it in again.")
                    else:
                        self.settle(epic.name, walk.name)
                except Refused as e:  # one walk that cannot go on does not keep the others from it  @spec WORK-RUNNER-065
                    print(f"{epic.name}/{walk.name} cannot be settled: {e}", file=sys.stderr)
                    with contextlib.suppress(Refused):
                        self.add(epic.name, walk.name, "held", reasons=["It could not be settled, and the desk's log says why."])
        self.risk.sweep()

    # @spec WORK-RUNNER-064
    def accept(self, password, epic, name, card, commit, tip, tree):
        """Accept what the owner was shown, and merge it. It is refused when the merge would now be another one."""
        walk = self.walk(epic, name)[1]
        if walk.state == "held" and commit == handed_in(walk):
            verdict = self.judge(self.lab, epic, walk, commit)
            if not verdict.returned and (verdict.tip, verdict.tree) != (tip, tree):
                raise Refused("the branch has moved since your page showed this, so the merge would be another one; look at it again")
            if verdict.blocked:
                raise Refused("it cannot be merged yet", *verdict.blocked)
        self.approval.accept(password, epic, name, card, commit, tip, tree)
        self.conclude(epic, name)

    # @spec WORK-PAGE-011
    def look(self, epic, name, change=contextlib.nullcontext):
        """What the owner is shown of handed-in work: what the merge does to the branch, or did. Done without the desk's lock."""
        with change():
            walk = self.walk(epic, name)[1]
            commit, merged = handed_in(walk), next((e["commit"] for e in walk.events if e["kind"] == "merged"), None)
            if commit is None:
                raise Refused(f"{name} has handed in nothing yet")
        lab = Lab(self.lab.repo)
        if merged:
            one, other, held = f"{merged}^1", merged, []
        else:
            verdict = self.judge(lab, epic, walk, commit)
            if verdict.tree is None:
                raise Refused("as the branch is now, this cannot be merged", *verdict.returned)
            one, other, held = verdict.tip, verdict.tree, [*(f"it would be returned: {why}" for why in verdict.returned), *verdict.held]
        text, cut, files = lab.diff(one, other)
        held += [] if merged else self.risk.standing(lab, walk, text, cut)
        return {"commit": commit, "tip": one, "tree": other, "reasons": held, "text": text, "cut": cut, "files": files,
                "command": f"git -C {shlex.quote(str(lab.repo))} diff {one} {other}"}
