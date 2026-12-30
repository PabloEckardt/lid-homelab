"""The hands: the agent account's service that runs sessions as the desk asks, and the command a session speaks to the desk with.

Design: docs/intent/work/runner/runner-design.md
"""
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from . import wire
from .record import MAIN, is_name

BEGIN = 60         # seconds a session has to begin
ENDS, HOUR = 3, 3600
AGAIN = 2          # seconds before the desk is tried again
AGAIN_REFUSED = 10  # and when it has said no to the question itself
SCREEN = 1500
START = ("Use the lid-homelab:walk skill. You are walk {walk} of epic {epic}, in {mode} mode, and this folder is yours alone.")
CARD = " Run `lid-homelab walk card` to see what the walk is to do."
PREPARE = " Before anything else, run `{prepare}` in this folder, which makes it ready to work in. What it leaves that git does not ignore, list in .git/info/exclude."
SKILL = (" This repo has its own way of doing a walk: read .claude/skills/{skill}/SKILL.md in this folder, whole, and work as it says, with the card for whatever arguments it asks for. "
         "The skill lid-homelab:walk counts for the card, questions, addenda, commits, branches and folders, the report, handing in and landing.")
LISTED = " The reviews are those that the card lists, whatever the repo's skill says of reviews."
LANDS = " The work of the epic's other walks is gathered, and it falls to this one to land it: run `lid-homelab walk refresh`, merge what it brings, and review and try the whole."
MANUAL = " The owner drives this walk: read the card, say in a few lines how you would go about it, and wait for the owner to answer here."
GO_ON = "Your session was cut off and has been brought back. Look at what is committed and what is not, and go on with the walk."
NEWS = "Something has come for you from the owner's side. Run `lid-homelab walk wait` to read it, and go on from there."


class Trouble(Exception):
    """A walk that cannot start or go on; the message says why."""


def run(*command, cwd=None, data=None):
    try:
        r = subprocess.run([str(c) for c in command], cwd=cwd, input=data, capture_output=True, text=True, errors="replace", timeout=300,
                           **({} if data is not None else {"stdin": subprocess.DEVNULL}))
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Trouble(f"{Path(command[0]).name} did not finish: {type(e).__name__}") from None
    if r.returncode:
        said = (r.stderr or r.stdout).strip().splitlines()
        raise Trouble(f"{Path(command[0]).name} {command[1] if len(command) > 1 else ''}: {said[-1] if said else f'status {r.returncode}'}")
    return r.stdout


