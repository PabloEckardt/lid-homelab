"""The owner's approval: a statement signed with a key that only the owner's password opens.

Design: docs/intent/work/approval/approval-design.md
"""
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import unicodedata
from pathlib import Path

from .record import CHOSEN, CHOSEN_TOO, OLD_CARD_KEYS, OLD_CHOSEN, Refused, card_hash, flush_folder, now, strict_json, write_new

KEYGEN = "/usr/bin/ssh-keygen"
ASKPASS = str(Path(__file__).resolve().parent.parent / "bin" / "askpass")
ROUNDS = 64  # how slow the key is to open; about a third of a second
LIMIT = 30
NAMESPACE = "lid-homelab"
KEYS = {"at", "epic", "format", "id", "kind", "walks"}
FORMAT = {"approve": 2, "amend": 2, "accept": 1, "apply": 1, "undo": 1}  # which form the statements of a kind have now


class WrongPassword(Refused):
    def __init__(self):
        super().__init__("that is not the password")


# @spec WORK-APPROVAL-006, WORK-APPROVAL-007, WORK-APPROVAL-008
def keygen(*args, passwords=(), data=b"", fds=()):
    """Run ssh-keygen. Each of its questions gets the next password, through a pipe that bin/askpass reads."""
    env, r = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}, None
    if passwords:
        r, w = os.pipe()
        with os.fdopen(w, "wb") as f:
            f.write(b"".join(p.encode() + b"\n" for p in passwords))
        env |= {"SSH_ASKPASS": ASKPASS, "SSH_ASKPASS_REQUIRE": "force", "ASKPASS_FD": str(r)}
        fds = (*fds, r)
    try:
        p = subprocess.Popen([KEYGEN, *map(str, args)], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, pass_fds=fds, start_new_session=True)
        with p:
            try:
                out, err = p.communicate(data, timeout=LIMIT)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
                raise Refused(f"ssh-keygen did not answer within {LIMIT} seconds") from None
    except OSError as e:
        raise Refused(f"ssh-keygen could not be run: {e.strerror}") from None
    finally:
        if r is not None:
            os.close(r)
    if p.returncode and passwords and b"incorrect passphrase" in err:
        raise WrongPassword()
    return p.returncode, out, err.decode(errors="replace").strip()


def must(result, what):
    code, out, err = result
    if code:
        raise Refused(f"ssh-keygen could not {what}: {err.splitlines()[-1] if err else f'status {code}'}")
    return out


# @spec WORK-APPROVAL-003
def check_new_password(password):
    if (not isinstance(password, str) or not 8 <= len(password) <= 200 or not password.strip()
            or any(unicodedata.category(c) in ("Cc", "Cs") for c in password)):
        raise Refused("a password has 8 to 200 characters, is not blank and holds no control characters")


def check_password(password):
    """One that could be right; what could not is told as wrong without asking ssh-keygen."""
    try:
        check_new_password(password)
    except Refused:
        raise WrongPassword() from None


