"""What the installer does to a machine. Run by start.sh as root in a throwaway container; never run it elsewhere.

The tests are steps of one story and run in the order of their names."""
import json
import os
import pwd
import re
import shutil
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


class Story(unittest.TestCase):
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
        finally:
            shutil.rmtree(CONFIG.parent)
            shutil.rmtree("/data")

    # @spec INSTALL-009
    def test_07_asks(self):
        self.refused("--owner", "alex", says="--yes")
        script = f"import pty,os,sys\npid,fd=pty.fork()\nif pid==0: os.execvp('sh',['sh','{REPO}/install.sh','--owner','alex'])\n" \
                 "out=b''\nwhile b'[y/N]' not in out: out+=os.read(fd,4096)\nos.write(fd,b'no\\n')\n" \
                 "try:\n  while True: os.read(fd,4096)\nexcept OSError: pass\nsys.exit(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))"
        r = sh(sys.executable, "-c", script, timeout=60)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(differences(self.before, picture()), [])

    # ---- an interrupted first run ----

    # @spec INSTALL-022
    def test_09_packages(self):
        """The packages step by itself, so that later tests see only what the installer makes."""
        family = I.system_family(Path("/etc/os-release").read_text(), os.uname().machine)
        I.install_packages(family)
        after = picture()
        I.install_packages(family)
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
        self.assertEqual(listed["accounts"], ["lidagent"])

    # ---- the install ----

    # @spec INSTALL-004, INSTALL-010, INSTALL-028, INSTALL-040
    def test_11_install(self):
        os.chmod("/home/alex", 0o755)
        r = self.install("--yes")  # the earlier run wrote the config
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout + r.stderr, r"(?i)other accounts can enter /home/alex")
        self.assertRegex(r.stdout, r"(?i)log.*in")
        self.assertIn('name = "Alex Doe"', CONFIG.read_text())
        self.assertEqual(sh(PROGRAM, "config", "check").stdout, "ok\n")
        os.chmod("/home/alex", 0o700)

    # @spec INSTALL-020
    def test_12_the_account(self):
        who = pwd.getpwnam("lidagent")
        self.assertEqual(mode(who.pw_dir), ("0o700", "lidagent"))
        self.assertEqual(sh("id", "-Gn", "lidagent").stdout.split(), ["lidagent"])
        password = [x for x in Path("/etc/shadow").read_text().splitlines() if x.startswith("lidagent:")][0].split(":")[1]
        self.assertTrue(password.startswith(("!", "*")), password)

    # @spec INSTALL-021
    def test_13_the_folders(self):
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

    # @spec INSTALL-024, INSTALL-030
    def test_15_lid(self):
        self.lid_is_on()
        name = "linked-intent-dev@jszmajda-lid"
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
        for name in ("linked-intent-dev", "arrow-maintenance"):
            part = listed.split(f"{name}@jszmajda-lid", 1)[1].split("❯")[0]
            self.assertIn(I.LID_VERSION, part)
            self.assertIn(str(I.LIB), part)
            self.assertIn("enabled", part)

    # @spec INSTALL-025
    def test_16_what_the_agent_cannot_write(self):
        paths = [CONFIG, CONFIG.parent, I.LIST, I.LIB, SETTINGS, SETTINGS.parent, STATE, PROGRAM]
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
        r = self.install("--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([p for p in differences(want, picture()) if not p.startswith("/home/lidagent/.")], [])

    # ---- taking it off ----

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
        LAB.mkdir()
        (LAB / "why.md").write_text("the lab")
        shutil.chown(LAB, "alex")
        r = sh(PROGRAM, "uninstall", "--yes", "--with-data")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((LAB / "why.md").read_text(), "the lab")
        for path in (STATE, WORK, CONFIG.parent, "/home/lidagent", I.LIB, PROGRAM, "/etc/claude-code"):
            self.assertFalse(os.path.lexists(path), path)
        self.assertNotEqual(sh("id", "lidagent").returncode, 0)
        self.assertIsNotNone(shutil.which("claude"))
        self.assertIsNotNone(shutil.which("tmux"))

    # @spec INSTALL-051
    def test_33_only_what_is_in_the_list(self):
        CONFIG.parent.mkdir()
        CONFIG.write_text('format = 1\n[owner]\nname = "Alex"\naccount = "alex"\n')
        self.assertEqual(self.install("--yes").returncode, 0)
        self.assertEqual(sh(PROGRAM, "uninstall", "--yes", "--with-data").returncode, 0)
        self.assertTrue(CONFIG.exists())  # the owner wrote it
        self.assertFalse(os.path.exists(I.LIST))
        self.assertEqual((LAB / "why.md").read_text(), "the lab")


if __name__ == "__main__":
    unittest.main(failfast=True)