def fit(text):
    """Text as the record takes it: what cannot be seen is left out, and there is something."""
    text = "".join(c for c in text if c == "\n" or c.isprintable())
    lines = [re.sub(r"\s{3,}", "  ", line.rstrip()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line.strip())[-SCREEN:] or "nothing"


# @spec WORK-WAYS-001, WORK-WAYS-002, WORK-WAYS-010
def first_prompt(epic, walk, mode, told):
    """What a session is told at its start. told: what the desk said of the walk."""
    skill, prepare = told.get("skill"), told.get("prepare")
    parts = [START.format(epic=epic, walk=walk, mode=mode), prepare and PREPARE.replace("{prepare}", prepare), CARD, skill and SKILL.format(skill=skill), skill and told.get("review") != "own" and LISTED,
             told.get("landing") and LANDS, mode == "manual" and MANUAL]
    return "".join(filter(None, parts)).rstrip(";")  # tmux ends a command at an argument that ends in one


class Hands:
    def __init__(self, work, path=wire.SOCKET, claude="/usr/bin/claude", tmux="/usr/bin/tmux"):
        self.work, self.path, self.claude, self.program = Path(work), path, claude, tmux
        self.begins = {}   # (epic, walk): (the session's ID, when it has to have begun)
        self.ends = {}     # (epic, walk): when its session was found ended
        self.ended = set() # (epic, walk) whose session the desk has had ended, since it was last brought back
        self.stop = threading.Event()
        self.said = None

    def ask(self, verb, **more):
        return wire.ask(verb, path=self.path, **more)

    # @spec WORK-RUNNER-009
    def tmux(self, *args):
        return run(self.program, "-S", self.work / ".tmux", *args)

    def live(self):
        """{(epic, walk): seconds its screen has stood still} of the sessions that are alive."""
        try:
            out = self.tmux("list-windows", "-a", "-F", "#{session_name} #{window_activity}")
        except Trouble as e:
            if re.search("no server running|error connecting|no sessions|no current target|server exited|lost server", str(e)):
                return {}  # there is a server only while there is a session
            raise
        found = {}
        for line in out.splitlines():
            name, _, at = line.partition(" ")
            epic, _, walk = name.partition("_")
            if is_name(epic) and is_name(walk) and at.isdigit():
                found[epic, walk] = max(0, int(time.time()) - int(at))
        return found

    # @spec WORK-RUNNER-080
    def opened_with(self, epic, walk):
        """{"model": the one that its session was opened with}, or {} where that is not known."""
        try:
            return {"model": json.loads((self.work / epic / f"{walk}.model").read_text())}
        except (OSError, ValueError):
            return {}

    def end(self, epic, walk):
        self.begins.pop((epic, walk), None)
        try:
            self.tmux("kill-session", "-t", f"={epic}_{walk}")
        except Trouble:
            pass  # it has ended by itself

    # ---- Starting ----

    # @spec WORK-RUNNER-005
    def start(self, epic, walk):
        folder = self.work / epic / walk
        folder.parent.mkdir(mode=0o700, exist_ok=True)
        beside = folder.with_name(f"{walk}.json")
        if folder.exists() or beside.exists():
            n = next(n for n in range(1, 10 ** 6) if not any(folder.with_name(f"{walk}.{n}{end}").exists() for end in ("", ".json")))
            for path, end in ((folder, ""), (beside, ".json")):
                if path.exists():
                    path.rename(folder.with_name(f"{walk}.{n}{end}"))
        bundle = folder.with_name(f"{walk}.bundle")
        try:
            with open(bundle, "w+b") as f:
                got = self.ask("take", epic=epic, walk=walk, into=f)
            run("git", "init", "-q", folder)
            fetch(bundle, got["refs"], folder)
        finally:
            bundle.unlink(missing_ok=True)
        for args in (("switch", "-q", "--no-track", "-c", f"walk/{walk}", f"refs/remotes/{got['refs'][0]['as']}"),
                     ("config", "user.name", "lid-homelab agent"), ("config", "user.email", "agent@localhost")):
            run("git", *args, cwd=folder)
        session = str(uuid.uuid4())
        beside.write_text(json.dumps({**got, "epic": epic, "walk": walk, "session": session}, ensure_ascii=False))
        self.ask("started", epic=epic, walk=walk, session=session, base=got["base"])
        self.open(epic, walk, session, (got["models"] or {}).get("driver"), got["mode"])

    # @spec WORK-RUNNER-011
    def open(self, epic, walk, session, model, mode, prompt=None):
        """A tmux session that runs Claude Code: a new session, or, with a prompt, the one there is a transcript of. model: None for its own default."""
        folder = self.work / epic / walk
        if not folder.is_dir():
            raise Trouble(f"its folder {folder} is gone")
        if prompt and transcript(session):
            args = ["--resume", session, prompt]
        else:
            args = ["--session-id", session, first_prompt(epic, walk, mode, json.loads(folder.with_name(f"{walk}.json").read_text()))]
        trust(folder)
        folder.with_name(f"{walk}.model").write_text(json.dumps(model))
        if not transcript(session):
            self.begins[epic, walk] = (session, time.monotonic() + BEGIN)
        # tmux ends a command at an argument that ends in ";", and none of these does.
        self.tmux("new-session", "-d", "-s", f"{epic}_{walk}", "-x", "200", "-y", "50", "-c", folder, self.claude, "--permission-mode", "auto",
                  *(("--model", model) if model else ()), *args)

    def watch_begins(self, live):
        """After a restart of the hands: take up the wait for a session to begin."""
        for epic, walk in live:
            if (epic, walk) not in self.begins:
                try:
                    session = json.loads((self.work / epic / f"{walk}.json").read_text())["session"]
                except (OSError, ValueError, KeyError):
                    continue
                if not transcript(session):
                    self.begins[epic, walk] = (session, time.monotonic() + BEGIN)

    # @spec WORK-RUNNER-007
    def check_begins(self, live):
        for (epic, walk), (session, until) in list(self.begins.items()):
            if transcript(session):
                del self.begins[epic, walk]
            elif (epic, walk) not in live:
                self.give_up(epic, walk, "its session ended before it began; is the agent account logged in to Claude Code?")
            elif time.monotonic() > until:
                try:
                    screen = fit(self.tmux("capture-pane", "-p", "-t", f"={epic}_{walk}:"))
                except Trouble as e:
                    screen = str(e)
                self.give_up(epic, walk, f"its session did not begin within {BEGIN} seconds. Its screen showed:\n{screen}")

    # @spec WORK-RUNNER-022, WORK-RUNNER-023, WORK-RUNNER-028
    def resume(self, epic, walk, session, news, model, mode, live):
        if (epic, walk) in live:
            self.end(epic, walk)
        elif (epic, walk) in self.ended:  # @spec WORK-WAYS-033
            self.ended.discard((epic, walk))
        else:
            now = time.monotonic()
            ends = self.ends[epic, walk] = [t for t in self.ends.get((epic, walk), []) if now - t < HOUR] + [now]
            if len(ends) >= ENDS:
                raise Trouble(f"its session ended {ENDS} times within an hour")
        self.open(epic, walk, session, model, mode, NEWS if news else GO_ON)

    def give_up(self, epic, walk, why):
        self.end(epic, walk)
        self.ends.pop((epic, walk), None)
        try:
            self.ask("failed", epic=epic, walk=walk, reason=fit(why))
        except wire.Refusal as e:
            log(f"{epic}/{walk}: {why}; the desk would not have it: {e}")

    # ---- The service ----

    # @spec WORK-RUNNER-024
    def turn(self):
        """Ask once what is next, and do it."""
        live = self.live()
        self.watch_begins(live)
        self.check_begins(live)
        live = self.live()
        for job in self.ask("next", form=wire.FORM, sessions=[{"epic": e, "walk": w, "still": s, **self.opened_with(e, w)} for (e, w), s in live.items()])["jobs"]:
            do, epic, walk = job["do"], job["epic"], job["walk"]
            try:
                if do == "start":
                    self.start(epic, walk)
                elif do == "resume":
                    self.resume(epic, walk, job["session"], job["news"], job["model"], job["mode"], live)
                elif do == "end":
                    self.end(epic, walk)
                    self.ended.add((epic, walk))
            except (Trouble, OSError, ValueError, KeyError) as e:
                self.give_up(epic, walk, str(e) or type(e).__name__)
            except wire.Refusal as e:
                log(f"{do} {epic}/{walk}: the desk refused: {e}")
                self.stop.wait(AGAIN)

    # @spec WORK-RUNNER-032
    def serve(self):
        while not self.stop.is_set():
            try:
                self.turn()
                self.said = None
            except (wire.Broken, wire.Refusal, Trouble) as e:
                if str(e) != self.said and not isinstance(e, wire.Away):  # which is said by what keeps the connection
                    log(str(e))
                self.said = str(e)
                self.stop.wait(AGAIN_REFUSED if isinstance(e, wire.Refusal) else AGAIN)


def log(text):
    print(text, file=sys.stderr, flush=True)


def fetch(bundle, refs, folder):
    """Bring what the desk gave into a walk's folder, each under the name the desk has for it there."""
    run("git", "fetch", "-q", "--no-tags", bundle, *(f"+{r['ref']}:refs/remotes/{r['as']}" for r in refs), cwd=folder)


def claude_home():
    return Path(os.path.expanduser("~"))


def transcript(session):
    return next((claude_home() / ".claude/projects").glob(f"*/{session}.jsonl"), None)


# @spec WORK-RUNNER-008
def trust(folder):
    """Mark a folder as trusted in ~/.claude.json, the way Claude Code documents for a start with nobody there."""
    path = claude_home() / ".claude.json"
    try:
        doc = json.loads(path.read_text())
    except FileNotFoundError:
        doc = {}
    except ValueError:
        raise Trouble(f"{path} cannot be read") from None
    project = doc.setdefault("projects", {}).setdefault(str(folder), {})
    if project.get("hasTrustDialogAccepted") is True:
        return
    project["hasTrustDialogAccepted"] = True
    new = path.with_name(f".claude.json.{os.getpid()}")
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=2)
    os.replace(new, path)


