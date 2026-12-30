"""A lab for the browser test: a real desk and page over throwaway folders, a port that leads to the page as ssh would, and an
agent that does as it is told, one JSON line on standard input at a time. No session and no model."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from lid_homelab import approval, desk, page, root  # noqa: E402
from tests.test_record import AGREED, MODELS, repos  # noqa: E402

PORT = 8765
TOP = Path(tempfile.mkdtemp())
STATE, LAB, SHOP, WORK = TOP / "state", TOP / "lab", TOP / "shop", TOP / "work"
ENV = {"PATH": "/usr/bin:/bin", "HOME": str(TOP), "GIT_CONFIG_NOSYSTEM": "1", **{f"GIT_{who}_{what}": "a@example.invalid" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
os.environ.update(ENV)
approval.ROUNDS = 1


def git(where, *args):
    return subprocess.run(["git", "-C", where, *args], check=True, capture_output=True, text=True).stdout.strip()


def pipe(a, b):
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


open_ends = []


def cut():
    """What happens to connections when the process at their end is gone."""
    while open_ends:
        try:
            open_ends.pop().shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def lead():
    """What ssh -L does."""
    near = socket.create_server(("127.0.0.1", PORT))
    while True:
        conn, _ = near.accept()
        far = socket.socket(socket.AF_UNIX)
        try:
            far.connect(str(TOP / "page.sock"))
        except OSError:
            conn.close()
            continue
        open_ends.extend((conn, far))
        for ends in ((conn, far), (far, conn)):
            threading.Thread(target=pipe, args=ends, daemon=True).start()


class Lab:
    def begin(self):
        there = repos(LAB, shop=SHOP)
        there["shop"] |= {"skill": "our-way", "landing": "make land BRANCH={branch}"}
        self.desk = desk.Desk(STATE, there, os.getuid(), 2 ** 31 - 7, models={**MODELS, "offered": ["opus", "sonnet", "haiku"]}, machines={"attic": "a key"})
        self.desk.start = "cd /srv/lab && sudo -u agent -H /usr/bin/claude"
        self.desk.listen(TOP / "desk.sock")
        page.serve(self.desk, TOP / "page.sock", os.getuid(), PORT, "Alex")
        self.desk.applier.socket = str(TOP / "root.sock")
        threading.Thread(target=self.desk.watch, daemon=True).start()
        threading.Thread(target=self.desk.look_ahead, daemon=True).start()

    def end(self):
        self.desk.end()
        (TOP / "page.sock").unlink()
        cut()

    def post(self, post):
        self.desk.post("agent", json.dumps(post))

    def revise(self, post, of):
        self.desk.revise("agent", json.dumps(post), of)

    def approve(self, epic, walk, password):
        found = self.desk.record.epic(epic)
        got = self.desk.approval.verdict_on(epic, found.walks[walk])
        self.desk.approve(epic, {walk: {**AGREED, **self.desk.runner.signed_way(found.walks[walk].card), "card": found.walks[walk].sha256, "asked": found.asked, "lands": found.lands, "verdict": got["verdict"] if got else "none",
                                         "preflight": self.desk.runner.preflight.shows(found, found.walks[walk])["value"]}}, found.revision, password)

    def state(self, epic):
        return {"sent_back": self.desk.record.epic(epic).sent_back}

    def approved(self, epic, walk):
        said = self.desk.record.epic(epic).walks[walk].agreed
        return {"mode": said["mode"], "review": said["review"], "worker": said["models"]["worker"]}

    def repo(self, epic, walk):
        return TOP / self.desk.record.epic(epic).walks[walk].card["repo"]

    def land(self, epic, walk):
        """What the pipeline of the owner's repo does."""
        repo = self.repo(epic, walk)
        git(repo, "merge", "-q", "--squash", f"lid-homelab/{epic}/{walk}")
        git(repo, "commit", "-q", "-m", "landed")
        with self.desk.change():
            self.desk.runner.take_up()  # as whenever the hands ask

    def start(self, epic, walk):
        base = git(self.repo(epic, walk), "rev-parse", "main")
        with self.desk.change():
            self.desk.runner.started(epic, walk, "session", base)

    def event(self, epic, walk, kind, **more):
        with self.desk.change():
            self.desk.runner.add(epic, walk, kind, by="agent", **more)

    def trash(self, epic):
        self.desk.owner("trashed", epic)

    def quiet(self, epic, walk):
        with self.desk.change():
            self.desk.runner.quiet = {(epic, walk)}

    def silent(self, machine, seconds):
        """The hands of a machine were last heard from so long ago."""
        with self.desk.change():
            runner = self.desk.runner
            runner.heard = {name: runner.clock() for name in runner.record.machines} | {machine: runner.clock() - seconds}

    def flood(self, epic, walk, seconds):
        """The record as an agent can make it change: as fast as it goes."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            with self.desk.change():
                self.desk.runner.quiet ^= {(epic, walk)}
            time.sleep(0.002)
        with self.desk.change():
            self.desk.runner.quiet = set()

    def move(self, epic, walk, to):
        """The branch moves under held work: the file it changes is renamed, or another one is added."""
        if to:
            git(LAB, "mv", "services/backup.timer", to)
        else:
            (LAB / "other").write_text("x\n")
            git(LAB, "add", "other")
        git(LAB, "commit", "-q", "-m", "moved")
        self.event(epic, walk, "noted", text="Now it does." if to else "Nothing to do with it.")

    def read(self, risks, reason):
        """What the reader does: the next thing to read has these risks, by walk."""
        judge = self.desk.runner.risk
        with self.desk.change():
            for reading in judge.wanted.values():
                reading.due = 0
            got = judge.offer()
            judge.read(got["id"], [{"walk": w, "risk": risks[w], "reason": reason} for w in got["walks"]], "a-model")
            self.desk.runner.take_up()

    def advise(self, way, text):
        """What the reader does with the question what would let the agent do a walk alone."""
        judge = self.desk.runner.risk
        with self.desk.change():
            reading = next(r for r in judge.wanted.values() if r.about == "way")
            judge.read(reading.id, [{"walk": w, "way": way, "text": text} for w in reading.names], "a-model")

    def tried(self, *ends):
        """What the hands do: the next card's commands end so."""
        ahead = self.desk.runner.preflight
        with self.desk.change():
            number = ahead.offer()["id"]
            ahead.given(number, git(LAB, "rev-parse", "main"))
            ahead.tried(number, [{"ended": ended, "said": said} for ended, said in ends])

    def unread(self, problem):
        with self.desk.change():
            self.desk.runner.risk.unread(self.desk.runner.risk.offer()["id"], problem, False, "a-model")

    def trust(self):
        root.put_key(TOP / "root", " ".join(self.desk.approval.public_key().split()[:2]))

    def hand_in(self, epic, walk, files):
        subprocess.run(["rm", "-rf", WORK], check=True)
        git(TOP, "clone", "-q", self.repo(epic, walk), "work")
        git(WORK, "switch", "-q", "-c", f"walk/{walk}")
        for name, text in files.items():
            path = WORK / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text.replace("{TOP}", str(TOP)))
        git(WORK, "add", "-A", "-f")
        git(WORK, "commit", "-q", "-m", "work")
        git(WORK, "bundle", "create", "-q", TOP / "in", f"walk/{walk}")
        with self.desk.change():
            self.desk.runner.hand_in(epic, walk, TOP / "in")


