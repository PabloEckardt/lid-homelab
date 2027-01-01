"""What the installer does to a machine. Run by start.sh as root in a throwaway container; never run it elsewhere.

The tests are steps of one story and run in the order of their names."""
import json
import os
import pty
import pwd
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

if not (os.path.exists("/run/.containerenv") or os.path.exists("/.dockerenv")):
    sys.exit("this changes the machine it runs on, so it runs only in a container")

REPO = Path("/home/alex/lid-homelab")
sys.path.insert(0, str(REPO))
from lid_homelab import install as I  # noqa: E402
from lid_homelab import root as R  # noqa: E402
from tests.test_report import written  # noqa: E402

PROGRAM = "/usr/local/bin/lid-homelab"
STATE, WORK, CONFIG = Path("/var/lib/lid-homelab"), Path("/srv/lid-homelab/work"), Path("/etc/lid-homelab/config.toml")
LAB = Path("/srv/lid-homelab/lab")
SETTINGS = Path("/etc/claude-code/managed-settings.d/50-lid-homelab.json")
WATCHED = ("/etc", "/usr/local", "/srv", "/var/lib/lid-homelab", "/home", "/opt")
NOT_LOOKED_AT = re.compile(r"/etc/(\.pwd\.lock|(group|gshadow|passwd|shadow|subuid|subgid)-)|/home/alex/|__pycache__")


def sh(*args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, stdin=subprocess.DEVNULL, **kw)


def as_account(name, *args):
    """As a login of that account would run it. A minimal Fedora has no runuser until the installer brings it."""
    who = pwd.getpwnam(name)
    return sh(*args, user=who.pw_uid, group=who.pw_gid, extra_groups=os.getgrouplist(name, who.pw_gid), cwd="/",
              env={"HOME": who.pw_dir, "USER": name, "PATH": os.environ["PATH"]})


def agent(command):
    return as_account("lidagent", "sh", "-c", command)


def picture():
    """Every watched path with its kind, owner, mode and contents, and contents."""
    got = {}
    for top in WATCHED:
        for folder, folders, files in os.walk(top):
            for name in [""] + files + [f for f in folders if os.path.islink(os.path.join(folder, f))]:
                path = os.path.join(folder, name) if name else folder
                if NOT_LOOKED_AT.search(path + "/"):
                    continue
                info = os.lstat(path)
                what = os.readlink(path) if stat.S_ISLNK(info.st_mode) else Path(path).read_bytes() if stat.S_ISREG(info.st_mode) else ""
                got[path] = (oct(info.st_mode), info.st_uid, info.st_gid, what)
    return got


def differences(a, b):
    return sorted(p for p in a.keys() | b.keys() if a.get(p) != b.get(p))


def mode(path):
    info = os.lstat(path)
    return oct(stat.S_IMODE(info.st_mode)), pwd.getpwuid(info.st_uid).pw_name