def main(config):
    os.umask(0o077)
    from .machines import way_to_desk
    from .trial import Trials  # which uses what is above
    way = way_to_desk(config)
    hands = Hands(config["paths.work"], way)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # at once: what this cuts off, the next start finds in the record
    keeper = threading.Thread(target=way.keep, args=(hands.stop, log), daemon=True) if config.main is not None else None
    if keeper:
        keeper.start()
    threading.Thread(target=Trials(config["paths.work"], way).serve, daemon=True).start()
    try:
        hands.serve()
    finally:  # @spec MACHINES-045
        hands.stop.set()
        if keeper:
            keeper.join(10)


# ---- What a session says ----

TOLD = {
    "answered": "The owner answers:\n{said}",
    "returned": "The work was returned. Put this right, have a reviewer look at what you changed, say in your report what came back and what you did, commit, and hand it in again:\n{said}",
    "amended": "The owner has signed the addendum. `lid-homelab walk card` prints the card as it is now. The walk is in {said} mode from here on.{more}",
    "declined": "The owner declines the addendum, and the card stays as it was:\n{said}",
    "gathered": "The work is gathered with that of the epic's other walks, and this walk has nothing more to do for now. End here.",
    "landing": "The work of all of the epic's walks is gathered, and it falls to you to land it. Run `lid-homelab walk refresh` and merge what it brings. "
               "`lid-homelab walk card` prints the cards of all of these walks. Have the joined result reviewed as a whole and try it, mend what is wrong, bring your report up to date, and hand it in.",
    "held": "The work is held for the owner to look at, and there is nothing for you to do. End here.\n{said}",
    # @spec WORK-WAYS-034
    "handed-over": "The work is taken, and is on the branch {said} of the owner's repo. The owner lands it, by the repo's own way, and there is nothing more to do for now. End here.",
    "merged": "The work is merged as {said}. The walk is done. End here.",
    "failed": "The walk has failed. End here.\n{said}",
    "stopped": "The owner has stopped the walk. End here.",
}


