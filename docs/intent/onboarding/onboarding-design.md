---
parent: high-level-design
prefix: ONBOARD
---

# Onboarding

## Context and Design Philosophy

`lid-homelab interview` asks the owner about their lab and writes their lab repo from the answers. Every later part rests on that repo: agents read it at the start of each session, walks change it, and it is where an owner looks up why something is there.

It is a questionnaire with fixed questions. No model is asked, so it needs no login, and nothing but the owner's own program runs with the owner's rights. What it cannot do is notice an answer that misses its question. So where the rest depends on whether there is something at all, it asks that first and takes only yes or no. And it keeps every question the owner could not answer, so that the gaps are in the repo and an agent or the owner can close them later.

The words in the repo are the owner's. The interview puts them in their places and does not improve them.

## What it does

The owner runs it from a terminal, with no root rights:

1. It checks that it can finish, before it asks anything (*What it refuses*).
2. It offers to look at what the machine runs.
3. It asks its questions, and keeps each answer as it is given.
4. It shows all answers. The owner can answer any of them again.
5. It writes the lab repo with one commit, and says what to do next.

## The look

The look is read-only, uses the owner's account and never `sudo`, and is skipped when the owner says no. What it reads:

| What | From |
|---|---|
| The system, its processors and memory, whether it is a virtual machine | `/etc/os-release`, `/proc`, `systemd-detect-virt` |
| Disks and network shares that are mounted | `/proc/self/mounts`. How full a disk is, is read for local ones only: asking a share whose server is gone can hang for good. |
| Services, timers and sockets | `systemctl`, for the system and for the owner's account |
| Ports open to other machines | `ss`, which names the place in systemd's tree of what holds each. A firewall is not asked, and the repo says so. |
| Containers | `docker ps` and `podman ps`, where these are installed. podman makes folders in the owner's home when it is first used, so it is asked only where they exist, also when it goes by docker's name. |

A program that is missing, fails or takes longer than ten seconds is one thing the look could not see. It says so, on the screen and in the repo, since an owner would take silence for "there is nothing". Without root it cannot see another account's containers. The repo says that too.

A machine runs dozens of services that nobody chose. The interview asks about those that somebody probably did, whether they run or have failed:

- every container, except one that ended well or was never started;
- a service, timer or socket whose file somebody put in `/etc/systemd/system`, among podman's service files, or in the owner's own folders for these;
- a service or socket that came with a package and listens on a port open to other machines, unless it is plumbing: ssh, time, name lookup, network set-up or the container programs themselves.

This package's own services are left out. **What another account can choose is not taken for a fact.** The agent account can run a service under any name in its own part of systemd's tree, listen on ports, and mount folders of its own. So a port belongs to a service only where the system's systemd or the owner's says so; any other is "a program of the account" that holds it. Mounts made by other accounts are left out. The names that remain are cut to plain characters before they are shown or written.

## The questions

Enter alone means "I don't know", except in a list, which it ends. So do those words themselves, and others like them. `-` means none, and so do words such as "none", "nobody" and "never" where that is an answer. An answer is one line. Before the first question the interview says that agents will read the answers, so that no password belongs in them.

| Part | Asked |
|---|---|
| The lab | What it is for. Who uses it besides the owner. |
| The machine | What it is and where it stands. Whether anything on it can be reached from the internet, and after a yes, what and how. |
| Services, one by one | What it is for. What happens when it is down for a day. `-` leaves the service out. Then any that the look did not find, by name. |
| Data that must survive, a list | What it is and where. Whether there is a copy, and after a yes, where, and when something was last got back from it. |
| Rules, a list | What agents must never do here, whatever they are asked. |
| Next, a list | What the owner would like the lab to do. |

**Whether comes before what.** "Where is its copy?" takes "still to come" for a place, and the design then speaks of a copy that does not exist. A question that is answered with yes or no cannot be missed like that: anything else is asked again. A question that is easily taken for another one gives an example of an answer.

An answer with a character that cannot be seen is refused, by the same check as a post (Record), but for the joiners that some scripts are written with.

Each answer is kept at once in `interview.json` in the state folder, which only the owner can read. Ctrl-C, Ctrl-D or a lost connection therefore loses at most the line being typed: the next run goes on at the first question without an answer. The file is removed once the repo is written. When the owner answers something again at the end, what is kept stays as it was until the new answers are complete. The repo is written on a typed `yes` and not on Enter, which a pasted text may hold.

One interview runs at a time, since two would each write over the other's answers.

## The lab repo

It is made in `paths.lab`, on a branch `main`, with one commit in the owner's name:

