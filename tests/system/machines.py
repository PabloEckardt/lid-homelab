"""Two containers as a main machine and another one that runs sessions for it, connected through the real sshd, ssh and services.

  tests/system/machines.py <image> [-v]

Started by `run`, on the machine that has podman. The tests are steps of one story and run in the order of their names. No model is called."""
import json
import re
import subprocess
import sys
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.test_report import written  # noqa: E402

IMAGE = next((a for a in sys.argv[1:] if ":" in a), "docker.io/library/debian:13")
BOOT = """(apt-get -qq update && apt-get -qq install -y systemd systemd-sysv {deb} || dnf -qy install systemd {rpm}) >/tmp/boot.log 2>&1
exec /sbin/init"""
CONFIG, KEYS, CONF = "/etc/lid-homelab/config.toml", "/etc/lid-homelab/machines.keys", "/etc/ssh/sshd_config.d/00-lid-homelab.conf"
WORK = "/srv/lid-homelab/work"
CLAUDE = """#!/usr/bin/python3 -I
import json, os, pathlib, sys, time
args = sys.argv[1:]
if args[0] == "plugin":  # the installer asks this of the real one
    os.execv("/usr/bin/claude.real", ["claude", *args])
if "-p" in args:
    walks = sys.stdin.read().rsplit("Walks to judge: ", 1)[1].strip().split(", ")
    print(json.dumps({"is_error": False, "structured_output": {"walks": [{"walk": w, "risk": "low", "reason": "A stand-in says so."} for w in walks]}}))
    sys.exit()
folder = pathlib.Path(os.path.expanduser("~/.claude/projects/x"))
folder.mkdir(parents=True, exist_ok=True)
(folder / (args[args.index("--resume" if "--resume" in args else "--session-id") + 1] + ".jsonl")).touch()
time.sleep(3600)
"""
CARD = {"name": "one", "waits_on": [], "repo": "lab", "machine": "workshop", "change": "Write a word.", "why": "x", "validate": "x", "checks": [{"run": "test -e docs/word", "now": "fails"}], "try": None,
        "scope": ["docs/word"], "merge_into": "main", "unclear": "ask", "questions": []}
APPROVE = """
import sys
sys.path.insert(0, "/usr/local/lib/lid-homelab/app")
from lid_homelab.approval import Approval
from lid_homelab.record import Record
with Record("/var/lib/lid-homelab", machines=("main", "workshop")) as rec:
    a, epic = Approval(rec), rec.epic("photos")
    if not a.has_key():
        a.set_password("a good password")
    a.approve("a good password", "photos", {"one": {"mode": "auto", "preflight": "none", "review": "standard", "tool": "claude-code", "way": "merge",
        "models": {"driver": "opus", "reviewer": "opus", "worker": "sonnet", "final": "opus"},
        "card": epic.walks["one"].sha256, "asked": epic.asked, "lands": epic.lands, "verdict": epic.walks["one"].verdict("card")["verdict"]}})
"""
SHOW = "import sys; sys.path.insert(0, '/usr/local/lib/lid-homelab/app')\nfrom lid_homelab import wire; import json; print(json.dumps(wire.ask('show', epic='photos')))"


ASK = """
import json, socket, subprocess, sys, time
line, given, knock = json.load(sys.stdin)
p = subprocess.Popen(line, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
if knock:
    said = "nobody listens"
    for _ in range(100):
        try:
            s = socket.create_connection(("127.0.0.1", 9999))
        except OSError:
            time.sleep(0.2)
            continue
        s.settimeout(10)
        try:
            said = f"it says {s.recv(99)}"
        except OSError as e:
            said = type(e).__name__
        break
    p.terminate()
    print(said)
else:
    p.stdin.write(given.encode())
    p.stdin.flush()
print(p.stdout.read().decode(errors="replace"), end="")
sys.exit(p.wait() and 1)
"""


