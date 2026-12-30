---
parent: work
prefix: WORK-PREFLIGHT
---

# Preflight

## Context and Design Philosophy

A walk that fails has cost its sessions, its reviews and the owner's attention, and then all of it again. In a record of 140 past walks, 22 failed at their first try, and most of these could have been told from the card and the repo before anybody approved them: the card left out a file that the change could not do without, another walk had changed the same lines, or a check on the card could not pass whatever the walk did.

So a card is looked at while it is a draft, and what is found goes to whoever can use it:

- **A hint** is for the agent that wrote the card. It names files that the card may have forgotten. Most of the time a file that it names needs no change, and only somebody who reads it can tell. The page has the hints folded away.
- **A warning** is for the owner as well. It names something that will stand in the walk's way unless somebody does something about it.

Nothing here refuses a card, and nothing keeps the owner from approving one. A preflight decides nothing: it says what it saw.

## What is read

The desk reads the repo of the card, at the commit that the branch of the card stands at, and runs nothing.

| Finding | Kind | When |
|---|---|---|
| No branch | warning | No walk could start from the branch: the repo cannot be used, has no such branch or lacks a part of its history, or the name is only another one for a branch |
| A check that cannot run | warning | A check or the try runs a file of the repo that is not there, and that neither this card's scope nor that of a walk it waits on lets anybody add |
| Work that waits | warning | A walk of another epic changes the same files on the same branch, and its work is held, or gathered and not landed. Whichever is merged second has to be joined with the other |
| A large walk | warning | Its scope has more than 12 paths |
| One after another | hint | A walk of another epic that is approved or under way changes the same files, or one that can be approved would. The desk never runs the two at once, and the second starts from what the first has made, if both are for one branch |
| Tests and programs beside the scope | hint | A file outside the scope names a program that the scope covers. Tests come first, then the files that name most of these programs, 12 at most |
| The design | hint | The repo has `docs/high-level-design.md`, and the scope leaves it out |

A program is named by its path, or by its file name alone where the repo has no other file of that name; one in Python also by the module that others import. A command runs its first word, or what an interpreter such as `sh` or `python3` is given to run. Only the first part of a command is looked at, and those it is piped into, since what comes later may run what the first part has made: in `make && ./build/films`, nothing can be said of `build/films`. A path that is absolute, or has a variable or a pattern in it, is left alone, and so is what a command merely reads.

Of the walks of other epics that change the same files, eight at most are named to one walk, those with work that waits first. Agents can have many drafts open, and the desk compares all of them while the page waits.

**An epic whose walks change the same files** and that lands each walk by itself gets one more line, on the epic and not on a walk: that these could land together, where they would be built on each other and reviewed as one. The owner chooses how an epic lands on the draft.

Reading a repo takes time, so the desk does it beside its other work and keeps what it found for that commit and that card. Where no walk could start, it looks again every half minute, since that can be put right without a new commit. A repo that git cannot search in 20 seconds gets no hints, and the draft says so.

## Checks that are tried

A card says of each of its checks whether it passes or fails on the code as it is today. That can be tried, and the hands do.

| The card says | It | Finding |
|---|---|---|
| `passes` | passes | none |
| `passes` | fails | warning: the tests are not green, or the command is wrong. For a card that waits on walks that are not merged it is a hint, since what it tests may come with them |
| `fails` | fails | none, unless it ended with 127, by which a shell says that it did not find a command, and runs no file from the walk's scope, which may be what is not there yet. Then it is a hint: that proves something only where the walk brings the command |
| `fails` | passes | warning: it passes without the walk, so it cannot show that the walk did anything |
| either | takes longer than five minutes | warning |

**The try** is run as well, for what the owner is asked to rely on later: whether the command starts at all today, and what it says. It has no right outcome before the walk, so it never makes a warning. The page shows how it ended, and does not mark a failure as a fault.

**When.** A card's checks are tried when it is posted or has changed, and again when its branch has moved, at the earliest ten minutes after the last time. They are tried on the machine that the card names, one card at a time on each. While nothing is heard from a machine (Runner), its cards are said to wait for it, and nobody waits for how their checks end. Only cards that can be approved are tried. One that the hands were given three times, and nothing was heard of, is left alone until it or its branch changes: its commands may be what ends the hands.

**What comes of it** is reported by the agent account, so it is that account's word. The commit is the desk's own, which gave out the branch. An agent could write a card whose checks lie, and could as well write one with no checks. The owner's own look at the work, and the reviews, are what a walk is held to later.

### The closed room

A draft's commands are run before the owner has seen them. The agent account could run them in a session just as well, but there Claude Code would judge each one, and here nobody does. So each runs in a room of its own that has in it only what is named here:

