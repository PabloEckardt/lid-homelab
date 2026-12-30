---
parent: high-level-design
prefix: CONFIG
---

# Config

## Context and Design Philosophy

The config file holds what differs between one lab and another and is read by the package's programs: accounts, folders and a port. It is a small file on purpose. What the owner's lab is made of, and why, belongs in their lab repo, where people and agents read it.

The file decides which account agents run as and where the record lives, so whoever can write it can move the ground under every approval. It belongs to root, and the loader refuses it otherwise.

A program that cannot be sure what the file means does not start. A misspelt key that is silently ignored leaves a default in force that the owner believes they changed.

## The file

`/etc/lid-homelab/config.toml`, in TOML, read with Python's `tomllib`. `config.example.toml` at the root of this repo is a complete, valid example.

| Key | Meaning | Default |
|---|---|---|
| `format` | The version of this file's layout. `1` is the only one. | required |
| `owner.name` | What the page and the agents call the owner | required |
| `owner.account` | The owner's login account | required |
| `agent.account` | The account agent sessions run as | `lidagent` |
| `reader.account` | The account that the model which reads for risk runs as (`docs/intent/risk/risk-design.md` § The reader) | `lidreader` |
| `reader.model` | That model, by the name Claude Code takes | `claude-sonnet-5-6` |
| `paths.lab` | The owner's lab repo | `/srv/lid-homelab/lab` |
| `paths.work` | Where walks' working trees are made, the one folder of the three that the agent account writes | `/srv/lid-homelab/work` |
| `paths.state` | The record, approvals and verdicts | `/var/lib/lid-homelab` |
| `repos.<name>.path` | Another repo of the owner's that walks may be for, under the name that cards use. `lab` is always `paths.lab` and takes no path | |
| `repos.<name>.security`, `.precise`, `.light` | Paths of that repo, or of `lab`, that ask for this kind of review (`docs/intent/work/review/review-design.md` § Which one a walk gets) | none |
| `repos.<name>.skill` | A skill in that repo that tells sessions how to do a walk there (`docs/intent/work/ways/ways-design.md` § Its own skill) | none |
| `repos.<name>.prepare` | A command that makes a fresh copy of that repo ready to work in, which sessions run first (§ Making a folder ready, there) | none |
| `repos.<name>.landing` | How the owner lands a branch there. With it the desk puts finished work on a branch of its own and does not merge it (§ Its own landing, there) | none |
| `machines.<name>.key` | The public ssh key with which another machine that runs sessions asks this one, under the name that cards use (`docs/intent/machines/machines-design.md`). `main` is always this machine | |
| `models.driver` | The model proposed for the driver of a walk, by the name the agent tool takes (`docs/intent/work/work-design.md` § Terms) | `opus` |
| `models.reviewer` | The one proposed for the reviewer | `opus` |
| `models.worker` | The one proposed for the worker | `sonnet` |
| `models.final` | The one proposed for the final reviewer | `opus` |
| `models.offered` | The models that the page offers beside those | `["opus", "sonnet", "haiku"]` |
| `page.port` | The port on the owner's own computer that ssh leads to the page (`docs/intent/work/page/page-design.md` § Reaching it) | `8765` |

### Another machine's file

On a machine that only runs sessions for the main one, the same file has a table `main`, which says where that is. By having it, the file is one of another machine.

| Key | Meaning | Default |
|---|---|---|
| `main.address` | The main machine's name or address, as ssh takes it | required |
| `main.host_key` | Its public ssh host key, the only one that is accepted there | required |
| `main.calls_this` | The name that the main machine has for this one | required |
| `main.port` | Its ssh port | `22` |
| `main.account` | Its agent account | `lidagent` |

`format`, the owner, `agent.account` and `paths.work` mean there what they mean here. Every other key is refused, since nothing there reads it: an owner who sets a repo or a model on the wrong machine has to hear of it.

## What makes a value valid