def podman(*args, **more):
    return subprocess.run(["podman", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", **{"timeout": 600, **more})


class Machine:
    def __init__(self, name, network, deb="", rpm=""):
        self.name = f"lh-{name}-{uuid.uuid4().hex[:8]}"
        got = podman("run", "-d", "--rm", "--name", self.name, "--network", network, "--systemd=always", "--cap-add", "SYS_PTRACE", "--security-opt", "unmask=ALL", "--security-opt", "label=type:container_engine_t",
                     "-v", f"{ROOT}:/src:ro,z", IMAGE, "sh", "-c", BOOT.format(deb=deb, rpm=rpm))
        if got.returncode:
            raise RuntimeError(got.stdout)

    def run(self, command, who=None, **more):
        """How a shell command ended, as root or as an account."""
        if who:
            return podman("exec", "-i", self.name, "runuser", "-u", who, "--", "env", f"HOME=/home/{who}", f"USER={who}", "sh", "-c", f"cd ~; {command}", **more)
        return podman("exec", "-i", self.name, "sh", "-c", command, **more)

    def ready(self):
        self.run("for i in $(seq 240); do [ -d /run/systemd/system ] && systemctl is-system-running --wait; [ -d /run/systemd/system ] && exit; sleep 1; done")
        self.address = podman("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", self.name).stdout.strip()
        got = self.run("command -v python3 >/dev/null || (apt-get -qq install -y python3 || dnf -qy install python3) >/dev/null; "
                       "useradd --create-home --comment 'Alex Doe,,,' alex && mkdir /home/alex/lid-homelab && cp -r /src/. /home/alex/lid-homelab/ && chown -R alex: /home/alex/lid-homelab")
        if got.returncode:
            raise RuntimeError(got.stdout)

    def write(self, path, text, mode="644", who=None):
        got = self.run(f"cat > {path} && chmod {mode} {path}", who, input=text)
        if got.returncode:
            raise RuntimeError(got.stdout)

    def stand_in(self):
        self.run("mv /usr/bin/claude /usr/bin/claude.real")
        self.write("/usr/bin/claude", CLAUDE, "755")


class Story(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.network = f"lh-{uuid.uuid4().hex[:8]}"
        if (got := podman("network", "create", cls.network)).returncode:
            raise RuntimeError(got.stdout)
        cls.addClassCleanup(podman, "network", "rm", "-f", cls.network)
        cls.main = Machine("main", cls.network, "openssh-server", "openssh-server")
        cls.addClassCleanup(podman, "rm", "-f", "-t", "2", cls.main.name)
        cls.far = Machine("workshop", cls.network)
        cls.addClassCleanup(podman, "rm", "-f", "-t", "2", cls.far.name)
        for box in (cls.main, cls.far):
            box.ready()

    def ok(self, got):
        self.assertEqual(got.returncode, 0, got.stdout)
        return got.stdout

    def no(self, got, says):
        self.assertNotEqual(got.returncode, 0, got.stdout)
        self.assertIn(says, got.stdout)
        self.assertNotIn("Traceback", got.stdout)

    def until(self, look, what, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            if got := look():
                return got
            time.sleep(0.5)
        self.fail(f"{what}\n" + "\n".join(box.run("journalctl -u 'lid-homelab-*' -u ssh -u sshd -n 30 --no-pager").stdout for box in (self.main, self.far)))

    def heard(self, seconds=5):
        """Whether the other machine was heard from within these seconds."""
        found = re.search(r"^workshop +heard from (\d+) second", self.main.run("lid-homelab machine list", "alex").stdout, re.M)
        return found and int(found[1]) <= seconds

    def shown(self):
        return json.loads(self.ok(self.main.run(f'python3 -c "{SHOW}"', "alex")))["epics"][0]

    def walk(self):
        return self.shown()["walks"][0]

    def connections(self):
        """What serves connections of the agent account on the main machine."""
        return self.main.run("pgrep -a -u lidagent sshd").stdout.split("\n")[:-1]

    def ssh(self, *more, command="door", given="", knock=False):
        """What a connection says that a session on the other machine makes by itself, with the key of its account. Its input stays open until it ends.
        knock: use a port that it forwards, 9999, and end it."""
        shown = self.far.run(f"sed -n 's/^host_key = //p' {CONFIG}").stdout.strip().strip('"')
        line = ["ssh", "-F", "none", "-T", "-i", "/home/lidagent/.ssh/lid-homelab", "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", f"KnownHostsCommand=/usr/bin/echo main {shown}",
                "-o", "HostKeyAlias=main", "-o", "UserKnownHostsFile=/dev/null", "-o", "ConnectTimeout=10", *more, "-l", "lidagent", self.main.address, *command.split()]
        self.far.write("/tmp/ask.py", ASK)
        return self.far.run("python3 -I /tmp/ask.py", "lidagent", input=json.dumps([line, given, knock]), timeout=90).stdout

    def files(self):
        return self.main.run(f"for f in {CONFIG} {KEYS} {CONF}; do echo \"== $f\"; cat $f 2>/dev/null; done; stat -c '%A %U %G %s' {CONFIG}; ls /etc/ssh/sshd_config.d").stdout

    # @spec MACHINES-001, MACHINES-002, MACHINES-021
    def test_01_the_main_machine(self):
        self.main.write("/etc/ssh/sshd_config.d/70-mine.conf", "AcceptEnv *\n")  # an owner's own, for everybody
        self.ok(self.main.run("systemctl enable --now ssh || systemctl enable --now sshd"))
        self.ok(self.main.run("cd /home/alex/lid-homelab && sh install.sh --yes --owner alex"))
        self.main.stand_in()
        self.no(self.main.run("lid-homelab machine invite workshop", "alex"), "--address")
        self.ok(self.main.run("cd /srv/lid-homelab/lab && git init -q -b main && echo x > README.md && git add -A && git -c user.name=Alex -c user.email=alex@localhost commit -q -m start", "alex"))
        self.assertEqual(self.main.run(f"ls {KEYS} {CONF} 2>/dev/null").stdout, "")
        self.no(self.main.run("lid-homelab machine add workshop 'ssh-ed25519 x'"), "not the key")
        self.no(self.main.run("lid-homelab machine add workshop x", "alex"), "not the key")

    # @spec INSTALL-080, INSTALL-081, INSTALL-082, INSTALL-083, INSTALL-084
    def test_02_the_other_one(self):
        said = self.ok(self.main.run(f"lid-homelab machine invite workshop --address {self.main.address}", "alex"))
        command = re.search(r"^  sudo (\./install\.sh .*)$", said, re.M)[1]
        type(self).command = f"cd /home/alex/lid-homelab && {command} --yes"
        self.no(self.far.run("cd /home/alex/lid-homelab && ./install.sh --main 192.0.2.10 --yes --owner alex"), "go together")
        said = self.ok(self.far.run(f"{self.command} --owner alex"))
        type(self).key = re.search(r"sudo lid-homelab machine add workshop '(ssh-ed25519 [^']+)'", said)[1]
        self.assertIn("sudo -u lidagent -H /usr/bin/claude", said)
        self.assertNotIn("lidreader", said)
        self.far.stand_in()
        self.assertEqual(self.far.run("systemctl list-units --all --plain --no-legend 'lid-homelab-*' | cut -d' ' -f1").stdout, "lid-homelab-hands.service\n")
        self.assertEqual(self.far.run("ls -d /home/lidreader /var/lib/lid-homelab* /srv/lid-homelab/* 2>/dev/null").stdout, f"{WORK}\n")
        self.assertEqual(self.far.run("stat -c '%a %U' /home/lidagent/.ssh/lid-homelab").stdout, "600 lidagent\n")
        for more in ("", "again "):
            self.assertIn(self.key, self.ok(self.far.run(self.command)), more)  # the command can be run again, and the key stays
        self.no(self.far.run(self.command.replace("workshop", "attic")), "says something else of main.calls_this")
        self.no(self.far.run("lid-homelab post x", "alex"), f"this is for the main machine, at {self.main.address}")
        self.until(lambda: "does not know this machine's key yet" in self.far.run("journalctl -u lid-homelab-hands --no-pager").stdout, "it does not say what is missing")

    # @spec MACHINES-004, MACHINES-008
    def test_03_let_in(self):
        type(self).before = self.files()
        said = self.ok(self.main.run(f"lid-homelab machine add workshop '{self.key}'"))
        self.assertIn("the branch that it names is then given to that machine", said)
        self.until(self.heard, "it does not come in", 90)
        after = self.files()
        self.assertIn(f'\n[machines.workshop]\nkey = "{self.key}"\n', after)
        self.ok(self.main.run(f"lid-homelab machine add workshop '{self.key}'"))
        self.assertEqual(self.files(), after)
        self.until(self.heard, "it does not come back", 90)
        self.no(self.main.run(f"lid-homelab machine add attic '{self.key}'"), "this is the key of workshop")

    # @spec MACHINES-020, MACHINES-024, MACHINES-026
    def test_04_what_the_key_opens(self):
        no, show = '{"refused": ["another machine may not ask that of the desk"]}\n', '{"verb": "show", "epic": null}\n'
        for command, more in (("door", ()), ("id", ()), ("sftp", ("-s",)), ("sh -c id", ()), ("", ())):
            self.assertIn(no.strip(), self.ssh(*more, command=command, given=show), (command, more))
        self.assertIn("PTY allocation request failed", self.ssh("-tt", command="", given=show))
        self.assertIn("not JSON", self.ssh(given="hello\n"))
        self.assertEqual(self.ssh(given=json.dumps({"verb": "show", "machine": None, "epic": None}) + "\n"), no)
        for way in ("9999:/run/lid-homelab/desk.sock", "9999:127.0.0.1:22", f"9999:{WORK}/.tmux"):
            self.assertRegex(self.ssh("-N", "-L", way, command="", knock=True), r"^(it says b''|ConnectionResetError)\n", way)
        self.assertIn("remote port forwarding failed", self.ssh("-N", "-o", "ExitOnForwardFailure=yes", "-R", "9998:127.0.0.1:22", command=""))
        self.assertEqual(self.ssh("-o", "SetEnv=BASH_ENV=/dev/stdin", given=show), no)
        self.assertEqual(self.ssh("-o", "SetEnv=BASH_ENV=/dev/stdin", given="echo FROM-OUTSIDE\n").count("FROM-OUTSIDE"), 0)
        # What a session on the main machine puts into the home of its account changes nothing
        self.ok(self.main.run("echo 'echo FROM-BASHRC' | tee .bashrc > .profile; mkdir -p .ssh; echo 'echo FROM-RC' > .ssh/rc; echo 'BASH_ENV=/dev/stdin' > .ssh/environment", "lidagent"))
        self.ok(self.far.run("test -f other || ssh-keygen -q -t ed25519 -N '' -f other", "lidagent"))
        other = self.far.run("cat other.pub", "lidagent").stdout
        self.main.write("/home/lidagent/.ssh/authorized_keys", other, "600", "lidagent")
        self.assertEqual(self.ssh(given=show), no)
        self.assertIn("Permission denied", self.far.run(
            f"ssh -F none -T -i ~/other -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -l lidagent {self.main.address} x", "lidagent").stdout)
        self.assertTrue(self.heard(20))
        # The other accounts come in as they did
        self.ok(self.main.run("mkdir -p .ssh && chmod 700 .ssh", "alex"))
        self.main.write("/home/alex/.ssh/authorized_keys", other, "600", "alex")
        self.assertTrue(self.alive())

    # @spec MACHINES-040, MACHINES-042, WORK-PREFLIGHT-026, WORK-RUNNER-081, WORK-RUNNER-085, WORK-DESK-027
    def test_05_a_walk(self):
        """From a post on the main machine to a merge there, with the session on the other."""
        self.main.write("/tmp/post.json", json.dumps({"name": "photos", "request": "Back up my photos.", "done": "A copy exists.", "lands": "each", "walks": [CARD]}))
        self.assertIn("draft", self.ok(self.main.run("lid-homelab post /tmp/post.json", "lidagent")))
        tried = self.until(lambda: next((e for e in self.shown()["events"] if e["kind"] == "tried"), None), "its check was not tried", 60)
        self.assertEqual([c["ended"] for c in tried["checks"]], [1])
        self.until(lambda: any(e["kind"] == "judged" for e in self.shown()["events"]), "it was not judged")
        self.approve()
        self.until(lambda: self.walk()["state"] == "running", "the walk did not start", 60)
        self.assertEqual([box.run(f"tmux -S {WORK}/.tmux list-sessions -F '#{{session_name}}'", "lidagent").stdout for box in (self.far,)], ["photos_one\n"])
        self.no(self.main.run("lid-homelab attach photos one", "alex"), "its session is on workshop")
        here = f"cd {WORK}/photos/one && "
        self.assertEqual(json.loads(self.ok(self.far.run(here + "lid-homelab walk card", "lidagent")))["card"]["machine"], "workshop")
        self.assertIn("is the branch as it is now", self.ok(self.far.run(here + "lid-homelab walk refresh", "lidagent")))
        self.ok(self.far.run(here + "mkdir -p docs/walks/photos && head -c 30000000 /dev/urandom > docs/word && cat > docs/walks/photos/one.md && git add -A && git commit -q -m work", "lidagent", input=written()))
        self.assertIn("not text: docs/word", self.ok(self.far.run(here + "lid-homelab walk hand-in", "lidagent", timeout=120)))  # all of it has come over
        self.assertEqual(self.main.run("git -C /srv/lid-homelab/lab cat-file -s refs/lid-homelab/in/photos/one:docs/word", "alex").stdout, "30000000\n")
        self.as_owner("rec.add('photos', {'kind': 'returned', 'by': 'owner', 'walk': 'one', 'reason': 'A word is enough.'})")
        self.assertIn("A word is enough.", self.ok(self.far.run(here + "lid-homelab walk wait", "lidagent", timeout=60)))
        self.ok(self.far.run(here + "git reset -q --soft HEAD^ && echo word > docs/word && git add -A && git commit -q -m work", "lidagent"))
        self.assertIn("The walk is done", self.ok(self.far.run(here + "lid-homelab walk hand-in", "lidagent", timeout=120)))
        self.assertEqual(self.walk()["state"], "merged")
        self.assertEqual(self.main.run("cat /srv/lid-homelab/lab/docs/word").stdout, "word\n")
        # One connection for all of that
        self.assertEqual(self.far.run("pgrep -c -u lidagent -f 'ssh .* -M '").stdout, "1\n")
        self.assertEqual(len([line for line in self.connections() if "lidagent" in line]), 1, self.connections())

    def as_owner(self, does):
        """An act on the record, as the page would do it."""
        self.ok(self.main.run("systemctl stop lid-homelab-desk"))  # one writer at a time
        self.main.write("/tmp/act.py", f"import sys\nsys.path.insert(0, '/usr/local/lib/lid-homelab/app')\nfrom lid_homelab.record import Record\nwith Record('/var/lib/lid-homelab') as rec:\n    {does}\n")
        self.ok(self.main.run("python3 /tmp/act.py", "alex"))
        self.ok(self.main.run("systemctl start lid-homelab-desk"))

    def approve(self):
        self.ok(self.main.run("systemctl stop lid-homelab-desk"))  # one writer at a time
        self.main.write("/tmp/approve.py", APPROVE)
        self.ok(self.main.run("python3 /tmp/approve.py", "alex"))
        self.ok(self.main.run("systemctl start lid-homelab-desk"))

    # @spec MACHINES-041
    def test_06_another_host_key(self):
        script = ("import sys; sys.path.insert(0, '/usr/local/lib/lid-homelab/app'); import threading, pathlib\nfrom lid_homelab import config, machines\n"
                  "cfg = config.load(); cfg.values['paths.work'] = '/tmp/w'; cfg.values['main.host_key'] = cfg['main.host_key'][:-6] + 'AAAAAA'\npathlib.Path('/tmp/w').mkdir(exist_ok=True)\n"
                  "stop = threading.Event()\nmachines.Main(cfg).keep(stop, lambda text: (print(text), stop.set()))\n")
        self.far.write("/tmp/other.py", script)
        self.assertIn("has another ssh host key than main.host_key", self.far.run("python3 /tmp/other.py", "lidagent").stdout)

    # @spec MACHINES-028, MACHINES-044, MACHINES-046
    def test_07_a_silent_end(self):
        """Each end is stopped in turn, as when a machine sleeps, and the other gives the connection up."""
        pid = self.far.run("pgrep -u lidagent -f 'ssh .* -M '").stdout.strip()
        serving = self.connections()[0].split()[0]
        self.ok(self.far.run(f"kill -STOP {pid}"))
        began = time.time()
        self.until(lambda: not any(line.split()[0] == serving for line in self.connections()), "sshd keeps a silent connection", 180)
        self.assertGreater(time.time() - began, 50)
        self.ok(self.far.run(f"kill -CONT {pid}"))
        self.until(self.heard, "it does not come back", 60)
        serving = next(line for line in self.connections() if "lidagent" in line).split()[0]
        self.ok(self.main.run(f"kill -STOP {serving}"))
        began = time.time()
        self.until(lambda: "cannot be reached" in self.far.run(f"journalctl -u lid-homelab-hands --since @{int(began) + 1} --no-pager").stdout, "ssh keeps a silent connection", 100)
        self.assertGreater(time.time() - began, 50)
        self.until(self.heard, "it does not come back", 60)
        self.main.run(f"kill -KILL {serving}")

    # @spec MACHINES-045
    def test_08_a_restart_of_the_hands(self):
        def one():
            """Whether the new hands have a connection, and nothing keeps another."""
            return self.far.run("pgrep -c -u lidagent -f 'ssh .* -M '").stdout == "1\n" and self.heard()
        self.ok(self.far.run("systemctl restart lid-homelab-hands"))
        time.sleep(6)  # what was heard from those before does not count
        self.until(one, "it does not come back", 60)
        self.ok(self.far.run("systemctl kill -s KILL lid-homelab-hands"))
        time.sleep(6)
        self.until(one, "it does not come back", 60)

    def alive(self):
        """Whether the main machine's sshd still answers its owner."""
        return "(alex)" in self.far.run(f"ssh -F none -T -i ~/other -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -l alex {self.main.address} id", "lidagent").stdout

    # @spec MACHINES-005, MACHINES-010, MACHINES-011
    def test_09_removed(self):
        """Also while a session starts programs that have the name of sshd."""
        self.ok(self.main.run("cp /usr/bin/sleep ~/sshd; (while [ -e ~/sshd ]; do ~/sshd 1; done) >/dev/null 2>&1 &", "lidagent"))
        self.ok(self.main.run("lid-homelab machine remove workshop"))
        self.ok(self.main.run("rm ~/sshd; sleep 2", "lidagent"))
        self.assertEqual(self.connections(), [])
        self.assertEqual(self.files(), self.before)
        self.ok(self.main.run("lid-homelab machine remove workshop"))
        self.assertEqual(self.main.run("lid-homelab machine list", "alex").stdout.split()[0], "main")
        self.assertNotIn("workshop", self.main.run("lid-homelab machine list", "alex").stdout)
        self.assertIn("Permission denied", self.ssh())

    # @spec MACHINES-007, MACHINES-022
    def test_10_an_sshd_that_would_not_do(self):
        for says, text in (("AllowUsers leaves out lidagent", "AllowUsers alex root"), ("AcceptEnv BASH_ENV", "Match User lidagent\n    AcceptEnv BASH_ENV"), ("does not take its configuration", "Nonsense yes"),
                           ("AuthorizedKeysFile for lidagent to be .ssh/authorized_keys", "Match User lidagent\n    AuthorizedKeysFile .ssh/authorized_keys"), ("MaxSessions", "Match LocalPort 22\n    MaxSessions 1"),
                           ("has a Match on where", "Match Address 127.0.0.0/8\n    AuthenticationMethods any\n    AuthorizedKeysFile .ssh/authorized_keys")):
            self.main.write("/etc/ssh/sshd_config.d/00-before.conf", text + "\n")
            self.no(self.main.run(f"lid-homelab machine add workshop '{self.key}'"), says)
            self.assertTrue(self.alive() or "AllowUsers" in text, text)
            self.ok(self.main.run("rm /etc/ssh/sshd_config.d/00-before.conf"))
            self.assertEqual(self.files(), self.before)
            self.assertEqual(self.main.run("systemctl is-active lid-homelab-desk").stdout, "active\n")
        # What is said for some places only stands where owners write it, at the end
        self.ok(self.main.run("cp /etc/ssh/sshd_config /tmp/sshd_config; printf '\\nMatch Address 127.0.0.0/8,10.0.0.0/8\\n    AcceptEnv EDITOR BASH_ENV\\n' >> /etc/ssh/sshd_config"))
        self.no(self.main.run(f"lid-homelab machine add workshop '{self.key}'"), "/etc/ssh/sshd_config has AcceptEnv EDITOR BASH_ENV in a Match")
        self.assertEqual(self.files(), self.before)
        self.ok(self.main.run("cat /tmp/sshd_config > /etc/ssh/sshd_config"))
        self.ok(self.main.run("cp /etc/lid-homelab/config.toml /tmp/config; printf 'machines = {}\\n' | cat - /tmp/config > /etc/lid-homelab/config.toml"))
        self.no(self.main.run(f"lid-homelab machine add workshop '{self.key}'"), "by hand")
        self.ok(self.main.run("cat /tmp/config > /etc/lid-homelab/config.toml"))

    # @spec MACHINES-013, MACHINES-014
    def test_10b_an_sshd_that_does_no_longer(self):
        """The owner has made a mistake in a file of their own. The key goes all the same, and sshd goes on."""
        other = self.far.run("cat ~/other.pub", "lidagent").stdout
        self.ok(self.main.run(f"lid-homelab machine add workshop '{self.key}'"))
        self.ok(self.main.run(f"lid-homelab machine add attic '{' '.join(other.split()[:2])}'"))
        self.until(self.heard, "it is not let in", 90)
        self.main.write("/etc/ssh/sshd_config.d/60-mine.conf", "Nonsense yes\n")
        self.no(self.main.run("lid-homelab machine remove workshop"), "workshop is not let in. Run this again")
        self.assertEqual(self.connections(), [])
        self.assertIn("Permission denied", self.ssh())
        self.assertNotIn("workshop", self.main.run(f"cat {CONFIG} {KEYS}").stdout)
        self.assertIn("sshd goes on with the settings that it has", self.ok(self.main.run("lid-homelab machine remove attic")))
        self.assertTrue(self.alive())
        self.ok(self.main.run("rm /etc/ssh/sshd_config.d/60-mine.conf"))
        self.ok(self.main.run("lid-homelab machine remove attic"))
        self.assertEqual(self.files(), self.before)
        self.assertTrue(self.alive())

    # @spec MACHINES-012, INSTALL-088
    def test_11_the_installer_does_it_too(self):
        """An owner may write the machine into the config by hand, and take it out so."""
        self.ok(self.main.run(f"cp {CONFIG} /tmp/config"))
        self.ok(self.main.run(f"printf '\\n[machines.workshop]\\nkey = \"{self.key}\"\\n' >> {CONFIG}"))
        self.no(self.main.run("flock -n /run/lid-homelab.lock true", "lidagent"), "Permission denied")
        got = self.main.run("exec 9>/run/lid-homelab.lock; flock 9; lid-homelab machine remove workshop 9>&-; cd /home/alex/lid-homelab; sh install.sh --yes 9>&-; lid-homelab uninstall --yes 9>&-")
        self.assertEqual(got.stdout.count("another command is changing this machine"), 3, got.stdout)
        self.ok(self.main.run("cd /home/alex/lid-homelab && sh install.sh --yes"))
        self.until(self.heard, "it is not let in", 90)
        self.ok(self.main.run("cat /tmp/config > /etc/lid-homelab/config.toml; cd /home/alex/lid-homelab && sh install.sh --yes"))
        self.assertEqual((self.connections(), self.files()), ([], self.before))

    # @spec INSTALL-086
    def test_12_uninstall_the_main_machine(self):
        self.ok(self.main.run(f"lid-homelab machine add workshop '{self.key}'"))
        self.until(self.heard, "it is not let in", 90)
        session = subprocess.Popen(["podman", "exec", self.main.name, "runuser", "-u", "lidagent", "--", "sleep", "3600"])
        self.addCleanup(session.kill)
        time.sleep(1)
        self.no(self.main.run("lid-homelab uninstall --yes"), "lidagent still has a process running (sleep)")
        self.until(self.heard, "it was not let in again", 90)
        # One that begins while the owner is asked: the way in is shut by then, and opened again
        self.main.run("pkill -u lidagent sleep")
        time.sleep(1)
        late = "(sleep 1; exec runuser -u lidagent -- sleep 3600) & (sleep 4; echo y) | python3 -c 'import pty; pty.spawn([\"lid-homelab\", \"uninstall\"])'; true"
        self.assertIn("still has a process running (sleep)", self.main.run(late).stdout)
        self.assertIn("command=", self.main.run(f"cat {KEYS}").stdout)
        self.until(self.heard, "it was not let in again", 90)
        self.main.run("pkill -u lidagent sleep")
        time.sleep(1)
        self.ok(self.main.run("lid-homelab uninstall --yes --with-data"))
        self.assertEqual(self.main.run(f"ls -d {KEYS} {CONF} /etc/lid-homelab /home/lidagent /usr/local/lib/lid-homelab 2>/dev/null").stdout, "")
        self.assertTrue(self.alive())

    # @spec INSTALL-085, INSTALL-087
    def test_13_uninstall_the_other(self):
        self.ok(self.far.run(f"cp {CONFIG} /tmp/config; sed -i '/^.main.$/,$d' {CONFIG}"))
        self.no(self.far.run("cd /home/alex/lid-homelab && ./install.sh --yes"), "was set up as a machine that runs sessions for another")
        self.ok(self.far.run(f"cat /tmp/config > {CONFIG}; tmux -S {WORK}/.tmux kill-server; pkill -u lidagent tmux; pkill -u lidagent python3; sleep 1; true"))
        self.assertIn("sudo lid-homelab machine remove workshop", self.ok(self.far.run("lid-homelab uninstall --yes --with-data")))
        self.assertEqual(self.far.run("ls -d /etc/lid-homelab /home/lidagent /usr/local/lib/lid-homelab /usr/local/bin/lid-homelab /srv/lid-homelab /etc/systemd/system/lid-homelab* /etc/sudoers.d/lid-homelab 2>/dev/null").stdout, "")


if __name__ == "__main__":
    sys.argv = [sys.argv[0], *(a for a in sys.argv[1:] if ":" not in a)]
    unittest.main(failfast=True)