class Session:
    """The walk whose folder a command is run in."""

    def __init__(self, work, path=wire.SOCKET, cwd=None):
        work, here = Path(work).resolve(), Path(cwd or os.getcwd()).resolve()
        parts = here.relative_to(work).parts if here.is_relative_to(work) else ()
        if len(parts) < 2 or not is_name(parts[0]) or not is_name(parts[1]):
            raise Trouble(f"this is not the folder of a walk; those are below {work}")
        self.epic, self.walk, self.path = parts[0], parts[1], path
        self.folder = work / self.epic / self.walk
        self.told = json.loads(self.folder.with_name(f"{self.walk}.json").read_text())

    def ask(self, verb, **more):
        return wire.ask(verb, path=self.path, epic=self.epic, walk=self.walk, **more)

    # @spec WORK-RUNNER-034
    def card(self):
        told = {"epic": self.epic, **self.ask("card")}
        return json.dumps({k: told[k] for k in ("epic", "mode", "risk", *(key for key in ("skill", "prepare") if told.get(key)), "review", "reviews", "report", "models", "lands", "landing", "request", "done", "card", *(key for key in ("numbers", "with") if told[key]))},
                          indent=1, ensure_ascii=False)

    # @spec WORK-RUNNER-020, WORK-RUNNER-021, WORK-RUNNER-032
    def wait(self):
        while True:
            try:
                news = self.ask("wait")["news"]
            except wire.Broken:
                time.sleep(AGAIN)
                continue
            if news:
                more = news["what"] == "amended" and (MANUAL if news["said"] == "manual" else " Go on with it by the card.")
                return TOLD[news["what"]].format(said=news["said"], more=more)

    def question(self, text):
        self.ask("ask", question=text)
        return self.wait()

    # @spec WORK-RUNNER-033
    def amend(self, file):
        """Propose the addendum in a file, and wait for the owner."""
        self.ask("amend", **addendum_in(file))
        return self.wait()

    # @spec WORK-RUNNER-030
    def hand_in(self):
        if run("git", "status", "--porcelain", cwd=self.folder):
            raise Trouble("there are changes that are not committed; commit them, or take them out, first")
        branch, base = f"walk/{self.walk}", self.told["base"]
        there = [f"^{base}"]
        if self.ask("card")["landing"]:  # it may have nothing to add, and git makes no bundle of nothing
            there = [f"^{c}" for c in run("git", "rev-list", "--parents", "-n1", base, cwd=self.folder).split()[1:2]]
        elif not run("git", "rev-list", "-n1", f"refs/heads/{branch}", f"^{base}", cwd=self.folder):
            raise Trouble(f"{branch} has no commit of its own yet")
        bundle = self.folder.with_name(f"{self.walk}.bundle")
        try:
            run("git", "bundle", "create", "-q", bundle, f"refs/heads/{branch}", *there, cwd=self.folder)
            with open(bundle, "rb") as f:
                self.ask("hand-in", bundle=f)
        except wire.Cut as e:  # @spec MACHINES-047
            raise Trouble(f"{e}. The work may have arrived. Run lid-homelab walk wait, which tells what became of it; if it says nothing for a minute, the walk still runs, and the work has to be handed in again") from None
        finally:
            bundle.unlink(missing_ok=True)
        return self.wait()

    # @spec WORK-RUNNER-031
    def refresh(self):
        bundle = self.folder.with_name(f"{self.walk}.bundle")
        try:
            with open(bundle, "w+b") as f:
                refs = self.ask("take", into=f)["refs"]
            fetch(bundle, refs, self.folder)
        finally:
            bundle.unlink(missing_ok=True)
        return "\n".join(f"{r['as']} is {'the branch as it is now' if r['ref'].startswith('refs/heads/') else 'the work of the epic so far'}. Merge it: git merge {r['as']}" for r in refs)

    def fail(self, reason):
        self.ask("failed", reason=reason)
        return "The walk is given up. End here."


