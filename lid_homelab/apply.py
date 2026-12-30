"""The desk's side of applying: reads the change a walk ships, has the owner's signature made, and hands it to the root helper.

Design: docs/intent/apply/apply-design.md
"""
import contextlib
import hashlib
import json
import posixpath
import tomllib
import unicodedata

from . import root, wire
from .merge import LINK, SUBMODULE, NotTaken, names, plain
from .record import MAIN, Refused, text_problem

SCRIPTS = ("do", "check", "undo")
MOST_TEXT, MOST_FILES, MOST_TOUCHED = 256 * 1024, 200, 200
NEEDS = ("to-apply", "set-aside", "rolled-back", "undone")


def folder_of(epic, walk):
    return f"changes/{epic}/{walk}"


def unseen(text, more=""):
    """Why the owner could not read this as it is, or None. A selector that chooses how an emoji looks shows nothing after a digit or a letter."""
    for c in sorted(set(text)):
        if c in "\ufe0e\ufe0f":
            return f"holds a character that cannot be seen (U+{ord(c):04X})"
        if c not in more and (why := text_problem(f".{c}.")):
            return "holds a carriage return" if c == "\r" else why
    return None


def read_text(lab, blob):
    """(text, why the owner could not read it)"""
    try:
        text = lab.git("cat-file", "blob", blob)[1].decode()
    except UnicodeDecodeError:
        return "", "is not text"
    why = unseen(text, "\n\t")
    return ("", why) if why else (text, None)


def is_shown(path):
    """Whether a path is seen as what it is."""
    return not any(c in "\n\t" or c != " " and unicodedata.category(c) == "Zs" for c in path) and unseen(path) is None and text_problem(path) is None


def is_place(path):
    return isinstance(path, str) and path.startswith("/") and path == posixpath.normpath(path) and not path.startswith("//") and path.count("/") > 1 and is_shown(path)


def both(one, others):
    """Whether two lists of paths on the machine have one in common, or one that lies in another."""
    return any((a + "/").startswith(b + "/") or (b + "/").startswith(a + "/") for a in one for b in others)


# @spec APPLY-002, APPLY-003
def change_of(lab, tree, epic, walk):
    """(the change that a tree holds for a walk, what is wrong with it), or (None, []) where there is none."""
    folder = folder_of(epic, walk)
    if not lab.git("ls-tree", "-z", tree, "--", folder)[1]:
        return None, []
    entries = {}
    for line in lab.git("ls-tree", "-r", "-z", "-l", tree)[1].decode(errors="surrogateescape").split("\0"):
        if line:
            about, _, path = line.partition("\t")
            mode, _, blob, size = about.split()
            entries[path] = (mode, blob, int(size) if size != "-" else 0)
    ours = {path.removeprefix(folder + "/"): entry for path, entry in entries.items() if path.startswith(folder + "/")}
    problems = [f"{folder} lacks {name}" for name in (*SCRIPTS, "change.toml") if name not in ours]
    problems += [f"{folder} holds {plain(name)}, which is no part of a change" for name in ours if name not in (*SCRIPTS, "change.toml")]
    problems += [f"{folder}/{plain(name)} is a link or a submodule" for name, entry in ours.items() if entry[0] in (LINK, SUBMODULE)]
    if problems:
        return {}, problems
    total = sum(ours[name][2] for name in ours)
    if total > MOST_TEXT:
        return {}, [f"the change is more than {MOST_TEXT // 1024} KiB"]
    texts = {}
    for name in ours:
        texts[name], why = read_text(lab, ours[name][1])
        problems += [f"{folder}/{name} {why}"] if why else []
    problems += [f"{folder}/{name} is blank" for name in ("do", "check") if not problems and not texts[name].strip()]
    if problems:
        return {}, problems
    try:
        listed = tomllib.loads(texts.pop("change.toml"))
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        return {}, [f"{folder}/change.toml is not TOML: {plain(str(e), 200)}"]
    where = f"{folder}/change.toml"
    problems += [f"{where} lacks {key}" for key in ("touches", "uses") if key not in listed]
    problems += [f"{where} has a key that is not known: {plain(key)}" for key in listed if key not in ("touches", "uses")]
    touches, uses = listed.get("touches", []), listed.get("uses", [])
    if not isinstance(touches, list) or len(touches) > MOST_TOUCHED:
        problems.append(f"{where}: touches is a list of at most {MOST_TOUCHED} paths")
        touches = []
    wrong = [t for t in touches if not is_place(t)]
    problems += [f"{where}: touches has {plain(str(t))!r}, which is not a plain absolute path of two or more parts" for t in wrong]
    good = sorted(t for t in touches if t not in wrong)
    problems += [f"{where}: touches has {plain(b)} twice" if a == b else f"{where}: touches has {plain(b)}, which lies in {plain(a)}"
                 for n, a in enumerate(good) for b in good[n + 1:] if b == a or b.startswith(a + "/")]
    used = {}
    if not isinstance(uses, list):
        problems.append(f"{where}: uses is a list of paths in the repo")
        uses = []
    for use in uses:
        found = {p: e for p, e in entries.items() if isinstance(use, str) and (p.startswith(use[:-2]) if use.endswith("/**") else p == use)}
        if not found:
            problems.append(f"{where}: uses has {plain(str(use))!r}, and there is no such file in the repo")
        used |= found
    links = [p for p, entry in used.items() if entry[0] in (LINK, SUBMODULE)]
    problems += [f"it uses links or submodules: {names(links)}"] if links else []
    total += sum(entry[2] for entry in used.values())
    if len(used) > MOST_FILES or total > MOST_TEXT:
        problems.append(f"the change with the files it uses is more than {MOST_TEXT // 1024} KiB or {MOST_FILES} files")
    if problems:
        return {}, problems
    files = {}
    for path, (mode, blob, _) in used.items():
        text, why = read_text(lab, blob)
        if why or not is_shown(path):
            problems.append(f"it uses {plain(path)}, which {why or 'has a name that cannot be shown'}")
        files[path] = {"text": text, "program": mode == "100755"}
    return {**texts, "touches": good, "files": files}, problems


