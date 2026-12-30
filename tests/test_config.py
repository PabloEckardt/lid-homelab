import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

from lid_homelab import config
from lid_homelab.cli import main

ROOT = Path(__file__).resolve().parent.parent
MINIMAL = 'format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n'
KEYS = ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI" + c * 43 for c in "ABC"]
NO_WAY = {"skill": None, "prepare": None, "landing": None}
FAR = MINIMAL + f'[main]\naddress = "192.0.2.10"\nhost_key = "{KEYS[0]}"\ncalls_this = "workshop"\n'


def problems(text):
    try:
        config.parse(text.encode() if isinstance(text, str) else text)
    except config.Invalid as e:
        return e.problems
    return []


def changed(key, value):
    """Another machine's file with one value in its table changed."""
    doc = {"address": "192.0.2.10", "host_key": KEYS[0], "calls_this": "workshop", key: value}
    return MINIMAL + "[main]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in doc.items())


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


def design_keys(table=0):
    """{key: default or None} from the design's key table, the authority for both; table: 1 for that of another machine's file."""
    text = (ROOT / "docs/intent/config/config-design.md").read_text().split("### Another machine's file")[table]
    rows = re.findall(r"^\| `([a-z_.]+)` \| .* \| (.+) \|$", text, re.M)
    return {k: None if d == "required" else d.strip("`") for k, d in rows}