- **Accounts** are Linux account names: a lower-case letter or underscore, then up to 31 lower-case letters, digits, underscores or hyphens. None may be `root`, and the three must differ: an agent sharing the owner's account can approve its own work, and one sharing the reader's can judge it.
- **Paths** are absolute, at least two folders deep, and written plainly: no `.` or `..`, no doubled or trailing slash, no control characters. None of the three, nor the config file's own folder, is the same as another or lies inside it, so that a folder the agent account may write never holds the record, the lab repo or this file. This is judged on the text. Whether a path passes through a link on the real machine is for the program that creates the folders.
- **Repos** are named like walks: 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit. Each but `lab` has a `path`, and its path keeps the rules for paths, those on overlapping included: a repo inside the folder that the agent account writes would let an agent choose the programs that git starts with the owner's rights.
- **A repo's skill** is named as Claude Code names skills: up to 64 lower-case letters, digits and hyphens, no hyphen first, last or doubled. **`prepare` and `landing`** are one line of at most 300 characters that can be seen, since they stand in a session's prompt and on the page.
- **Machines** are named like walks, and none is called `main`. No two have the same key, which would leave open who is asking.
- **An ssh key** is an Ed25519 public key as OpenSSH writes it, `ssh-ed25519` and the 68 characters after it, without a comment.
- **An address** is 1 to 253 letters, digits, dots, colons and hyphens and does not start with a hyphen, which ssh would take for an option. The port of ssh is a whole number from 1 to 65535.
- **Lists of paths** hold paths as a card's scope does (`docs/intent/work/record/record-design.md` § A post).
- **The name** is 1 to 100 characters with no control characters and is not blank.
- **A model** is 1 to 100 letters, digits, dots, hyphens, underscores, colons, slashes, `@` or square brackets, and starts with a letter or digit.
- **The port** is a whole number from 1024 to 65535.
- **No other key** is accepted, at any level.

Every problem in the file is reported at once, each naming its key, so that an owner fixes the file in one pass. The exception is a `format` other than `1`: the rest of such a file cannot be judged, so that is the only problem reported.

## Loading

Programs call `load()` and get a value with every key filled in, or an error holding the list of problems. `load()` reads the system path and no other, and neither an option of a program nor an environment variable moves it.

Before reading, `load()` checks that the file and the folder it sits in belong to root and that neither its group nor others can write them, that the file is a regular file and not a link, and that it is no larger than 64 KiB. The checks are made on the opened file, so that it cannot be swapped between the check and the read.

What `load()` returns is worth something only in a process that the owner or root started. An account can make a private view of the machine for the processes it starts itself, and show them any file as root's.

## Command

`lid-homelab config <check|show> [--file <path>]`, where `lid-homelab` is the program `bin/lid-homelab`. It starts Python in isolated mode and loads the package from the folder it lies in itself, so that a file planted in the folder where it is run is never loaded. It has to be run directly: given to a Python that is not isolated, as in `python3 bin/lid-homelab`, it stops before it loads the package, and no module of the package runs a command under `python3 -m`. It uses `/usr/bin/python3`, the one Python a session cannot swap, and says so when that is older than 3.11.

- `check` prints `ok`, or one problem to a line.
- `show` prints every key with its value, each repo's and each machine's among them, and whether the file set it or it is the default, which answers "why is it using that folder?".
- `--file` names another file, for checking one before installing it. Its contents are judged by the same rules, and who owns it is not.

The exit status is 0 when the file is valid, 1 when it has problems or cannot be read, and 2 when the command was used wrongly.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Format | TOML | YAML; JSON; CUE | Python reads TOML with no dependency, and people can write it with comments. CUE checks values in the file's own language, and would add a binary to install for a score of keys. |
| Unknown keys | Refused | Ignored; warned about | A warning from a background program is read by nobody. |
| Moving the file | Not possible for a running program | An environment variable; an option on each program | Either would let an agent session start one of the package's programs against a config of its own. |
| Services | Not in this file | A full inventory here | No program reads them. They are described in the lab repo, and a second copy here would drift from it. |
| The kind of machine | Told by the table `main` | A key that names the kind; a file of another name | A kind that is stated can contradict the rest of the file. |
| Keys that a machine has no use for | Refused | Ignored | The owner believes that a key they set does something. |
| Naming a repo | In this file, by root | On the page, by the owner; found by looking through a folder | It widens where agents' work goes, and is done once for each repo. |
| New keys | Under the same `format` | A new `format` | A file of before means what it meant. An older version that is given a newer file refuses it by the name of the key. |
| Do the accounts exist? | Not checked here | Look them up while loading | The installer checks the file before it creates the agent account. |

## Open Questions & Future Decisions

### Deferred
1. The installer refuses a `paths.work` that is the owner's home folder, holds it, or already holds files the installer did not put there. The loader cannot judge this, because it does not look at the machine.

## References

- `docs/high-level-design.md` § Everything that differs between labs is in one checked file
- `docs/high-level-design.md` § Nothing that decides is writable by the agent account, its rule on isolated mode included
