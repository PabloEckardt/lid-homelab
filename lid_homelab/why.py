"""lid-homelab why <thing>: the trail from something on the machine or in the lab repo back to what was asked for. Reads, and changes nothing.

Design: docs/intent/why/why-design.md
"""
import concurrent.futures
import contextlib
import datetime
import json
import os
import posixpath
import pwd
import re
import shutil
import subprocess
import textwrap
import unicodedata

from . import look, report
from .apply import both, package_of
from .approval import Approval
from .look import Unseen
from .merge import Lab, NotTaken, plain
from .record import LAB, Record, Refused, text_problem

FULL, LINES, SPOKEN, MOST_TEXT, MOST_COMMITS = 3, 20, 5, 1000, 1000
# What a finding is worth, best first. From WRITES on it is a hint.
NAMED, TOUCHES, CHANGED, WRITES, SAYS, EPIC, CARD = range(7)
UNITS = (".service", ".timer", ".socket", ".path", ".mount", ".target", ".container", ".pod", ".volume", ".network", ".kube")
MACHINE = {"to-apply": "waits for you to apply it", "set-aside": "was set aside by you", "applying": "is being applied", "applied": "is applied",
           "rolled-back": "was tried and taken back", "undoing": "is being undone", "undone": "was undone", "broken": "is broken: it could not be taken back whole"}
BECAME = {"not-applied": "Not applied", "applied": "Applied", "rolled-back": "Taken back", "not-undone": "Not undone", "undone": "Undone", "broken": "Broken", "set-aside": "Set aside"}
REVIEWS = {"light": "a light review", "standard": "a standard review", "precise": "a precise review", "security": "a security review", "own": "the reviews that the repo's own skill asks for"}
PARTS = {"change": "what it changes", "validate": "how to see that it works", "checks": "its checks", "try": "its try", "scope": "the files it may change"}
UNCHECKED = "signature could not be checked with your present key."


def day(at):
    return datetime.datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


