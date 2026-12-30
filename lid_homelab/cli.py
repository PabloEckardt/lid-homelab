"""lid-homelab <command>, started by bin/lid-homelab"""
import argparse
import io
import json
import sys
import time
from pathlib import Path

from . import config, desk, hands, install, interview, machines, page, reader, root, system, why, wire
from .record import Refused


# @spec CONFIG-030, CONFIG-031, CONFIG-032, CONFIG-033
def config_command(args):
    try:
        got = config.load() if args.file is None else config.read(args.file)
    except config.Invalid as e:
        for problem in e.problems:
            print(problem, file=sys.stderr)
        return 1
    if args.verb == "check":
        print("ok")
        return 0
    for key, value in [*got.values.items(), *((f"repos.{name}.{key}", value) for name, repo in got.repos.items() for key, value in repo.items() if key != "path" or name != config.LAB),
                       *((f"machines.{name}.key", key) for name, key in got.machines.items())]:
        origin = "set in the file" if key in got.given or key.startswith("machines.") else "default"
        print(f"{key} = {json.dumps(value, ensure_ascii=False)}  ({origin})")
    return 0


# @spec INSTALL-001
def machine_command(act):
    def command(args):
        try:
            act(args)
        except (system.Refused, system.Failed) as e:
            for line in e.args:
                print(f"{args.command}: {line}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print(f"\n{args.command}: stopped", file=sys.stderr)
            return 1
        return 0
    return command


# @spec MACHINES-009
def work_command(act, elsewhere=False):
    """A command that needs the config; what it returns is printed. elsewhere: whether it is for another machine than the main one as well."""
    def command(args):
        try:
            cfg = config.load()
            if cfg.main is not None and not elsewhere:
                raise hands.Trouble(f"this is for the main machine, at {cfg.main}; run it there")
            said = act(cfg, args)
        except config.Invalid as e:
            problems = e.problems
        except Refused as e:
            problems = e.problems
        except (system.Refused, system.Failed) as e:
            problems = e.args
        except wire.Refusal as e:
            problems = e.reasons
        except (wire.Broken, hands.Trouble) as e:
            problems = [str(e)]
        else:
            if said is not None:
                print(said)
            return 0
        for problem in problems:
            print(f"{args.command}: {problem}", file=sys.stderr)
        return 1
    return command


# @spec INSTALL-089
def service(part):
    """What systemd runs. Its threads end with the program, wherever they are. Python 3.11 aborts when one of them is in the middle of a buffered write then,
    so its log has no buffer that a thread could hold."""
    def run(cfg, args):
        sys.stderr = io.TextIOWrapper(io.FileIO(2, "w", closefd=False), encoding="utf-8", errors="backslashreplace", line_buffering=True)
        part.main(cfg)
    return run


def walk(cfg, args):
    session = hands.Session(cfg["paths.work"], machines.way_to_desk(cfg))
    if args.verb == "amend":
        if len(args.text) != 1:
            raise hands.Trouble("name the file that holds the addendum: lid-homelab walk amend <file>")
        return session.amend(args.text[0])
    if args.verb in ("ask", "fail"):
        if not args.text:
            raise hands.Trouble(f"say what: lid-homelab walk {args.verb} <text>")
        return (session.question if args.verb == "ask" else session.fail)(" ".join(args.text))
    if args.text:
        raise hands.Trouble(f"{args.verb} takes nothing more")
    return getattr(session, args.verb.replace("-", "_"))()


def text_in(file):
    try:
        return sys.stdin.read() if file == "-" else Path(file).read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        raise hands.Trouble(f"{file} cannot be read: {e}") from None


# @spec WORK-DESK-024
def found(preflight):
    """What the preflight found in the repo at once, as lines after an answer."""
    lines = [f"{walk}: {'warning' if kind == 'warnings' else 'hint'}: {text}" for walk, shows in preflight["walks"].items() for kind in ("warnings", "hints") for text in shows[kind]]
    lines += [f"{walk}: to make it auto: {text}" for walk, text in preflight["ways"].items()]
    if preflight["together"]:
        lines.append(f"{' and '.join(preflight['together'])} change the same files. Landing together, they are built on each other and reviewed as one.")
    return "".join(f"\n{line}" for line in ["", "A look at the repo found this. Follow it up before the owner reads the draft:", *lines]) if lines else ""


def post(cfg, args):
    got = wire.ask("post", post=text_in(args.file))
    epic = got["epic"]
    return (f"{epic} is posted. It is a draft: nothing starts until the owner approves it on the page.\n"
            f"Its checks are tried now, and its risk is read. To wait for that, and for what the owner says: lid-homelab draft {epic} --wait" + found(got["preflight"]))


# @spec WORK-DESK-021
def revise(cfg, args):
    got = wire.ask("revise", post=text_in(args.file), of=args.of)
    return f"This is revision {got['revision']}. The owner sees what it changes." + found(got["preflight"])


# @spec WORK-DESK-020, WORK-DESK-025
def draft(cfg, args):
    epic = wire.ask("show", epic=args.epic)["epics"][0]
    # What is new since the event that is named, or since an agent last posted or revised the epic.
    after = args.after or max((n for n, e in enumerate(epic["events"], 1) if e["by"] == "agent" and e["kind"] in ("posted", "revised")), default=1)
    while args.wait:
        try:
            if got := wire.ask("follow", epic=args.epic, after=after)["epic"]:
                epic = got
                break
        except wire.Broken:
            time.sleep(hands.AGAIN)
    said = [{key: value for key, value in e.items() if key in ("at", "kind", "walk", "text", "revision", "mode", "answer", "reason")} for e in epic["events"][after:] if e["by"] == "owner"]
    return json.dumps({"revision": epic["revision"], "event": len(epic["events"]), "state": epic["state"], "walks": {w["name"]: w["state"] for w in epic["walks"]},
                       "the_owner": said, "found": {w["name"]: finding(w) for w in epic["walks"] if "preflight" in w}, "post": epic["post"]}, indent=1, ensure_ascii=False)


def finding(walk):
    """What was found out about a card that is a draft."""
    risk, shows = walk["risk"], walk["preflight"]
    return {"verdict": risk and {"verdict": risk["verdict"], "reasons": risk["reasons"]}, "to_make_it_auto": walk["way"] and (walk["way"]["text"] or "is being looked for"),
            "warnings": shows["warnings"], "hints": shows["hints"],
            "checks": "tried" if shows["tried"] else "none" if shows["trying"] is None else f"could not be tried: {shows['trying']}" if shows["trying"] else "are being tried"}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lid-homelab")
    commands = parser.add_subparsers(dest="command", required=True)
    cfg = commands.add_parser("config", help="check or show the config file")
    cfg.add_argument("verb", choices=("check", "show"))
    cfg.add_argument("--file", help="judge this file's contents and not the system file")
    cfg.set_defaults(run=config_command)
    add = commands.add_parser("install", help="set this machine up, or bring it up to date; needs root")
    add.add_argument("--owner", help="the owner's login account; without it, the account that called sudo")
    add.add_argument("--name", help="what to call the owner")
    add.add_argument("--main", metavar="ADDRESS", help="set this up as another machine of the lab, whose main machine has this address; lid-homelab machine invite prints the command there")
    add.add_argument("--host-key", help="the main machine's ssh host key")
    add.add_argument("--as", dest="called", metavar="NAME", help="what the main machine calls this one")
    add.add_argument("--port", type=int, help="the port of the main machine's ssh server")
    add.add_argument("--account", help="the agent account on the main machine")
    add.set_defaults(run=machine_command(install.install))
    off = commands.add_parser("uninstall", help="take lid-homelab off this machine; needs root")
    off.add_argument("--with-data", action="store_true", help="remove the agent account, the record and agents' work as well")
    off.set_defaults(run=machine_command(install.uninstall))
    for command in (add, off):
        command.add_argument("--yes", action="store_true", help="do not ask before starting")
    commands.add_parser("interview", help="answer questions about your lab, and get a lab repo written from them").set_defaults(run=work_command(lambda cfg, args: interview.main(cfg)))
    asks = commands.add_parser("post", help="post an epic, a draft for the owner to approve")
    asks.add_argument("file", help="the post, as JSON; - reads it from standard input")
    asks.set_defaults(run=work_command(post))
    drafts = commands.add_parser("draft", help="print an epic's post as it is now, and what the owner has said of it")
    drafts.add_argument("epic")
    drafts.add_argument("--wait", action="store_true", help="wait until the owner has done something with it since an agent last revised it, or its checks and its risk show something to follow up")
    drafts.add_argument("--after", type=int, metavar="EVENT", help="count what the owner has done since this event, as draft printed it, and not since the last revision")
    drafts.set_defaults(run=work_command(draft))
    again = commands.add_parser("revise", help="give an epic a new version of its post")
    again.add_argument("file", help="the whole post, as JSON; - reads it from standard input")
    again.add_argument("--of", type=int, required=True, help="the revision that it was made from, as draft prints it")
    again.set_defaults(run=work_command(revise))
    more = commands.add_parser("amend", help="propose an addendum to the card of a walk that has failed")
    more.add_argument("epic")
    more.add_argument("walk")
    more.add_argument("file", help='JSON with "why" and "changes"')
    more.set_defaults(run=work_command(lambda cfg, args: hands.amend(args.epic, args.walk, args.file, machines.way_to_desk(cfg)), elsewhere=True))
    says = commands.add_parser("walk", help="what an agent's session says about its walk; run in the walk's folder")
    says.add_argument("verb", choices=("card", "ask", "amend", "hand-in", "wait", "refresh", "fail"))
    says.add_argument("text", nargs="*")
    says.set_defaults(run=work_command(walk, elsewhere=True))
    look = commands.add_parser("attach", help="look at an agent's session, and type in it")
    look.add_argument("epic")
    look.add_argument("walk")
    look.set_defaults(run=work_command(lambda cfg, args: hands.attach(cfg, args.epic, args.walk), elsewhere=True))
    trail = commands.add_parser("why", help="why something is here: a path, a service, a port, a file of the lab repo, or an epic")
    trail.add_argument("thing")
    trail.set_defaults(run=work_command(lambda cfg, args: why.main(cfg, args.thing)))
    commands.add_parser("page", help="how to reach the page from your computer").set_defaults(run=work_command(lambda cfg, args: page.how_to_reach(cfg)))
    commands.add_parser("trust", help="let the root helper know the password you set on the page; needs root").set_defaults(run=work_command(lambda cfg, args: root.trust(cfg)))
    back = commands.add_parser("put-back", help="what an undo script calls to have its files put back")
    back.add_argument("id")
    back.set_defaults(run=work_command(lambda cfg, args: root.put_back(args.id)))
    other = commands.add_parser("machine", help="other machines that run agents' sessions for this one").add_subparsers(dest="verb", required=True)
    asked = other.add_parser("invite", help="print the command that sets another machine up")
    asked.add_argument("name", help="what cards are to call it")
    asked.add_argument("--address", help="where the other machine reaches this one; without it, the address that your ssh session came to")
    asked.add_argument("--port", type=int, help="the port of this machine's ssh server")
    asked.set_defaults(run=work_command(lambda cfg, args: machines.invite(cfg, args.name, args.address, args.port)))
    known = other.add_parser("add", help="let another machine in; needs root")
    known.add_argument("name")
    known.add_argument("key", help="the key that install.sh printed there, in quotes")
    known.set_defaults(run=work_command(lambda cfg, args: machines.add(args.name, args.key)))
    gone = other.add_parser("remove", help="let another machine in no more; needs root")
    gone.add_argument("name")
    gone.set_defaults(run=work_command(lambda cfg, args: machines.remove(args.name)))
    other.add_parser("list", help="which machines there are, and when each was last heard from").set_defaults(run=work_command(lambda cfg, args: machines.listed()))
    lets = commands.add_parser("door", help="passes one request of another machine on to the desk; sshd runs it")
    lets.add_argument("key")
    lets.set_defaults(run=work_command(lambda cfg, args: machines.door(args.key, cfg["paths.work"])))
    for name, part in (("desk", desk), ("hands", hands), ("reader", reader), ("root", root)):
        commands.add_parser(name, help=f"the {name}; systemd runs it").set_defaults(run=work_command(service(part), elsewhere=name == "hands"))
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit("run bin/lid-homelab, which does not load files from the current folder")
