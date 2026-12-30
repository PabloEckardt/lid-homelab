# High-Level Design: lid-homelab

## Problem

People run homelabs from memory. A service is installed one evening, a port is opened to make it work, and a year later nobody can say why the port is open, what depends on it, or what breaks if it closes. The lab grows until its owner is afraid to touch it.

Coding agents make growth cheap and make this worse. An agent will install, configure and expose things faster than its owner can follow, it does not say when it is out of its depth, and it leaves behind a result without the reasons for it.

Linked-Intent Development (LID) answers the first half: every change goes from design to requirements to tests to code, and the reasons are kept. Used by hand it asks for its user at every step, which is too slow for a hobby and spends the same attention on a typo as on a firewall. And LID ends at code. It says nothing of the step that matters most in a lab, which is changing a running machine.

## Approach

lid-homelab is a package that sets up a homelab run this way on one Linux machine, its *main machine*, and gives its owner a repo of their own that describes the lab. The owner says what they want. An agent designs and builds it under LID. The package decides how much of the owner's attention each change needs, carries the change out on the machine only when it is allowed to, and records why.

The owner's other repos, and other machines that lend their processors to agents, can join. What decides stays on the main machine.

### The unit of work is a walk

A *walk* is one change taken through LID, from design to code, by one agent session. An *epic* is something the owner asked for, in their words, with the walks that deliver it. Nothing runs that does not belong to an epic the owner approved, or to a policy they signed (*Approval*, below).

**A draft is talked over until it is signed.** An epic is posted as a draft. The owner sees it as a picture: its walks, what each waits on, how risky each is, how it will be reviewed and what is still open. They answer questions, change it or send it back in place, and it becomes binding only by their signature. What was signed never changes by itself.

**A card is tried while it is a draft.** Most walks that fail could have been told beforehand. So the package looks for files that a card forgets, for other work on the same files and for a walk that is too large, and runs the card's own checks on the code as it is today, in a room where they can touch nothing. What it finds goes to the agent that wrote the card, and what stands in the walk's way to the owner as well. It refuses nothing.

**A walk that needs more than its card allows asks for it.** It proposes an *addendum*: exactly what would differ, and why. The owner signs that difference, and the walk goes on with its work kept. One is signed for each card. A walk that fails again gets a new card, and the rest of its epic is left alone.

**Walks can land together.** Work normally reaches the owner's branch walk by walk. Where walks build on the same files, their epic can be made to *land together*: the walks share one tree, one after another, and what they made is reviewed, tried and added as a whole.

### Risk decides who drives

Every walk gets a *verdict*: `auto`, where an agent carries it through, or `manual`, where the package recommends that the owner drives it and inspects each step. A verdict comes with its reason in a sentence. It is a recommendation: the owner may override it either way, and the override is signed and recorded with the verdict it replaced.

A `manual` verdict on a card also says what would make it `auto`: a question that the owner can answer on the draft, a risky part that can be a small walk of its own, or something that is missing, such as an undo. What the fixed rules find stays with the owner, and then the most that can be done is to split it off.

A verdict is reached three times, each on firmer evidence: on the walk's card when it is posted, on the actual diff before it merges, and on the exact commands before they are applied. A walk whose risk rises on the way stops and waits for the owner.

Fixed rules come first. A walk is `manual` when it deletes data, or touches storage, the network or remote access, secrets or logins, root's rights, public exposure, backups, firmware or power, or money; when it has no tested undo; or when it changes the rules themselves. A model then reads what the rules passed, under an account of its own that can do nothing else, and it can only raise the risk. When it is unsure, fails or cannot be reached, the verdict is `manual`.

### Care follows what is at stake

How closely a walk is reviewed is a matter of its own, beside who drives it. There are four kinds of review, from a light one for documents to one that attacks the change as an enemy would. A repo with its own skill for doing changes can bring its own reviews instead. Rules on the paths a walk may change propose the kind, because guesses made beforehand turned out to be poor, and the owner signs it with the walk. The models that build and review are chosen and signed in the same way.

Every walk leaves a report of one page in the repo it changes, in plain words: what changed, who looked at it and what they found, what was tried, and what nobody checked. An owner who does not read code judges a walk by it, and so does whoever comes back to the change in a year. It is the agent's own word on its work, and is shown as that.

### Applying is a step of its own

A merged walk has changed a repo, not the machine. *Applying* it is a separate step with its own verdict. A walk that changes the machine ships the commands to run, a check that says whether the result is healthy, and an undo. A small helper that runs as root carries out exactly the commands that were approved, runs the check, and runs the undo when the check fails.

### Agents run as someone else