class Contents(unittest.TestCase):
    # @spec CONFIG-001
    def test_defaults_are_the_design_tables(self):
        got = config.parse(MINIMAL.encode()).values
        table = design_keys()
        self.assertEqual(set(got), set(table))
        for key, default in table.items():
            if default is not None:
                self.assertEqual(json.dumps(got[key]) if isinstance(got[key], list) else str(got[key]), default, key)
        self.assertEqual((got["owner.name"], got["owner.account"]), ("Alex", "alex"))

    # @spec CONFIG-001
    def test_values_in_the_file_win(self):
        got = config.parse((MINIMAL + '[agent]\naccount = "helper"\n[paths]\nwork = "/data/walks"\n'
                            '[page]\nport = 9000\n').encode()).values
        self.assertEqual((got["agent.account"], got["paths.work"], got["page.port"]), ("helper", "/data/walks", 9000))

    # @spec CONFIG-002
    def test_missing_required_keys_are_each_named(self):
        got = "\n".join(problems("[page]\nport = 9000\n"))
        for key in ("format", "owner.name", "owner.account"):
            self.assertIn(key, got)

    # @spec CONFIG-003
    def test_unknown_keys_at_any_level(self):
        for extra, name in (("\n[owners]\nx = 1\n", "owners"), ("\n[page]\nprot = 9000\n", "page.prot"),
                            ("\n[paths.lab]\nx = 1\n", "paths.lab")):
            with self.subTest(name):
                self.assertTrue(any(name in p for p in problems(MINIMAL + extra)))
        self.assertTrue(any("colour" in p for p in problems("colour = 1\n" + MINIMAL)))

    # @spec CONFIG-003
    def test_a_quoted_key_is_not_the_nested_one(self):
        got = problems('format = 1\n"owner.name" = "Alex"\n"owner.account" = "alex"\n')
        self.assertTrue(any("owner.name is not" in p for p in got))
        got = problems('"agent.account" = "helper"\n' + MINIMAL + '[agent]\naccount = "other"\n')
        self.assertTrue(any("agent.account is not" in p for p in got))

    # @spec CONFIG-003
    def test_a_value_where_a_table_belongs(self):
        self.assertTrue(any("page" in p for p in problems(MINIMAL.replace("format = 1", "format = 1\npage = 3"))))

    # @spec CONFIG-004
    def test_other_formats_are_the_only_problem(self):
        for value in ("2", "true", '"1"', "1.0"):
            with self.subTest(value):
                got = problems(f"format = {value}\nnew_key = 1\n[owner]\naccount = 'root'\n")
                self.assertEqual(len(got), 1)
                self.assertIn("format", got[0])

    # @spec CONFIG-005
    def test_bad_accounts(self):
        for bad in ('"root"', '"Alex"', '"9lives"', '""', '"a b"', '"' + "a" * 33 + '"', "7", '"alex\\n"'):
            with self.subTest(bad):
                self.assertTrue(any("owner.account" in p for p in problems(MINIMAL.replace('"alex"', bad))))
                self.assertTrue(any("agent.account" in p for p in problems(MINIMAL + f"[agent]\naccount = {bad}\n")))
                self.assertTrue(any("reader.account" in p for p in problems(MINIMAL + f"[reader]\naccount = {bad}\n")))
        self.assertEqual(problems(MINIMAL.replace('"alex"', '"_' + "a" * 31 + '"')), [])

    # @spec CONFIG-006
    def test_the_accounts_must_differ(self):
        for one, two in (("alex", "x"), ("lidagent", "lidagent"), ("x", "x")):
            self.assertTrue(problems(MINIMAL + f'[agent]\naccount = "{two}"\n[reader]\naccount = "{one}"\n'))
        self.assertEqual(problems(MINIMAL + '[agent]\naccount = "x"\n[reader]\naccount = "y"\n'), [])
        self.assertTrue(problems(MINIMAL + '[agent]\naccount = "alex"\n'))
        self.assertTrue(problems(MINIMAL.replace('"alex"', '"lidagent"')))

    # @spec CONFIG-013
    def test_the_model(self):
        for good in ("claude-sonnet-5-6", "sonnet", "us.anthropic.claude-x-v1:0", "claude-x[1m]", "publishers/x@20260101"):
            self.assertEqual(problems(MINIMAL + f'[reader]\nmodel = "{good}"\n'), [])
        for bad in ('""', '"-p"', '"a b"', '"a\\n"', "5", '"' + "a" * 101 + '"'):
            self.assertTrue(any("reader.model" in p for p in problems(MINIMAL + f"[reader]\nmodel = {bad}\n")), bad)

    # @spec CONFIG-044
    def test_the_models_of_a_walk(self):
        got = config.parse((MINIMAL + '[models]\ndriver = "sonnet"\noffered = ["claude-x[1m]"]\n').encode())
        self.assertEqual((got["models.driver"], got["models.final"], got["models.offered"]), ("sonnet", "opus", ["claude-x[1m]"]))
        for key in ("driver", "reviewer", "worker", "final"):
            self.assertTrue(any(f"models.{key}" in p for p in problems(MINIMAL + f'[models]\n{key} = "-p"\n')), key)
        for bad in ('"opus"', '["a b"]', "[1]", '["opus", ""]'):
            self.assertTrue(any("models.offered" in p for p in problems(MINIMAL + f"[models]\noffered = {bad}\n")), bad)
        self.assertEqual(problems(MINIMAL + "[models]\noffered = []\n"), [])

    # @spec CONFIG-040
    def test_repos(self):
        self.assertEqual(config.parse(MINIMAL.encode()).repos, {"lab": {"path": "/srv/lid-homelab/lab", "security": [], "precise": [], "light": [], **NO_WAY}})
        got = config.parse((MINIMAL + '[paths]\nlab = "/data/lab"\n[repos.lab]\nsecurity = ["services/proxy/**"]\n'
                            '[repos.web-shop]\npath = "/home/alex/src/shop"\nprecise = ["api/v1.json", "db/**"]\nlight = ["notes/**"]\n').encode()).repos
        self.assertEqual(got, {"lab": {"path": "/data/lab", "security": ["services/proxy/**"], "precise": [], "light": [], **NO_WAY},
                               "web-shop": {"path": "/home/alex/src/shop", "security": [], "precise": ["api/v1.json", "db/**"], "light": ["notes/**"], **NO_WAY}})

    # @spec CONFIG-041
    def test_bad_repos(self):
        for text, says in (('[repos."Web Shop"]\npath = "/data/shop"\n', "Web Shop"), ('[repos.-x]\npath = "/data/shop"\n', "-x"), ("[repos.shop]\n", "repos.shop"),
                           ('[repos.lab]\npath = "/data/lab"\n', "repos.lab"), ('[repos.shop]\npath = "/data/shop"\nbranch = "main"\n', "repos.shop.branch"),
                           ('[repos]\nshop = "/data/shop"\n', "repos.shop"), ("repos = 3\n", "repos")):
            with self.subTest(text):
                self.assertTrue(any(says in p for p in problems(MINIMAL + text if text[0] == "[" else text + MINIMAL)))

    # @spec CONFIG-042
    def test_the_paths_of_repos(self):
        for bad in ('"shop"', '"/shop"', '"/data/../shop"', '"/data/shop/"', "5"):
            self.assertTrue(any("repos.shop.path" in p for p in problems(MINIMAL + f"[repos.shop]\npath = {bad}\n")), bad)
        for place, other in (("/srv/lid-homelab/work/photos/one", "paths.work"), ("/srv/lid-homelab", "paths.work"), ("/srv/lid-homelab/lab", "paths.lab"),
                             ("/var/lib/lid-homelab/x", "paths.state"), ("/etc/lid-homelab/x", "/etc/lid-homelab"), ("/data/blog/themes", "repos.blog.path")):
            got = problems(MINIMAL + f'[repos.blog]\npath = "/data/blog"\n[repos.shop]\npath = "{place}"\n')
            self.assertTrue(any("repos.shop.path" in p and other in p for p in got), (place, got))
        self.assertEqual(problems(MINIMAL + '[repos.blog]\npath = "/data/blog"\n[repos.shop]\npath = "/data/blog-shop"\n'), [])

    # @spec CONFIG-043
    def test_the_lists_of_repos(self):
        for bad in ('"a"', '["/etc/x"]', '["a/../b"]', '["**/x"]', "[3]", '[""]'):
            for key in ("security", "precise", "light"):
                self.assertTrue(any(f"repos.lab.{key}" in p for p in problems(MINIMAL + f"[repos.lab]\n{key} = {bad}\n")), (key, bad))

    # @spec CONFIG-057, CONFIG-058
    def test_a_repos_own_way(self):
        got = config.parse((MINIMAL + '[repos.lab]\nlanding = "ask me"\n[repos.shop]\npath = "/data/shop"\nskill = "shop-changes2"\nprepare = "pnpm install && pnpm build"\n').encode()).repos
        self.assertEqual([[got[name][key] for key in ("skill", "prepare", "landing")] for name in ("lab", "shop")], [[None, None, "ask me"], ["shop-changes2", "pnpm install && pnpm build", None]])
        for key, good, bad in (("skill", ("a", "a" * 64, "1-b-c"), ('""', '"A"', '"a--b"', '"-a"', '"a-"', '"a b"', '"shop:walk"', '"/a"', f'"{"a" * 65}"', "3", "[]")),
                               ("prepare", ("make", "x" * 300), ('""', '" "', '"a\\nb"', '"a\\u202eb"', f'"{"x" * 301}"', "true")), ("landing", ("land {branch}", "Ask Alex."), ('""', '"a\\tb\\u0000"', "1"))):
            for value in good:
                self.assertEqual(problems(f'{MINIMAL}[repos.lab]\n{key} = "{value}"\n'), [], value)
            for value in bad:
                self.assertTrue(any(f"repos.lab.{key}" in p for p in problems(f"{MINIMAL}[repos.lab]\n{key} = {value}\n")), (key, value))

    # @spec CONFIG-050
    def test_machines(self):
        self.assertEqual(config.parse(MINIMAL.encode()).machines, {})
        got = config.parse((MINIMAL + f'[machines.workshop]\nkey = "{KEYS[0]}"\n[machines.attic]\nkey = "{KEYS[1]}"\n').encode())
        self.assertEqual((got.machines, got.main), ({"workshop": KEYS[0], "attic": KEYS[1]}, None))

    # @spec CONFIG-051, CONFIG-052
    def test_bad_machines(self):
        def machine(name, key=KEYS[0], more=""):
            return f'[machines.{name}]\nkey = "{key}"\n{more}'
        for text, says in ((machine("main"), "machines.main"), (machine('"Work Shop"'), "Work Shop"), (machine("-x"), "machines.-x"), ("[machines.workshop]\n", "machines.workshop.key"), ("machines = 3\n", "machines"),
                           ("[machines]\nworkshop = 3\n", "machines.workshop"), (machine("workshop", more="port = 22\n"), "machines.workshop.port"), ("[machines.workshop]\nkey = 3\n", "machines.workshop.key"),
                           *((machine("workshop", bad), "machines.workshop.key") for bad in ("", KEYS[0] + " alex", KEYS[0][:-1], KEYS[0] + "A", KEYS[0].replace("AAAAC3", "AAAAD3"), "ssh-rsa" + KEYS[0][11:], 'command=\\"x\\" ' + KEYS[0], KEYS[0][:-1] + "-", KEYS[0] + "\\n"))):
            with self.subTest(text):
                self.assertTrue(any(says in p for p in problems((text if text.startswith("machines =") else "") + MINIMAL + (text if text.startswith("[") else ""))), problems(MINIMAL + text))
        got = problems(MINIMAL + machine("workshop") + machine("attic"))
        self.assertEqual(len(got), 1)
        self.assertIn("machines.workshop", got[0])
        self.assertIn("machines.attic", got[0])

    # @spec CONFIG-053
    def test_another_machines_file(self):
        got = config.parse(FAR.encode())
        self.assertEqual({key: str(got[key]) for key, default in design_keys(1).items() if default}, {key: default for key, default in design_keys(1).items() if default})
        self.assertEqual({key for key in got.values if key.startswith("main.")}, set(design_keys(1)))
        self.assertEqual(got.values, {"format": 1, "owner.name": "Alex", "owner.account": "alex", "agent.account": "lidagent", "paths.work": "/srv/lid-homelab/work",
                                      "main.address": "192.0.2.10", "main.host_key": KEYS[0], "main.calls_this": "workshop", "main.port": 22, "main.account": "lidagent"})
        self.assertEqual((got.main, got.machines, got.repos), ("192.0.2.10", {}, {}))
        got = config.parse((FAR + 'port = 2222\naccount = "agents"\n[agent]\naccount = "worker"\n[paths]\nwork = "/data/work"\n').encode())
        self.assertEqual([got[key] for key in ("main.port", "main.account", "agent.account", "paths.work")], [2222, "agents", "worker", "/data/work"])

    # @spec CONFIG-054, CONFIG-055, CONFIG-056
    def test_a_bad_one(self):
        self.assertEqual(sorted(p.split()[0] for p in problems(MINIMAL + "[main]\n")), ["main.address", "main.calls_this", "main.host_key"])
        self.assertTrue(any("main" in p for p in problems("main = 3\n" + MINIMAL)))
        for text, key in (('[reader]\naccount = "x"\n', "reader.account"), ('[paths]\nlab = "/data/lab"\n', "paths.lab"), ('[paths]\nstate = "/data/state"\n', "paths.state"), ("[page]\nport = 8765\n", "page.port"),
                          ('[models]\ndriver = "opus"\n', "models.driver"), ('[repos.shop]\npath = "/data/shop"\n', "repos"), (f'[machines.x]\nkey = "{KEYS[1]}"\n', "machines")):
            with self.subTest(key):
                self.assertEqual([(p.split()[0], "main machine's file" in p) for p in problems(FAR + text)], [(key, True)])
        self.assertEqual([p.split()[0] for p in problems(FAR + "speed = 3\n")], ["main.speed"])
        for key, good in (("address", ("lab", "lab.example", "2001:db8::1", "::1")), ("calls_this", ("a", "x-1")), ("port", (1, 65535)), ("account", ("_x",))):
            for value in good:
                self.assertEqual(problems(changed(key, value)), [], value)
        for key, bad in (("address", ("", "-oProxyCommand=x", "a b", "x" * 254, "alex@lab", "a/b", 3)), ("host_key", ("", KEYS[0] + " x", 3)), ("calls_this", ("main", "Work", "", 3)), ("port", (0, 65536, "22", True)), ("account", ("root", "Alex", 3))):
            for value in bad:
                with self.subTest(key, value=value):
                    self.assertEqual([p.split()[0] for p in problems(changed(key, value))], [f"main.{key}"])

    # @spec CONFIG-007
    def test_bad_paths(self):
        for bad in ('"lab"', '"/"', '"/srv"', '"/srv/../etc"', '"/srv/./lab"', '"/srv//lab"', '"/srv/lab/"',
                    '"//srv/lab"', '"/srv/l\\u0000ab"', '"/srv/lab\\n"', '""', "5"):
            for key in ("lab", "work", "state"):
                with self.subTest(bad=bad, key=key):
                    self.assertTrue(any(f"paths.{key}" in p for p in problems(MINIMAL + f"[paths]\n{key} = {bad}\n")))

    # @spec CONFIG-008
    def test_paths_may_not_overlap(self):
        for lab, work in (("/data/x", "/data/x"), ("/data/x", "/data/x/work"), ("/data/x/lab", "/data/x")):
            with self.subTest(lab=lab, work=work):
                got = problems(MINIMAL + f'[paths]\nlab = "{lab}"\nwork = "{work}"\n')
                self.assertTrue(any("paths.lab" in p and "paths.work" in p for p in got))
        for one, two in (("lab", "state"), ("work", "state")):
            got = problems(MINIMAL + f'[paths]\n{one} = "/data/x"\n{two} = "/data/x/y"\n')
            self.assertTrue(any(f"paths.{one}" in p and f"paths.{two}" in p for p in got))
        # against a default, and a shared beginning that is not a shared folder
        self.assertTrue(problems(MINIMAL + '[paths]\nwork = "/var/lib/lid-homelab/work"\n'))
        self.assertEqual(problems(MINIMAL + '[paths]\nlab = "/data/x"\nwork = "/data/xy"\n'), [])

    # @spec CONFIG-008
    def test_paths_may_not_overlap_the_configs_own_folder(self):
        for key in ("lab", "work", "state"):
            for path in ("/etc/lid-homelab", "/etc/lid-homelab/x"):
                got = problems(MINIMAL + f'[paths]\n{key} = "{path}"\n')
                self.assertTrue(any(f"paths.{key}" in p and "/etc/lid-homelab" in p for p in got))

    # @spec CONFIG-009
    def test_port(self):
        for bad in ("1023", "65536", "true", '"8765"', "8765.0", "-1"):
            with self.subTest(bad):
                self.assertTrue(any("page.port" in p for p in problems(MINIMAL + f"[page]\nport = {bad}\n")))
        for good in ("1024", "65535"):
            self.assertEqual(problems(MINIMAL + f"[page]\nport = {good}\n"), [])

    # @spec CONFIG-010
    def test_name(self):
        for bad in ('""', '"   "', '"a\\u001bb"', '"a\\u0085b"', '"' + "a" * 101 + '"', "1"):
            with self.subTest(bad):
                self.assertTrue(any("owner.name" in p for p in problems(MINIMAL.replace('"Alex"', bad))))
        self.assertEqual(problems(MINIMAL.replace('"Alex"', '"Zoë 王"')), [])

    # @spec CONFIG-011
    def test_all_problems_at_once(self):
        got = "\n".join(problems('format = 1\nx = 1\n[owner]\nname = ""\naccount = "root"\n[page]\nport = 1\n'
                                 '[paths]\nlab = "lab"\n'))
        for key in ("x", "owner.name", "owner.account", "page.port", "paths.lab"):
            self.assertIn(key, got)

    # @spec CONFIG-012
    def test_not_text_or_not_toml(self):
        self.assertIn("UTF-8", problems(b"\xff\xfe")[0])
        self.assertIn("TOML", problems("format = = 1")[0])
        self.assertIn("TOML", problems(MINIMAL + "[page]\nport = " + "9" * 5000)[0])
        self.assertIn("TOML", problems("x = " + "[" * 5000)[0])


