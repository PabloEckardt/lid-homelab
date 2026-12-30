---
parent: work
prefix: WORK-DESK
---

# Desk

## Context and Design Philosophy

The desk is the owner's service: the one program that writes the record. Everything else asks it. It trusts what the system tells it about who is asking, and nothing that the asker says about itself.

It is one process that handles one change at a time, so two requests can never act on the same state. A request that waits for something to happen does not hold up the others.

## The service

`lid-homelab-desk.service` is a system service that runs as the owner's account, starts at boot and is started again when it fails. It counts as started once it listens, so whatever is started after it can ask it at once. Its socket is `/run/lid-homelab/desk.sock`, in a folder that the system makes for it, owned by the owner, that others can enter but not write. So no other account can put a socket of its own in its place.

## A request

A program connects, sends one line of JSON and gets one line of JSON back. A request that hands in work, and an answer that gives a branch, carry a bundle after the line, whose length in bytes the line states. One connection carries one request.

- A line is at most 1 MiB and a bundle at most 512 MiB. What is longer is refused before it is read.
- A request that has not arrived in full within 30 seconds, or a bundle within 10 minutes, is dropped.
- At most 32 connections are open for each account, so that the agent account cannot keep the owner out. Requests of other machines come in under the agent account as well; those of each machine are counted by themselves, 12 at most.
- An answer has either `ok` and what was asked for, or `refused` with a list of reasons.

## Who may ask for what

The account at the other end is read from the socket (`SO_PEERCRED`), never from the request.

| Request | Agent account | Owner's account | Does |
|---|---|---|---|
| `post` | yes | yes | Posts an epic, a draft |
| `revise` | yes | yes | Gives an epic a new version of its post, made from the revision that is named (Record). It counts as an agent's, whichever of the two asks |
| `show` | yes | yes | Gives the epics, or one, with their states and events, and the machine of each walk |
| `follow` | yes | yes | Waits until the owner does something with an epic, after so many of its events, and gives the epic |
| `next` | yes | no | Waits for something the hands have to do, and gives it (Runner) |
| `card` | yes | no | Gives what a walk's session is told, as it is now (Runner) |
| `take` | yes | no | The same, with what the walk starts from or merges with, for one that is ready or running (Runner) |
| `started`, `failed` | yes | no | Says that a session began, or that a walk cannot go on |
| `ask` | yes | no | Asks the owner a question |
| `amend` | yes | no | Proposes an addendum to a walk's card (Record) |
| `hand-in` | yes | no | Hands in a walk's finished work |
| `wait` | yes | no | Waits for the answer to a question, or for what became of the work |
| `to-try` | yes | no | Waits for a card whose checks are to be tried, and gives it with a bundle of its branch (Preflight) |
| `tried`, `untried` | yes | no | Says how the checks ended, or why they could not be tried |
| `note` | no | yes | Adds a note |
| `machines` | yes | yes | Gives the machines of the config, how many seconds ago the hands of each last asked for anything, and whether they have to be updated |

The reader's account may ask for a reading (`to-read`, which waits as `next` does), and say what came of it (`read`, `unread`): Risk. It may ask for nothing else, and no other account may ask for these.

**From another machine** requests come through a door on this one, which runs as the agent account and puts the key that opened it into the request as `machine` (`docs/intent/machines/machines-design.md` § The door). The config says whose key that is. Such a request is answered only when it is one of the config's, only for `next`, `to-try` and what a session or the hands say about a walk, and only about a walk whose card names that machine. One that was taken out of the config is shut out as soon as the desk has started anew.

**`next` holds the number of the form of requests** that the hands speak. It is changed with every change of what a request from another machine or its answer holds. The desk refuses another number than its own, and says so on the page and to `machine list`, since the two machines have different versions of the package.

Any other account is refused, root included: a program running as root has no need to ask.

What is only the owner's, approving above all, goes through the page and not this socket (Page).

**Sessions are not told apart.** All sessions run as the one agent account, and any of them could read another's files, so a secret for each walk would keep nothing in. A session that speaks for another walk can spoil that walk's work. It cannot get more merged than that walk's approval covers.

## Waiting

`next`, `to-try`, `wait` and `follow` are answered when there is something to say, or after 60 seconds with nothing (15 for `next`, whose question changes as sessions do, and for `to-try`), and then asked again. A waiting request can be cut off and simply asked again: what it may change, a walk that is failed because its approval does not hold or a check that is taken up, would come about the same way without it.

## The terminal

`lid-homelab post <file>` posts an epic, and prints what the preflight finds in the repo at once, for which it waits 30 seconds at most. `lid-homelab revise` does the same. `lid-homelab draft <epic>` prints the epic's post with its revision, the state of each walk, the verdict on it with what would make it `auto`, what the preflight found, and what the owner has said since an agent last revised it. With `--wait` it first waits until the owner has done something with the epic since an agent last posted or revised it, which may be so already, or until everything about the draft has been read and tried and something of it is for the agent: a check that ended otherwise than its card says, or a way to make a walk `auto`. It also prints the number of the epic's last event, and `--after <event>` counts from that instead: an answer needs no revision, and an agent that waits again would otherwise be told of the same answer at once. `lid-homelab revise <file> --of <revision>` revises. So an agent that has posted an epic can wait for the owner's word on it and act on that word, for as long as its session lasts, and another agent can take it up later.

## Starting and stopping

At its start the desk opens the record as its writer; when another process has it, it ends with the reason. Once it answers, it takes up any walk in `checking`, since a stop may have cut its check short (Runner). When told to stop it finishes the change it is making and answers no more. systemd tells the desk alone, and not the git that may be writing to the owner's checkout for it.

Nothing that an asker does ends the desk. Connections beyond an account's 32 are turned away before anything waits for the desk's lock, and when it runs out of open files it goes on once some are free.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Kind of service | A system service with the owner as its user | A user service of the owner's | A user service runs at boot only with lingering on, which changes how the owner's own services behave. |
| One request, one connection | Yes | A lasting connection with many requests | Nothing to keep in step after either side restarts. |
| Owner's approval over the socket | No | The same verb with a password | The password then has one way in, the page, and one place to get right. |
| Bundles | After the line, with their length | In the JSON as text; a file in a shared folder | Text is a third larger and has to be held in memory whole. A file can change between the check and its use. |

## Relies on

- The record's writer, events and states (`record` § Events, § Storage; WORK-RECORD-020, WORK-RECORD-045).
- `SO_PEERCRED` gives the account that connected (Linux: https://man7.org/linux/man-pages/man7/unix.7.html).

## References

- `docs/intent/work/work-design.md` § The line between the two accounts
