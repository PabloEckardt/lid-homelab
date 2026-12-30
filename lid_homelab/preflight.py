"""The preflight: what can be told of a card while it is a draft, from its repo and from trying its checks.

Every method is called with the desk's lock held, but for `read`, which takes time and needs nothing of the desk's.
Design: docs/intent/work/preflight/preflight-design.md
"""
import collections
import hashlib
import itertools
import json
import posixpath
import re
import secrets
import shlex
import time

from .config import OWN_WAY
from .merge import Lab, NotTaken, in_scope, overlaps, plain
from .record import APPROVABLE, MAIN, MOST_SAID, Refused
from .rules import DOCUMENTS, TESTS

LARGE = 12               # paths of a scope
NAMED = 12               # files that a hint names
PROGRAMS = 200           # that are looked for elsewhere
SEARCH = 20              # seconds
AGAIN = 600              # seconds between two tries of a card
UNANSWERED = 3           # times that a card is offered and nothing is heard of it
NUMBERS = 40
DESIGN = "docs/high-level-design.md"
PROGRAM = re.compile(r"\.(?:py|[cm]?[jt]sx?|sh|bash|zsh|go|rs|rb|pl|php|java|kt|swift|lua|c|h|cc|cpp|hpp)$")
# With the options that are given a text or a module to run, and those that take the next word as their value.
INTERPRETERS = {**dict.fromkeys(("sh", "bash", "zsh", "dash"), ({"c", "s"}, {"o", "O", "--rcfile", "--init-file"})),
                **dict.fromkeys(("python", "python3"), ({"c", "m"}, {"W", "X", "--check-hash-based-pycs"})),
                "node": ({"e", "p", "--eval", "--print"}, {"r", "C", "--import", "--require", "--loader", "--experimental-loader", "--conditions", "--watch-path"}),
                "perl": ({"e", "E"}, {"I"}), "ruby": ({"e"}, {"r", "I", "C"}), "source": (set(), set()), ".": (set(), set())}
ALONE = {"--test", "--no-warnings", "--enable-source-maps", "--trace-warnings", "--norc", "--noprofile", "--posix", "--login", "--debug", "--verbose"}  # long options that take no value
BEFORE = {"env", "command", "time", "exec", "nice", "!"}  # words that a command can stand behind
MAKES_NOTHING = {"set", "unset", "export", "test", "[", "[[", ":", "true", "echo", "umask", "ulimit", "type"}
SHELL = re.compile(r"""(?P<space>[^\S\n]+|\\\n)|(?P<into>&>>?|\d*[<>]+(?!\()[&|]?)|(?P<pipe>\|&?(?!\|))|(?P<end>&&|\|\||[<>]\(|[;&()\n])|(?P<word>(?:\\.|'[^']*'|"(?:\\.|[^"\\])*"|[^\s;|&()<>'"\\])+)""", re.S)
ID = re.compile(r"\*\*([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*)-(\d{2,4})\*\*")
NOT_FOUND = 127          # how a shell ends that does not find a command
OTHERS = 8               # walks of other epics that are named to one walk
RETRY = 30               # seconds until a repo that no walk can start in is read again
UNDER_WAY = ("running", "waiting", "checking", "amending")


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode(errors="surrogatepass")).hexdigest()


def commands_of(card):
    return [check["run"] for check in card["checks"]] + ([card["try"]["run"]] if card["try"] else [])


def words_of(command):
    """The words of a shell command without their quotes, as (kind, text). ValueError when it is none that can be read so."""
    at = 0
    while at < len(command):
        if not (got := SHELL.match(command, at)):
            raise ValueError("a quote is not closed")
        at = got.end()
        if got.lastgroup == "word":
            if got[0].startswith("#"):
                return
            yield "word", "".join(shlex.split(got[0]))
        elif got.lastgroup != "space":
            yield got.lastgroup, got[0]


def given_to(interpreter, words):
    """The file that an interpreter is told to run, or None."""
    codes, valued = INTERPRETERS[interpreter]
    words = iter(words)
    for word in words:
        if word == "--":
            return next(words, None)
        if word[:1] not in ("-", "+"):
            return word
        if word.startswith("--"):
            name, has_value, _ = word.partition("=")
            if name in codes:
                return None
            if name in valued and not has_value:
                next(words, None)
            elif not has_value and name not in ALONE:
                return None  # the next word may be its value
            continue
        for n, letter in enumerate(word[1:] or "-", 1):
            if letter in codes or letter == "-":  # `-` by itself is what comes in
                return None
            if letter in valued:
                if n == len(word) - 1:
                    next(words, None)
                break  # else the value is the rest of the word
    return None