class SystemFile(unittest.TestCase):
    """The system file's checks, on a folder that stands in for /etc/lid-homelab and an owner that stands in for root."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "lid-homelab"
        self.dir.mkdir(mode=0o755)
        self.file = self.dir / "config.toml"
        self.file.write_text(MINIMAL)
        self.file.chmod(0o644)
        self.dir.chmod(0o755)

    def load(self, uid=None):
        with mock.patch.object(config, "SYSTEM_PATH", str(self.file)), \
             mock.patch.object(config, "ROOT_UID", os.getuid() if uid is None else uid):
            return config.load()

    def refused(self, **kw):
        with self.assertRaises(config.Invalid) as e:
            self.load(**kw)
        return "\n".join(e.exception.problems)

    # @spec CONFIG-020
    def test_the_path_is_fixed(self):
        self.assertEqual((config.SYSTEM_PATH, config.ROOT_UID), ("/etc/lid-homelab/config.toml", 0))

        class Untouchable(dict):
            def refuse(self, *a, **k):
                raise AssertionError("the loader consulted the environment")
            __getitem__ = __contains__ = __iter__ = get = items = keys = values = copy = refuse
        with mock.patch.object(os, "environ", Untouchable()), \
             mock.patch.object(os, "getenv", Untouchable().refuse):
            self.assertEqual(self.load().values["owner.account"], "alex")

    # @spec CONFIG-021
    def test_owner_and_mode_of_file_and_folder(self):
        self.assertIn("root", self.refused(uid=os.getuid() + 1))
        real = os.stat, os.fstat
        other = os.getuid() + 1

        def owned(info):
            return os.stat_result([other if i == 4 else v for i, v in enumerate(info[:10])])
        with mock.patch.object(config.os, "stat", lambda *a, **k: owned(real[0](*a, **k))):
            self.assertEqual(self.refused(), f"{self.dir} does not belong to root")
        with mock.patch.object(config.os, "fstat", lambda *a: owned(real[1](*a))):
            self.assertEqual(self.refused(), f"{self.file} does not belong to root")
        for path, modes in ((self.file, (0o664, 0o646)), (self.dir, (0o775, 0o757))):
            keep = path.stat().st_mode & 0o777
            for mode in modes:
                with self.subTest(path=path.name, mode=oct(mode)):
                    path.chmod(mode)
                    got = self.refused()
                    self.assertIn(str(path), got)
                    if path == self.dir:
                        self.assertNotIn(str(self.file), got)
            path.chmod(keep)

    # @spec CONFIG-022
    def test_links_and_other_kinds_of_file(self):
        real = self.dir / "real.toml"
        self.file.rename(real)
        self.file.symlink_to(real)
        self.assertIn("link", self.refused())
        self.file.unlink()
        os.mkfifo(self.file, 0o644)
        self.assertIn("regular file", self.refused())  # and does not hang
        self.file.unlink()
        self.file.mkdir()
        self.assertIn("regular file", self.refused())

    # @spec CONFIG-023
    def test_missing_file(self):
        self.file.unlink()
        got = self.refused()
        self.assertIn(str(self.file), got)
        self.assertIn("config.example.toml", got)

    # @spec CONFIG-024
    def test_too_large(self):
        self.file.write_text(MINIMAL + "#" * 65536)
        self.assertIn("64 KiB", self.refused())


class Command(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "c.toml"

    def config(self, verb, text):
        self.file.write_text(text)
        return run("config", verb, "--file", str(self.file))

    # @spec CONFIG-030, CONFIG-033
    def test_check_ok_whoever_owns_it(self):
        self.file.write_text(MINIMAL)
        self.file.chmod(0o666)
        self.assertEqual(run("config", "check", "--file", str(self.file)), (0, "ok\n", ""))

    # @spec CONFIG-031, CONFIG-033
    def test_problems_one_to_a_line(self):
        for verb in ("check", "show"):
            code, out, err = self.config(verb, MINIMAL + "[page]\nport = 1\nx = 2\n")
            self.assertEqual((code, out, len(err.splitlines())), (1, "", 2))
            self.assertIn("64 KiB", self.config(verb, MINIMAL + "#" * 65536)[2])
            self.assertEqual(run("config", verb, "--file", str(self.file) + ".gone")[0], 1)

    # @spec CONFIG-032
    def test_show_says_where_each_value_comes_from(self):
        code, out, _ = self.config("show", MINIMAL + "[page]\nport = 9000\n")
        self.assertEqual(code, 0)
        lines = {line.split(" = ")[0]: line for line in out.splitlines()}
        self.assertEqual(set(lines), {*design_keys(), *(f"repos.lab.{key}" for key in ("security", "precise", "light", "skill", "prepare", "landing"))})
        self.assertRegex(lines["page.port"], r"9000 .*set in the file")
        self.assertRegex(lines["paths.state"], r"/var/lib/lid-homelab.*default")
        _, out, _ = self.config("show", MINIMAL + '[repos.shop]\npath = "/data/shop"\nprecise = ["api/**"]\n[repos.lab]\nlight = ["notes/**"]\n')
        for line in ('repos.shop.path = "/data/shop"  (set in the file)', 'repos.shop.precise = ["api/**"]  (set in the file)', 'repos.lab.light = ["notes/**"]  (set in the file)', "repos.shop.light = []  (default)"):
            self.assertIn(line, out.splitlines())
        _, out, _ = self.config("show", MINIMAL + f'[machines.workshop]\nkey = "{KEYS[0]}"\n')
        self.assertIn(f'machines.workshop.key = "{KEYS[0]}"  (set in the file)', out.splitlines())
        _, out, _ = self.config("show", FAR)
        self.assertEqual({line.split(" = ")[0] for line in out.splitlines()}, {"format", "owner.name", "owner.account", "agent.account", "paths.work", *design_keys(1)})

    # @spec CONFIG-034
    def test_the_example(self):
        example = ROOT / "config.example.toml"
        self.assertEqual(run("config", "check", "--file", str(example))[0], 0)
        doc = tomllib.loads(example.read_text())
        keys = {f"{t}.{k}" for t, v in doc.items() if isinstance(v, dict) and t not in ("repos", "machines") for k in v} | {"format"}
        self.assertEqual(keys, set(design_keys()))
        self.assertEqual({key for name, repo in doc["repos"].items() if name != "lab" for key in repo}, {"path", "security", "precise", "light", "skill", "prepare", "landing"})
        self.assertEqual({key for machine in doc["machines"].values() for key in machine}, {"key"})

    # @spec CONFIG-035
    def test_the_program_loads_nothing_planted(self):
        program = ROOT / "bin" / "lid-homelab"
        self.assertEqual(program.read_text().splitlines()[0], "#!/usr/bin/python3 -I")
        self.assertTrue(os.access(program, os.X_OK))
        here = self.file.parent
        for name in ("tomllib.py", "argparse.py", "sitecustomize.py", "lid_homelab.py"):
            (here / name).write_text("print('planted')\n")
        link = here / "link"
        link.symlink_to(program)
        env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(here), "HOME": str(here), "LC_ALL": "C"}
        self.file.write_text(MINIMAL.replace("Alex", "Zoë"))
        for start in (program, link):
            r = subprocess.run([sys.executable, "-I", str(start), "config", "show", "--file", str(self.file)], cwd=here,
                               env=env, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stderr), (0, ""))
            self.assertNotIn("planted", r.stdout)

    # @spec CONFIG-036
    def test_not_run_as_a_module(self):
        for name in ("lid_homelab", "lid_homelab.cli", "lid_homelab.config"):
            r = subprocess.run([sys.executable, "-m", name, "config", "check", "--file", str(ROOT / "config.example.toml")],
                               cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(r.stdout, "")

    # @spec CONFIG-037
    def test_needs_an_isolated_and_recent_python(self):
        program = ROOT / "bin" / "lid-homelab"
        check = ["config", "check", "--file", str(ROOT / "config.example.toml")]
        r = subprocess.run([sys.executable, str(program), *check], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("directly", r.stderr)
        old = f"import sys; sys.version_info = (3, 9, 6); sys.argv = ['x']; exec(open({str(program)!r}).read())"
        r = subprocess.run([sys.executable, "-I", "-c", old], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        for said in ("3.11", "Debian 12", "Fedora 43"):
            self.assertIn(said, r.stderr)

    def test_wrong_use(self):
        self.assertEqual(run("config", "mend")[0], 2)
        self.assertEqual(run()[0], 2)


if __name__ == "__main__":
    unittest.main()