def addendum_in(file):
    """The why and the changes of an addendum that is written down in a file."""
    try:
        got = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Trouble(f"{file} cannot be read: {e}") from None
    if not isinstance(got, dict) or set(got) != {"why", "changes"} or not isinstance(got["why"], str) or not isinstance(got["changes"], dict):
        raise Trouble(f'{file}: an addendum is {{"why": text, "changes": {{the new values, by their keys on the card}}}}')
    return got


# @spec WORK-RUNNER-036
def amend(epic, walk, file, path=wire.SOCKET):
    """Propose an addendum for a walk whose session has ended."""
    wire.ask("amend", path=path, epic=epic, walk=walk, **addendum_in(file))
    return f"The addendum waits for the owner on the page. When they sign it, {walk} goes on."


# @spec WORK-RUNNER-025
def attach(config, epic, walk, path=wire.SOCKET):
    if not is_name(epic) or not is_name(walk):
        raise Trouble("give the names of an epic and of its walk")
    if config.main is None:  # @spec WORK-RUNNER-085
        with contextlib.suppress(wire.Broken, wire.Refusal, StopIteration):  # a session can be looked at without the desk
            machine = next(w["on"] for w in wire.ask("show", path=path, epic=epic)["epics"][0]["walks"] if w["name"] == walk)
            if machine != MAIN:
                raise Trouble(f"its session is on {machine}. Log in there with your own account, and run: lid-homelab attach {epic} {walk}")
    agent = config["agent.account"]
    print(f"What you see next comes from {agent}, the agents' account. Never type a password there.\n"
          f"To leave and let it run on, press Ctrl-b, then d. sudo may ask for your password now, before it starts.", flush=True)
    os.execvp("sudo", ["sudo", "-u", agent, "-H", "/usr/bin/tmux", "-S", f"{config['paths.work']}/.tmux", "attach", "-t", f"={epic}_{walk}"])
