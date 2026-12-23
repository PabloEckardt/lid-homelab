"""lid-homelab config <check|show> [--file <path>], started by bin/lid-homelab"""
import argparse
import json
import sys

from . import config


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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lid-homelab")
    commands = parser.add_subparsers(dest="command", required=True)
    cfg = commands.add_parser("config", help="check or show the config file")
    cfg.add_argument("verb", choices=("check", "show"))
    cfg.add_argument("--file", help="judge this file's contents and not the system file")
    cfg.set_defaults(run=config_command)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit("run bin/lid-homelab, which does not load files from the current folder")
