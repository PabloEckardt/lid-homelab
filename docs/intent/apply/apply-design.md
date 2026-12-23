---
parent: high-level-design
prefix: APPLY
---

# Apply

## Context and Design Philosophy

A merged walk has changed a repo. Apply is how the machine is changed: by commands that the owner has read and signed, run as root by a small program that checks the signature itself, saves what it is about to touch, and takes the change back when it turns out wrong.

The owner reads commands, and not a description of them. So what is run is what was read, to the byte, and it can use nothing that was not shown.

An undo that somebody wrote is only as good as they made it. So the program does not rely on it for files: it keeps copies of its own and compares.

## A change

A walk that changes the machine ships a *change*: the folder `changes/<epic>/<walk>/` in the lab repo. A walk's own folder is always in its scope.

| File | Holds |
|---|---|
| `do` | A bash script that makes the change |
| `check` | A bash script that ends with status 0 when the result is healthy. It changes nothing. |
| `undo` | A bash script that takes the change back. It may run after a `do` that stopped half-way, and more than once. |
| `change.toml` | `touches`: every file and folder on the machine that `do` writes, moves or deletes, as absolute paths. `uses`: files of the repo that the scripts read; a path ending in `/**` covers all below it. |

A change is checked when the work is handed in. Work whose change is not sound is returned, since the session can put it right:

- one of the four files is missing, or `change.toml` has another key or is not TOML;
- an entry of `touches` is not a plain absolute path of two or more parts, is there twice, or lies inside another;
- an entry of `uses` matches nothing, or matches a link or a submodule;
- a script or a file that it uses is not text, or holds a character that cannot be seen: the owner could not read it. A carriage return is one, a tab is not;
- all of it together is more than 256 KiB, or more than 200 files.

**The package** is the change as one JSON text with sorted keys: the epic, the walk, the merge commit, the three scripts, `touches`, and each file that is used, with its text and whether it is a program. It is made from the merge commit, so that nothing that comes later is in it. Its SHA-256 is what the owner signs.

## On the page

A merged walk with a change shows, under *On the machine*, all of the package: what it touches, the three scripts, and every file they use. **The button to apply works once every part of that has been on the screen,** as with a card. It takes the password.

The owner can set a change aside instead, which needs no password and can be taken up again. While a change is carried out, and afterwards, the page shows what its scripts said.

Each apply is one change. Until the risk check is trusted, each needs the owner (`docs/high-level-design.md` § Calibrated before trusted).

**Order.** A change is refused when a walk that was merged later touches one of the same paths and has been applied: this one would put older things in its place.

## The root helper

`lid-homelab-root.service` runs `lid-homelab root` as root. It listens on `/run/lid-homelab-root/root.sock`, which belongs to the owner's account and is closed to all others. It knows three requests: begin, tell the state of a run, and tell what a run said.

**It believes a signature and nobody's word.** To begin, it is given a statement, its signature, and for an apply the package. It refuses unless all of these hold:

- the signature verifies against the helper's own copy of the owner's public key;
- the statement is an `apply` or an `undo`, for one walk, signed within the last ten minutes, and its id has not been used;
- the package has the SHA-256 that was signed, and names the same epic and walk;
- nothing else is being carried out.

The helper keeps its copy of the public key where only root can write. The first key it is shown becomes that copy. After that another key is refused, with the command that replaces it: `sudo lid-homelab trust`. Whoever can run that could do as root whatever they like already.

### A run

What belongs to a run is kept in `/var/lib/lid-homelab-root/<id>/`, open to root alone. Each step is written down there, and flushed to disk, before it begins.

1. **Saving.** Everything in `touches` is copied, with owner, mode and extended attributes, or noted as not there. A change is not begun when that comes to more than 200 MiB or 20,000 files, or when an entry holds a mounted filesystem, a device or a socket.
2. **Doing.** `do` runs.
3. **Checking.** `check` runs.
4. **Applied**, when both ended with status 0. What the touched files look like now is noted.

When `do` or `check` fails or takes too long, the change is taken back:

5. **Undoing.** `undo` runs. In it, the command `put-back` puts the saved files back at the moment it is called, for an undo that has something to do before and after that, such as stopping a service and reloading systemd. When `undo` has ended, however it ended, the helper puts back whatever still differs from what was saved.
6. **Rolled back**, when `undo` ended with status 0 and every touched file is as it was. Otherwise **broken**: the machine is in a state nobody planned, and the page says so, with the reason.

**When the machine or the helper stops in between,** the run is taken back when the helper starts again. A run that had not got beyond saving has done nothing, and ends there.

