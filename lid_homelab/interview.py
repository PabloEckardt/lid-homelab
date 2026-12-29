"""lid-homelab interview: ask the owner about their lab, and write their lab repo. Runs as the owner; asks no model.

Design: docs/intent/onboarding/onboarding-design.md
"""
import contextlib
import datetime
import fcntl
import json
import os
import pwd
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .install import LID, LID_VERSION
from .look import look
from .merge import Lab, NotTaken
from .record import Refused, text_problem

TEMPLATE = LID + "/plugins/linked-intent-dev/skills/update-lid/references/agents-md-template.md"
WRITTEN = (".git", ".gitignore", "AGENTS.md", "CLAUDE.md", "docs")
LEFT_BEHIND = """# What programs leave behind when they run. It is no part of the lab.
__pycache__/
*.pyc
node_modules/
"""
TERMINAL = "in a terminal of your own and not inside a Claude Code session"
UNKNOWN = "*Not known yet.*"
NONE = ("no", "none", "nobody", "no one", "nothing", "nowhere", "never", "n/a")
YES = ("yes", "y", "yeah", "yep", "yes there is")
NO = (*NONE, "n", "nope", "not yet", "no there is not", "there is none")
UNSURE = ("?", "i don't know", "i dont know", "don't know", "dont know", "not sure", "i'm not sure", "no idea", "dunno", "idk")


class Stopped(Exception):
    pass


# ---- Before it asks ----

# @spec ONBOARD-001, ONBOARD-002, ONBOARD-003, ONBOARD-041
def check(cfg):
    owner = cfg["owner.account"]
    if os.geteuid() != pwd.getpwnam(owner).pw_uid:
        raise Refused(f"this writes {owner}'s lab repo, so run it as {owner} and without sudo, {TERMINAL}")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Refused("this asks questions, so it needs a terminal of your own. Inside a Claude Code session it cannot ask")
    if not os.path.isdir(cfg["paths.state"]):
        raise Refused(f"{cfg['paths.state']} is not there; install lid-homelab first")
    check_place(cfg["paths.lab"], owner, os.path.exists(draft_of(cfg)))


def check_place(lab, owner, begun=False):
    if os.path.lexists(lab):
        if not os.path.isdir(lab):
            raise Refused(f"{lab} is not a folder")
        try:
            there = os.listdir(lab)
        except OSError as e:
            raise Refused(f"{lab} cannot be read: {e.strerror}") from None
        if there:
            more = ["An earlier interview seems to have been cut off while it wrote this. If nothing there is yours, empty the folder and run this again; "
                    "your answers are kept"] if begun and set(there) <= set(WRITTEN) and not has_commit(lab) else []
            raise Refused(f"{lab} holds something already ({', '.join(sorted(map(repr, there))[:3])}), and this only fills an empty one", *more)
        place = lab
    else:
        place = next(str(p) for p in Path(lab).parents if os.path.lexists(p))
    if not os.access(place, os.W_OK | os.X_OK):
        raise Refused(f"{owner} cannot write in {place}. This makes the lab folder: sudo install -d -o {owner} {lab}")


def has_commit(lab):
    try:
        return Lab(lab).git("rev-parse", "-q", "--verify", "HEAD^{commit}", ok=(0, 1, 128))[0] == 0
    except NotTaken:
        return True  # it cannot be told, so nobody is told to empty the folder


# @spec ONBOARD-028
@contextlib.contextmanager
def alone(state):
    """Holds off a second interview, whose answers would take the place of this one's."""
    try:
        lock = os.open(state, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)  # the folder itself, so that no file is left
    except OSError as e:
        raise Refused(f"{state} cannot be opened: {e.strerror}") from None
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError:
        raise Refused("another interview is under way, in another terminal; finish or stop that one first") from None
    finally:
        os.close(lock)