def on_a_terminal(command, answers, timeout=240):
    """Run command on a terminal. answers: [(text to wait for, seconds to wait then, bytes to send or a function)]."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(str(command[0]), [str(c) for c in command])
    out, end, answers = b"", time.time() + timeout, list(answers)
    while time.time() < end:
        if answers and answers[0][0].encode() in out:
            _, wait, answer = answers.pop(0)
            time.sleep(wait)
            os.write(fd, answer() if callable(answer) else answer)
        if select.select([fd], [], [], 0.2)[0]:
            try:
                got = os.read(fd, 65536)
            except OSError:
                got = b""
            if not got:
                break
            out += got
    else:
        os.kill(pid, signal.SIGKILL)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), out.decode(errors="replace")


class OnAMachine(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.before = picture()

    def install(self, *args, **kw):
        return sh("sh", REPO / "install.sh", *args, **kw)

    def refused(self, *args, says, **kw):
        """Run the installer; it must refuse, say why, and change nothing."""
        before = picture()
        r = self.install(*args, **kw)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        for text in [says] if isinstance(says, str) else says:
            self.assertIn(text, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(differences(before, picture()), [])


class Story(OnAMachine):
    """A machine's life: refusals, an install cut short, an install, repair, removal."""

    # ---- before anything changes ----

    # @spec INSTALL-001
    def test_01_only_root(self):
        for command in (["sh", str(REPO / "install.sh")], [str(REPO / "bin/lid-homelab"), "install", "--yes"],
                        [str(REPO / "bin/lid-homelab"), "uninstall", "--yes"]):
            r = as_account("alex", *command)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("root", r.stderr)
        self.assertEqual(differences(self.before, picture()), [])

    # @spec INSTALL-002
    def test_02_other_systems(self):
        real = Path("/etc/os-release").read_text()
        link = os.path.realpath("/etc/os-release")
        try:
            Path(link).write_text("ID=arch\n")
            self.refused("--owner", "alex", "--yes", says=["Debian 12", "Fedora 43"])
        finally:
            Path(link).write_text(real)

    # @spec INSTALL-005
    def test_03_owner(self):
        self.refused("--yes", says="--owner")
        self.refused("--owner", "nobody-here", "--yes", says="nobody-here")
        self.refused("--owner", "root", "--yes", says="root")
        self.refused("--yes", says="root", env={**os.environ, "SUDO_USER": "root"})

    # @spec INSTALL-006
    def test_04_a_config_that_is_there(self):
        CONFIG.parent.mkdir()
        try:
            CONFIG.write_text("format = 1\n")
            self.refused("--yes", says="owner.account")
            CONFIG.write_text('format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n')
            self.refused("--owner", "alex", "--yes", says="--owner")
            self.refused("--name", "Alex", "--yes", says="--name")
        finally:
            shutil.rmtree(CONFIG.parent)

    # @spec INSTALL-007
    def test_05_things_in_the_way(self):
        sh("useradd", "--no-create-home", "lidagent")
        for folder in (STATE, WORK, I.LIB, SETTINGS.parent):
            Path(folder).mkdir(parents=True)
        SETTINGS.write_text("{}")
        os.symlink("/nowhere", PROGRAM)
        try:
            self.refused("--owner", "alex", "--yes", says=["lidagent", str(STATE), str(WORK), str(I.LIB), PROGRAM, str(SETTINGS)])
        finally:
            sh("userdel", "lidagent")
            os.unlink(PROGRAM)
            for folder in (STATE, "/srv/lid-homelab", I.LIB, "/etc/claude-code"):
                shutil.rmtree(folder)

    # @spec INSTALL-008
    def test_06_folders_above(self):
        work = lambda path: f'format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n[paths]\nwork = "{path}"\n'  # noqa: E731
        os.makedirs("/data/open")
        os.chmod("/data/open", 0o777)
        os.symlink("/srv", "/data/link")
        CONFIG.parent.mkdir()
        try:
            for path, bad in (("/home/alex/work", "/home/alex"), ("/data/open/x/work", "/data/open"), ("/data/link/work", "/data/link")):
                CONFIG.write_text(work(path))
                self.refused("--yes", says=bad)
            CONFIG.write_text(work("/data/open/x/work"))  # @spec INSTALL-091
            self.refused("--yes", says="sudo chmod go-w /data/open")
        finally:
            shutil.rmtree(CONFIG.parent)
            shutil.rmtree("/data")

    # @spec INSTALL-009
    def test_07_asks(self):
        self.refused("--owner", "alex", says="--yes")
        for answer in (b"no\n", b"\n", b"\x04", b"\x03"):
            code, out = on_a_terminal(["sh", REPO / "install.sh", "--owner", "alex"], [("[y/N]", 0.5, answer)])  # a key sent before the prompt reads is lost
            self.assertEqual(code, 1, out)
            self.assertNotIn("Traceback", out)
        self.assertEqual(differences(self.before, picture()), [])

    # ---- an interrupted first run ----

    # @spec INSTALL-022
    def test_09_packages(self):
        """The packages step by itself, so that later tests see only what the installer makes."""
        family = I.system_family(Path("/etc/os-release").read_text(), os.uname().machine)
        I.install_packages(family, I.missing_packages(family))
        after = picture()
        self.assertEqual(I.missing_packages(family), [])
        self.assertEqual(differences(after, picture()), [])
        self.assertEqual([p for p in (STATE, WORK, CONFIG, I.LIB, SETTINGS) if os.path.lexists(p)], [])

    # @spec INSTALL-023, INSTALL-027, INSTALL-029
    def test_10_the_wrong_lid(self):
        copy = Path(tempfile.mkdtemp()) / "c"
        shutil.copytree(REPO, copy)
        module = copy / "lid_homelab/install.py"
        text = module.read_text()
        self.assertEqual(text.count(I.LID_COMMIT), 1)
        module.write_text(text.replace(I.LID_COMMIT, "0" * 40))
        r = sh("sh", copy / "install.sh", "--owner", "alex", "--yes")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("LID", r.stderr)
        self.assertIn("again", r.stderr)
        self.assertEqual([p for p in Path(I.LIB).glob("lid*") if any(p.rglob("SKILL.md"))] if Path(I.LIB).exists() else [], [])
        listed = json.loads(Path(I.LIST).read_text())
        accounts = {"/etc/" + f for f in ("passwd", "group", "shadow", "gshadow", "subuid", "subgid")}
        changed = [p for p in differences(self.before, picture()) if p in self.before and p not in accounts]
        self.assertEqual(changed, [])
        made = [p for p in differences(self.before, picture()) if p not in self.before and p not in accounts]
        for path in made:
            self.assertTrue(any(path == e or path.startswith(e + "/") for e in [*listed["paths"], I.LIST]), path)
        self.assertEqual(listed["accounts"], {name: pwd.getpwnam(name).pw_uid for name in ("lidagent", "lidreader")})

    # ---- the install ----

    # @spec INSTALL-004, INSTALL-010, INSTALL-028, INSTALL-040, INSTALL-063
    def test_11_install(self):
        os.chmod("/home/alex", 0o755)
        r = self.install("--yes")  # the earlier run wrote the config
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout + r.stderr, r"every account can enter /home/alex")
        self.assertRegex(r.stdout, r"(?i)log.*in")
        self.assertIn("systemctl enable --now lid-homelab-desk.service lid-homelab-hands.service lid-homelab-reader.service lid-homelab-root.service", r.stdout)  # no systemd runs this container
        self.assertTrue(os.path.exists(I.DESK) and os.path.exists(I.HANDS))
        self.assertIn("cd /srv/lid-homelab/work && sudo -u lidagent -H /usr/bin/claude", r.stdout)
        self.assertIn("cd / && sudo -u lidreader -H /usr/bin/claude", r.stdout)  # @spec INSTALL-073
        self.assertRegex(r.stdout, r"as alex and without sudo:\n  lid-homelab interview")  # @spec INSTALL-068
        self.assertRegex(r.stdout, r"(?s)-H /usr/bin/claude.*type /login.*type /exit.*in this terminal.*lid-homelab interview.*lid-homelab trust")  # @spec INSTALL-074
        self.assertIn("sudo lid-homelab trust", r.stdout)  # @spec INSTALL-069
        self.assertIn('name = "Alex Doe"', CONFIG.read_text())
        self.assertEqual(sh(PROGRAM, "config", "check").stdout, "ok\n")
        for program in ("/usr/bin/ssh-keygen", I.APP + "/bin/askpass"):
            self.assertEqual(as_account("alex", "test", "-x", program).returncode, 0, program)
        os.chmod("/home/alex", 0o700)

    # @spec INSTALL-020, INSTALL-070
    def test_12_the_accounts(self):
        for name in ("lidagent", "lidreader"):
            who = pwd.getpwnam(name)
            self.assertEqual(mode(who.pw_dir), ("0o700", name))
            self.assertEqual(sh("id", "-Gn", name).stdout.split(), [name])
            password = [x for x in Path("/etc/shadow").read_text().splitlines() if x.startswith(name + ":")][0].split(":")[1]
            self.assertTrue(password.startswith(("!", "*")), password)

    # @spec RISK-040, RISK-041
    def test_12_the_reader_asks_the_real_program(self):
        """It takes every option it is given, and says what is missing: a login. So nothing is sent to a model."""
        ask = ("import sys; sys.path.insert(0, '/usr/local/lib/lid-homelab/app')\nfrom lid_homelab.reader import *\n"
               "try: print(Asked('claude-sonnet-5-6').ask('x'))\nexcept Unread as e: print('unread:', e)")
        self.assertRegex(as_account("lidreader", sys.executable, "-c", ask).stdout, r"^unread: Claude Code failed: .*(Not logged in|/login)")

    # @spec INSTALL-021, INSTALL-066
    def test_13_the_folders(self):
        self.assertEqual((mode(LAB), os.listdir(LAB)), (("0o755", "alex"), []))
        self.assertEqual(mode(STATE), ("0o700", "alex"))
        self.assertEqual(mode(WORK), ("0o2750", "lidagent"))
        self.assertEqual(os.stat(WORK).st_gid, pwd.getpwnam("alex").pw_gid)
        self.assertEqual(agent(f"touch {WORK}/x && rm {WORK}/x").returncode, 0)
        self.assertEqual(as_account("alex", "ls", WORK).returncode, 0)
        self.assertNotEqual(as_account("nobody", "ls", WORK).returncode, 0)
        self.assertNotEqual(agent(f"ls {STATE}").returncode, 0)

    # @spec INSTALL-022
    def test_14_claude_code(self):
        self.assertRegex(agent("claude --version").stdout, r"Claude Code")
        path = os.path.realpath(shutil.which("claude"))
        self.assertEqual(mode(path)[1], "root")
        if shutil.which("dpkg"):
            self.assertIn("downloads.claude.ai", sh("apt-cache", "policy", "claude-code").stdout)
        else:
            self.assertIn("claude-code", sh("dnf", "-q", "repoquery", "--installed", "--qf", "%{from_repo}", "claude-code").stdout)

    # @spec INSTALL-024, INSTALL-030, WORK-SKILLS-001
    def test_15_lid(self):
        self.lid_is_on()
        for skill in ("post", "walk"):
            self.assertTrue(Path(I.LID, "plugins/lid-homelab/skills", skill, "SKILL.md").exists())
        checked = sh("claude", "plugin", "validate", I.LID + "/plugins/lid-homelab", env={"HOME": "/tmp", "PATH": os.environ["PATH"]})
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        name = "linked-intent-dev@lid-homelab"
        self.assertNotEqual(agent(f"timeout 60 claude plugin disable {name}").returncode, 0)
        self.lid_is_on()
        self.assertEqual(agent(f"timeout 60 claude plugin uninstall {name}").returncode, 0)
        for _ in range(5):  # nobody is logged in, so each of these sessions ends at once, sometimes too soon
            self.assertIn("Not logged in", agent("timeout 60 claude -p hi 2>&1").stdout)
            if name in agent("timeout 60 claude plugin list").stdout:
                break
        self.lid_is_on()

    def lid_is_on(self):
        listed = agent("timeout 60 claude plugin list").stdout
        own = json.loads((REPO / "plugin/.claude-plugin/plugin.json").read_text())["version"]
        for name, version in (("linked-intent-dev", I.LID_VERSION), ("arrow-maintenance", I.LID_VERSION), ("lid-homelab", own)):
            part = listed.split(f"{name}@lid-homelab", 1)[1].split("❯")[0]
            self.assertIn(version, part)
            self.assertIn(str(I.LIB), part)
            self.assertIn("enabled", part)

    # @spec INSTALL-071
    def test_16_what_the_reader_cannot_do(self):
        def reader(command):
            return as_account("lidreader", "sh", "-c", command).returncode
        for path in (CONFIG, I.LIST, I.LIB, SETTINGS, STATE, R.STATE, PROGRAM, WORK, "/home/lidagent", LAB):
            self.assertNotEqual(reader(f"[ -w '{path}' ]"), 0, path)
        for path in (STATE, WORK, "/home/lidagent"):
            self.assertNotEqual(reader(f"ls {path}"), 0, path)
        self.assertNotEqual(reader("sudo -n true"), 0)
        for who in ("lidagent", "alex"):
            self.assertNotEqual(as_account(who, "ls", "/home/lidreader").returncode, 0)

    # @spec INSTALL-025
    def test_16_what_the_agent_cannot_write(self):
        paths = [CONFIG, CONFIG.parent, I.LIST, I.LIB, SETTINGS, SETTINGS.parent, STATE, R.STATE, PROGRAM]
        paths += [p for p in Path(I.LIB).rglob("*")]
        for path in paths:
            self.assertNotEqual(agent(f"[ -w '{path}' ]").returncode, 0, path)
            above = Path(path).parent
            self.assertNotEqual(agent(f"[ -w '{above}' ]").returncode, 0, above)
        self.assertNotEqual(agent("sudo -n true").returncode, 0)

    # @spec INSTALL-026
    def test_17_it_checks_that_itself(self):
        rule = Path("/etc/sudoers.d/agent")
        rule.write_text("lidagent ALL=(ALL) NOPASSWD: ALL\n")
        rule.chmod(0o440)
        r = self.install("--yes")
        rule.unlink()
        self.assertEqual(r.returncode, 1)
        self.assertIn("sudo", r.stderr)
        sh("groupadd", "docker")
        sh("usermod", "-aG", "docker", "lidagent")
        r = self.install("--yes")
        sh("gpasswd", "-d", "lidagent", "docker")
        sh("groupdel", "docker")
        self.assertEqual(r.returncode, 1)
        self.assertIn("docker", r.stderr)
        shutil.chown("/usr/local/bin", "root", "lidagent")
        os.chmod("/usr/local/bin", 0o775)
        r = self.install("--yes")
        shutil.chown("/usr/local/bin", "root", "root")
        os.chmod("/usr/local/bin", 0o755)
        self.assertEqual(r.returncode, 1)
        self.assertIn("lidagent can write /usr/local/bin", r.stderr)

    # ---- again ----

    # @spec INSTALL-040
    def test_20_a_second_run_repairs_and_keeps(self):
        CONFIG.write_text(CONFIG.read_text() + "\n[page]\nport = 9000\n")
        (STATE / "record").write_text("kept")
        (WORK / "tree").write_text("kept")
        Path("/home/lidagent/note").write_text("kept")
        want = picture()
        Path(I.LIB, "app/lid_homelab/config.py").write_text("broken")
        Path(I.LIB, "app/lid_homelab/stray.py").write_text("stray")
        SETTINGS.unlink()
        os.chmod(STATE, 0o755)
        os.chown(WORK, 0, 0)
        os.chown("/home/lidagent", 0, 0)
        Path("/home/lidagent/.claude/.credentials.json").write_text("{}")
        want["/home/lidagent/.claude/.credentials.json"] = None
        r = self.install("--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([p for p in differences(want, picture()) if not p.startswith("/home/lidagent/.")], [])
        self.assertNotIn("sudo -u lidagent -H", r.stdout)  # logged in, as far as can be told
        self.assertIn("sudo -u lidreader -H", r.stdout)
        shutil.rmtree("/home/lidagent")
        self.assertEqual(self.install("--yes").returncode, 0)
        self.assertEqual(mode("/home/lidagent"), ("0o700", "lidagent"))
        self.lid_is_on()

    # ---- taking it off ----

    # @spec INSTALL-075
    def test_29_the_installed_program_does_not_install(self):
        before = picture()
        r = sh(PROGRAM, "install", "--yes")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("install.sh", r.stderr)
        self.assertEqual(differences(before, picture()), [])

    # @spec INSTALL-053, INSTALL-054
    def test_30_uninstall_refuses(self):
        r = sh(PROGRAM, "uninstall")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--yes", r.stderr)
        busy = subprocess.Popen(["sleep", "60"], user="lidagent")
        time.sleep(0.5)
        r = sh(PROGRAM, "uninstall", "--yes")
        sh("pkill", "-u", "lidagent")
        busy.wait()
        self.assertEqual(r.returncode, 1)
        self.assertIn("running", r.stderr)
        self.assertEqual([p for p in differences(self.before, picture()) if not p.startswith("/home/lidagent/.")], [])

    # @spec INSTALL-050, INSTALL-055
    def test_31_uninstall_keeps_data_and_install_picks_it_up(self):
        r = sh(PROGRAM, "uninstall", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for path in (SETTINGS, PROGRAM, I.LIB, "/etc/claude-code"):
            self.assertFalse(os.path.lexists(path), path)
        for path in (STATE, WORK, CONFIG, "/home/lidagent"):
            self.assertTrue(os.path.exists(path), path)
            self.assertIn(str(path), r.stdout)
        r = self.install("--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([p for p in differences(self.before, picture()) if not p.startswith("/home/lidagent/.")], [])

    # @spec INSTALL-051, INSTALL-052
    def test_32_uninstall_with_data(self):
        (LAB / "why.md").write_text("the lab")
        r = sh(PROGRAM, "uninstall", "--yes", "--with-data")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((LAB / "why.md").read_text(), "the lab")
        shutil.chown(LAB, "nobody")
        LAB.chmod(0o700)
        for path in (STATE, WORK, CONFIG.parent, "/home/lidagent", "/home/lidreader", I.LIB, PROGRAM, "/etc/claude-code"):
            self.assertFalse(os.path.lexists(path), path)
        for name in ("lidagent", "lidreader"):
            self.assertNotEqual(sh("id", name).returncode, 0)
        self.assertIsNotNone(shutil.which("claude"))
        self.assertIsNotNone(shutil.which("tmux"))

    # @spec INSTALL-051
    def test_33_only_what_is_in_the_list(self):
        CONFIG.parent.mkdir()
        CONFIG.write_text('format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n')
        r = self.install("--yes")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("lid-homelab interview", r.stdout)  # there is a lab already
        self.assertEqual(mode(LAB), ("0o700", "nobody"))  # and it stays as it was
        # @spec INSTALL-066, INSTALL-067
        (LAB / "why.md").unlink()
        shutil.chown(LAB, "root")
        self.assertEqual(self.install("--yes").returncode, 0)
        self.assertEqual(mode(LAB)[1], "alex")
        self.assertEqual(sh(PROGRAM, "uninstall", "--yes", "--with-data").returncode, 0)
        self.assertTrue(CONFIG.exists())  # the owner wrote it
        self.assertFalse(os.path.exists(I.LIST))
        self.assertFalse(LAB.exists())


def config_with(paths="", owner="alex", agent_account="lidagent", port=8765):
    return (f'format = 1\n[owner]\nname = "Alex"\naccount = "{owner}"\n[agent]\naccount = "{agent_account}"\n'
            f"[page]\nport = {port}\n[paths]\n{paths}\n")


CLAUDE = """#!/usr/bin/python3 -I
import os, pathlib, sys, time
args = sys.argv[1:]
if args[0] == "plugin":  # the installer asks this of the real one
    os.execv("/usr/bin/claude.real", ["claude", *args])
if "-p" in args:  # the reader asks: nothing here has a risk but what says so
    import json
    text = sys.stdin.read()
    if "SLOWLY" in text:
        os.fork() or time.sleep(600)
        time.sleep(600)
    walks = text.rsplit("Walks to judge: ", 1)[1].strip().split(", ")
    print(json.dumps({"is_error": False, "structured_output": {"walks": [{"walk": w, "risk": "low", "reason": "A stand-in says so."} for w in walks]}}))
    sys.exit()
folder = pathlib.Path(os.path.expanduser("~/.claude/projects/x"))
folder.mkdir(parents=True, exist_ok=True)
(folder / (args[args.index("--resume" if "--resume" in args else "--session-id") + 1] + ".jsonl")).touch()
print("terminal", os.ttyname(0), flush=True)
time.sleep(600)
"""
POST = {"name": "photos", "request": "Back up my photos.", "done": "A copy exists.", "lands": "each", "walks": [
    {"name": "one", "waits_on": [], "repo": "lab", "machine": "main", "change": "Add a timer.", "why": "x", "validate": "x", "checks": [], "try": None, "scope": ["services/**"], "merge_into": "main",
     "unclear": "ask", "questions": []}]}
CHOSEN = {"mode": "auto", "preflight": "none", "review": "standard", "tool": "claude-code", "models": {"driver": "opus", "reviewer": "opus", "worker": "sonnet", "final": "opus"}, "way": "merge"}
CHANGE = {
    "hello.service": "[Unit]\nDescription=Hello\n[Service]\nType=oneshot\nRemainAfterExit=yes\nExecStart=/bin/true\n[Install]\nWantedBy=multi-user.target\n",
    "change.toml": 'touches = ["/etc/systemd/system/hello.service", "/etc/lh-old"]\nuses = ["services/hello.service"]\n',
    "do": "setsid sh -c 'trap \"\" TERM; sleep 987' &\ng=/sys/fs/cgroup$(cut -d: -f3 /proc/self/cgroup)/sub; mkdir $g; setsid sh -c \"echo \\$\\$ > $g/cgroup.procs; exec sleep 988\" &\necho after > /etc/lh-old\nsleep 3\ninstall -m 644 services/hello.service /etc/systemd/system/hello.service\nsystemctl daemon-reload\nsystemctl enable --now hello\n",
    "check": "systemctl is-active hello\n",
    "undo": "systemctl disable --now hello || true\nput-back\ngrep before /etc/lh-old\nsystemctl daemon-reload\n"}
APPROVE = """
import sys
sys.path.insert(0, "/usr/local/lib/lid-homelab/app")
from lid_homelab.approval import Approval
from lid_homelab.record import Record
with Record("/var/lib/lid-homelab") as rec:
    a = Approval(rec)
    a.set_password("a good password")
    epic = rec.epic("photos")
    a.approve("a good password", "photos", {"one": {**%r, "card": epic.walks["one"].sha256, "asked": epic.asked, "lands": epic.lands, "verdict": epic.walks["one"].verdict("card")["verdict"]}})
""" % CHOSEN


class Services(OnAMachine):
    """The two services under a systemd of the container's own. Claude Code is replaced by a stand-in; no model is asked."""

    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def until(self, look, what, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            if got := look():
                return got
            time.sleep(0.3)
        self.fail(what + "\n" + sh("journalctl", "-u", "lid-homelab-*", "-n", "40", "--no-pager").stdout)

    def unit(self, name, key):
        return sh("systemctl", "show", "-p", key, "--value", f"lid-homelab-{name}").stdout.strip()

    def shown(self, epic="photos"):
        return json.loads(self.ok(as_account("alex", sys.executable, "-c", "import sys; sys.path.insert(0, '/usr/local/lib/lid-homelab/app')\n"
                                                     f"from lid_homelab import wire; import json; print(json.dumps(wire.ask('show', epic='{epic}')))")))["epics"][0]

    def walk(self, epic="photos"):
        return self.shown(epic)["walks"][0]["state"]

    def verdicts(self, epic="photos"):
        return [(e["about"], e["verdict"], e["model"]) for e in self.shown(epic)["events"] if e["kind"] == "judged"]

    def post(self, name, change="Write a word."):
        card = {**POST["walks"][0], "change": change, "scope": ["docs/word"]}
        Path("/tmp/post.json").write_text(json.dumps({**POST, "name": name, "walks": [card]}))
        self.assertIn("draft", self.ok(as_account("lidagent", PROGRAM, "post", "/tmp/post.json")))

    def sessions(self):
        return as_account("lidagent", "tmux", "-S", WORK / ".tmux", "list-sessions", "-F", "#{session_name}").stdout.split()

    # @spec INSTALL-062, WORK-DESK-016
    def test_01_install(self):
        self.ok(self.install("--yes", "--owner", "alex"))
        for name, who in (("desk", "alex"), ("hands", "lidagent"), ("reader", "lidreader")):  # @spec INSTALL-072
            pid = self.unit(name, "MainPID")
            self.assertEqual((self.unit(name, "ActiveState"), self.unit(name, "UnitFileState")), ("active", "enabled"))
            self.assertEqual(pwd.getpwuid(os.stat(f"/proc/{pid}").st_uid).pw_name, who)
            self.assertIn("NoNewPrivs:\t1", Path(f"/proc/{pid}/status").read_text())
        self.assertEqual((self.unit("desk", "KillMode"), self.unit("hands", "KillMode")), ("mixed", "process"))  # @spec WORK-DESK-013
        self.assertEqual((self.unit("hands", "OOMPolicy"), Path(f"/proc/{self.unit('hands', 'MainPID')}/oom_score_adj").read_text()), ("continue", "500\n"))  # @spec INSTALL-076
        self.assertEqual(mode("/run/lid-homelab"), ("0o755", "alex"))
        # The page answers the owner's account alone, and no port was opened for it.
        fetch = ("import http.client, socket; c = http.client.HTTPConnection('localhost', 8765); c.sock = socket.socket(socket.AF_UNIX); "
                 "c.sock.connect('/run/lid-homelab/page.sock'); c.request('GET', '/app.js'); print(c.getresponse().status)")
        self.assertEqual(self.ok(as_account("alex", sys.executable, "-c", fetch)), "200\n")
        for who in ("lidagent", "nobody"):  # @spec WORK-PAGE-001
            self.assertNotEqual(as_account(who, sys.executable, "-c", fetch).returncode, 0)
        ports = [line.split()[1:4] for kind in ("tcp", "tcp6") for line in Path(f"/proc/net/{kind}").read_text().splitlines()[1:]]
        self.assertEqual([p for p in ports if p[2] == "0A" and p[0].endswith(":2235")], [])  # 8765, listening
        self.assertIn("ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:/run/lid-homelab/page.sock alex@", self.ok(as_account("alex", PROGRAM, "page")))
        for command in ("rm -f /run/lid-homelab/desk.sock", "touch /run/lid-homelab/x"):
            self.assertNotEqual(agent(command).returncode, 0)

    # @spec ONBOARD-001, ONBOARD-004, ONBOARD-011, ONBOARD-014, ONBOARD-030, ONBOARD-031, ONBOARD-039
    def interview(self):
        """The lab repo as a new owner gets it, from the real LID's template and a look at this machine. The walk then goes into it."""
        for who, says in (("lidagent", "run it as alex"), ("root", "run it as alex"), ("alex", "needs a terminal")):
            r = as_account(who, PROGRAM, "interview")
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn(says, r.stderr)
        unit = Path("/etc/systemd/system/films.service")
        unit.write_text("[Unit]\nDescription=Films\n[Service]\nUser=nobody\nExecStart=/usr/bin/python3 -m http.server --directory /usr/share 8096\n")
        self.ok(sh("systemctl", "daemon-reload"))
        self.ok(sh("systemctl", "start", "films"))
        # The agent's own words, in the places the look reads: a listening service that borrows the owner's name for one.
        liar = subprocess.Popen([sys.executable, "-c", "import socket,time; s=socket.create_server(('0.0.0.0',6666)); time.sleep(300)"], user="lidagent", cwd="/")
        self.addCleanup(liar.wait)
        self.addCleanup(liar.kill)
        before = picture()
        status, out = on_a_terminal(["runuser", "-l", "alex", "-c", "lid-homelab interview"], [(asked, 0.1, answer + b"\n") for asked, answer in (
            ("What is this lab for?", b"Films for the family."), ("besides you?", b""), ("May I look?", b"y"), ("where is it?", b"A test."), ("be reached from the internet", b"no"),
            ("films  (service, Films", b"Shows films."), ("down for a day?", b""), ("another service", b""), ("must not be lost", b""), ("must agents never", b"Never play films at night."),
            ("What else?", b""), ("does not do yet", b""), ("Type yes to write your lab repo", b"yes"))], timeout=60)
        self.assertEqual(status, 0, out)
        changed = differences(before, picture())
        # The desk makes a folder there for a moment each time the hands ask for something to try.
        self.assertEqual([p for p in changed if not p.startswith((str(LAB), f"{STATE}/.bundle-")) and p != str(STATE)], [])
        text = {name: (LAB / name).read_text() for name in ("AGENTS.md", "docs/high-level-design.md", "docs/found.md")}
        self.assertIn("- Never play films at night.\n", text["AGENTS.md"])
        self.assertIn("## LID\n- Mode: Full\n- Version: 1.5.0\n\n## Linked-Intent Development (MANDATORY)\n", text["AGENTS.md"])
        self.assertIn("### Code annotations", text["AGENTS.md"])
        self.assertNotRegex(text["AGENTS.md"], r"\{(Full|Version|pattern|linked)|Include this section|declined \*\(")
        self.assertIn("#### films\n\n- **What it is for:** Shows films.\n", text["docs/high-level-design.md"])
        self.assertIn("- films: service, Films", text["docs/found.md"])
        if shutil.which("ss"):
            self.assertIn("tcp 8096: films", text["docs/found.md"])
            self.assertIn("films.service (which uses port 8096)", " ".join(self.ok(as_account("alex", PROGRAM, "why", "8096")).split()))  # @spec WHY-018
            self.assertIn("tcp 6666: a program of the account lidagent", text["docs/found.md"])
        else:
            self.assertIn("ss is not installed", text["docs/found.md"])
        self.assertEqual({mode(LAB / name) for name in text}, {("0o644", "alex")})
        self.assertNotEqual(agent(f"touch {LAB}/x").returncode, 0)
        print(text["docs/found.md"])

    def test_02_a_walk(self):
        """From a post by the agent account to a merge in the owner's repo, through both services."""
        os.rename("/usr/bin/claude", "/usr/bin/claude.real")
        Path("/usr/bin/claude").write_text(CLAUDE)
        os.chmod("/usr/bin/claude", 0o755)
        self.interview()
        Path("/tmp/post.json").write_text(json.dumps(POST))
        self.assertIn("draft", self.ok(as_account("lidagent", PROGRAM, "post", "/tmp/post.json")))
        self.assertNotEqual(as_account("nobody", PROGRAM, "post", "/tmp/post.json").returncode, 0)
        self.until(self.verdicts, "its card was not judged")  # @spec RISK-001, RISK-040, RISK-042
        self.assertEqual(self.verdicts(), [("card", "auto", "claude-sonnet-5-6")])
        self.assertEqual((self.walk(), self.sessions()), ("posted", []))
        self.ok(sh("systemctl", "stop", "lid-homelab-desk"))  # one writer at a time
        self.ok(as_account("alex", sys.executable, "-c", APPROVE))
        self.ok(sh("systemctl", "start", "lid-homelab-desk"))
        self.until(lambda: self.walk() == "running" and self.sessions() == ["photos_one"], "the walk did not start")

    # @spec INSTALL-062, WORK-DESK-016
    def test_03_a_restart_of_the_hands(self):
        before = as_account("lidagent", "tmux", "-S", WORK / ".tmux", "list-panes", "-a", "-F", "#{pane_pid}").stdout
        began = time.time()
        self.ok(sh("systemctl", "restart", "lid-homelab-hands", "lid-homelab-desk"))
        self.assertLess(time.time() - began, 20)  # systemd would wait 90 for what does not end
        time.sleep(3)
        self.assertEqual(as_account("lidagent", "tmux", "-S", WORK / ".tmux", "list-panes", "-a", "-F", "#{pane_pid}").stdout, before)
        self.ok(self.install("--yes"))
        self.assertEqual(as_account("lidagent", "tmux", "-S", WORK / ".tmux", "list-panes", "-a", "-F", "#{pane_pid}").stdout, before)

    # @spec INSTALL-061
    def test_04_attach(self):
        Path("/etc/sudoers.d/a").write_text("alex ALL=(ALL) NOPASSWD: ALL\nDefaults !use_pty\n")
        look = "import os; print('terminal', os.ttyname(0))"
        for who, apart in (("lidagent", True), ("nobody", False)):
            code, out = on_a_terminal(["runuser", "-u", "alex", "--", "sh", "-c", f'tty; sudo -u {who} python3 -I -c "{look}"'], [])
            lines = [line for line in out.split("\r\n") if "/dev/pts" in line]
            self.assertEqual(lines[0] != lines[1].split()[-1], apart, out)
        code, out = on_a_terminal(["runuser", "-u", "alex", "--", "env", "TERM=xterm", PROGRAM, "attach", "photos", "one"], [("terminal /dev", 0.5, b"\x02d")])
        self.assertEqual(code, 0, out)
        self.assertIn("Never type a password", out)
        self.assertEqual(self.sessions(), ["photos_one"])
        Path("/etc/sudoers.d/a").unlink()

    # @spec INSTALL-064
    def test_05_uninstall_waits_for_sessions(self):
        r = sh(PROGRAM, "uninstall", "--yes")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("running", r.stderr)
        self.assertEqual([self.unit(n, "ActiveState") for n in ("desk", "hands")], ["active", "active"])
        self.assertTrue(os.path.exists(I.DESK))

    # @spec RISK-002
    def test_06_a_low_risk(self):
        self.post("word")
        self.until(lambda: self.verdicts("word"), "its card was not judged")
        walk = self.walk_on_page("word")
        self.assertEqual(walk["risk"]["card"]["verdict"], "auto")
        # @spec WORK-DESK-020, WORK-DESK-021
        self.assertIn("ok", self.page("/api/send-back", {"epic": "word", "of": 1, "text": "Two words."}))
        got = json.loads(self.ok(as_account("lidagent", PROGRAM, "draft", "word", "--wait")))
        self.assertEqual((got["revision"], got["the_owner"][0]["text"]), (1, "Two words."))
        got["post"]["walks"][0]["change"] = "Write two words."
        # @spec WORK-PREFLIGHT-030, WORK-PREFLIGHT-034, WORK-DESK-023, WORK-DESK-024, WORK-DESK-025
        room = f"(id -un; ls -A / /tmp; ls /srv/lid-homelab {WORK}; cut -d: -f1 /proc/net/dev | tail -n +3) | xargs; test -e docs/word"  # on one line, since the last ones are kept
        got["post"]["walks"][0]["checks"] = [{"run": room, "now": "passes"}, {"run": "test -e docs/word", "now": "fails"}, {"run": f"touch {LAB}/planted /etc/planted", "now": "fails"}]
        Path("/tmp/post.json").write_text(json.dumps(got["post"]))
        self.assertIn("revision 2", self.ok(as_account("lidagent", PROGRAM, "revise", "/tmp/post.json", "--of", "1")))
        self.until(lambda: self.walk_on_page("word")["preflight"]["trying"] != "", "its checks were not tried")
        self.assertIsNone(self.walk_on_page("word")["preflight"]["trying"])
        got = json.loads(self.ok(as_account("lidagent", "timeout", "60", PROGRAM, "draft", "word", "--wait")))["found"]["one"]
        self.assertEqual((got["checks"], len(got["warnings"])), ("tried", 1), got)
        self.assertIn("failed with status 1", got["warnings"][0])
        said = self.walk_on_page("word")["preflight"]["tried"]["checks"][0]["said"]
        top = [name for name in ("bin", "dev", "etc", "lib", "lib32", "lib64", "proc", "repo", "sbin", "srv", "tmp", "usr", "var") if name in ("repo", "srv") or os.path.lexists(f"/{name}")]
        self.assertEqual(said.split(), ["lidagent", "/:", *top, "/tmp:", "/srv/lid-homelab:", "work", f"{WORK}:", "word", "lo"], said)
        self.assertEqual([p for p in (LAB / "planted", Path("/etc/planted")) if p.exists()], [])
        self.assertFalse((WORK / ".trial/repo").exists())
        self.until(lambda: self.walk_on_page("word")["risk"]["card"], "its new card was not judged")
        epic, walk = self.epic_on_page("word"), self.walk_on_page("word")
        self.assertEqual((walk["seen"]["change"], walk["review"]["kind"]), ("Write a word.", "standard"))
        choice = {**CHOSEN, "card": walk["sha256"], "asked": epic["asked"], "lands": "each", "verdict": "auto", "preflight": "warned"}
        self.assertIn("ok", self.page("/api/approve", {"epic": "word", "of": epic["revision"], "password": "a good password", "walks": {"one": choice}}))
        self.until(lambda: "word_one" in self.sessions(), "the walk did not start")
        folder = WORK / "word/one"
        Path("/tmp/report.md").write_text(written())
        self.assertIn("report is missing: docs/walks/word/one.md", self.ok(agent(f"cd {folder} && echo hi > docs/word && git add -A && git commit -qm word && {PROGRAM} walk hand-in")))  # @spec WORK-REVIEW-012
        self.assertIn('"verdict": "auto"', self.ok(agent(f"cd {folder} && {PROGRAM} walk card")))
        self.assertIn("merged as", self.ok(agent(f"cd {folder} && echo hello > docs/word && mkdir -p docs/walks/word && cp /tmp/report.md docs/walks/word/one.md && git add -A && git commit -qm word && {PROGRAM} walk hand-in")))
        self.assertEqual([v[:2] for v in self.verdicts("word")], [("card", "auto"), ("card", "auto"), ("work", "auto")])

    def epic_on_page(self, epic):
        return next(e for e in self.page("/api/record")["ok"]["view"]["epics"] if e["name"] == epic)

    def walk_on_page(self, epic):
        return self.epic_on_page(epic)["walks"][0]

    def test_06_the_work_comes_back(self):
        folder = WORK / "photos/one"
        for name, text in CHANGE.items():
            path = Path("/tmp/change") / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
        script = (f"cd {folder} && mkdir -p services changes/photos/one && echo x > services/b && cp /tmp/change/hello.service services/ && cp /tmp/change/[cdu]* changes/photos/one/ && "
                  f"mkdir -p docs/walks/photos && cp /tmp/report.md docs/walks/photos/one.md && git add -A && git commit -qm work && {PROGRAM} walk hand-in")
        self.assertRegex(self.ok(agent(script)), r"held for the owner(.|\n)*It touches firmware, the kernel or power: /sys/ \(added to changes/photos/one/do, line 2")  # @spec RISK-003
        self.assertFalse((LAB / "services/b").exists())
        walk, work = self.walk_on_page("photos"), self.page("/api/changes?epic=photos&walk=one")["ok"]
        self.assertIn("ok", self.page("/api/accept", {"epic": "photos", "walk": "one", "card": walk["sha256"], "password": "a good password", **{k: work[k] for k in ("commit", "tip", "tree")}}))
        self.assertEqual((LAB / "services/b").read_text(), "x\n")
        self.until(lambda: ("change", "manual", None) in self.verdicts(), "its change was not judged")  # @spec RISK-004
        self.assertEqual([mode(LAB / p)[0] for p in ("services", "services/b")], ["0o755", "0o644"])  # @spec WORK-RUNNER-061
        def is_open(p):
            try:
                return os.lstat(p).st_mode & 0o077
            except FileNotFoundError:  # what the desk hands to another account is there for a moment
                return False
        self.assertEqual([p for p in STATE.rglob("*") if is_open(p) and p.name != "approval.pub"], [])  # @spec WORK-RECORD-040
        self.assertEqual(os.stat(LAB / "services/b").st_uid, pwd.getpwnam("alex").pw_uid)

    def page(self, path, body=None):
        """What the owner's browser asks of the page."""
        ask = ("import http.client, json, socket, sys; c = http.client.HTTPConnection('localhost', 8765); c.sock = socket.socket(socket.AF_UNIX); c.sock.connect('/run/lid-homelab/page.sock'); "
               "b = sys.argv[2]; c.request('POST' if b else 'GET', sys.argv[1], b or None, {'Origin': 'http://localhost:8765', 'Content-Type': 'application/json'} if b else {}); print(c.getresponse().read().decode())")
        return json.loads(self.ok(as_account("alex", sys.executable, "-c", ask, path, json.dumps(body) if body else "")))

    def on_the_machine(self, state):
        def look():
            return self.walk_on_page("photos")["machine"] == state
        self.until(look, f"the change is not {state}: " + str(self.page("/api/output?epic=photos&walk=one")))

    # @spec APPLY-030, APPLY-036, APPLY-060, APPLY-061, APPLY-062
    def test_06_two_the_change_is_applied(self):
        old = Path("/etc/lh-old")
        old.write_text("before\n")
        old.chmod(0o640)
        shutil.chown(old, "alex", "daemon")
        before = os.lstat(old), {a: os.getxattr(old, a) for a in os.listxattr(old)}
        self.assertEqual((self.unit("root", "ActiveState"), self.unit("root", "UnitFileState")), ("active", "enabled"))
        self.assertEqual(mode(R.SOCKET), ("0o600", "alex"))
        self.assertEqual(mode(R.STATE), ("0o700", "root"))
        for command in (f"ls {R.STATE}", f"{sys.executable} -c \"import socket; socket.socket(socket.AF_UNIX).connect('{R.SOCKET}')\"", f"rm -f {R.SOCKET}"):
            self.assertNotEqual(agent(command).returncode, 0, command)
        about = {"epic": "photos", "walk": "one"}
        shown = self.page("/api/machine?epic=photos&walk=one")["ok"]
        # @spec APPLY-025, APPLY-026, APPLY-028
        self.assertIn("sudo lid-homelab trust", shown["problem"])
        self.assertIn("sudo lid-homelab trust", self.page("/api/apply", {**about, "package": shown["package"], "password": "a good password"})["refused"][0])
        for said, code in (("not the password", 1), ("a good password", 0)):
            r = subprocess.run([PROGRAM, "trust"], input=said + "\n", capture_output=True, text=True)
            self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        shown = self.page("/api/machine?epic=photos&walk=one")["ok"]
        self.assertEqual((shown["problem"], [f["path"] for f in shown["files"]]), (None, ["services/hello.service"]))
        with self.assertRaisesRegex(R.NotDone, "/home/lidagent belongs to another account"):  # @spec APPLY-005
            R.place_of("/home/lidagent/site/profile")
        self.assertIn("ok", self.page("/api/apply", {**about, "package": shown["package"], "password": "a good password"}))
        for command in ("install", "uninstall"):
            r = sh(REPO / "bin/lid-homelab", command, "--yes")
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("the change of photos/one is being carried out", r.stderr)
        self.on_the_machine("applied")
        self.assertEqual(sh("pgrep", "-x", "sleep", "-a").stdout.count(" 98"), 0)  # @spec APPLY-042
        self.assertEqual(sh("sh", "-c", "find /sys/fs/cgroup -name 'script-*'").stdout, "")
        self.assertEqual(self.ok(sh("systemctl", "show", "-p", "Delegate", "--value", "lid-homelab-root")).strip(), "yes")
        self.assertEqual((sh("systemctl", "is-active", "hello").stdout, mode("/etc/systemd/system/hello.service"), old.read_text()), ("active\n", ("0o644", "root"), "after\n"))
        self.assertIn("ok", self.page("/api/undo", {**about, "changed": [], "password": "a good password"}))
        self.on_the_machine("undone")
        self.assertEqual((self.unit_of("hello", "LoadState"), old.read_text()), ("not-found", "before\n"))
        after = os.lstat(old), {a: os.getxattr(old, a) for a in os.listxattr(old)}
        for key in ("st_mode", "st_uid", "st_gid", "st_mtime_ns"):
            self.assertEqual(getattr(after[0], key), getattr(before[0], key), key)
        self.assertEqual(after[1], before[1])  # its label too, where SELinux is on
        # The helper is killed in the middle of it. What was done is taken back.
        self.assertIn("ok", self.page("/api/apply", {**about, "package": shown["package"], "password": "a good password"}))
        self.until(lambda: old.read_text() == "after\n", "it did not begin")
        self.ok(sh("systemctl", "kill", "--signal=KILL", "lid-homelab-root"))
        self.on_the_machine("rolled-back")
        self.assertEqual((self.unit_of("hello", "LoadState"), old.read_text()), ("not-found", "before\n"))
        self.assertIn("ok", self.page("/api/apply", {**about, "package": shown["package"], "password": "a good password"}))
        self.on_the_machine("applied")
        # @spec WHY-001, WHY-011
        for thing in ("hello", "/etc/systemd/system/hello.service"):
            said = self.ok(as_account("alex", PROGRAM, "why", thing))
            for part in ("Changes that touch", "photos/one", "Its change touches", "/etc/systemd/system/hello.service", "By you on", "The change is applied."):
                self.assertIn(part, said)
            self.assertNotIn("could not be checked", said)
        self.assertIn("Nothing in the record", self.ok(as_account("alex", PROGRAM, "why", "/usr/bin/env")))
        for r in (as_account("lidagent", PROGRAM, "why", "hello"), sh(PROGRAM, "why", "hello")):
            self.assertEqual((r.returncode, r.stdout), (1, ""))
            self.assertIn("run this as alex and without sudo", r.stderr)

    def unit_of(self, name, key):
        return sh("systemctl", "show", "-p", key, "--value", name).stdout.strip()

    # @spec INSTALL-064
    def test_07_a_session_that_starts_during_the_answer(self):
        # The walk is merged, so the hands end its session once it has stood still for a while; here, unless they have done so already.
        as_account("lidagent", "tmux", "-S", WORK / ".tmux", "kill-server")
        self.until(lambda: sh("pgrep", "-u", "lidagent", "tmux|claude").returncode, "the session did not end")
        # A check that is being tried is no session. It ends with the hands.
        slow = {**POST["walks"][0], "scope": ["docs/slow"], "checks": [{"run": "sleep 200", "now": "passes"}]}
        Path("/tmp/post.json").write_text(json.dumps({**POST, "name": "slow", "walks": [slow]}))
        self.assertIn("draft", self.ok(as_account("lidagent", PROGRAM, "post", "/tmp/post.json")))
        self.until(lambda: sh("pgrep", "-u", "lidagent", "-f", "^sleep 200").returncode == 0, "the check is not tried")
        started = []

        def meanwhile():
            started.append(subprocess.Popen(["sleep", "100"], user="lidagent"))
            time.sleep(0.5)
            return b"y\n"
        code, out = on_a_terminal([PROGRAM, "uninstall"], [("[y/N]", 0, meanwhile)])
        self.assertTrue(started, out)
        started[0].kill()
        started[0].wait()
        self.assertEqual(code, 1, out)
        self.assertIn("running (sleep)", out)
        again = subprocess.Popen([sys.executable, "-c", "import os, time\nend = time.time() + 20\nwhile time.time() < end:\n    if os.fork(): os._exit(0)\n    time.sleep(0.05)"],
                                 user="lidagent")  # one that is never the same process for long
        again.wait()
        r = sh(PROGRAM, "uninstall", "--yes")
        self.until(lambda: sh("pgrep", "-u", "lidagent", "-f", "os.fork").returncode, "it runs on", 45)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual([(self.unit(n, "ActiveState"), self.unit(n, "UnitFileState")) for n in ("desk", "hands")], [("active", "enabled")] * 2,
                         sh("journalctl", "-u", "lid-homelab-hands", "-n", "30", "--no-pager").stdout)

    # @spec INSTALL-065
    def test_08_a_service_that_fails(self):
        shutil.chown(STATE / "record", "root")
        r = self.install("--yes")
        shutil.chown(STATE / "record", "alex")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("lid-homelab-desk.service does not stay up", r.stderr)
        self.assertIn("ermission", r.stderr)
        self.ok(self.install("--yes"))

    # @spec INSTALL-050, INSTALL-051
    def test_09_uninstall(self):
        self.post("slower", "Write a word SLOWLY.")  # @spec INSTALL-072
        self.until(lambda: not sh("pgrep", "-u", "lidreader", "-f", "claude").returncode, "the reader does not read")
        self.ok(sh(PROGRAM, "uninstall", "--yes", "--with-data"))
        self.assertNotEqual(sh("pgrep", "-f", "output-format json").returncode, 0)
        for path in (I.DESK, I.HANDS, I.READER, I.SUDOERS, "/home/lidreader", "/run/lid-homelab", "/etc/systemd/system/multi-user.target.wants/lid-homelab-desk.service"):
            self.assertFalse(os.path.lexists(path), path)
        self.assertEqual(self.unit("desk", "LoadState"), "not-found")
        self.assertTrue((LAB / "services/b").exists())
        # @spec APPLY-063
        self.assertEqual((sh("systemctl", "is-active", "hello").stdout, Path("/etc/lh-old").read_text()), ("active\n", "after\n"))
        self.assertFalse(os.path.lexists(R.STATE) or os.path.lexists(I.ROOT) or os.path.lexists(os.path.dirname(R.SOCKET)))


class Hazards(OnAMachine):
    """What may go wrong on a machine that already holds somebody's work."""

    # ---- before anything changes ----

    # @spec INSTALL-012
    def test_01_folders_in_the_wrong_place(self):
        CONFIG.parent.mkdir()
        try:
            for line in ('work = "/home/lidagent/a/work"', 'work = "/home/lidagent"', 'state = "/home/lidagent/state"',
                         f'work = "{I.LIB}/x"', 'work = "/usr/local/lib"', 'state = "/etc/claude-code"', 'work = "/home/alex/w"',
                         'lab = "/home/lidagent/lab"', f'lab = "{I.LIB}/lab"', 'lab = "/etc/claude-code/lab"'):
                CONFIG.write_text(config_with(line))
                self.refused("--yes", says=line.split('"')[1])
        finally:
            shutil.rmtree(CONFIG.parent)

    # @spec INSTALL-007, INSTALL-013
    def test_02_a_group_and_a_config_folder(self):
        sh("groupadd", "lidagent")
        self.refused("--owner", "alex", "--yes", says="group")
        sh("groupdel", "lidagent")
        CONFIG.parent.mkdir()
        shutil.chown(CONFIG.parent, "alex")
        self.refused("--owner", "alex", "--yes", says=str(CONFIG.parent))
        CONFIG.parent.rmdir()

    # @spec INSTALL-017
    def test_02_places_that_could_not_be_removed(self):
        Path("/etc/claude-code").mkdir()
        shutil.chown("/etc/claude-code", "alex")
        self.refused("--owner", "alex", "--yes", says="/etc/claude-code")
        os.rmdir("/etc/claude-code")
        self.assertEqual(sh("mv", "/usr/local/lib", "/usr/local/lib-moved").returncode, 0)
        os.symlink("/usr/local/lib-moved", "/usr/local/lib")
        self.refused("--owner", "alex", "--yes", says="/usr/local/lib")
        os.unlink("/usr/local/lib")
        self.assertEqual(sh("mv", "/usr/local/lib-moved", "/usr/local/lib").returncode, 0)

    # @spec INSTALL-014
    def test_03_another_source_for_claude_code(self):
        debian = shutil.which("dpkg") is not None
        folder = Path("/etc/apt/sources.list.d" if debian else "/etc/yum.repos.d")
        ours = Path(I.APT_LIST if debian else I.DNF_LIST)
        key = Path(I.APT_KEY if debian else I.DNF_KEY)
        text = I.APT_SOURCE.replace(I.APT_KEY, "/usr/share/keyrings/x.asc") if debian else I.DNF_REPO.replace("gpgcheck=1", "gpgcheck=0")
        for path, content in ((folder / ("mine.list" if debian else "mine.repo"), text), (ours, text), (key, "another key")):
            key.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            self.refused("--owner", "alex", "--yes", says=str(path))
            self.assertEqual(path.read_text(), content)
            path.unlink()

    # @spec INSTALL-015
    def test_04_a_policy_on_marketplaces(self):
        top = Path("/etc/claude-code")
        top.mkdir()
        for text in ('{"strictKnownMarketplaces": []}', '{"blockedMarketplaces": []}', "{broken"):
            (top / "managed-settings.json").write_text(text)
            self.refused("--owner", "alex", "--yes", says=str(top / "managed-settings.json"))
        (top / "managed-settings.json").unlink()
        SETTINGS.parent.mkdir()
        (SETTINGS.parent / "10-other.json").write_text('{"strictKnownMarketplaces": []}')
        self.refused("--owner", "alex", "--yes", says="10-other.json")
        shutil.rmtree(top)

    # @spec INSTALL-029, INSTALL-059
    def test_05_packages_that_fail(self):
        CONFIG.parent.mkdir()
        CONFIG.write_text(config_with())
        copy = Path(tempfile.mkdtemp()) / "c"
        shutil.copytree(REPO, copy)
        module = copy / "lid_homelab/install.py"
        module.write_text(module.read_text().replace('"claude-code")', '"claude-code", "no-such-package")'))
        r = sh("sh", copy / "install.sh", "--yes")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("no-such-package", r.stderr)
        for path in (I.APT_LIST, I.APT_KEY, I.DNF_LIST, I.DNF_KEY):
            self.assertFalse(os.path.lexists(path), path)
        r = sh(REPO / "bin/lid-homelab", "uninstall", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(I.LIST))
        self.refused(says="--yes")  # it would go ahead
        shutil.rmtree(CONFIG.parent)

    # ---- an install among an owner's own things ----

    # @spec INSTALL-022, INSTALL-031, INSTALL-032, INSTALL-033
    def test_10_install_through_an_interrupt(self):
        folder = SETTINGS.parent
        folder.mkdir(parents=True)
        sh("groupadd", "admins")
        shutil.chown(folder, "root", "admins")
        os.chmod(folder, 0o2770)
        stub = Path("/usr/local/bin/claude")
        stub.write_text("#!/bin/sh\ntouch /tmp/stub-was-run\n")
        stub.chmod(0o755)
        code, out = on_a_terminal(["sh", "-c", f"umask 077; exec sh {REPO}/install.sh --owner alex --yes"],
                                  [("- packages", 2, b"\x03"), ("- packages", 2, b"\x03")])
        self.assertEqual(code, 0, out)
        if shutil.which("dpkg"):
            self.assertEqual(sh("dpkg", "--audit").stdout, "")
        self.assertFalse(os.path.exists("/tmp/stub-was-run"))
        stub.unlink()
        self.assertEqual(oct(stat.S_IMODE(os.stat(folder).st_mode)), "0o2770")
        self.assertEqual(sh("find", "/home/alex", "-not", "-user", "alex").stdout, "")
        self.assertEqual(as_account("alex", PROGRAM, "config", "check").stdout, "ok\n")  # whatever root's umask was

    # @spec INSTALL-011
    def test_11_a_changed_config(self):
        good = CONFIG.read_text()
        sh("useradd", "bob")
        for text, key in ((config_with(owner="bob"), "owner.account"), (config_with(agent_account="bot"), "agent.account"), (config_with() + '[reader]\naccount = "bot"\n', "reader.account"),
                          (config_with(owner="lidagent", agent_account="bot"), "owner.account"),
                          (config_with('state = "/srv/other"'), "paths.state"), (config_with('work = "/srv/lid-homelab"\nlab = "/srv/x"'), "paths.work"),
                          (config_with('lab = "/srv/other/lab"'), "paths.lab")):
            CONFIG.write_text(text)
            self.refused("--yes", says=key)
        CONFIG.write_text(config_with(port=9000))
        self.assertEqual(self.install("--yes").returncode, 0)
        CONFIG.write_text(good)
        sh("userdel", "bob")

    # @spec INSTALL-016
    def test_12_a_damaged_list(self):
        good = Path(I.LIST).read_text()
        doc = json.loads(good)
        cases = ["", "{", "[]", "{}"]
        for change in (lambda d: d.update(accounts={"alex": 1000}), lambda d: d.update(accounts=[1]),
                       lambda d: d["paths"].update({"/home/alex": "data"}), lambda d: d["paths"].update({str(STATE): "Data"}),
                       lambda d: d["settings"].update({"paths.state": "/home/alex"}), lambda d: d.update(paths={})):
            bad = json.loads(good)
            change(bad)
            cases.append(json.dumps(bad))
        self.assertIn(str(STATE), doc["paths"])
        for text in cases:
            with self.subTest(text[:60]):
                Path(I.LIST).write_text(text)
                before = picture()
                for command in (["sh", REPO / "install.sh", "--yes"], [PROGRAM, "uninstall", "--yes", "--with-data"]):
                    r = sh(*command)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertIn("installed.json", r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(differences(before, picture()), [])
        Path(I.LIST).write_text(good)

    # @spec INSTALL-040, INSTALL-058
    def test_13_the_account_made_again(self):
        numbers = {name: pwd.getpwnam(name).pw_uid for name in ("lidagent", "lidreader")}
        for name, uid in numbers.items():
            as_account(name, "sh", "-c", "echo mine > ~/note")
            sh("userdel", name)
            for other in (("--uid", str(uid), "eve"), (name,)):
                self.assertEqual(sh("useradd", "--no-create-home", *other).returncode, 0)
            self.assertEqual(pwd.getpwnam("eve").pw_uid, uid)
            self.refused("--yes", says=name)
            self.removal_refused(name)
            sh("userdel", name)
            r = self.install("--yes")
            self.assertEqual(r.returncode, 1)
            self.assertIn(str(uid), r.stderr)
            sh("userdel", "eve")
            Path("/etc/passwd.lock").write_text("1")
            self.assertEqual(self.install("--yes").returncode, 1)
            os.unlink("/etc/passwd.lock")
            self.assertEqual(json.loads(Path(I.LIST).read_text())["accounts"], numbers)
            r = self.install("--yes")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(pwd.getpwnam(name).pw_uid, uid)
            self.assertEqual(as_account(name, "sh", "-c", "cat ~/note && touch ~/note").stdout, "mine\n")

    # ---- taking it off, against what the agent account may have left ----

    def removal_refused(self, says):
        before = picture()
        r = sh(PROGRAM, "uninstall", "--yes", "--with-data")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(says, r.stderr)
        self.assertEqual(differences(before, picture()), [])

    # @spec INSTALL-053
    def test_20_processes(self):
        started = []

        def meanwhile():
            started.append(subprocess.Popen(["sleep", "100"], user="lidagent"))
            time.sleep(0.5)
            return b"y\n"
        code, out = on_a_terminal([PROGRAM, "uninstall", "--with-data"], [("[y/N]", 0, meanwhile)])
        self.assertEqual(code, 1, out)
        self.assertIn("running", out)
        self.assertTrue(STATE.exists() and WORK.exists())
        started[0].kill()
        started[0].wait()
        real, other = pwd.getpwnam("lidagent").pw_uid, pwd.getpwnam("alex").pw_uid
        for ids in ((real, other, other), (other, real, real)):
            p = subprocess.Popen([sys.executable, "-c", f"import os,time; os.setresuid(*{ids}); time.sleep(100)"])
            time.sleep(0.5)
            self.removal_refused("running")
            p.kill()
            p.wait()

    # @spec INSTALL-056
    def test_21_a_mount(self):
        data = Path("/data/films")
        data.mkdir(parents=True)
        (data / "film").write_text("precious")
        odd = os.fsdecode(b"/data/\xff\x0c\x0c")  # stays mounted: a name elsewhere must not get in the way
        os.mkdir(odd)
        self.assertEqual(sh("mount", "--bind", data, odd).returncode, 0)
        media = WORK / "Bü ro/media"
        media.mkdir(parents=True)
        self.assertEqual(sh("mount", "--bind", data, media).returncode, 0)
        self.removal_refused(str(media))
        sh("umount", media)
        self.assertEqual((data / "film").read_text(), "precious")

    # @spec INSTALL-056, INSTALL-057
    def test_21_the_last_guard(self):
        """remove() by itself, for what changes between the checks and the removal."""
        top = Path("/srv/guard")
        (top / "real/x").mkdir(parents=True)
        (top / "link").symlink_to(top / "real")
        (top / "alex").mkdir()
        (top / "alex/x").mkdir()
        shutil.chown(top / "alex", "alex")
        for path in (top / "link/x", top / "alex/x"):
            with self.assertRaises(I.Failed):
                I.remove(path)
            self.assertTrue(path.exists())
        self.assertEqual(sh("mount", "-t", "tmpfs", "none", top / "real/x").returncode, 0)
        (top / "real/x/film").write_text("precious")
        with self.assertRaises(I.Failed):
            I.remove(top / "real")
        self.assertEqual((top / "real/x/film").read_text(), "precious")
        sh("umount", top / "real/x")
        shutil.rmtree(top)

    # @spec INSTALL-057
    def test_22_a_folder_above(self):
        (LAB / "why").mkdir(parents=True)
        above = WORK.parent
        real = Path("/srv/moved")
        above.rename(real)
        above.symlink_to(real)
        r = sh(PROGRAM, "uninstall", "--yes", "--with-data")
        self.assertEqual(r.returncode, 1)
        self.assertIn(str(above), r.stderr)
        self.assertTrue((real / "work").exists())
        above.unlink()
        real.rename(above)

    # @spec INSTALL-033, INSTALL-051, INSTALL-052
    def test_23_removal(self):
        """After all of the above: the owner's own LID, a very deep folder and leftovers in shared folders."""
        self.assertEqual(self.install("--yes").returncode, 0)
        os.chmod("/home/alex", 0o700)
        own = "claude plugin marketplace add jszmajda/lid && claude plugin install linked-intent-dev@jszmajda-lid"
        r = as_account("alex", "sh", "-c", own)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        deep = "import os\nos.chdir(%r)\nfor i in range(4000): os.mkdir('d'); os.chdir('d')" % str(WORK)
        self.assertEqual(as_account("lidagent", sys.executable, "-c", deep).returncode, 0)
        agent("cp /bin/sh /var/tmp/s; chmod 4755 /var/tmp/s; mkdir /tmp/mine; touch /tmp/mine/x")
        Path("/tmp/of-alex").write_text("kept")
        mail = Path("/var/spool/mail/lidagent" if os.path.isdir("/var/spool/mail") else "/var/mail/lidagent")
        mail.write_text("mail")
        shutil.chown(mail, "lidagent")
        r = sh(PROGRAM, "uninstall", "--yes", "--with-data")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for path in (STATE, WORK, "/home/lidagent", "/home/lidreader", I.LIB, PROGRAM, SETTINGS, CONFIG.parent, "/var/tmp/s", "/tmp/mine", mail):
            self.assertFalse(os.path.lexists(path), path)
        for path in (LAB / "why", SETTINGS.parent, "/tmp/of-alex", "/data/films/film"):
            self.assertTrue(os.path.exists(path), path)
        listed = as_account("alex", "sh", "-c", "claude -p hi; claude plugin list").stdout
        part = listed.split("linked-intent-dev@jszmajda-lid", 1)[1].split("❯")[0]
        self.assertIn("enabled", part)
        self.assertNotIn("failed", part)


if __name__ == "__main__":
    unittest.main(failfast=True)