| File | Holds |
|---|---|
| `AGENTS.md`, with `CLAUDE.md` a link to it | What an agent has to know in every session: whose lab this is, the owner's rules, how changes are made, and LID's own directives |
| `docs/high-level-design.md` | What the lab is for and who uses it, the machine, each service, the data that must survive, what is wanted next, and the open questions |
| `docs/found.md` | What the look saw, with its date, and what it could not see. Only where a look was made. |
| `.gitignore` | What programs leave behind when they run, such as Python's compiled files. A walk runs its tests before it commits, and work that holds a file nobody can read is held. |

**The rules are in `AGENTS.md`.** Claude Code reads that file by itself in every session. It is also a file that tools obey, so work that changes it is always held for the owner (Runner): no walk can loosen a rule unseen.

**Every question without an answer is in *Open Questions*,** worded so that it can be understood without the interview. So is every kind of thing the look could not see, data without a copy, and a copy nothing was ever got back from. In the text, the place where the answer would stand says that it is not known yet.

**A service gets a design node of its own when a walk first changes it.** Until then its entry in the high-level design is all there is. A folder per service, filled with headings and nothing under them, would look like a design and hold none.

**What was found is kept apart from what is meant.** `docs/found.md` is a picture of one day, says so, and is not kept up to date.

**LID's directives come from the installed LID,** out of the template that it gives to its own set-up skill, with the mode Full and the version the package names. The interview reads and fills the template before it asks its first question, so that a template it does not understand costs the owner nothing.

The files can be read by every account, as those of a merge can (Runner). git runs without the owner's hooks and commit signing. It uses the name and address that the owner has given git. Without these it uses the owner's name from the config file and an address at `localhost`.

When something fails while the repo is written, the interview takes away what it wrote and keeps the answers. Finally it checks the repo as the desk will, says where it is and how many questions are open, and gives the next steps: read the design and correct it, start Claude Code in the repo, say what is wanted, and approve on the page.

## What it refuses

- To run as another account than the owner's, root included. The repo would belong to the wrong account.
- To run without a terminal.
- A lab folder that holds anything, or is not a folder. Where it is a lab repo already, there is nothing left to do. It never adds to or writes over what is there. Only where all that is there is what an interview writes, with no commit yet, does it say that the folder may be emptied.
- A lab folder that the owner cannot make or write. It gives the command that makes one.
- A kept draft that it cannot read. It names the file.
- To run while another interview does.

The installer makes an empty lab folder that belongs to the owner, where every folder above it is root's (Install). Elsewhere, such as in the owner's home, the interview makes it.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who asks | A fixed questionnaire | A conversation with an agent, as the owner or as the agent account | As the owner, the agent would have all the owner's rights before a single rule is written down. As the agent account it sees less, and the owner would have to check everything it writes. |
| Looking at the machine | Offered, without root | Not at all; with `sudo` | Owners forget what they run, which is why they are here. What root would add is little, and it would be the first thing the package asks of a new owner. |
| A question without an answer | Kept as an open question | Asked until answered; left out | Knowing what one does not know is a goal of the package. A forced answer is a guess that later reads as a fact. |
| Where the rules stand | `AGENTS.md` | The high-level design; a file of their own | An agent has to have them in every session, whether or not it looks for them. |
| Design nodes at the start | None | One for each service | They would be empty (above). |
| An answer that misses its question | Prevented, by asking for yes or no first | A model that reads the answers; words that are looked for | The interview needs no login, and is run before there is one. A list of words finds the slips somebody thought of. |
| The answers | One line each, corrected at the end | Going back at any time; an editor | One rule to learn. The repo is the owner's to edit afterwards. |
| A lab repo that is there already | Refused | Merged into; asked about | An owner who has one does not need the interview, and nothing they wrote is at risk. |

## Open Questions & Future Decisions

### Deferred
1. More than one machine. The questions name one, as the first release does.
2. A second look later that shows what has changed since. It belongs with the monitoring of the second release.

## Relies on

- Who the owner is and where the folders are (`config` § The file; CONFIG-001). Pinned by `tests/test_interview.py`.
- An empty lab folder that belongs to the owner (`install` § What it does; INSTALL-066). Pinned by `tests/system/inside.py`.
- The check for characters that cannot be seen (`record` § A post; WORK-RECORD-007). Pinned by `tests/test_interview.py`.
- What the desk needs of a lab repo, and that work on `AGENTS.md` is held (`runner` § Taking work back; WORK-RUNNER-004 and the files that tools obey). Pinned by `tests/test_interview.py`.
- LID's instruction-file template, at the version the installer names (https://github.com/jszmajda/lid, `plugins/linked-intent-dev/skills/update-lid/references/agents-md-template.md`). Pinned by `tests/system/inside.py`, which fills the real one.

## References

- `docs/high-level-design.md` § Two repos, § Target Users, § Goals, § Nothing that decides is writable by the agent account
