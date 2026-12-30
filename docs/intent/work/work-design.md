---
parent: high-level-design
prefix: WORK
---

# Work

## Context and Design Philosophy

Work is how an owner hands changes to agents and stays in charge of them. An agent and the owner work out a request and the walks that deliver it, and the agent *posts* them as an epic. The owner reads the draft on the page, puts it right there or has it put right, and approves it. Each walk then runs in a session of its own under the agent account, and comes back as commits that the owner's side checks and merges.

Two failures shape it. An agent that makes up work and starts on it is stopped, because a post is only a draft and nothing an agent can do turns it into more. And an owner who has lost sight of what is going on is given one place that shows it, with what waits for them at the top.

## The line between the two accounts

The owner's account and the agent account share a machine and nothing else. A third account runs the model that reads for risk, and is held apart from both in the same way (Risk). Everything below follows from keeping it so.

- **One program of the owner's writes the record.** The *desk*, a service that runs as the owner, holds the record, serves the page and merges finished work. An agent asks it for things over a local socket, where the system itself tells the desk which account is asking. What an agent may ask for is a short list, and none of it approves, starts or merges.
- **Work crosses the line as data.** A session never works in a repo of the owner's. The desk gives it the branch as a git bundle, a file of commits. The session works in a clone of its own and hands its commits back as another bundle. Git runs programs named in a repo's own settings, so the desk never runs git in a folder an agent can write.
- **The desk believes git and not the agent.** What a walk changed is read from the bundle, and what it would do to the branch from a merge the desk makes itself. The commit it says it started from has to be in what the desk gave it to start from.
- **Nothing the agent wrote runs as the owner on its own.** Some files in a repo are run or obeyed by the owner's tools as soon as the repo is opened: Claude Code's settings and hooks, an editor's tasks, git's own attributes. A walk that touches one is held for the owner to look at before it is merged (Runner).

The desk takes everything that comes from the agent account for hostile: requests, bundles, file names and histories. The high-level design says that the package is no sandbox, and that is about the other side: what a session can do under its own account, such as use the network and the machine's time.

Because of this there is no program that watches an agent's every command. What an agent does in its own folders stays there until the desk takes it, and the desk takes only the work of a walk that was approved and is running.

## Terms

- A *card* is what a walk is to do: its change, why, how it is validated, its scope, and the repo and branch it goes into.
- An epic is a *draft* until the owner approves a walk of it. A *revision* is a new version of an epic's post. A card can be revised as long as no approval stands on it.
- An *addendum* is a change to the card of a walk that is under way or has failed. The owner signs it, and the walk goes on with its work kept.
- How an epic *lands* is how its walks' work reaches their branch: `each` by itself, or all `together`. In a repo that lands its own way, the owner brings it there and not the desk (Ways).
- A repo has a *name* in the config. `lab` is the lab repo. A machine has one too, and `main` is the machine that the desk runs on.
- A walk's *mode* is `auto`, run by an agent on its own, or `manual`, driven by the owner, who attends the session. The owner sets the mode when approving. The verdict on the card (Risk) proposes it.
- An *approval* is a statement, signed with the owner's password, that names an epic, its walks, each walk's card, what the epic was asked for, and what the owner chose for each: its mode, its kind of review, its agent tool and the models for the four *roles*, which are the *driver* that carries the walk out, the *reviewer* of its design, tests and code, the *worker* that builds under the driver, and the *final* reviewer.

## Leaves

| Leaf | Covers | State |
|---|---|---|
| Record | `docs/intent/work/record/`: a post and its rules, its revisions, the events of an epic, the states that follow from them, and how they are stored. Owns `WORK-RECORD`. | Built |
| Review | `docs/intent/work/review/`: the kinds of review, which one a walk gets, and the report it leaves. Owns `WORK-REVIEW`. | Built |
| Ways | `docs/intent/work/ways/`: a repo that has its own skill, its own way to make a folder ready, or its own landing. Owns `WORK-WAYS`. | Built |
| Preflight | `docs/intent/work/preflight/`: what is looked at and tried while a card is a draft, and the numbers a walk gets for new specs. Owns `WORK-PREFLIGHT`. | Built |
| Approval | `docs/intent/work/approval/`: the owner's key and password, what is signed, and when an approval holds. Owns `WORK-APPROVAL`. | Built |
| Desk | `docs/intent/work/desk/`: the owner's service and the socket agents ask it over. Owns `WORK-DESK`. | Built |
| Runner | `docs/intent/work/runner/`: starting a session, taking its work back, merging or holding it, and reaching a session. Owns `WORK-RUNNER`. | Built |
| Skills | `docs/intent/work/skills/`: what an agent session is told about posting an epic and carrying out a walk. Owns `WORK-SKILLS`. | Built |
| Page | `docs/intent/work/page/`: what the owner sees and does in the browser. Owns `WORK-PAGE`. | Built |

## A walk from start to end

```mermaid
sequenceDiagram
  participant O as Owner, on the page
  participant D as Desk (owner's account)
  participant A as Agent session (agent account)
  A->>D: post an epic
  D->>A: the card's checks, to try in a closed room
  D-->>A: what the card may have forgotten
  D-->>O: a draft waits
  O->>D: answers, corrections, or what should be different
  A->>D: a revision
  O->>D: approval, signed with the password
  D->>A: the card and a bundle of the branch
  A->>D: a question, when it has one
  O->>D: an answer
  A->>D: an addendum, when the card does not allow what is needed
  O->>D: the addendum, signed with the password
  A->>D: a bundle of the finished work
  D->>D: check it, then merge or hold it
  D-->>O: merged, or held for a look
```

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who writes the record | One service of the owner's | Every program, with file locks; a database | The agent account must not be able to write it at all, so something has to stand between. A service can also tell the page at once when something changes. |
| How an agent asks | A local socket | A `sudo` rule that lets the agent account run one program as the owner; files dropped in a shared folder | The system vouches for who is at the other end of a socket. A `sudo` rule starts a program of the owner's in an environment the agent partly sets. Files in a folder say nothing about who wrote them until each is checked. |
| How work comes back | A git bundle | The desk fetches from the agent's clone; a shared bare repo both can write | Git's documentation advises against running git in a repo that an untrusted account controls. A bundle is only commits. |
| Holding an agent to its walk | At the desk, when work is handed in | A hook in the agent's tool that judges each command | A hook reads a command's text and misses what it does not recognise, and it has to be kept up with every release of the tool. |
| Who picks auto or manual, the review and the models | The owner, at approval, from what the package proposes | The agent, in the post | An agent has a stake in its own work going through, and in how closely it is looked at. |
| Where a repo's path stands | In the config, under a name that cards use | A path on each card | The desk runs git in that folder with the owner's rights, and git runs programs that a repo's own settings name. An agent that could name any folder could name one it had made. |

## References

- `docs/high-level-design.md` § The unit of work is a walk, § Nothing that decides is writable by the agent account, § Approval is per epic, with an optional policy
- Git on repos that others control: https://git-scm.com/docs/git#_security