Scripts run with `bash -eu -o pipefail`, in a folder that holds the files they use, under the paths these have in the repo. They get root's plain environment, no input and no terminal. `do` and `undo` have 30 minutes and `check` has 10. Then they are ended with all that they started. What outlives a script has to be started through systemd. The first and the last 128 KiB that a run says are kept.

### Undoing later

The owner can undo an applied change at any time, also when its epic is closed, with the password. It is steps 5 and 6 with what was saved then, and ends as **undone** or **broken**.

Something else may have changed the same files since: a later change, the owner's own hand, or the service itself. To put the old ones back would take that out as well. So the page names the files that are not as the change left them, and the signed statement names them too. The helper refuses when it finds another one.

## What the record says

The walk stays `merged` whatever becomes of its change. Beside that it has a state *on the machine*:

| Event | Adds | From | To |
|---|---|---|---|
| `merged` | `change`: true, when there is one | | `to-apply` |
| `applying` | `approval`, `package` | `to-apply`, `set-aside`, `rolled-back`, `undone` | `applying` |
| `not-applied` | `reason` | `applying` | `to-apply` |
| `applied` | | `applying` | `applied` |
| `rolled-back` | `reason` | `applying` | `rolled-back` |
| `undoing` | `approval` | `applied` | `undoing` |
| `not-undone` | `reason` | `undoing` | `applied` |
| `undone` | | `undoing` | `undone` |
| `broken` | `reason` | `applying`, `undoing` | `broken` |
| `set-aside` | | `to-apply`, `rolled-back`, `broken` | `set-aside` |

`to-apply`, `rolled-back` and `broken` wait for the owner. An epic cannot be closed or trashed while a change of it is `applying` or `undoing`. These events are accepted in a closed epic, and not in a trashed one.

The desk signs and stores the statement, writes `applying` or `undoing`, and hands the statement on. It then asks the helper each second how the run stands, and writes the event that ends it. After a restart it goes on asking. A run that the helper knows nothing of was never begun.

What scripts say is not put into the record. It may hold a secret, and the record is kept for good.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| What an agent ships | Three scripts and a list of files | A fixed list of actions, such as "install this package" | A lab needs things that no list foresees, and a list that grows to meet them becomes the configuration system this package is not. The owner reads scripts either way once an action is not on the list. |
| Who checks the signature | The helper, with its own copy of the key | The desk, which root then believes | A program running as the owner could tell root anything. Without the password it cannot sign. |
| What the scripts can read of the repo | What `uses` names, copied from the signed package | The whole repo at the merge commit | Then the owner would have to read the repo to know what is run. |
| Files that are not text | Refused | Shown as a size and a checksum | Nobody can judge a checksum. A script can fetch a file and compare it with a checksum the owner sees. |
| Saved copies | Made by the helper | Left to `undo` | An agent that forgot a file would be found out when it is needed. |
| Order of undo and putting back | `undo` calls `put-back` when it suits | Always before; always after | A service is stopped before its unit file goes, and systemd is reloaded after. |
| A run that was cut off | Taken back | Gone on with; left for the owner | Nobody knows how far `do` got. `undo` has to cope with that already. |
| How the helper is reached | A service with a socket | `sudo` for one program | A service goes on when the page or the session ends, and starts again after a power cut. |

## Open Questions & Future Decisions

### Deferred
1. Changes that can lock the owner out, to the network or ssh, pass a check made on the machine itself. The helper could undo such a change unless the owner confirms in the page within some minutes. Until then they are for the owner to make with a console at hand.
2. What `do` changes and does not list is not noticed. The helper could compare `/etc` before and after.
3. A rehearsal of `do` and `undo` in a container, before the owner is asked. It belongs with the risk check, which calls a change without a tested undo risky.

## Relies on

- The signed statement and the key (`docs/intent/work/approval/approval-design.md` § The statement, § The key; WORK-APPROVAL-020). Pinned by `tests/test_root.py`, which signs with the real `ssh-keygen`.
- The merge commit, and that what is held to a card is what the merge does (`docs/intent/work/runner/runner-design.md` § Merging; WORK-RUNNER-052). Pinned by `tests/test_apply.py`.
- Events and their storage (`docs/intent/work/record/record-design.md` § Events; WORK-RECORD-020). Pinned by `tests/test_apply.py`.
- That a part of the page has been on the screen (`docs/intent/work/page/page-design.md`; WORK-PAGE-024). Pinned by `tests/browser/page.test.mjs`.

## References

- `docs/high-level-design.md` § Applying is a step of its own, § Accounts, § Nothing that decides is writable by the agent account, § Calibrated before trusted