- `/usr` and `/etc` to read, with the links into `/usr` that a system has at its top, and a `/proc` and `/dev` of its own. No other folder of the machine is there: not the home folders, nor `/run`, `/var`, `/srv` or a mounted disk. So nothing can be reached that is not thought of here, such as the socket of a database or a disk that is mounted while the command runs, which would be there to write even below a folder that is only to be read;
- a fresh clone of the branch, in the place where the walk's own would be, and an empty `/tmp`. Both are in memory, hold two and one GiB, and are gone with the room. The clone reads its history from a copy outside that the room cannot change, so that git, which runs what a repo tells it to, is never run outside on anything that a command has touched;
- no network but the loopback address, no sight of other processes, nothing of the environment of the hands, and at most 1024 processes;
- at most five minutes for each and fifteen for a card, the lowest claim on the processor, and a place before the owner's services among those that are ended when memory runs out. systemd gives everything that the hands run that place, sessions too, and a command cannot take it back.

Each check starts from the branch as it is, so one cannot lean on what another has built.

`bubblewrap` makes the room, a small program that Debian and Fedora ship and that needs no root. Where it cannot, as on a system that lets no ordinary account make a namespace, or where the files of the branch do not fit, no check is tried, and the page says why.

A check that needs the network, a real service, the owner's files or a program that is installed in somebody's home folder cannot pass there. The page says where checks are tried, and the skill for posting tells agents to write checks that need none of these.

## Numbers for new specs

Two walks that each add a requirement to the same spec file would give it the same number, when the second starts before the first is merged. That happens where the first is held.

So a walk is given its own numbers when it starts. For every file in its scope whose name ends in `-specs.md`, and for each prefix of the IDs in it, it gets the next 40 numbers that are free: above the highest one in the file, and above the last one given to a walk of an open epic that has started in this repo and is not merged. The walk's session is told them with its card, and its `started` event keeps them.

## What the owner signs

The statement of an approval says what the preflight had shown (Approval):

| Value | When |
|---|---|
| `warned` | There was a warning for this walk |
| `clear` | The repo was read, every check was tried, and there was no warning |
| `none` | Something was not known yet, or could not be found out |

The preflight says nothing of an addendum, and its statement has `none`: the walk's own session is in the middle of the work and knows more.

## In the record

| Event | Adds |
|---|---|
| `tried` | `of`, the SHA-256 of the card; `commit`, what it was tried on; `checks`, for each in the card's order how it `ended`, a status or `null` when it ran out of time, and what it `said` last; `try`, the same for the try, or `null` |

It changes no state. It is written when a card is tried for the first time, and after that only when something ended in another way than before, so that a draft that waits for weeks does not fill the record.

What is read from the repo is worked out anew when it is needed, and is not in the record.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who hears of a file that may be missing | The agent that wrote the card | The owner, as a warning | Tried on 114 walks that had gone through and on those that had failed: the hints named 9 of the 14 files that failed cards had lacked, and on the other cards 19 of the 716 files that they named were changed. An owner who is shown that on every draft stops reading. |
| Which files are named | Those that name a program in the scope, and the high-level design | Also every document that names a file of the scope; also every place that holds a name from the card's text; tests that hold the number of specs | On the same walks, documents and names from the text added over a thousand files and next to no right ones, and the numbers found the tests that the first rule finds. |
| What makes a walk large | The number of paths in its scope | The length of the card's text; a model's guess | Of what a card has before the work, the number of paths went furthest along with the size of what was built. In past walks serious faults that were found late were many times as common in the largest quarter as in the smallest. |
| Where checks run | In a closed room under the agent account | In the walk's own session, at its start; as another account; without any walls | By the time a session runs, the owner has approved. Another account would be a fourth to look after. Without walls a draft could do what no session may. |
| What makes the room | `bubblewrap` | systemd's sandboxing of a service; `unshare` and a script; a container | systemd would need another service and account. A script of our own would be a sandbox of our own. A container needs an image. |
| What is in the room | What is named | The whole system, to read and without what is known to be private | A list of what is left out is never complete. A socket below a folder that is only to be read still answers, and a disk that is mounted later can be written to. |
| Where the clone is | In memory, one for each command | On disk, one for a card | A command could fill the disk that the record is on, leave folders that nothing can remove, and write what git would run outside. |
| Unproven cards | Approvable | Refused until the preflight is clear | The owner decides. A check may need what the closed room does not have. |

## Open Questions & Future Decisions

### Deferred
1. Whether the hints and warnings make walks fail less often. The record holds what an owner was shown and what became of the walk, so it can be counted later.

## Relies on

- Cards, their checks and the try, scopes, states and events (`docs/intent/work/record/record-design.md` § A post, § Events, § States; WORK-RECORD-008, WORK-RECORD-016, WORK-RECORD-020). Pinned by `tests/test_preflight.py`.
- Which walks never run at once, and what a walk starts from (`docs/intent/work/runner/runner-design.md` § Starting a walk; WORK-RUNNER-002). Pinned by `tests/test_preflight.py`.
- The bundle of a branch that the desk gives (`docs/intent/work/runner/runner-design.md` § Starting a walk; WORK-RUNNER-003). Pinned by `tests/test_preflight.py`.
- `bwrap` and its options (https://github.com/containers/bubblewrap). Pinned by `tests/system/inside.py`, which has a check tried on each system.

## References

- `docs/high-level-design.md` § What an owner does, and what agents do