Agents work under their own account, with no root access and no way to write what decides about them. Judging risk only matters if an agent cannot step around the judgement, and an agent sharing its owner's account always can.

## Target Users

- **The new owner.** Has a spare machine or a VM, can follow a README and use a terminal, and has not used LID. Wants a working lab without first learning a method, and wants to understand what they end up with.
- **The established owner.** Has services already running and is losing track of them. Wants to describe what exists, then grow without breaking it.
- **The agent.** Starts each session knowing nothing. Needs the lab's design, its rules and its limits readable in a few minutes.

## Goals

- A person who has never seen the project gets from a blank VM to a running service with only the README.
- For any service or file the package put on the machine, one command shows the request, the design, the verdict and the approval that led to it.
- No change the rules call risky is applied without the owner's own decision on that change.
- The owner can say what they do not know about their lab, because the package asked and wrote the gaps down.
- Low-risk work costs the owner one approval per epic, and costs fewer tokens than risky work.
- Taking the package off the machine leaves the services and the owner's repo working.

## Non-Goals

- **Not a configuration management system.** It does not model every package and file on a machine the way Ansible or NixOS does. A lab may use those, and a walk may write for them.
- **Not a sandbox for hostile code.** It keeps a well-meaning agent that is wrong from doing damage. It does not promise to hold a determined attacker who controls the agent.
- **Not a dashboard or a monitoring suite.**
- **Not a replacement for LID.** It pins a released version and does not fork it.
- **Not for several owners.** A lab has one person who approves.
- **Not a cluster.** Another machine runs agents' sessions and nothing else. It holds no record, decides nothing, and is not changed by an apply.

## Tenets

Listed in priority order: when two conflict, the higher one wins.

1. **Unsure means manual.** A wrong `manual` costs minutes and a wrong `auto` can cost the lab. The opposite would be to let work through unless something is clearly wrong.
2. **The owner decides, and the record says why.** The package recommends, and every decision is kept with its reason. The opposite would be a package that enforces its own judgement.
3. **Attention and tokens go where the risk is.** Small safe changes get a light process on purpose. The opposite would be the same care for everything.
4. **Plain parts.** Python's standard library, text files, systemd and ssh before any service or dependency, so an owner can read and repair all of it. The opposite would be to adopt a stronger tool wherever one exists.

## System Design

```mermaid
graph TD
  O[Owner] -- request, approval --> P[Page]
  P --> R[(Record)]
  A[Agent session, own account, on any machine] -- asks, hands in --> R
  R --> K{Risk}
  K -- auto, approved --> RUN[Runner]
  K -- manual --> O
  RUN --> A
  A -- merged walk --> K
  R -- approved commands --> H[Apply helper, root]
  H --> M[The machine]
  W[why] -. reads .-> R
```

### The repos

- **This one**, the package: the programs, their design, and the skills the agents load. It is public and holds nothing about any real lab.
- **The owner's lab repo**, made by the first-run interview: a LID project whose design tree describes the owner's machine, services, rules and open questions. It is private to them. Updating the package never edits it.
- **Other repos of the owner's,** where they have some that agents are to work in. The config names each, and a walk's card names the one it is for. A repo that has its own way of building and landing changes keeps it.

### Design tree

| Node | What it covers | State |
|---|---|---|
| Config | `docs/intent/config/`: the one file that holds everything that differs between labs, and the checks on it. Owns `CONFIG`. | Built |
| Privacy | `docs/intent/privacy/`: the scan that keeps real people's details out of this public repo. Owns `PRIVACY`. | Built |
| Install | `docs/intent/install/`: one command that sets up a fresh Debian or Fedora machine, and its removal. Owns `INSTALL`. | Built |
| Work | `docs/intent/work/`: the record of epics and walks, approval, the runner that starts sessions, and the owner's page, which shows epics, walks, approvals and what waits for the owner in any browser over ssh. A sub-HLD that roots `WORK`. | Built |
| Onboarding | `docs/intent/onboarding/`: the first-run interview, which asks the owner about their lab, and the lab repo it writes. Owns `ONBOARD`. | Built |
| Apply | `docs/intent/apply/`: the change that a walk ships for the machine, reading and signing it on the page, and the root helper that carries it out and takes it back. Owns `APPLY`. | Built |
| Machines | `docs/intent/machines/`: other machines that run agents' sessions for the main one, how one is added, and what it can ask for. Owns `MACHINES`. | Built |
| Risk | `docs/intent/risk/`: the rules, the model's reading, the verdicts on a card, on work and on a change, and how good they are on labelled cases. Owns `RISK`. What a good score opens is still to be designed. | Built |
| Why | `docs/intent/why/`: the command that tells the trail from a service, a file or a port back to the request behind it. Owns `WHY`. | Built |