# @spec APPLY-002, APPLY-005
def problems_of(lab, tree, epic, walk):
    """What is wrong with the change that handed-in work ships: with the change itself, and with where on this machine it would write."""
    change, problems = change_of(lab, tree, epic, walk)
    for path in change["touches"] if change and not problems else ():
        with contextlib.suppress(OSError):  # what the owner's account cannot look at, the helper will
            try:
                root.place_of(path)
            except root.NotDone as e:
                problems.append(f"{folder_of(epic, walk)}/change.toml: touches has {plain(str(e), 600)}")
    return problems


# @spec APPLY-016
def package_of(lab, epic, walk):
    """The package's text, from the walk's merge commit."""
    commit = next((e["commit"] for e in walk.events if e["kind"] == "merged" and e.get("change")), None)
    if commit is None:
        raise Refused(f"{walk.name} has no change to apply")
    change, problems = change_of(lab, commit, epic, walk.name)
    if problems or not change:
        raise Refused("the change cannot be read as it was merged", *problems)
    return json.dumps({"format": 2, "epic": epic, "walk": walk.name, "repo": walk.card["repo"], "machine": MAIN, "commit": commit, **change}, sort_keys=True)


class Applier:
    """Every method but look is called with the desk's lock held."""

    def __init__(self, runner, socket=root.SOCKET):
        self.runner, self.record, self.approval, self.socket = runner, runner.record, runner.approval, socket

    def ask(self, verb, **more):
        try:
            return wire.ask(verb, path=self.socket, who="the root helper", **more)
        except wire.Refusal as e:
            raise Refused(*e.reasons) from None

    @staticmethod
    def last(walk, kind):
        """The id of the last statement of this kind."""
        return next((e["approval"] for e in reversed(walk.events) if e["kind"] == kind), None)

    # @spec APPLY-014
    def later(self, lab, epic, name, package):
        """Which walk that was merged later is applied and touches the same paths, or None."""
        mine, found = json.loads(package), self.record.epic(epic)
        at, order = found.walks[name].last("merged")["at"], {e["walk"]: n for n, e in enumerate(found.events) if e["kind"] == "gathered"}

        def before(one, other):
            return lab.git("merge-base", "--is-ancestor", one, other, ok=(0, 1, 128))[0] == 0

        def touched(other, walk):
            try:
                return json.loads(package_of(self.runner.lab_of(walk), other.name, walk))["touches"]
            except (NotTaken, Refused):  # its repo is gone or away, and the helper knows it still
                known = self.ask("state", id=self.last(walk, "applying"))
                if "touches" not in known:
                    raise Refused(f"{other.name}/{walk.name} was merged later and is applied. Its repo cannot be read and the root helper does not know what it touched, so nobody can tell whether "
                                  "it changed the same files. Bring its repo back first")
                return known["touches"]

        def is_later(walk):
            merge = walk.last("merged")
            if walk.card["repo"] == mine["repo"]:
                if merge["commit"] == mine["commit"]:  # they landed together
                    return order[walk.name] > order[name]
                if before(mine["commit"], merge["commit"]) or before(merge["commit"], mine["commit"]):
                    return before(mine["commit"], merge["commit"])
            return merge["at"] >= at
        for other in self.record.epics():
            for walk in other.walks.values() if not other.damaged else ():
                if walk.machine == "applied" and (other.name, walk.name) != (epic, name) and is_later(walk) and both(mine["touches"], touched(other, walk)):
                    return f"{other.name}/{walk.name}"
        return None

    # @spec APPLY-010, APPLY-041
    def look(self, epic, name, change):
        """What the owner is shown of a change. Done without the desk's lock."""
        with change():
            walk = self.runner.walk(epic, name)[1]
            lab = self.runner.lab_of(walk)
            package = package_of(lab, epic, walk)
            later, problem = None, None
            try:
                later = self.later(lab, epic, name, package) if walk.machine in NEEDS else None
            except wire.Broken as e:
                problem = str(e)
            applied = self.last(walk, "applying") if walk.machine == "applied" else None
        got = {**json.loads(package), "package": hashlib.sha256(package.encode()).hexdigest(), "later": later, "changed": [], "above": None, "problem": problem}
        try:
            got["problem"] = problem or (self.ask("knows", key=self.approval.public_key())["problem"] if self.approval.has_key() else "No password is set yet.")
            if applied:
                stands = self.ask("state", id=applied)
                got |= {"changed": stands.get("changed", []), "above": stands.get("above")}
        except wire.Broken as e:
            got["problem"] = str(e)
        return got

    # @spec APPLY-039
    def output(self, epic, name, change):
        with change():
            walk = self.runner.walk(epic, name)[1]
            number = self.last(walk, "applying")
        return self.ask("output", id=number)["text"] if number else ""

    def may(self, epic, walk, kind, **more):
        """Refused when this event could not come next, before anything is signed."""
        why = self.record.sound(epic).problem({"at": "2000-01-01T00:00:00Z", "by": "owner", "kind": kind, "walk": walk, "approval": "0" * 32, **more})
        if why:
            raise Refused(why)
        busy = [f"{e.name}/{w.name}" for e in self.record.epics() for w in e.walks.values() if w.machine in ("applying", "undoing")]
        if busy:
            raise Refused(f"{busy[0]} is being carried out on the machine; wait for it to end")
        self.approval.need_key()
        try:
            problem = self.ask("knows", key=self.approval.public_key())["problem"]
        except wire.Broken as e:
            problem = str(e)
        if problem:
            raise Refused(problem)

    # @spec APPLY-012, APPLY-013
    def apply(self, password, epic, name, package):
        """package: the SHA-256 of what the owner was shown."""
        walk = self.runner.walk(epic, name)[1]
        self.may(epic, name, "applying", package=package)
        lab = self.runner.lab_of(walk)
        text = package_of(lab, epic, walk)
        if hashlib.sha256(text.encode()).hexdigest() != package:
            raise Refused("this is not the change your page showed; look at it again")
        later = self.later(lab, epic, name, text)
        if later:
            raise Refused(f"{later} was merged later, touches the same files and is applied, so this would put older things in its place. "
                          "Undo that one first, or ask for a new walk")
        self.hand_over(password, epic, name, "apply", {"package": package}, text, {"kind": "applying", "package": package}, "not-applied")

    # @spec APPLY-040, APPLY-041
    def undo(self, password, epic, name, changed):
        """changed: the paths that the owner was told are not as the change left them."""
        walk = self.runner.walk(epic, name)[1]
        self.may(epic, name, "undoing")
        number = self.last(walk, "applying")
        stands = self.ask("state", id=number)
        if stands.get("above"):
            raise Refused(f"{stands['above']} was applied later and touches the same files; undo that one first")
        if not set(stands.get("changed", [])) <= set(changed):
            raise Refused("something has changed the same files since your page showed this; look again")
        self.hand_over(password, epic, name, "undo", {"apply": number, "changed": changed}, "", {"kind": "undoing"}, "not-undone")

    def hand_over(self, password, epic, name, kind, terms, package, event, otherwise):
        number, said, signature = self.approval.sign_for_root(password, epic, name, kind, terms)
        self.record.add(epic, {**event, "by": "owner", "walk": name, "approval": number})
        try:
            self.ask("begin", said=said.decode(), signature=signature.hex(), key=self.approval.public_key(), package=package)
        except Refused as e:
            with contextlib.suppress(Refused, wire.Broken):  # @spec APPLY-029
                self.ask("void", id=number)
            self.runner.add(epic, name, otherwise, reason=plain("; ".join(e.problems), 2000))
            raise
        except wire.Broken:
            pass  # it may have begun; settle() finds out

    def pending(self):
        return [(e.name, w) for e in self.record.epics() if not e.damaged for w in e.walks.values() if w.machine in ("applying", "undoing")]

    # @spec APPLY-050, APPLY-051
    def settle(self):
        """Write down how what is under way has ended, if it has."""
        for epic, walk in self.pending():
            got = self.ask("state", id=self.last(walk, walk.machine))
            otherwise = "not-applied" if walk.machine == "applying" else "not-undone"
            state = got["state"]
            reason = plain(got.get("reason") or "the root helper gave no reason", 2000)
            if state is None:
                if self.ask("void", id=self.last(walk, walk.machine))["state"] == "not-begun":
                    self.runner.add(epic, walk.name, otherwise, reason="The root helper knew nothing of it, so it was not begun.")
            elif state == "not-begun":
                self.runner.add(epic, walk.name, otherwise, reason=reason)
            elif state in ("rolled-back", "broken"):
                self.runner.add(epic, walk.name, state, reason=reason)
            elif state in ("applied", "undone"):
                self.runner.add(epic, walk.name, state)
