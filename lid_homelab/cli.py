"""lid-homelab <config|install|uninstall>, started by bin/lid-homelab"""
import argparse
import json
import sys

from . import config, install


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
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit("run bin/lid-homelab, which does not load files from the current folder")