### Accounts

| Account | Runs | May write |
|---|---|---|
| The owner | The page, the runner, and the rules of the risk check | The record with its verdicts, approvals, their lab repo |
| The agent account | Agent sessions | Its walks' working trees |
| The reader's account | The model that reads for risk, with no tools | Nothing but its own login |
| root | The apply helper and the installer | The machine, the config file |

## Key Design Decisions

### Nothing that decides is writable by the agent account

The config file, the record, the approvals, the risk rules and the trusted key are owned by the owner or by root, and the agent account cannot write them. An agent reaches the record only by asking the package's own programs. This binds every node that holds something a decision rests on: Config, Work, Apply and Risk.

The same goes for the programs that decide. They are started by the owner or by root, and in Python's isolated mode, so that neither the folder they are started in nor the environment changes what they load. What a program reports from inside a process an agent started is that agent's word and decides nothing. This binds every node that has a program.

The alternative is one account for owner and agents, with a hook in the agent's tool that refuses certain calls. It is easier to install, and it catches drift, but a hook that reads a command's text misses what it does not recognise.

### Everything that differs between labs is in one checked file

No program names a user, a path or a port of its own. Each reads them from the config file through one loader that refuses a file it does not fully understand. This binds every node that has a program. The alternatives were environment variables, which any session can change for the programs it starts, and settings beside each program, which drift apart.

### A package beside the lab, not a template to fork

The owner's repo is generated once and is theirs. A template repo that owners fork is simpler to publish, but each update of the package would then arrive as a merge into documents the owner has rewritten.

### Only what one owner needs to change their lab is bundled

A part belongs in the package when an owner needs it to ask for a change, approve it, have it run, undo it, or find out why it is there. That gives the page for epics, walks and approvals; the record and the runner behind it; the skills the agents load; the apply step; the risk check; and `why`. LID and Claude Code are installed at released versions and not copied in.

Services an owner may want, such as file sync, a git server or home automation, are what labs are built of and stay out. So does a merge queue: it earns its keep where many checkouts land changes on one branch at once, and here the desk lands one walk or one epic at a time. Serving models locally stays out too, because it depends on the owner's hardware.

### Approval is per epic, with an optional policy

The owner approves an epic once and its `auto` walks run. An owner may also sign a *policy*: for named repos and until a stated date, walks with an `auto` verdict start without asking. It is off until signed and can be revoked at any moment. A `manual` verdict is never covered by it. Approving every walk was rejected because approvals given by habit stop being decisions.

### Calibrated before trusted

Until the risk check has been measured against labelled walks, a held-out set of dangerous ones among them, and has missed none of the dangerous ones, every apply is `manual` and no policy can be signed. The share of safe walks it wrongly calls risky is published with each release.

### What is signed says everything that was decided

A signature covers the exact card, who drives it, the verdict the owner was shown, the kind of review, the agent tool, the models and how the work lands. So the record can later tell what the owner agreed to without guessing at defaults of that day. This binds Record and Approval. A form of statement, once used, can always be read: old records are read as they are and never converted, since a converted card is not the one that was signed.

### One machine decides, others may work

The record, the page, the approvals and the risk check are on the main machine alone. Another machine runs sessions, reached over an ssh key that can do nothing but ask the main machine for work and hand it in. A lab whose machines each hold a part of the record would need them to agree, and an owner would have several places to look and to guard.

### One agent tool at a time

Claude Code is the tool that is supported. Each agent tool differs in how it starts, how it is trusted and how it is stopped, and each has to be tested. An approval names its tool, so that another can be added without a new form.

### Approved on the page and nowhere else

The owner approves by reading the draft on the page and typing their password there. A grant typed to an agent in conversation was considered, because it is quicker. It leaves no record of what was agreed, and an agent could claim one.

### Design follows building order

A node is designed when it is about to be built, and the tree above names the rest. Designing all of them first would fix decisions about later parts before the earlier ones had tested them.

## Success Metrics

- Someone other than the author completes the release test: blank VM, running service, a risky change caught, a successful undo, using only the README.
- **Falsification signals.** The package is not working if any of these hold:
  - a change on the fixed list was applied without the owner's decision on it;
  - an owner cannot find out why something is on their machine;
  - owners sign a policy and stop reading verdicts because too many safe walks are called risky;
  - epics are trashed and posted anew because a draft could not be put right in place.

## References

- LID: https://github.com/jszmajda/lid, version 1.5.0.
- The discussion this project started from: https://forum.level1techs.com/t/ai-driven-homelab-using-lid/261601
