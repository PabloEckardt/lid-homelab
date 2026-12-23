"""The desk's side of applying: reads the change a walk ships, has the owner's signature made, and hands it to the root helper.

Design: docs/intent/apply/apply-design.md
"""
import hashlib
import json
import posixpath
import tomllib

from . import root, wire
from .merge import LINK, SUBMODULE, Lab, names, overlaps, plain
from .record import Refused, text_problem

SCRIPTS = ("do", "check", "undo")
MOST_TEXT, MOST_FILES, MOST_TOUCHED = 256 * 1024, 200, 200
NEEDS = ("to-apply", "set-aside", "rolled-back", "undone")


def folder_of(epic, walk):
    return f"changes/{epic}/{walk}"


def read_text(lab, blob):
    """(text, why the owner could not read it)"""
    try:
        text = lab.git("cat-file", "blob", blob)[1].decode()
    except UnicodeDecodeError:
        return "", "is not text"
    for c in sorted(set(text)):
        if c not in "\n\t" and (why := text_problem(f".{c}.")):
            return "", "holds a carriage return" if c == "\r" else why
    return text, None


def is_place(path):
    return (isinstance(path, str) and path.startswith("/") and path == posixpath.normpath(path) and not path.startswith("//") and path.count("/") > 1
            and "\n" not in path and "\t" not in path and text_problem(path) is None)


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
        if why or text_problem(path):
            problems.append(f"it uses {plain(path)}, which {why or 'has a name that cannot be shown'}")
        files[path] = {"text": text, "program": mode == "100755"}
    return {**texts, "touches": good, "files": files}, problems


class Applier:
    """Every method but look is called with the desk's lock held."""

    def __init__(self, runner, socket=root.SOCKET):
        self.runner, self.record, self.approval, self.socket = runner, runner.record, runner.approval, socket

    def ask(self, verb, **more):
        try:
            return wire.ask(verb, path=self.socket, who="the root helper", **more)
        except wire.Refusal as e:
            raise Refused(*e.reasons) from None

    def package(self, lab, epic, walk):
        """The package's text, from the walk's merge commit."""
        commit = next((e["commit"] for e in walk.events if e["kind"] == "merged" and e.get("change")), None)
        if commit is None:
            raise Refused(f"{walk.name} has no change to apply")
        change, problems = change_of(lab, commit, epic, walk.name)
        if problems or not change:
            raise Refused("the change cannot be read as it was merged", *problems)
        return json.dumps({"format": 1, "epic": epic, "walk": walk.name, "commit": commit, **change}, sort_keys=True)

    @staticmethod
    def last(walk, kind):
        """The id of the last statement of this kind."""
        return next((e["approval"] for e in reversed(walk.events) if e["kind"] == kind), None)

    # @spec APPLY-014
    def later(self, lab, epic, name, package):
        """Which walk that was merged later is applied and touches the same paths, or None."""
        mine = json.loads(package)
        for other in self.record.epics():
            for walk in other.walks.values() if not other.damaged else ():
                if walk.machine != "applied" or (other.name, walk.name) == (epic, name):
                    continue
                theirs = json.loads(self.package(lab, other.name, walk))
                if (lab.git("merge-base", "--is-ancestor", mine["commit"], theirs["commit"], ok=(0, 1))[0] == 0
                        and any(overlaps([a.lstrip("/"), a.lstrip("/") + "/**"], [b.lstrip("/"), b.lstrip("/") + "/**"]) for a in mine["touches"] for b in theirs["touches"])):
                    return f"{other.name}/{walk.name}"
        return None

    # @spec APPLY-010, APPLY-041
    def look(self, epic, name, change):
        """What the owner is shown of a change. Done without the desk's lock."""
        with change():
            walk = self.runner.walk(epic, name)[1]
            later_lab = Lab(self.runner.lab.repo)
            package = self.package(later_lab, epic, walk)
            later = self.later(later_lab, epic, name, package) if walk.machine in NEEDS else None
            applied = self.last(walk, "applying") if walk.machine == "applied" else None
        got = {**json.loads(package), "package": hashlib.sha256(package.encode()).hexdigest(), "later": later, "changed": [], "problem": None}
        try:
            stands = self.ask("state", id=applied or "0" * 32)
            got["changed"] = stands.get("changed", [])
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
        try:
            self.ask("state", id="0" * 32)
        except wire.Broken as e:
            raise Refused(str(e)) from None

    # @spec APPLY-012, APPLY-013
    def apply(self, password, epic, name, package):
        """package: the SHA-256 of what the owner was shown."""
        walk = self.runner.walk(epic, name)[1]
        self.may(epic, name, "applying", package=package)
        lab = self.runner.lab
        text = self.package(lab, epic, walk)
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
        if not set(self.ask("state", id=number).get("changed", [])) <= set(changed):
            raise Refused("something has changed the same files since your page showed this; look again")
        self.hand_over(password, epic, name, "undo", {"apply": number, "changed": changed}, "", {"kind": "undoing"}, "not-undone")

    def hand_over(self, password, epic, name, kind, terms, package, event, otherwise):
        number, said, signature = self.approval.sign_for_root(password, epic, name, kind, terms)
        self.record.add(epic, {**event, "by": "owner", "walk": name, "approval": number})
        try:
            self.ask("begin", said=said.decode(), signature=signature.hex(), key=self.approval.public_key(), package=package)
        except Refused as e:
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
                self.runner.add(epic, walk.name, otherwise, reason="The root helper knows nothing of it, so it was not begun.")
            elif state == "not-begun":
                self.runner.add(epic, walk.name, otherwise, reason=reason)
            elif state in ("rolled-back", "broken"):
                self.runner.add(epic, walk.name, state, reason=reason)
            elif state in ("applied", "undone"):
                self.runner.add(epic, walk.name, state)