class Approval:
    def __init__(self, record):
        self.record = record
        self.folder = record.folder.parent / "key"
        self.verdict_on = lambda epic, walk: walk.verdict("card")  # what the owner is shown of a walk's risk; the runner knows better
        self.preflight_on = lambda epic, walk: "none"  # and what the preflight shows of it
        self.way_on = lambda card: {"way": "merge"}  # and how its work reaches its branch, with the repo's own skill where it has one
        self.checked = {}  # what has been verified: ssh-keygen takes a while, and is asked often

    def has_key(self):
        return self.folder.is_dir()

    # @spec WORK-APPROVAL-001, WORK-APPROVAL-002
    def set_password(self, password):
        self.record.writing()
        check_new_password(password)
        if os.path.lexists(self.folder):
            raise Refused("a password is set already; change it, or move the key folder away if it is forgotten")
        new = Path(tempfile.mkdtemp(prefix=".key-", dir=self.folder.parent))  # open to its owner alone
        try:
            must(keygen("-q", "-t", "ed25519", "-a", ROUNDS, "-C", "", "-f", new / "approval", passwords=(password, password)), "make the key")
            must(keygen("-Y", "sign", "-n", NAMESPACE, "-f", new / "approval", passwords=(password,)), "sign with the new key")
            flush_folder(new)
            os.rename(new, self.folder)
            flush_folder(self.folder.parent)
        finally:
            shutil.rmtree(new, ignore_errors=True)

    # @spec WORK-APPROVAL-004, WORK-APPROVAL-005
    def change_password(self, old, new):
        self.record.writing()
        self.need_key()
        check_new_password(new)
        check_password(old)
        with tempfile.TemporaryDirectory(prefix=".key-", dir=self.folder.parent) as tmp:
            copy = Path(tmp) / "approval"
            write_new(copy, (self.folder / "approval").read_bytes())
            must(keygen("-q", "-p", "-a", ROUNDS, "-f", copy, passwords=(old, new, new)), "change the password")
            must(keygen("-Y", "sign", "-n", NAMESPACE, "-f", copy, passwords=(new,)), "sign with the changed key")
            fd = os.open(copy, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
            os.replace(copy, self.folder / "approval")
            flush_folder(self.folder)

    def need_key(self):
        if not self.has_key():
            raise Refused("no password is set yet")

    # ---- Signing ----

    def choice_problem(self, epic, walk, choice, more=()):
        """Why what the owner chose for a walk cannot be signed, or None. It has to be about what they were shown."""
        if (not isinstance(choice, dict) or set(choice) - set(CHOSEN_TOO) != {"card", "asked", "lands", *CHOSEN, *more}
                or not all(right(choice[key]) for key, right in (CHOSEN | CHOSEN_TOO).items() if key in choice)):
            return "choose who drives it, the kind of review, the tool and a model for each role"
        if choice["card"] != walk.in_question[1]:
            return "its card is not the one you were shown; read it again"
        if choice["asked"] != epic.asked:  # @spec WORK-APPROVAL-028
            return "what its epic was asked for is not what you were shown; read it again"
        if choice["lands"] != epic.lands:  # @spec WORK-APPROVAL-026
            return f"its epic lands {epic.lands}, which is not what you were shown; look at it again"
        if choice["verdict"] != (self.verdict_on(epic.name, walk) or {"verdict": "none"})["verdict"]:  # @spec WORK-APPROVAL-024
            return "the verdict on its risk is not the one you were shown; look at it again"
        if choice["preflight"] != ("none" if walk.state == "amending" else self.preflight_on(epic, walk)):  # @spec WORK-PREFLIGHT-051
            return "what was found out about its card is not what you were shown; look at it again"
        if {key: choice[key] for key in ("way", *CHOSEN_TOO) if key in choice} != self.way_on(walk.in_question[0]):  # @spec WORK-APPROVAL-037
            return "how its work reaches its branch, or the repo's own skill, is not what you were shown; look at it again"
        if choice["review"] == "own" and "skill" not in choice:  # @spec WORK-APPROVAL-038
            return "only a repo with a skill of its own has the review `own`"
        return None

    # @spec WORK-APPROVAL-020, WORK-APPROVAL-021, WORK-APPROVAL-022, WORK-APPROVAL-025, WORK-APPROVAL-026
    def approve(self, password, name, chosen):
        """chosen: {walk: what the owner agrees to with it: the SHA-256 of the card they saw and of what was asked, how its epic lands, and what CHOSEN names}. Returns the approval's id."""
        epic = self.record.sound(name)
        if not isinstance(chosen, dict) or not chosen:
            raise Refused("name at least one walk to approve")
        number = secrets.token_hex(16)
        events, problems = [], []
        for walk, choice in chosen.items():
            if walk not in epic.walks:
                problems.append(f"{name} has no walk {str(walk)[:60]}")
            elif why := self.choice_problem(epic, epic.walks[walk], choice):
                problems.append(f"{walk}: {why}")
            else:
                event = {"kind": "approved", "by": "owner", "walk": walk, "approval": number, **agreed_to(choice)}
                why = epic.problem({"at": now(), **event})
                problems += [why] if why else []
                events.append(event)
        left = [walk.name for walk in epic.walks.values() if walk.state == "posted" and walk.name not in chosen]
        if epic.lands == "together" and left:
            problems.append(f"the walks of {name} land together, so they are approved together: {', '.join(left)} is left out")
        if problems:
            raise Refused(*problems)
        self.sign(password, name, {"id": number, "kind": "approve", "walks": chosen})
        self.record.add_all(name, events)
        return number

    # @spec WORK-APPROVAL-027
    def amend(self, password, name, walk, choice):
        """Sign the addendum that is proposed for a walk. choice: as for an approval, about the card that results, with the SHA-256 of the present card as `from`."""
        epic = self.record.sound(name)
        if walk not in epic.walks or epic.walks[walk].state != "amending":
            raise Refused(f"no addendum is proposed for {str(walk)[:60]}")
        why = self.choice_problem(epic, epic.walks[walk], choice, ("from",))
        if why or choice["from"] != epic.walks[walk].sha256:
            raise Refused(f"{walk}: {why or 'its card is not the one you were shown; read it again'}")
        number, _, _ = self.sign_as(password, name, "amend", FORMAT["amend"], {walk: choice})
        self.record.add(name, {"kind": "amended", "by": "owner", "walk": walk, "approval": number, **agreed_to(choice)})
        return number

    # @spec WORK-APPROVAL-023, WORK-APPROVAL-029
    def accept(self, password, name, walk, card, commit, tip, tree, others=()):
        """Accept the held work of one walk, as the owner saw it: its card's SHA-256, the commit, and what the merge makes of the branch:
        where the branch stands and the tree it gets. others: {walk: its card's SHA-256} of those that land with it."""
        epic = self.record.sound(name)
        if walk not in epic.walks or epic.walks[walk].state != "held":
            raise Refused(f"no work of {str(walk)[:60]} is held")
        if card != epic.walks[walk].sha256 or commit != handed_in(epic.walks[walk]):
            raise Refused(f"{walk}: this is not the work that is held now; look at it again")
        number = secrets.token_hex(16)
        what = {"commit": commit, "tip": tip, "tree": tree, "held": hold_of(epic.walks[walk])}
        self.sign(password, name, {"id": number, "kind": "accept", "walks": {one: {"card": theirs, **what} for one, theirs in {**dict(others), walk: card}.items()}})
        return number

    def sign(self, password, name, more):
        self.record.writing()
        self.need_key()
        check_password(password)
        said = json.dumps({"format": FORMAT[more["kind"]], "at": now(), "epic": name, **more}, sort_keys=True, separators=(",", ":")).encode()
        signature = must(keygen("-Y", "sign", "-n", NAMESPACE, "-f", self.folder / "approval", passwords=(password,), data=said), "sign")
        folder = self.record.path(name) / "approvals"
        if not self.verifies(said, signature):
            raise Refused("the signature that was made does not match approval.pub; the key folder has been changed")
        folder.mkdir(mode=0o700, exist_ok=True)
        write_new(folder / f"{more['id']}.sig", signature)
        write_new(folder / f"{more['id']}.json", said)
        flush_folder(folder)
        return said, signature

    def sign_as(self, password, name, kind, form, walks):
        """(id, statement, signature) of a new statement of this kind and form."""
        number = secrets.token_hex(16)
        return number, *self.sign(password, name, {"id": number, "kind": kind, "format": form, "walks": walks})

    # @spec APPLY-012
    def sign_for_root(self, password, name, walk, kind, terms):
        """The same for the root helper, which checks it by itself."""
        return self.sign_as(password, name, kind, FORMAT[kind], {walk: terms})

    def public_key(self):
        return (self.folder / "approval.pub").read_text(encoding="ascii")

    # ---- Reading ----

    def verifies(self, said, signature):
        try:
            public = (self.folder / "approval.pub").read_text(encoding="ascii").split()[:2]
        except (OSError, UnicodeDecodeError):
            return False
        key = hashlib.sha256(json.dumps([*public, signature.hex(), said.hex()]).encode()).digest()
        if key not in self.checked:
            if len(self.checked) > 1000:
                self.checked.clear()
            if not self.ask_keygen(public, said, signature):
                return False  # and not remembered: ssh-keygen may have failed for a reason of its own
            self.checked[key] = True
        return True

    @staticmethod
    def ask_keygen(public, said, signature):
        # Handed over as open files, so that nothing is written, and nothing can change between a check and its use.
        fds = []
        try:
            for text in (f'owner namespaces="{NAMESPACE}" {" ".join(public)}\n'.encode(), signature):
                fd = os.memfd_create("approval")
                fds.append(fd)
                with os.fdopen(os.dup(fd), "wb") as f:
                    f.write(text)
                os.lseek(fd, 0, os.SEEK_SET)
            code, _, _ = keygen("-Y", "verify", "-I", "owner", "-n", NAMESPACE, "-f", f"/dev/fd/{fds[0]}", "-s", f"/dev/fd/{fds[1]}",
                                data=said, fds=tuple(fds))
        finally:
            for fd in fds:
                os.close(fd)
        return code == 0

    def statement(self, name, number, kind, form=None):
        """What the stored statement of this id says about its walks, when all but its walks is right; else {}. form: that of today, unless another is named."""
        folder = self.record.path(name) / "approvals"
        try:
            said, signature = (folder / f"{number}.json").read_bytes(), (folder / f"{number}.sig").read_bytes()
            doc = strict_json(said)
        except (OSError, ValueError, RecursionError):
            return {}
        if (not isinstance(doc, dict) or set(doc) != KEYS or doc["format"] != (form or FORMAT[kind]) or doc["kind"] != kind or doc["id"] != number
                or doc["epic"] != name or not isinstance(doc["walks"], dict) or not self.verifies(said, signature)):
            return {}
        return doc["walks"]

    # @spec WORK-APPROVAL-030, WORK-APPROVAL-031, WORK-APPROVAL-034
    def holds(self, name, walk):
        """The mode the walk is approved in, or None."""
        epic = self.record.epic(name)
        if epic is None or epic.damaged or walk not in epic.walks:
            return None
        found = epic.walks[walk]
        return found.agreed["mode"] if found.agreed and self.is_signed(epic, found, found.agreed) else None

    def is_signed(self, epic, walk, event):
        """Whether the owner's signature stands behind an `approved` or `amended` event, for the card that the walk had then."""
        card, before = walk.signed[event["approval"]]
        if "review" not in event:  # @spec WORK-APPROVAL-035
            want = {"card": card_hash(card), **{key: event[key] for key in OLD_CHOSEN}}
            return set(card) == set(OLD_CARD_KEYS) and self.statement(epic.name, event["approval"], "approve", 1).get(walk.name) == want
        want = {"card": card_hash(card), "asked": epic.asked, "lands": epic.lands, **agreed_to(event), **({"from": before} if before else {})}
        said = self.statement(epic.name, event["approval"], "amend" if before else "approve")
        # A stop while an approval was being written down can leave some of its walks without it.  @spec WORK-APPROVAL-036
        return said.get(walk.name) == want and all(name in epic.all and event["approval"] in epic.all[name].signed for name in said)

    # @spec WORK-APPROVAL-032
    def accepted(self, name, walk):
        """{(tip, tree)} of the merges that the owner has accepted of the work that is held now. An acceptance answers one hold: once the
        walk has been returned or stopped, the same work handed in again needs another."""
        epic = self.record.epic(name)
        if epic is None or epic.damaged or walk not in epic.walks or epic.walks[walk].state != "held":
            return set()
        return self.answers(name, epic.walks[walk])

    def answers(self, name, walk):
        """The same for the last hold of a walk, whatever became of it since."""
        commit = handed_in(walk)
        try:
            numbers = [n[:-5] for n in os.listdir(self.record.path(name) / "approvals") if re.fullmatch(r"[0-9a-f]{32}\.json", n)]
        except FileNotFoundError:
            return set()
        found = [self.statement(name, n, "accept").get(walk.name) for n in numbers]
        return {(f["tip"], f["tree"]) for f in found if isinstance(f, dict) and set(f) == {"card", "commit", "tip", "tree", "held"}
                and commit and (f["card"], f["commit"], f["held"]) == (walk.sha256, commit, hold_of(walk))}


def agreed_to(choice):
    """What an event says of what the owner chose."""
    return {key: choice[key] for key in (*CHOSEN, *CHOSEN_TOO) if key in choice}


def hold_of(walk):
    """Which of the walk's events holds its work: the number of the last `held`."""
    return max(n for n, e in enumerate(walk.events) if e["kind"] == "held")


def handed_in(walk):
    return next((e["commit"] for e in reversed(walk.events) if e["kind"] == "handed-in"), None)
