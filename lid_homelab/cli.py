"""lid-homelab <command>, started by bin/lid-homelab"""
import argparse
import json
import sys

from . import config, desk, hands, install, interview, page, reader, root, why, wire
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
    for key, value in got.values.items():
        origin = "set in the file" if key in got.given else "default"
        print(f"{key} = {json.dumps(value, ensure_ascii=False)}  ({origin})")
    return 0


# @spec INSTALL-001
def machine_command(act):
    def command(args):
        try:
            act(args)
        except (install.Refused, install.Failed) as e:
            for line in e.args:
                print(f"{args.command}: {line}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print(f"\n{args.command}: stopped", file=sys.stderr)
            return 1
        return 0
    return command


def work_command(act):
    """A command that needs the config; what it returns is printed."""
    def command(args):
        try:
            said = act(config.load(), args)
        except config.Invalid as e:
            problems = e.problems
        except Refused as e:
            problems = e.problems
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


def walk(cfg, args):
    session = hands.Session(cfg["paths.work"])
    if args.verb in ("ask", "fail"):
        if not args.text:
            raise hands.Trouble(f"say what: lid-homelab walk {args.verb} <text>")
        return (session.question if args.verb == "ask" else session.fail)(" ".join(args.text))
    if args.text:
        raise hands.Trouble(f"{args.verb} takes nothing more")
    return getattr(session, args.verb.replace("-", "_"))()


def post(cfg, args):
    try:
        text = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8").read()
    except (OSError, ValueError) as e:
        raise hands.Trouble(f"{args.file} cannot be read: {e}") from None
    return f"{wire.ask('post', post=text)['epic']} is posted. It is a draft: nothing starts until the owner approves it on the page."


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
    says = commands.add_parser("walk", help="what an agent's session says about its walk; run in the walk's folder")
    says.add_argument("verb", choices=("card", "ask", "hand-in", "wait", "refresh", "fail"))
    says.add_argument("text", nargs="*")
    says.set_defaults(run=work_command(walk))
    look = commands.add_parser("attach", help="look at an agent's session, and type in it")
    look.add_argument("epic")
    look.add_argument("walk")
    look.set_defaults(run=work_command(lambda cfg, args: hands.attach(cfg, args.epic, args.walk)))
    trail = commands.add_parser("why", help="why something is here: a path, a service, a port, a file of the lab repo, or an epic")
    trail.add_argument("thing")
    trail.set_defaults(run=work_command(lambda cfg, args: why.main(cfg, args.thing)))
    commands.add_parser("page", help="how to reach the page from your computer").set_defaults(run=work_command(lambda cfg, args: page.how_to_reach(cfg)))
    commands.add_parser("trust", help="let the root helper know the password you set on the page; needs root").set_defaults(run=work_command(lambda cfg, args: root.trust(cfg)))
    back = commands.add_parser("put-back", help="what an undo script calls to have its files put back")
    back.add_argument("id")
    back.set_defaults(run=work_command(lambda cfg, args: root.put_back(args.id)))
    for name, service in (("desk", desk), ("hands", hands), ("reader", reader), ("root", root)):
        commands.add_parser(name, help=f"the {name}; systemd runs it").set_defaults(run=work_command(lambda cfg, args, s=service: s.main(cfg)))
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit("run bin/lid-homelab, which does not load files from the current folder")