STATE.mkdir()
(TOP / "root").mkdir()
(TOP / "etc").mkdir()
root.TRUSTED = {0, 65534, os.getuid()}
helper = root.Helper(TOP / "root", os.getuid())
helper.listen(TOP / "root.sock")
threading.Thread(target=helper.serve_all, daemon=True).start()
git(TOP, "init", "-q", "-b", "main", "lab")
(LAB / "services").mkdir()
(LAB / "services/backup.timer").write_text("[Timer]\nOnCalendar=weekly\n\n[Install]\nWantedBy=timers.target\n")
git(LAB, "add", "-A")
git(LAB, "commit", "-q", "-m", "start")
git(TOP, "init", "-q", "-b", "main", "shop")
(SHOP / ".claude/skills/our-way").mkdir(parents=True)
(SHOP / ".claude/skills/our-way/SKILL.md").write_text("# Our way\n")
git(SHOP, "add", "-A")
git(SHOP, "commit", "-q", "-m", "start")
lab = Lab()
lab.begin()
threading.Thread(target=lead, daemon=True).start()
print("ready", flush=True)
for line in sys.stdin:
    verb, *args = json.loads(line)
    more = args.pop() if args and isinstance(args[-1], dict) and verb == "event" else {}
    try:
        got = getattr(lab, verb)(*args, **more)
        print("done" if got is None else f"done {json.dumps(got)}", flush=True)
    except Exception as e:
        print(f"{type(e).__name__}: {e}".replace("\n", " "), flush=True)