def places_of(word):
    """The files that a unit or a program of this name comes from."""
    found = []
    if re.fullmatch(r"[\w@.:\\-]{1,250}", word):
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            said = subprocess.run(["systemctl", "show", "-p", "FragmentPath,DropInPaths,SourcePath", "--", word], stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            for line in said.stdout.decode(errors="replace").splitlines():
                key, _, value = line.partition("=")
                found += value.split() if key == "DropInPaths" else [value] if value else []
        found += [shutil.which(word) or ""]
    return [path for path in found if path.startswith("/")]


# @spec WHY-018, WHY-019
def users_of(port):
    """[("system", unit) or ("account", name)] of what listens on a port, TCP or UDP, now."""
    which, found = {f"tcp {port}", f"udp {port}"}, []
    for whose, name, _, at in look.listening(-1):  # nobody's own services: a change cannot touch their files
        if at not in which:
            continue
        if whose == "init":  # systemd holds it until the service is wanted, and after that as well
            units = [("system", unit) for unit, _, _, listens in look.units() if at in listens]
            found += units or [("account", "root")]
        else:
            found.append((whose, name + ".service" if whose == "system" else name))
    return list(dict.fromkeys(found))


def is_port(word):
    return bool(re.fullmatch("[1-9][0-9]{0,4}", word)) and int(word) < 65536


def in_full(path):
    """An absolute path as it is, and where its links lead."""
    return list(dict.fromkeys((posixpath.normpath("/" + path.lstrip("/")), os.path.realpath(path))))


# @spec WHY-027
def several(reasons):
    return reasons[0] if len(reasons) == 1 else "\n".join(f"- {reason}" for reason in reasons)


def cut(text):
    return text if len(text) <= MOST_TEXT else text[:MOST_TEXT].rstrip() + " … (cut; the page has all of it)"


# @spec WHY-024
def in_effect(walk):
    """Whether its change may have left something on the machine: it is applied, or broken, or under way. Setting it aside changes nothing there."""
    now = before = False
    for event in walk.events:
        if event["kind"] == "applying":
            before, now = now, True
        elif event["kind"] in ("not-applied", "rolled-back", "undone"):  # as it was before, which may be broken
            now = before
    return now


class Found:
    """A walk that was found. how: in the command's words; quote: what was found there, in somebody else's."""

    def __init__(self, epic, walk, worth, how, quote=None):
        self.epic, self.walk, self.worth, self.how, self.quote = epic, walk, worth, how, quote
        self.effect = in_effect(walk)
        self.merged = next((e for e in walk.events if e["kind"] == "merged"), None)
        self.rank = (-1 if worth == NAMED else 0 if self.effect or worth == CHANGED else 1 if self.merged else 2, worth)
        self.at = (self.merged or epic.events[0])["at"]


class Why:
    def __init__(self, record, labs, places=places_of, users=users_of):
        """labs: {a repo's name: its Lab}, and the lab repo among them."""
        self.record, self.labs, self.places, self.users = record, labs, places, users
        self.approval = Approval(record)
        self.missed = []    # what could not be searched
        self.packages = {}  # (epic, walk): its package
        self.hits = {}      # (epic, walk): the best that was found
        self.commits = {}   # a repo's name: what changed the thing there and is of nobody's walk

    def each(self, act, things):
        """[(thing, what act gave)], some at a time; what could not be read is noted, by the name that things have for it."""
        def one(thing):
            try:
                return thing, act(*thing[1:]), None
            except (Refused, NotTaken) as e:
                return thing, None, plain(str(e), 200)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            for thing, got, problem in pool.map(one, things):
                if problem:
                    self.missed.append(f"{thing[0]}: {problem}")
                else:
                    yield thing, got

    # @spec WHY-017
    def read(self):
        """All epics that can be read, and the package of each change that was merged."""
        self.epics = []
        for epic in self.record.epics():
            if epic.damaged:
                self.missed.append(f"epic {epic.name}, which is damaged: {plain(epic.damaged, 200)}")
            else:
                self.epics.append(epic)
        self.walks = [(epic, walk) for epic in self.epics for walk in epic.walks.values()]
        self.there = {name: lab for name, lab in self.labs.items() if lab.is_there()}
        self.missed += [f"the {name} repo and all changes that came with it, since there is no repo at {lab.repo}" for name, lab in self.labs.items() if name not in self.there]
        gone = {walk.card["repo"] for _, walk in self.walks if walk.last("merged")} - set(self.labs)
        self.missed += [f"the {name} repo, which the config does not name any more" for name in sorted(gone)]
        for (_, epic, walk), package in self.each(lambda epic, walk: json.loads(package_of(self.there[walk.card["repo"]], epic.name, walk)),
                                                  [(f"the change of {e.name}/{w.name}", e, w) for e, w in self.walks if w.machine and w.card["repo"] in self.there]):
            self.packages[epic.name, walk.name] = package

    # ---- Finding ----

    def hit(self, epic, walk, worth, how, quote=None):
        had = self.hits.get((epic.name, walk.name))
        if not had or worth < had.worth:
            self.hits[epic.name, walk.name] = Found(epic, walk, worth, how, quote)

    # @spec WHY-028
    def in_which(self, path):
        """(the name of the repo that an absolute path lies in, its path there), or None. Of a repo within another, the inner one."""
        roots = [(root, name) for name, lab in self.labs.items() for root in {str(lab.repo), os.path.realpath(lab.repo)} if (path + "/").startswith(root + "/")]
        return max(((len(root), name, path[len(root):].strip("/")) for root, name in roots), default=(0, None))[1:] if roots else None

    def ask(self, thing):
        """What there is to say about a thing, as text."""
        self.read()
        name, _, one = thing.strip("/").partition("/") if not thing.startswith("/") else ("", "", "")
        for epic, walk in self.walks:  # @spec WHY-015
            if epic.name == name and one == walk.name:
                self.hit(epic, walk, NAMED, "It is the walk of this name.")
            elif epic.name == name and not one:
                self.hit(epic, walk, EPIC, "It is a walk of the epic that has this name.")
        called, word, more = plain(thing, 200), None, ""
        if thing.startswith("/"):
            places, word = in_full(thing), posixpath.basename(posixpath.normpath(thing))
            if inside := self.in_which(places[0]):
                called, word = f"{plain(inside[1] or '.', 200)} in the {inside[0]} repo", None
        elif "/" in thing:
            places, called = [], f"{plain(thing, 200)} in the lab repo"
            self.in_repo(LAB, posixpath.normpath(thing))
        else:
            places, word = [one for path in self.places(thing) for one in in_full(path)], thing
            self.in_repo(LAB, thing)
            self.by_file_name(thing)
            if is_port(thing):
                units, more = self.on_port(thing)
                places += [one for unit in units for path in self.places(unit) for one in in_full(path)]
                called = f"{' and '.join(units)} (which use{'' if len(units) > 1 else 's'} port {thing})" if units else called
        for place in dict.fromkeys(places):
            if inside := self.in_which(place):
                self.in_repo(*inside)
            else:
                self.on_machine(place)
                self.by_word(place, WRITES)
        if word and not (thing.startswith("/") and any(f.worth == CHANGED or f.worth == TOUCHES and f.effect for f in self.hits.values())):
            self.by_word(word, SAYS)
        return self.answer(called, word or posixpath.basename(thing.rstrip("/")), thing, more)

    # @spec WHY-018, WHY-019
    def on_port(self, port):
        """(the services of the system that listen on it, what else is to be said about it)"""
        try:
            users = self.users(port)
        except Unseen as e:
            self.missed.append(f"what uses port {port}: {plain(str(e), 200)}")
            return [], ""
        if not users:
            return [], f"Nothing listens on port {port} now. The service that used it may be stopped, and is found by its name."
        others = [plain(name, 80) for whose, name in users if whose != "system"]
        return [plain(name, 200) for whose, name in users if whose == "system"], \
            f"What listens on port {port} now is a program of the account {' and of '.join(others)}, and no service of the machine." if others else ""

    def touching(self, entries, epic, walk):
        if entries:
            self.hit(epic, walk, TOUCHES, f"Its change touches {', '.join(entries[:3])}{f' and {len(entries) - 3} more' if len(entries) > 3 else ''}.")

    # @spec WHY-010, WHY-011
    def on_machine(self, place):
        for epic, walk in self.walks:
            if package := self.packages.get((epic.name, walk.name)):
                self.touching([entry for entry in package["touches"] if both([entry], [place]) or place == "/"], epic, walk)

    # @spec WHY-011
    def by_file_name(self, word):
        """A unit that is gone, or a file that is not there yet: systemd does not know those."""
        for epic, walk in self.walks:
            if package := self.packages.get((epic.name, walk.name)):
                self.touching([entry for entry in package["touches"] if posixpath.basename(entry) in (word + unit for unit in UNITS) or word.endswith(UNITS) and posixpath.basename(entry) == word], epic, walk)
                for entry in package["touches"]:  # which may be another program's file about it
                    if posixpath.basename(entry) == word:
                        self.hit(epic, walk, SAYS, f"Its change touches a file of this name, {entry}.")

    # @spec WHY-029
    @staticmethod
    def landing(epic, walk):
        """(the walks that one merge brought, the one that landed them last, and the commit that had all of their work), or None for a walk that was merged by itself."""
        if not walk.last("gathered"):
            return None
        merge = walk.last("merged")["commit"]
        first = next(n for n, e in enumerate(epic.events) if e["kind"] == "merged" and e["commit"] == merge)
        names = [e["walk"] for e in epic.events if e["kind"] == "merged" and e["commit"] == merge]
        return [epic.walks[name] for name in names], next(e["commit"] for e in reversed(epic.events[:first]) if e["kind"] == "gathered")

    # @spec WHY-012, WHY-029
    def changed(self, epic, walk, spec):
        """The commits to show for what a walk did to such paths: its merge, or those that put its work with the epic's and that landed it."""
        lab, merge = self.there[walk.card["repo"]], walk.last("merged")["commit"]

        def differs(one, other):
            return lab.git("diff-tree", "--quiet", "-r", one, other, "--", spec, ok=(0, 1))[0]
        if not (landing := self.landing(epic, walk)):
            return [merge] if differs(f"{merge}^1", merge) else []
        found = [e["commit"] for e in walk.events if e["kind"] == "gathered" and differs(f"{e['commit']}^1", e["commit"])]
        whole, gathered = landing
        beyond = whole[-1] is walk and differs(f"{merge}^1", merge) and lab.text("rev-list", "-n1", f"{merge}^2", f"^{merge}^1", f"^{gathered}", "--", spec)
        return found + ([merge] if beyond else [])

    # @spec WHY-012, WHY-013, WHY-028
    def in_repo(self, name, path):
        """Each walk's own merge is asked, wherever it stands in the history by now. What else changed the path is not of any walk."""
        path = path.strip("/")
        if name not in self.there:
            return
        lab, spec, of_walks = self.there[name], f":(top,literal){path}" if path not in ("", ".") else ":(top)", set()

        def merge(epic, walk):
            commit = walk.last("merged")["commit"]
            return self.changed(epic, walk, spec), lab.text("rev-list", f"{commit}^1..{commit}", "--", spec).split()
        merged = [(f"the merge of {epic.name}/{walk.name}", epic, walk) for epic, walk in self.walks if walk.last("merged") and walk.card["repo"] == name]
        for (_, epic, walk), (changed, commits) in self.each(merge, merged):
            # @spec WHY-032
            of_walks |= {walk.last("merged")["commit"], walk.last("merged").get("landed") if walk.last("merged")["by"] == "desk" else None, *commits}
            if changed:
                self.hit(epic, walk, CHANGED, f"Its merge changed {plain(path or '.', 200)} in the {name} repo.")
        try:
            out = lab.git("log", "--branches", "--no-show-signature", "--no-color", "--format=%H%x00%cs%x00%an%x00%s", f"-n{MOST_COMMITS}", "--", spec)[1]
        except NotTaken as e:
            self.missed.append(f"the history of the {name} repo: {plain(str(e), 200)}")
            return
        lines = [line.split("\0") for line in out.decode(errors="replace").split("\n") if line.count("\0") == 3]
        if len(lines) == MOST_COMMITS:
            self.missed.append(f"what changed {plain(path, 200)} in the {name} repo before its last {MOST_COMMITS} commits")
        self.commits.setdefault(name, []).extend(f"{commit[:10]}  {plain(date)}  {plain(author)}: {plain(subject, 120)}" for commit, date, author, subject in lines if commit not in of_walks)

    # @spec WHY-014
    def by_word(self, word, worth):
        find = re.compile(rf"(?<![\w.~-]){re.escape(word)}(?![\w-])" if worth == WRITES else rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)

        def line_with(text):
            return next(((n, plain(line.strip(), 160)) for n, line in enumerate(text.split("\n"), 1) if find.search(line)), None)
        for epic, walk in self.walks:
            package = self.packages.get((epic.name, walk.name))
            texts = [("touches", "\n".join(package["touches"])), *((name, package[name]) for name in ("do", "check", "undo")),
                     *((path, file["text"]) for path, file in package["files"].items())] if package else []
            for name, text in texts:
                if found := line_with(text):
                    self.hit(epic, walk, worth, f"Its change names it in {plain(name, 200)}, line {found[0]}:", found[1])
                    break
            said = [("A question of the agent", e["question"]) if e["kind"] == "asked" else ("An answer of yours", e["answer"]) for e in walk.events if e["kind"] in ("asked", "answered")]
            for what, text in (("The card", walk.card["change"]), ("The card", walk.card["why"]), *said, ("The epic's request", epic.post["request"])):
                if found := line_with(text):
                    self.hit(epic, walk, CARD, f"{what} names it:", found[1])
                    break

    # @spec WHY-016
    def spoken_of(self, word):
        """Where the lab repo's documents have this word."""
        if LAB not in self.there or not word:
            return []
        lab = self.there[LAB]
        try:
            if lab.git("rev-parse", "--verify", "--quiet", "HEAD", ok=(0, 1, 128))[0]:
                return []  # there is no commit yet
            out = lab.git("grep", "-n", "-w", "-i", "-I", "-F", "-z", "--full-name", "--no-color", "--no-column", "-e", word, "HEAD", "--", ":(top)*.md", ok=(0, 1))[1]
        except NotTaken as e:
            self.missed.append(f"the lab repo's documents: {plain(str(e), 200)}")
            return []
        lines = re.findall(r"HEAD:([^\0]*)\0(\d+)\0([^\n]*)\n", out.decode(errors="replace"))
        return [f"{plain(path, 200)}:{number}: {plain(text.strip(), 200)}" for path, number, text in lines[:SPOKEN]]

    # ---- Answering ----

    # @spec WHY-020
    def answer(self, called, word, thing, more=""):
        hits = sorted(self.hits.values(), key=lambda f: (f.at, f.epic.name, f.walk.name), reverse=True)
        hits.sort(key=lambda f: f.rank)
        told = [f for f in hits if f.rank == hits[0].rank][:FULL]
        rest = [f for f in hits if f not in told]
        commits = {name: list(dict.fromkeys(lines)) for name, lines in self.commits.items() if lines}
        spoken = [] if hits or commits else self.spoken_of(word)  # before the opening, which says whether all was searched
        out = [self.opening(called, hits, commits, thing), "\n".join(wrapped(more, "", "")) if more else ""]
        if spoken:
            out.append(listed("Your lab repo speaks of it:", spoken))
        out += [self.trail(found) for found in told]
        if rest:
            out.append(listed("Also:", [f"{f.epic.name}/{f.walk.name} ({self.stands(f)}). {f.how}{' ' + f.quote if f.quote else ''}" for f in rest]) + "\nTo read one in full: lid-homelab why <epic>/<walk>")
        out += [listed(f"Changed in the {name} repo outside of any walk:", lines) for name, lines in commits.items()]
        if self.missed:
            out.append(listed("Not searched:", self.missed))
        return "\n\n".join(part for part in out if part)

    # @spec WHY-014, WHY-016, WHY-017, WHY-024
    def opening(self, called, hits, commits, thing):
        touching, hint = [f for f in hits if f.worth == TOUCHES], bool(hits) and hits[0].worth in (WRITES, SAYS, CARD)
        if not hits and self.missed:
            said = f"Nothing was found about {called}, but not everything could be searched. So this does not tell why it is there."
        elif not hits and commits:
            said = f"No walk in the record changed {called}."
        elif not hits:
            said = f"Nothing in the record is about {called}. No walk brought it or names it, so it was there before, or it came another way: by hand, or with a system package."
            said += " For a file on the machine, give its whole path." if "/" in thing and not thing.startswith("/") else ""
        elif hits[0].worth == NAMED:
            said = ""
        elif any(f.effect for f in touching):
            said = f"Changes that touch {called}, those that are applied first:"
        elif touching:
            said = f"No change that touches {called} is applied now" + (", but not everything could be searched." if self.missed else ", so none of those is why it is there.")
            said += " What comes first here only names it, which is a hint and no proof:" if hint else ""
        elif hint:
            said = f"No change is known to touch {called}. What follows only names it, which is a hint and no proof:"
        elif hits[0].worth == CHANGED:
            said = f"These merges changed {called if called.endswith(' repo') else f'{called} in the lab repo'}, the last first:"
        else:
            said = ""
        return "\n".join(wrapped(said, "", "")) if said else ""

    @staticmethod
    def stands(found):
        over = f", in a {found.epic.over} epic" if found.epic.over else ""
        return (f"its change {MACHINE[found.walk.machine]}" if found.walk.machine else found.walk.state) + over

    def signed(self, name, event, kind, fits):
        """Whether the stored statement behind an event is the owner's and says what the event does."""
        try:
            return fits(self.approval.statement(name, event["approval"], kind).get(event["walk"]) or {})
        except Refused:  # ssh-keygen cannot be run
            return False

    # @spec WHY-021
    def trail(self, found):
        """Rows of (name, text in the command's words or None, somebody else's words or None)."""
        epic, walk, merged = found.epic, found.walk, found.merged
        posted, rows = epic.events[0], [("Found by", found.how, found.quote)]
        rows.append(("Asked for", f"{day(posted['at'])}, posted by {'you' if posted['by'] == 'owner' else 'an agent'}:", epic.post["request"]))
        rows += [("Change", None, walk.card["change"]), ("Because", None, walk.card["why"]), *self.approved(epic, walk), *self.amended(epic, walk)]
        for n, event in enumerate(walk.events):
            if event["kind"] == "asked":
                answer = next((e for e in walk.events[n:] if e["kind"] in ("answered", "failed", "stopped")), None)
                rows.append(("It asked", None, event["question"]))
                rows.append(("You said", None, answer["answer"]) if answer and answer["kind"] == "answered" else ("", "There was no answer.", None))
        if merged:
            whole = (self.landing(epic, walk) or ([walk], None))[0]
            before = whole[-1].events[:next(n for n, e in enumerate(whole[-1].events) if e["kind"] == "merged")]
            held = next((e for e in reversed(before) if e["kind"] in ("held", "handed-in")), None)
            if held and held["kind"] == "held":  # @spec WHY-022
                rows.append(("Held", None, several(held["reasons"])))
                rows.append(("", "You looked at the work and accepted it." + self.of_acceptance(epic, whole[-1], merged["commit"]), None))
            others = " and ".join(w.name for w in whole if w is not walk)
            rows.append(("Merged", f"{day(merged['at'])}, into {walk.card['merge_into']}{f' of the {repo} repo' if (repo := walk.card['repo']) != LAB else ''}"
                                   f"{f', together with {others}' if others else ''}. To see it:", None))
            lab, commits, documents = self.labs.get(repo), self.shown(epic, walk), self.documents(epic, walk)
            rows += [(None, f"git -C {lab.repo if lab else repo} show --first-parent {commit[:12]}", None) for commit in commits]
            if (page := report.path_of(epic.name, walk.name)) in documents:  # @spec WHY-031
                documents.remove(page)
                rows.append(("Report", page, None))
            rows += [("Documents" if not n else "", document, None) for n, document in enumerate(documents[:SPOKEN] + ([f"and {len(documents) - SPOKEN} more"] if len(documents) > SPOKEN else []))]
        else:
            on = walk.state == "to-land" and walk.last("handed-over")["branch"]
            rows.append(("State", f"Its work is on the branch {on}, and waits for you to land it." if on else f"The walk is {walk.state}, and nothing of it is merged.", None))
        rows += self.on_the_machine(epic, walk) if walk.machine else []
        return f"{epic.name}/{walk.name}{f' (its epic is {epic.over})' if epic.over else ''}\n" + "\n".join(row(*one) for one in rows)

    def shown(self, epic, walk):
        """The commits that show what a walk did, where they can be told apart."""
        with contextlib.suppress(NotTaken, KeyError):
            return self.changed(epic, walk, ":(top)") or [walk.last("merged")["commit"]]
        return [walk.last("merged")["commit"]]

    # @spec WHY-022, WHY-023
    def approved(self, epic, walk):
        approved = walk.last("approved")
        if not approved:
            return [("Approved", "No." if epic.over else "Not yet.", None)]
        said = f"By you on {day(approved['at'])}, {'to run without you' if approved['mode'] == 'auto' else 'to go ahead with you'}"
        said += f", with {REVIEWS[approved['review']]}." if "review" in approved else "."
        return [("Approved", *self.of_approval(epic, walk, approved, said))]

    # @spec WHY-030
    def amended(self, epic, walk):
        amended = walk.last("amended")
        if not amended or walk.events.index(amended) < walk.events.index(walk.last("approved")):
            return []
        proposed = next(e for e in reversed(walk.events[:walk.events.index(amended)]) if e["kind"] == "proposed")
        said = f"On {day(amended['at'])} you signed a change to its card: {', '.join(PARTS[key] for key in proposed['changes'])}."
        said, against = self.of_approval(epic, walk, amended, said)
        return [("Changed", said, against), ("", "It was needed because:", proposed["why"])]

    def of_approval(self, epic, walk, approved, said):
        """(what is said of an approval and its signature, and the reasons that stood against it, or None)"""
        against = None
        try:
            fits = self.approval.is_signed(epic, walk, approved)
        except Refused:  # ssh-keygen cannot be run
            fits = False
        if not fits:
            said += f" The {UNCHECKED}"
        if approved["verdict"] == "none":
            said += " There was no verdict on its risk yet."
        elif approved["verdict"] != approved["mode"]:
            before = walk.events[:walk.events.index(approved)]
            judged = next((e for e in reversed(before) if e["kind"] == "judged" and e["about"] == "card" and e["verdict"] == approved["verdict"]), None)
            said += f" The risk check had said {approved['verdict']}{':' if judged else '.'}"
            against = several(judged["reasons"]) if judged else None
        return said, against

    # @spec WHY-023
    def of_acceptance(self, epic, walk, commit):
        """What is wrong with the acceptance of this very merge, or ""."""
        try:
            merge = tuple(self.there[walk.card["repo"]].text("rev-parse", f"{commit}^1", f"{commit}^{{tree}}").split())
        except (NotTaken, KeyError):
            return f" That could not be checked, since the {walk.card['repo']} repo could not be read."
        try:
            return "" if merge in self.approval.answers(epic.name, walk) else f" The {UNCHECKED}"
        except Refused:
            return f" The {UNCHECKED}"

    # @spec WHY-021, WHY-023
    def on_the_machine(self, epic, walk):
        rows, applying = [("Machine", f"The change {MACHINE[walk.machine]}.", None)], walk.last("applying")
        known = walk.events[:walk.events.index(applying)] if applying else walk.events
        judged = next((e for e in reversed(known) if e["kind"] == "judged" and e["about"] == "change"), None)
        if judged:
            rows.append(("", f"The risk check said {judged['verdict']} on {day(judged['at'])}:", several(judged["reasons"])))
        rows += [("", f"{BECAME[e['kind']]} on {day(e['at'])}{':' if 'reason' in e else '.'}", e.get("reason")) for e in walk.events if e["kind"] in BECAME]
        if applying and not self.signed(epic.name, applying, "apply", lambda got: got.get("package") == applying["package"]):
            rows.append(("", f"The last apply: its {UNCHECKED}", None))
        undoing = walk.last("undoing")
        if undoing:
            of = next(e for e in reversed(walk.events[:walk.events.index(undoing)]) if e["kind"] == "applying")
            if not self.signed(epic.name, undoing, "undo", lambda got: got.get("apply") == of["approval"]):
                rows.append(("", f"The last undo: its {UNCHECKED}", None))
        return rows

    def documents(self, epic, walk):
        try:
            lab, landing, found = self.there[walk.card["repo"]], self.landing(epic, walk), set()

            def between(one, other):
                out = lab.git("diff-tree", "--name-only", "--no-renames", "-r", "-z", one, other, "--", ":(top)docs")[1]
                return {plain(path, 200) for path in out.decode(errors="surrogateescape").split("\0") if path}
            for commit in self.changed(epic, walk, ":(top)docs"):
                own = between(f"{commit}^1", commit)
                found |= own & between(landing[1], commit) if landing and commit == walk.last("merged")["commit"] else own
        except (NotTaken, KeyError):
            return []
        return sorted(found)


# ---- On the terminal ----

def width():
    """Of the terminal, also when the answer goes to a pager in it."""
    for stream in (1, 2, 0):
        with contextlib.suppress(OSError):
            if columns := os.get_terminal_size(stream).columns:
                return columns
    return 80


# @spec WHY-026
def wrapped(text, first, later):
    """The lines of a text, none wider than the terminal, which would go on at its left edge: there, only the command's own words stand."""
    wide = max(40, min(width(), 120)) - max(len(first), len(later))
    wide = wide // 2 if any(unicodedata.east_asian_width(c) in "WF" for c in text) else wide
    lines = [part for line in text.split("\n") for part in textwrap.wrap(line, wide, break_on_hyphens=False) or [""]]
    return [((later if n else first) + line).rstrip() for n, line in enumerate(lines)]


def listed(head, lines):
    more = [f"  and {len(lines) - LINES} more"] if len(lines) > LINES else []
    return "\n".join([head, *(part for line in lines[:LINES] for part in wrapped(line, "  ", "      ")), *more])


def row(name, said, quote):
    """A name, and beside it what the command says and what somebody else wrote, which has a line down its side. Without a name: a command to copy, whole."""
    side = " " * 13
    if name is None:
        return side + said
    out = wrapped(said, side, side) if said else []
    out += wrapped(cut(quote), side + "│ ", side + "│ ") if quote else []
    return f"  {name:<11}{out[0][13:]}" + "".join("\n" + line for line in out[1:])


# @spec WHY-001, WHY-002, WHY-003, WHY-025
def main(cfg, thing):
    owner = cfg["owner.account"]
    if os.geteuid() != pwd.getpwnam(owner).pw_uid:
        raise Refused(f"the record is {owner}'s, so run this as {owner} and without sudo")
    thing = thing.strip()
    if not thing or len(thing) > 4096 or "\n" in thing or text_problem(thing):
        raise Refused("say what: a path, a service, a port, a file of the lab repo, or an epic")
    return Why(Record(cfg["paths.state"], write=False), {name: Lab(repo["path"]) for name, repo in cfg.repos.items()}).ask(thing)