# @spec WORK-PREFLIGHT-003
def files_run(command):
    """The files of the repo that a command runs, as far as can be told from its words. What comes after a part that can have made them is left alone."""
    found, part, into, wrote = [], [], "", False
    try:
        for kind, text in [*words_of(command), ("end", ";")]:
            if kind == "into":
                into = text
            elif kind == "word":
                part += [] if into else [text]
                wrote |= ">" in into and not into.endswith("&") and text != "/dev/null"
                into = ""
            else:
                while part and (part[0] in BEFORE or re.fullmatch(r"\w+=.*", part[0], re.S)):
                    part.pop(0)
                name = posixpath.basename(part[0]) if part else None
                if part:
                    found.append(given_to(name, part[1:]) if name in INTERPRETERS else part[0] if "/" in part[0] else None)
                if wrote or part and kind == "end" and name not in MAKES_NOTHING:
                    break
                part = []
    except ValueError:
        return []
    return [path for path in map(posixpath.normpath, filter(None, found)) if re.fullmatch(r"[\w+-][\w./+-]*", path)]


def is_program(path, mode):
    return bool(PROGRAM.search(path)) or mode == "100755" and "." not in posixpath.basename(path)


def names_of(program, often):
    """What other files call a program by."""
    name = posixpath.basename(program)
    yield name if often[name] == 1 and len(name) > 4 else program
    if program.endswith(".py"):
        stem, dotted = name[:-3], program[:-3].replace("/", ".")
        yield from (f"import {stem}", f"from {stem} import", f".{stem} import", *([dotted] if "." in dotted else []))


# @spec WORK-PREFLIGHT-001, WORK-PREFLIGHT-002, WORK-PREFLIGHT-003, WORK-PREFLIGHT-007, WORK-PREFLIGHT-008, WORK-PREFLIGHT-010
def read(lab, commit, card, others, skill=None):
    """What a repo tells of a card at this commit. others: the scopes of the walks that come before it; skill: the repo's own for walks, or None."""
    entries = [entry.split("\t", 1) for entry in lab.git("ls-tree", "-r", "-z", commit)[1].decode(errors="surrogateescape").split("\0") if entry]
    modes = {path: head.split(" ")[0] for head, path in entries}
    inside = {path for path in modes if in_scope(path, card["scope"])}
    folders = {path.rsplit("/", n)[0] for path in modes for n in range(1, path.count("/") + 1)}
    there = [path for scope in (card["scope"], *others) for path in scope]
    found = {"design": DESIGN in modes and DESIGN not in inside, "uses": [], "more": 0,
             "missing": sorted({(command, path) for command in commands_of(card) for path in files_run(command) if path not in modes and path not in folders and not in_scope(path, there)})}
    if skill and modes.get(f".claude/skills/{skill}/SKILL.md", "")[:3] != "100":
        found["skill"] = f".claude/skills/{skill}/SKILL.md"
    often = collections.Counter(map(posixpath.basename, modes))
    called = collections.defaultdict(set)
    for path in sorted(path for path in inside if is_program(path, modes[path]) and not TESTS.search(path))[:PROGRAMS]:
        for name in names_of(path, often):
            called[name].add(path)
    try:
        lab.check_ready(card["merge_into"])
    except NotTaken as e:
        found["start"] = str(e)
    if not called:
        return found
    try:
        _, out = lab.git("grep", "-z", "-I", "-F", "-w", "-o", "--no-color", "-f", "-", commit, ok=(0, 1), data="".join(f"{name}\n" for name in called).encode(errors="surrogateescape"),
                         limit=SEARCH, most=8 * 1024 * 1024)
    except NotTaken as e:
        return {**found, "problem": str(e)}
    uses = collections.defaultdict(set)
    for line in out.decode(errors="surrogateescape").split("\n"):
        path, _, name = line.removeprefix(f"{commit}:").partition("\0")
        if path in modes and path not in inside and not path.lower().endswith(DOCUMENTS) and not path.startswith("changes/"):
            uses[path] |= called.get(name, set())
    order = sorted((path for path in uses if uses[path]), key=lambda path: (not TESTS.search(path), -len(uses[path]), path))
    return {**found, "uses": order[:NAMED], "more": len(order[NAMED:])}