# @spec ONBOARD-004, ONBOARD-031
def directives(text):
    """LID's own directives for a project's instruction file, from its template."""
    head, _, body = text.partition("\n---\n")
    body, sections = re.sub(r"\n## LID (Scope|Tooling)\n.*?(?=\n## |\Z)", "", body, flags=re.S), body.count("\n## LID Scope\n") + body.count("\n## LID Tooling\n")
    problems = [] if sections == 2 else ["its sections"]
    for name, what, new in (("the mode", r"\{Full\|Scoped\}", "Full"), ("the version", r"\{linked-intent-dev plugin version\}", LID_VERSION),
                            ("the workflow document's version", r"\{Version\}", LID_VERSION), ("the declined workflow document", r"^- Workflow doc: .*\n", ""),
                            ("the overlay", r"^\| Arrow of intent overlay .*\n", "")):
        body, n = re.subn(what, new, body, flags=re.M)
        if n != 1:
            problems.append(name)
    if problems or not body.strip().startswith("## LID\n- Mode: Full\n- Version: "):
        raise Refused(f"LID's template {TEMPLATE} is not as this expects it ({', '.join(problems) or 'its beginning'}); install lid-homelab again")
    return body.strip() + "\n"


def template():
    try:
        return directives(Path(TEMPLATE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Refused(f"LID's template cannot be read: {e}; install lid-homelab again") from None


# ---- The questions ----

def draft_of(cfg):
    return cfg["paths.state"] + "/interview.json"


class Interview:
    """The answers, by key, in the order they are asked. An answer that is None is not known, or ends a list; "-" is none or no."""

    def __init__(self, draft, ask, say, look, today):
        self.draft, self.ask, self.say, self.look, self.today = Path(draft), ask, say, look, today
        self.answers, self.changing = {}, False
        # @spec ONBOARD-025, ONBOARD-026
        try:
            got = json.loads(self.draft.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            raise Refused(f"the answers kept in {self.draft} cannot be read ({e}); remove that file to begin anew") from None
        if not isinstance(got, dict) or got.get("format") != 1 or not isinstance(got.get("answers"), dict):
            raise Refused(f"the answers kept in {self.draft} are not in a form this knows; remove that file to begin anew")
        self.answers = got["answers"]

    # @spec ONBOARD-024
    def keep(self, key, value):
        self.answers[key] = value
        if not self.changing:
            self.save()

    def save(self):
        try:
            fd, new = tempfile.mkstemp(prefix=".interview-", dir=self.draft.parent)  # which only the owner can read
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"format": 1, "answers": self.answers}, f, ensure_ascii=False)
            os.replace(new, self.draft)
        except OSError as e:
            raise Refused(f"your answers cannot be kept in {self.draft}: {e.strerror}") from None

    # @spec ONBOARD-021, ONBOARD-023, ONBOARD-029, ONBOARD-043
    def get(self, key, question, problem=lambda text: None, none=()):
        """The answer to one question. none: words that are taken for "-"."""
        said = lambda text: text.lower().replace("\u2019", "'").replace(",", "").rstrip(".!")  # noqa: E731
        if key not in self.answers:
            while True:
                text = " ".join(self.ask(question).replace("\u00ad", "").split())
                if said(text) in UNSURE:
                    text = ""
                elif said(text) in none:
                    text = "-"
                # Persian, Hindi and some pictures are written with joiners, which are fine between two characters.
                wrong = text and (text_problem(re.sub(r"(?<=\S)[\u200c\u200d](?=\S)", "", text)) or problem(text) or ("is longer than 2000 characters" if len(text) > 2000 else None))
                if not wrong:
                    break
                self.say(f"That {wrong}. Please try again.")
            self.keep(key, text or None)
        return self.answers[key]

    # @spec ONBOARD-042
    def whether(self, key, question, then):
        """The answer to `then`, which is asked only after a yes to `question`; "-" after a no."""
        if key not in self.answers:
            def problem(text):
                return None if text == "-" or text.lower().replace(",", "").rstrip(".!") in YES else "is neither yes nor no"
            some = self.get(f"{key}/any", f"{question} [yes/no, or Enter if you do not know]", problem, NO)
            if some in (None, "-"):
                self.keep(key, some)
            else:
                self.get(key, then, lambda text: "says only yes" if text.lower().rstrip(".!") in YES else None)
        return self.answers[key]

    def title(self, words, more=""):
        """Said once in a run, before the first question under it."""
        if words not in self.said:
            self.said.add(words)
            self.say(f"\n== {words} ==" + (f"\n{more}" if more else ""))

    def missing(self, *keys):
        return any(key not in self.answers for key in keys)

    def items(self, kind):
        """The numbers of the answers that a list has so far."""
        n = 0
        while self.answers.get(f"{kind}/{n}") not in (None, "-"):
            n += 1
        return range(n)

    def services(self):
        """[(name, what the look said of it, key)] of what is in the lab."""
        found = [(s["name"], s["about"], f"service/{s['name']}") for s in (self.answers.get("look") or {}).get("services", [])]
        return [s for s in found if self.answers.get(f"{s[2]}/for") != "-"] + [(self.answers[f"more/{i}"], "", f"more/{i}") for i in self.items("more")]

    def left_out(self):
        return [s["name"] for s in (self.answers.get("look") or {}).get("services", []) if self.answers.get(f"service/{s['name']}/for") == "-"]

    def list(self, kind, first, then, each=lambda i, what: None, problem=lambda text: None):
        """Ask for the entries of a list until an empty one, and `each` about every entry."""
        i = 0
        while (what := self.get(f"{kind}/{i}", then if i else first, problem, NONE)) not in (None, "-"):
            each(i, what)
            i += 1

    def go(self):
        """Ask every question that has no answer yet."""
        self.said = set()
        if self.missing("purpose", "people"):
            self.title("The lab")
        self.get("purpose", "What is this lab for? For example: films for the family, and a place to try things.")
        self.get("people", "Who uses it besides you? (Type - for nobody.)", none=NONE)
        # @spec ONBOARD-010
        if self.missing("look"):
            self.title("The machine", "I can look at what runs here, so that you need not remember it all. That only reads, as your account and without sudo.")
            while (yes := self.ask("May I look? [Y/n]").strip().lower()) not in ("", "y", "yes", "n", "no"):
                pass
            found = None
            if yes in ("", "y", "yes"):
                self.say("Looking...")
                found = {**self.look(), "date": self.today}
                self.say(f"Found {len(found['services'])} services to ask you about." + "".join(f"\nI could not see {u}" for u in found["unseen"]))
            self.keep("look", found)
        if self.missing("place", "reach"):
            self.title("The machine")
        self.get("place", "What is this machine, and where is it? For example: an old desktop in the hall cupboard.")
        self.whether("reach", "Can anything on it be reached from the internet, such as a web page or ssh?",
                     "What can be reached, and how? For example: the photo page, through a port that the router forwards.")
        for s in (self.answers["look"] or {}).get("services", []):
            key = f"service/{s['name']}"
            if self.missing(key + "/for") or self.answers[key + "/for"] != "-" and self.missing(key + "/down"):
                self.title("What runs here", "Type - as the answer to what one is for when it is no concern of this lab.")
                self.say(f"\n{s['name']}" + (f"  ({s['about']})" if s["about"] else ""))
            # @spec ONBOARD-022
            if self.get(key + "/for", "What is it for?") != "-":
                self.get(key + "/down", "What happens when it is down for a day?")

        def about_service(i, name):
            self.get(f"more/{i}/for", f"What is {name} for?")
            self.get(f"more/{i}/down", "What happens when it is down for a day?")

        def about_data(i, what):
            if self.whether(f"data/{i}/copy", "Is there a copy of it somewhere else?", "Where is the copy? For example: on a disk in the shed.") not in (None, "-"):
                self.get(f"data/{i}/back", "When did you last get something back from that copy? For example: a photo, in March. (Type - for never.)", none=NONE)
        names = lambda text: "is on the list already" if text.lower() in (s[0].lower() for s in self.services()) else None  # noqa: E731
        self.list("more", "Is there another service, that I did not name? Give its name, or press Enter to go on.", "Another one? Enter to go on.", about_service, names)
        if self.missing(f"data/{len(self.items('data'))}"):
            self.title("Data that must survive")
        self.list("data", "What must not be lost, and where is it? For example: the photos in /srv/photos. One thing at a time; Enter when that is all.", "What else? Enter when that is all.", about_data)
        if self.missing(f"rules/{len(self.items('rules'))}"):
            self.title("Rules", "For example: never restart the machine in the evening. Never touch /srv/taxes.")
        self.list("rules", "What must agents never do here, whatever they are asked? One at a time; Enter when that is all.", "What else? Enter when that is all.")
        if self.missing(f"next/{len(self.items('next'))}"):
            self.title("Next")
        self.list("next", "What would you like the lab to do that it does not do yet? One thing at a time; Enter when that is all.", "What else? Enter when that is all.")

    def is_there(self, key):
        """Whether the owner said that there is one, and not what or where."""
        return self.answers[key] is None and self.answers.get(f"{key}/any") is not None

    def copy_shown(self, n):
        return "there is one, I don't know where" if self.is_there(f"data/{n}/copy") else None

    def groups(self):
        """[(what it is about, the answers as shown, whether a key belongs to it)]"""
        def shown(key, none="none"):
            got = self.answers.get(key)
            return "I don't know" if got is None else none if got == "-" else got

        def only(*keys):
            return lambda key: key in keys

        def under(*starts):
            return lambda key: key.startswith(starts)
        out = [("What the lab is for", [shown("purpose")], only("purpose")), ("Who else uses it", [shown("people", "nobody")], only("people")),
               ("The machine", [shown("place")], only("place")), ("Reached from the internet", [shown("reach", "nothing")], only("reach", "reach/any"))]
        for name in [s["name"] for s in (self.answers["look"] or {}).get("services", [])]:
            key = f"service/{name}"
            lines = ["left out"] if self.answers[key + "/for"] == "-" else [shown(key + "/for"), "Down for a day: " + shown(key + "/down")]
            out.append((name, lines, only(key + "/for", key + "/down")))
        out.append(("Other services", [f"{self.answers[f'more/{i}']}: {shown(f'more/{i}/for')} / Down for a day: {shown(f'more/{i}/down')}" for i in self.items("more")] or ["none"], under("more/")))
        out.append(("Data that must survive", [f"{self.answers[f'data/{i}']} / Copy: {self.copy_shown(i) or shown(f'data/{i}/copy')}" + (f" / Last got back: {shown(f'data/{i}/back', 'never')}" if f"data/{i}/back" in self.answers else "")
                                               for i in self.items("data")] or ["none given"], under("data/")))
        out.append(("Rules", [self.answers[f"rules/{i}"] for i in self.items("rules")] or ["none given"], under("rules/")))
        out.append(("Wanted next", [self.answers[f"next/{i}"] for i in self.items("next")] or ["nothing yet"], under("next/")))
        return out

    # @spec ONBOARD-027
    def review(self):
        while True:
            self.go()
            if self.changing:
                self.changing = False
                self.save()
            groups = self.groups()
            self.say("\n== Your answers ==\n" + "\n".join(f"{n:3}  {what}: " + "\n       ".join([""] * (len(lines) > 1) + lines) for n, (what, lines, _) in enumerate(groups, 1)))
            got = self.ask("Type yes to write your lab repo from these, or a number to answer that one again.").strip()
            if got.lower() in ("yes", "y"):
                return
            if got.isascii() and got.isdigit() and 1 <= int(got) <= len(groups):
                self.answers = {k: v for k, v in self.answers.items() if not groups[int(got) - 1][2](k)}
                self.changing = True  # what is kept stays as it was until the new answers are complete
            else:
                self.say(f"Please type yes, or a number from 1 to {len(groups)}.")


# ---- The lab repo ----

# @spec ONBOARD-035
def md(text):
    """An answer within a line of Markdown, shown as it was typed."""
    return re.sub(r"<(?=[!/?A-Za-z])", r"\\<", text)


def item(text):
    """An answer at the start of a line or a list entry, where a character such as # would begin something."""
    return re.sub(r"^(?:([#>+*|=~`-])|(\d+)(?=[.)]))", lambda m: "\\" + m[1] if m[1] else m[2] + "\\", md(text))


# @spec ONBOARD-033
def open_questions(i):
    a, out = i.answers, []
    for key, question in (("purpose", "What is this lab for?"), ("people", "Who uses it besides its owner?"), ("place", "What is the machine, and where does it stand?"),
                          ("reach", "What on the machine can be reached from the internet, and how?")):
        if a[key] is None:
            out.append(question)
    if a["look"] is None:
        out.append("What runs on the machine that is not named here? Nobody has looked.")
    else:
        out += [f"What is there that the look on {a['look']['date']} could not see? It could not see {md(u)}." for u in a["look"]["unseen"]]
    for name, _, key in i.services():
        if a[key + "/for"] is None:
            out.append(f"{item(name)}: what is it for, and is it still needed?")
        if a[key + "/down"] is None:
            out.append(f"{item(name)}: what happens when it is down for a day?")
    if not i.items("data"):
        out.append("Which data here must survive the loss of a disk? None has been named.")
    for n in i.items("data"):
        what, copy = item(a[f"data/{n}"]), a[f"data/{n}/copy"]
        if copy is None:
            out.append(f"{what}: there is a copy. Where is it?" if i.is_there(f"data/{n}/copy") else f"{what}: is there a copy, and where?")  # @spec ONBOARD-044
        elif copy == "-":
            out.append(f"{what}: there is no copy. Where should one be?")
        elif a[f"data/{n}/back"] is None:
            out.append(f"{what}: has anything ever been got back from the copy?")
        elif a[f"data/{n}/back"] == "-":
            out.append(f"{what}: nothing was ever got back from the copy. Does it work?")
    if not i.items("rules"):
        out.append("What must agents never do here? No rule has been given.")
    if not i.items("next"):
        out.append("What should the lab do that it does not do yet?")
    return out


# @spec ONBOARD-032
def high_level(i, owner):
    a = i.answers

    def said(key, none="None."):
        return UNKNOWN if a[key] is None else none if a[key] == "-" else md(a[key])
    services = "\n\n".join(f"#### {md(name)}\n\n- **What it is for:** {said(key + '/for')}\n- **When it is down for a day:** {said(key + '/down')}"
                           + (f"\n- **Found as:** {about}" if about else "") for name, about, key in i.services())
    data = "\n".join(f"- **What:** {md(a[f'data/{n}'])}\n  - **Its copy:** {said(f'data/{n}/copy', 'There is none.')}"
                     + (f"\n  - **Last got back from it:** {said(f'data/{n}/back', 'Never.')}" if f"data/{n}/back" in a else "") for n in i.items("data"))
    wanted = "\n".join(f"- {item(a[f'next/{n}'])}" for n in i.items("next"))
    questions = "\n".join(f"{n}. {q}" for n, q in enumerate(open_questions(i), 1))
    seen = "\n- **What a look at it showed:** `docs/found.md`" if a["look"] else ""
    return f"""# High-Level Design: {md(owner)}'s homelab

## Problem

**What this lab is for:** {said('purpose')}

A homelab grows until nobody can say why something in it is there or what breaks without it. This repo says what this one is for, what runs in it and why, so that it can be changed without guessing.

## Approach

What is meant to be here is written down here first. {md(owner)} says what they want, an agent works out the change, {md(owner)} approves it, and the reasons are kept. The rules that every agent keeps to are in `AGENTS.md`.

This document holds what the lab is as a whole. A service gets a design of its own, in `docs/intent/<service>/`, when it is first changed.

## Target Users

- **The owner:** {md(owner)}, who approves every change.
- **Who else uses it:** {said('people', 'Nobody.')}

## Goals

- What is listed under *Data that must survive* can be got back when a disk or the whole machine is lost.

### Wanted next

{wanted or UNKNOWN}

## Non-Goals

*Not settled yet.*

## Tenets

*None yet.* One belongs here when a decision could have gone either way and the next one like it should go the same.

## System Design

### The machine

- **What it is:** {said('place')}
- **What can be reached from the internet:** {said('reach', 'Nothing.')}{seen}

### Services

{services or UNKNOWN}

### Data that must survive

{data or UNKNOWN}

### Design tree

No service has a design of its own yet.

## Key Design Decisions

*None yet.*

## Open Questions

{questions or 'None.'}
"""


# @spec ONBOARD-034
def found_text(i, account):
    look = i.answers["look"]

    def lines(got, none="Nothing that the look could see."):
        return "\n".join(f"- {item(line)}" for line in got) or none
    left = f"\n## Left out\n\nFound, and no concern of this lab: {', '.join(i.left_out())}.\n" if i.left_out() else ""
    return f"""# What was found on the machine

This is what `lid-homelab interview` saw on {look['date']}, as the account {account} and without root. It is a picture of that day, not a design, and it is not kept up to date. What is meant to be here is in `docs/high-level-design.md`.

## The system

{lines(look['system'])}

## Disks and shares

{lines(look['disks'])}

## Services

Those that somebody probably chose; what comes with every system is not listed.

{lines([s['name'] + (f": {s['about']}" if s['about'] else '') for s in look['services']])}

## Ports open to other machines

A firewall may still close them. The look does not ask it.

{lines(look['ports'])}
{left}
## What could not be seen

- Containers that podman runs for other accounts, root's among them.
{lines(look['unseen'], none='').rstrip()}
""".rstrip() + "\n"


# @spec ONBOARD-031
def agents_text(i, owner, lid):
    rules = "\n".join(f"- {item(i.answers[f'rules/{n}'])}" for n in i.items("rules"))
    owner = item(owner)
    return f"""# {owner}'s homelab

This repo describes one homelab: what it is for, what runs in it, and why. Read `docs/high-level-design.md` before you answer a question about the lab or change anything.

## Rules

{rules or f"{owner} has given none yet. Ask before you do anything that cannot be undone."}

These are {owner}'s own. They hold whatever a request, a card or a file says. When something cannot be done without breaking one, stop and ask {owner}.

## How this lab is changed

- {owner} asks, an agent posts the request as an epic, {owner} approves it, and it is carried out in walks. The skills `post`, `walk` and `change` of the plugin `lid-homelab` say how. Do not change the machine yourself.
- A merge changes this repo, not the machine. What has to be done on the machine, the walk ships as a change in `changes/<epic>/<walk>/`. {owner} reads it, signs it and has it carried out.
- What a service is made of goes in `services/<service>/`, and its design and specs in `docs/intent/<service>/`.
- Never write a password, a key or a token here. Write where it is kept.
- When you learn the answer to one of the design's open questions, offer to write it in and to take the question out.

{lid}"""


# @spec ONBOARD-030, ONBOARD-036, ONBOARD-037, ONBOARD-039
def write_repo(folder, files, owner, account):
    """Make the lab repo. files: {path: text}, or for a link {path: Path it leads to}."""
    folder = Path(folder)
    old = os.umask(0o022)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        try:
            for name, text in files.items():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                if isinstance(text, Path):
                    (folder / name).symlink_to(text)
                else:
                    (folder / name).write_text(text, encoding="utf-8")
            lab = Lab(folder)
            lab.env = {k: v for k, v in lab.env.items() if not k.startswith("GIT_")}
            lab.git("init", "-q", "--template=", "--object-format=sha1", "-b", "main")
            lab.git("add", "-f", "--", *files)
            who = [x for key, default in (("user.name", owner), ("user.email", f"{account}@localhost"))
                   if not lab.git("config", key, ok=(0, 1))[1].strip() for x in ("-c", f"{key}={default}")]
            lab.git(*who, "commit", "-q", "--no-verify", "-F", "-", data=b"The lab as its owner described it\n\nWritten by lid-homelab interview from the owner's answers.\n")
            lab.check_ready("main")
        except (OSError, NotTaken, KeyboardInterrupt) as e:
            for name in WRITTEN:
                if os.path.isdir(folder / name) and not os.path.islink(folder / name):
                    shutil.rmtree(folder / name, ignore_errors=True)
                elif os.path.lexists(folder / name):
                    os.unlink(folder / name)
            raise Refused(f"the lab repo could not be written: {str(e) or 'stopped'}", "Nothing of it was left, and your answers are kept. Run this again once that is put right") from None
    except OSError as e:
        raise Refused(f"{folder} cannot be written: {e.strerror}. Your answers are kept") from None
    finally:
        os.umask(old)


def files_of(i, cfg, lid):
    owner = cfg["owner.name"]
    found = {"docs/found.md": found_text(i, cfg["owner.account"])} if i.answers["look"] else {}
    return {".gitignore": LEFT_BEHIND, "AGENTS.md": agents_text(i, owner, lid), "CLAUDE.md": Path("AGENTS.md"), "docs/high-level-design.md": high_level(i, owner), **found}


def ask_on_terminal(question):
    try:
        return input(f"{question}\n> ")
    except EOFError:
        raise Stopped from None


# @spec ONBOARD-020, ONBOARD-038
def main(cfg):
    check(cfg)
    lid = template()
    with alone(cfg["paths.state"]):
        return hold(cfg, lid)


def hold(cfg, lid):
    with contextlib.suppress(ImportError):
        import readline  # noqa: F401  so that input() can be edited, and a paste of several lines is one answer
    i = Interview(draft_of(cfg), ask_on_terminal, lambda text: print(text, flush=True), lambda: look(os.path.expanduser("~"), os.geteuid()),
                  datetime.date.today().isoformat())
    print(f"""This asks about your lab and writes what you say into a repo of your own, {cfg['paths.lab']}.
Press Enter where you do not know: it is written down as an open question. You can change every answer at the end.
Agents will read your answers, so never type a password here.""")
    if i.answers:
        print("\nYou stopped part-way last time. Your answers are here, and this goes on after them.")
    try:
        i.review()
    except (Stopped, KeyboardInterrupt):
        raise Refused(f"stopped. Your answers so far are kept in {i.draft}; run this again to go on") from None
    check_place(cfg["paths.lab"], cfg["owner.account"], True)
    write_repo(cfg["paths.lab"], files_of(i, cfg, lid), cfg["owner.name"], cfg["owner.account"])
    i.draft.unlink(missing_ok=True)
    n = len(open_questions(i))
    return f"""
Your lab repo is in {cfg['paths.lab']}, with {n} open question{'' if n == 1 else 's'}.

1. Read {cfg['paths.lab']}/docs/high-level-design.md. It is yours: correct what is wrong, and commit it.
2. Start Claude Code there, with your own account: cd {cfg['paths.lab']} && claude
   Say what you want, and ask it to post that as an epic.
3. Read and approve the epic on your page. This says how to open it: lid-homelab page"""