# @spec WORK-PREFLIGHT-040
def numbers(lab, commit, card, taken):
    """{prefix: [first, last]}: the numbers for new specs of a walk that starts from this commit. taken: those of other walks, in the same form."""
    files = [path for path in lab.git("ls-tree", "-r", "-z", "--name-only", commit)[1].decode(errors="surrogateescape").split("\0")
             if path.endswith("-specs.md") and in_scope(path, card["scope"])][:100]
    highest = {}
    for path in files:
        for prefix, number in ID.findall(lab.git("cat-file", "blob", f"{commit}:{path}", most=4 * 1024 * 1024)[1].decode(errors="replace")):
            highest[prefix] = max(highest.get(prefix, 0), int(number))
    for prefix in highest:
        highest[prefix] = max(highest[prefix], *(given[prefix][1] for given in taken if prefix in given), 0)
    return {prefix: [last + 1, last + NUMBERS] for prefix, last in sorted(highest.items()) if len(prefix) <= 100}


class Preflight:
    def __init__(self, record, labs, tips, clock=time.monotonic, away=lambda machine: None, way_of=lambda card: dict.fromkeys(OWN_WAY)):
        """tips: what tells ({repo: {branch: commit}, or None where the repo is not to be used}, {repo: why}). away: why a machine tries
        nothing now, or None. way_of: what the config says of the own way of a card's repo."""
        self.record, self.labs, self.tips, self.clock, self.away, self.way_of = record, labs, tips, clock, away, way_of
        self.found = {}     # {what was read: what it told}
        self.read_at = {}   # {what was read: when}
        self.last = {}      # {(epic, walk): (the card's SHA-256, the commit, when it was tried)}
        self.problems = {}  # {(epic, walk): (the card's SHA-256, why it could not be tried)}
        self.out = {}       # {machine: [the number of what its hands are trying, (epic, walk, SHA-256, commit), the commit they were given]}
        self.offered = collections.Counter()  # {(epic, walk, SHA-256, commit): how often it was offered with nothing heard of it}

    # ---- The repo ----

    def drafts(self):
        """Every walk that can be approved, with its epic."""
        for epic in self.record.epics():
            if not epic.damaged and not epic.over:
                yield from ((epic, walk) for walk in epic.walks.values() if walk.state in APPROVABLE)

    def tip(self, card):
        """(the commit that its branch stands at, None), or (None, why there is none, or "" while that is not known)."""
        tips, why = self.tips()
        there = tips.get(card["repo"])
        if there is None:
            return None, why.get(card["repo"], "")
        return (there[card["merge_into"]], None) if card["merge_into"] in there else (None, f"the repo {card['repo']} has no branch {card['merge_into']}")

    @staticmethod
    def before(epic, walk):
        """The walks that it waits on, and those that they wait on."""
        found, left = [], list(walk.card["waits_on"])
        while left:
            name = left.pop()
            if name not in found and name in epic.walks:
                found.append(name)
                left += epic.walks[name].card["waits_on"]
        return [epic.walks[name] for name in sorted(found)]

    def key(self, epic, walk, commit):
        card = walk.card
        return card["repo"], commit, digest(card["merge_into"], card["scope"], commands_of(card), sorted(w.card["scope"] for w in self.before(epic, walk)), self.way_of(card)["skill"])

    # @spec WORK-PREFLIGHT-001
    def to_read(self):
        """The next repo to look into, as (its key, what `read` takes), or None."""
        wanted, first = set(), None
        for epic, walk in self.drafts():
            commit, _ = self.tip(walk.card)
            if commit:
                key = self.key(epic, walk, commit)
                wanted.add(key)
                unfit = "start" in self.found.get(key, ()) and self.clock() - self.read_at.get(key, 0) > RETRY  # which its owner may have put right
                if (key not in self.found or unfit) and not first:
                    self.read_at[key] = self.clock()
                    first = key, (Lab(self.labs[walk.card["repo"]].repo), commit, walk.card, [w.card["scope"] for w in self.before(epic, walk)], self.way_of(walk.card)["skill"])
        self.found, self.read_at = ({key: value for key, value in kept.items() if key in wanted} for kept in (self.found, self.read_at))
        return first

    def is_unread(self, epic):
        """Whether the repo of a walk of this epic is still to be looked into."""
        return not epic.over and any((commit := self.tip(walk.card)[0]) and self.key(epic, walk, commit) not in self.found for walk in epic.walks.values() if walk.state in APPROVABLE)

    # ---- What it shows ----

    # @spec WORK-PREFLIGHT-002, WORK-PREFLIGHT-004, WORK-PREFLIGHT-005, WORK-PREFLIGHT-006, WORK-PREFLIGHT-023, WORK-PREFLIGHT-024, WORK-PREFLIGHT-050
    def shows(self, epic, walk):
        """What the owner and the agent see of a walk that can be approved. tried: the event; trying: why the checks were not tried as the card is now, ""
        while that is on its way, or None."""
        card, warnings, hints = walk.card, [], []
        commit, why = self.tip(card)
        found = self.found.get(self.key(epic, walk, commit)) if commit else None
        if why := why or found and found.get("start"):
            warnings.append(f"This walk could not start: {why}.")
        if found and "skill" in found:  # @spec WORK-WAYS-004
            warnings.append(f"Your config names a skill for walks in this repo, and {card['merge_into']} has no {found['skill']}. This walk would not start.")
        for command, path in found["missing"] if found else ():
            warnings.append(f"`{command}` runs {plain(path)}, which is not in the repo, and the scope lets no walk add it.")
        others = list(itertools.islice(self.beside(epic, card), OTHERS + 1))
        for other_epic, other in others[:OTHERS]:
            what, same = f"The walk {other.name} of the epic {other_epic.name} changes the same files", other.card["merge_into"] == card["merge_into"]
            if is_waiting(other) and same:
                warnings.append(f"{what}, and its work is finished and not on the branch yet. Whichever goes in second has to be joined with the other, which can fail.")
            elif not same:
                hints.append(f"{what} on another branch, {other.card['merge_into']}. The two do not run at once.")
            elif other.state in APPROVABLE:
                hints.append(f"{what}, and can be approved as well. The second to run starts from what the first has made.")
            else:
                hints.append(f"{what}, and was approved before. This walk waits for it, and starts from what it has made.")
        if len(others) > OTHERS:
            hints.append("More walks of other epics change the same files.")
        if len(card["scope"]) > LARGE:
            warnings.append(f"This walk is large: its scope has {len(card['scope'])} paths. Serious faults are found late far more often in large walks. Can it be split?")
        tried = tried_as_it_is(walk)
        later = any(w.state != "merged" for w in self.before(epic, walk))
        for check, end in zip(card["checks"], tried["checks"]) if tried else ():
            if got := unexpected(check, end, walk.card["scope"], later):
                (warnings if got[0] == "warning" else hints).append(got[1])
        if found and found["uses"]:
            hints.append("These files are not in the scope, and use programs that are. Does the walk have to change one of them too? "
                         + ", ".join(map(plain, found["uses"])) + (f", and {found['more']} more" if found["more"] else ""))
        if found and found["design"]:
            hints.append(f"{DESIGN} is not in the scope. A walk that changes what the repo is for, or how its parts work together, needs it.")
        if found and "problem" in found:
            hints.append(f"The repo could not be searched for what uses the files of the scope: {found['problem']}.")
        way = self.way_of(card)
        if way["landing"] and epic.lands == "each" and (names := [name for name in card["waits_on"] if epic.walks[name].state != "merged"]):  # @spec WORK-WAYS-037
            hints.append(f"It starts only when the work of {', '.join(names)} has landed, which in this repo is for the owner to do. Walks that land together do not wait for that.")
        if way["prepare"] and commands_of(card):  # @spec WORK-WAYS-011
            hints.append(f"Its checks are not tried while it is a draft. A copy of this repo has to be made ready first, with `{way['prepare']}`, which often needs the network, and there is none where checks are tried.")
        trying = self.trying(epic, walk, tried)
        value = "warned" if warnings else "none" if not found or "problem" in found or trying is not None else "clear"
        return {"value": value, "warnings": warnings, "hints": hints, "tried": tried, "trying": trying}

    def trying(self, epic, walk, tried=None):
        """Why the commands of a card were not tried as it is now, or could not be tried again: a reason, "" while that is on its way, or None."""
        of, problem = self.problems.get((epic.name, walk.name), (None, ""))
        if not commands_of(walk.card) or self.way_of(walk.card)["prepare"] or tried and of != walk.sha256:
            return None
        if of == walk.sha256:
            return problem
        away = self.away(walk.card["machine"])  # @spec WORK-PREFLIGHT-027
        return f"it waits for {walk.card['machine']}. {away}" if away else ""

    def beside(self, epic, card):
        """The walks of other epics that change the same files of the same repo and are not over, those with work that waits first."""
        others = [(other, walk) for other in self.record.epics() if other.name != epic.name and not other.damaged and not other.over
                  for walk in other.walks.values() if walk.state != "merged" and walk.card["repo"] == card["repo"]]
        for waiting in (True, False):
            yield from ((other, walk) for other, walk in others if is_waiting(walk) == waiting and overlaps(walk.card["scope"], card["scope"]))

    # @spec WORK-PREFLIGHT-009
    @staticmethod
    def together(epic):
        """The walks that change the same files and would each land by itself, where the epic has some."""
        if epic.damaged or epic.over or epic.lands == "together" or any(walk.signed for walk in epic.all.values()):
            return []
        walks = [w for w in epic.walks.values() if w.state in APPROVABLE]
        if len({(w.card["repo"], w.card["machine"], w.card["merge_into"]) for w in epic.walks.values()}) > 1:  # these cannot land together
            return []
        return [w.name for w in walks if any(o is not w and overlaps(o.card["scope"], w.card["scope"]) for o in walks)]

    # ---- Trying the checks ----

    # @spec WORK-PREFLIGHT-020, WORK-PREFLIGHT-024, WORK-PREFLIGHT-025, WORK-PREFLIGHT-026
    def offer(self, machine=MAIN):
        """The next card for the hands of a machine to try, or None: {id, epic, walk, repo, branch, commands}. They try one at a time, so what they had before
        is over."""
        now, first = self.clock(), None
        self.out.pop(machine, None)
        drafts = list(self.drafts())
        there = {(epic.name, walk.name) for epic, walk in drafts}
        self.last, self.problems = ({key: value for key, value in kept.items() if key in there} for kept in (self.last, self.problems))
        for epic, walk in drafts:
            key, (commit, _) = (epic.name, walk.name), self.tip(walk.card)
            if not commit or not commands_of(walk.card) or walk.card["machine"] != machine or self.way_of(walk.card)["prepare"]:
                continue
            of, on, at = self.last.get(key, (None, None, None))
            before = tried_as_it_is(walk)
            if of is None and before:
                of, on, at = walk.sha256, before["commit"], now - AGAIN
            failed = key in self.problems
            if self.offered[*key, walk.sha256, commit] >= UNANSWERED:  # its commands may be what ends the hands, so not again as it is
                self.note(epic.name, walk, f"it was given to the hands {UNANSWERED} times, and nothing was heard of it. It is tried again when the card or its branch has changed")
                continue
            if of == walk.sha256 and (on == commit and not failed or now - at < AGAIN):
                continue
            if first is None or before is None and first[3]:  # one that nobody has seen tried comes first
                first = epic, walk, commit, before
        if first is None:
            return None
        epic, walk, commit, _ = first
        self.offered[epic.name, walk.name, walk.sha256, commit] += 1
        number = secrets.token_hex(16)
        self.out[machine] = [number, (epic.name, walk.name, walk.sha256, commit), None]
        return {"id": number, "epic": epic.name, "walk": walk.name, "repo": walk.card["repo"], "branch": walk.card["merge_into"], "commands": commands_of(walk.card)}

    def given(self, number, commit):
        """Keep which commit the hands were given. They are not asked for it."""
        for out in self.out.values():
            if out[0] == number:
                out[2] = commit

    def answered(self, number, machine):
        """(epic, walk, commit) that the hands speak of, once. Refused when nobody waits for it."""
        if number != self.out.get(machine, [None])[0]:
            raise Refused("nobody waits for this card to be tried any more")
        _, (name, walk, sha256, tip), commit = self.out.pop(machine)
        del self.offered[name, walk, sha256, tip]
        epic = self.record.epic(name)
        if not epic or epic.damaged or epic.over or walk not in epic.walks or epic.walks[walk].sha256 != sha256 or epic.walks[walk].state not in APPROVABLE:
            raise Refused(f"the card of {walk} is not the one that was tried any more")
        return epic, epic.walks[walk], commit

    # @spec WORK-PREFLIGHT-021, WORK-PREFLIGHT-022
    def tried(self, number, ends, machine=MAIN):
        """Take how the commands of a card ended: [{ended, said}] in the order of the offer."""
        epic, walk, commit = self.answered(number, machine)
        if not commit or len(ends) != len(commands_of(walk.card)) or not all(isinstance(e, dict) and set(e) == {"ended", "said"} and isinstance(e["said"], str) for e in ends):
            raise Refused("this does not say how each command of the card ended")
        ends = [{"ended": e["ended"], "said": shown(e["said"])} for e in ends]
        checks, attempt = ends[:len(walk.card["checks"])], ends[-1] if walk.card["try"] else None
        before = next((e for e in reversed(walk.events) if e["kind"] == "tried"), None)
        if not before or before["of"] != walk.sha256 or [e["ended"] for e in [*before["checks"], before["try"]] if e] != [e["ended"] for e in ends]:
            self.record.add(epic.name, {"kind": "tried", "by": "agent", "walk": walk.name, "of": walk.sha256, "commit": commit, "checks": checks, "try": attempt})
        self.last[epic.name, walk.name] = walk.sha256, commit, self.clock()
        self.problems.pop((epic.name, walk.name), None)

    # @spec WORK-PREFLIGHT-024
    def untried(self, number, problem, machine=MAIN):
        epic, walk, _ = self.answered(number, machine)
        self.note(epic.name, walk, plain(problem, 500).strip() or "the hands gave no reason")

    def note(self, epic, walk, problem):
        self.problems[epic, walk.name] = walk.sha256, problem
        self.last[epic, walk.name] = walk.sha256, None, self.clock()

    def is_untried(self, epic):
        """Whether a card of this epic is still to be tried as it is now."""
        return not epic.over and any(self.trying(epic, walk, tried_as_it_is(walk)) == "" and self.tip(walk.card)[0] for walk in epic.walks.values() if walk.state in APPROVABLE)

    # ---- Numbers ----

    # @spec WORK-PREFLIGHT-040
    def numbers(self, epic, walk, commit):
        """The numbers for new specs that a walk gets when it starts from this commit."""
        taken = [started["numbers"] for other in self.record.epics() if not other.damaged and not other.over for w in other.walks.values()
                 if (w is not walk) and w.state != "merged" and w.card["repo"] == walk.card["repo"] and (started := w.last("started")) and started.get("numbers")]
        return numbers(self.labs[walk.card["repo"]], commit, walk.card, taken)


def is_waiting(walk):
    """Whether its work is finished and not on its branch."""
    return walk.state in ("held", "to-land") or bool(walk.gathered) and walk.state != "merged"


def tried_as_it_is(walk):
    """The last event that tells how the commands of its card ended, as the card is now, or None."""
    return next((e for e in reversed(walk.events) if e["kind"] == "tried" and e["of"] == walk.sha256), None)


# @spec WORK-PREFLIGHT-023
def unexpected(check, end, scope=(), later=False):
    """("warning" or "hint", the text) for a check that ended otherwise than its card says, or None. scope: the card's; later: the walk waits on another that
    is not merged."""
    run, said = check["run"], f" It said last:\n{end['said']}" if end["said"] else ""
    if end["ended"] is None:
        return "warning", f"`{run}` did not end in time when it was tried." + said
    if check["now"] == "fails" and not end["ended"]:
        return "warning", f"`{run}` passes today already, so it cannot show that the walk did anything."
    missing = "a command in it was not found where checks are tried, which has what is installed below /usr and nothing from anybody's home folder."
    if check["now"] == "fails":
        if end["ended"] != NOT_FOUND or any(in_scope(path, scope) for path in files_run(run)):  # which the walk may be about to write
            return None
        return "hint", f"`{run}` failed, and not for what the walk is to do unless the walk brings that command: {missing}" + said
    if end["ended"]:
        return "hint" if later else "warning", f"`{run}` passes today by its card, and failed with status {end['ended']} when it was tried" + (f": {missing}" if end["ended"] == NOT_FOUND else ".") + said
    return None


def is_for_the_agent(event, walk):
    """Whether an event tells the agent that wrote the card of something to follow up."""
    if event["kind"] == "advised":
        return event["way"] != "none"
    return event["kind"] == "tried" and event["of"] == walk.sha256 and any(unexpected(*both, walk.card["scope"]) for both in zip(walk.card["checks"], event["checks"]))


def shown(text):
    """The last lines of what a command said, as the record takes text."""
    lines = [plain(line.replace("\t", "  ").rstrip(), 300) for line in text[-8 * MOST_SAID:].splitlines()]
    kept, size = [], 0
    for line in reversed([line for line in lines if line.strip()]):
        size += len(line) + 1
        if size > MOST_SAID or len(kept) == 15:
            break
        kept.insert(0, line)
    return "\n".join(kept)
