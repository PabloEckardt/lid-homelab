---
parent: high-level-design
prefix: MACHINES
---

# Machines

## Context and Design Philosophy

An owner may have a second machine with more memory, a graphics card, or only time to spare. This lets it carry walks. The main machine keeps everything that decides: the record, the page, the approvals, the risk check and the owner's repos (`docs/high-level-design.md` § One machine decides, others may work). Another machine asks it for work, does the work in an agent's session of its own, and hands it in.

So another machine is trusted with no more than an agent's session is. Whoever holds it can spoil the walks that were given to it, and can read what it is given. They cannot get anything merged that the approval of such a walk does not cover, cannot act for a walk of another machine, and cannot reach anything on the main machine but the desk's answers.

The connection is ssh, which every owner of a homelab has and can read. The other machine connects to the main one and never the other way round, so it needs no open port, may sleep, and may stand behind a router.

## What is where

| | Main machine | Another machine |
|---|---|---|
| Services | desk, hands, reader, root helper | hands |
| Accounts it makes | the agent account, the reader's | the agent account |
| The owner's repos | yes | none; it gets as a bundle the branch, with its history, of each walk that names it, and of each draft that names it, whose checks are tried there |
| Claude Code logins | two | one, the agent account's |
| Applies changes | yes | no |

A card's `machine` says where its session runs, and `main` is the main machine. A change that a walk ships is always for the main machine, wherever the walk ran.

A draft can be posted by any agent, so the other machine can be given a branch of any repo in the config before the owner has approved a thing. On the main machine an agent can read these repos too; an owner who would not have one of them on the other machine should not add that machine. `machine add` says so.

A session elsewhere sees neither the main machine nor its services. A walk that has to look at them, or that writes a change for them, belongs on `main`.

## Adding one

1. On the main machine, `lid-homelab machine invite workshop` prints the command to run on the other. It holds the main machine's address, port and ssh host key, so that the other machine knows from the first moment whom it talks to. Address and port are those that the owner's own ssh session came in on. Without one, or where another is wanted, they are given with `--address` and `--port`; a port that nothing tells is taken to be 22, and the command says that it was.
2. On the other machine, in a checkout of this repo, the owner runs that command: `sudo ./install.sh --main 192.0.2.10 --host-key 'ssh-ed25519 …' --as workshop`. It sets up what the table says (Install), has the agent account make an ssh key that never leaves its home, and prints the command for the main machine, with the public half in it. It also says how to log the agent account in to Claude Code.
3. On the main machine, `sudo lid-homelab machine add workshop 'ssh-ed25519 …'` writes the machine into the config, lets its key in, and starts the desk anew.

The other machine tries once a minute until its key is known, so a minute after the last step it is there. `lid-homelab machine list` tells of each machine when it was last heard from.

`sudo lid-homelab machine remove workshop` shuts its key out, takes the machine out of the config, and starts the desk anew. A walk that is under way there is stuck then, and the page says so; the owner stops it, or adds the machine again. On the other machine `sudo lid-homelab uninstall` takes the package off as it does on any. A machine that was set up anew has a new key: remove the old one, then add it.

**The config is the one place that says which machines there are.** What sshd needs to know is written from it, by these commands and by every run of the installer. An owner may as well edit the config and run the installer; a restart of the desk alone does not reach sshd. `machine add` puts a table at the end of the file, and `machine remove` takes out the lines of that table. Either writes the file only when the result reads as the old config with that one machine more or less, and otherwise says what to edit by hand.

**Each command can be run again.** `add` with a name and a key that the config has already, and `remove` with a name that it does not have, change nothing in the config and bring sshd and the desk in line with it. So one that was stopped half-way is finished by running it once more. When a step of `add` fails, the config and sshd's files are put back as they were, and the machines that worked go on working. Two of these commands, or one and the installer, do not run at once, and only root can hold the lock that sees to that.

**A key that goes, goes first and stays out.** `remove`, the installer and `uninstall` take it out of sshd's file of keys and end the connections before they do anything else. Whatever fails after that, such as an sshd whose configuration has something new in it that would not do, the key is not put back. `remove` then does the steps that are left, and says what went wrong and that it has to be run again.

## The door

The main machine lets another in through its own sshd, as the agent account, with one thing it can run.

`/etc/ssh/sshd_config.d/00-lid-homelab.conf` has a `Match` for the agent account. It takes keys only from `/etc/lid-homelab/machines.keys`, which is root's and which anybody can read, and nothing but keys; allows no terminal, no forwarding of any kind and no file `~/.ssh/rc`; and ends a connection that has been silent for a minute, or for up to three with an older sshd, which counts more slowly. So a key that a session puts into its account's home lets nobody in. In the file of keys each line has `restrict` and one command, `lid-homelab door <key>`, which runs whatever the other side asked for. The name of the machine stands behind each key, for people.

sshd starts that command through the account's shell, and bash would read `~/.bashrc` first, which every session on the main machine can write. One program that prints from there would cut off every other machine. So sshd is told to give the command an environment in which bash leaves it out.

The environment is a way in as well. If sshd took any variable from the other side (`AcceptEnv`), that machine could name a file from which the shell reads commands, its own input included. So the file names the one that it takes from this account, in place of those that the owner has set for everybody. What an `AcceptEnv` in a `Match` of the owner's adds to that is looked for, wherever it stands, and only variables for language, colours and time are let pass.

**The agent accounts of all machines trust each other.** A session on the main machine that is out to do harm can reach what goes through the doors, since they run as its own account: through files that the shell or PAM reads for the account, or as any program reaches another of the same account. It could answer another machine in the desk's place, and so have that machine's agent account run what it likes. That account can do there what a session can, and no more. What is kept out of the doors is what a session does without meaning to, as with `~/.bashrc`.

The first value that sshd reads for a setting wins, in its order of files. The name of the file puts it before those that an owner is likely to have, and the file sets everything that matters here, what it wants to be empty included. After writing the files, `machine add` has sshd check its configuration, and asks sshd what then holds for the agent account. It refuses, puts back what was there and names the setting when that differs from what the file says, when more of the environment is taken, when a rule such as `AllowUsers` shuts the account out, or when sshd is not one that asks PAM, since it then lets no account in whose password is locked. Where there is no ssh server, it says that one is needed.

sshd answers for one connection, and an owner's `Match` on an address, a host or a port may hold for others only. So `machine add` also goes through all that sshd reads, in sshd's order and by its rules for words, quotes and comments. A `Match` that may hold for some connections of the agent account and not for others is refused before this file, since it could set anything first. After it, one is refused that takes more of the environment: that is the one setting here to which a later `Match` can still add. A `Match` whose users leave the agent account out does not count.

Then sshd is told to read its files again, if it takes them. On some systems an sshd that is told to and finds a mistake in them ends, and with it the owner's own way in. So where the owner has left a mistake of their own there, sshd is left as it runs, and the command says so. A key that has gone is out all the same, since sshd looks into the file of keys at each connection. While the config names no other machine, neither file is there.

**`lid-homelab door <key>`** reads the one line of a request, writes the key into it as `machine`, in place of whatever stood there, and passes everything else on between the other side and the desk's socket until one of them is done. It judges nothing: the desk does that, in one place, for every request (Desk). At most 12 doors are open for one key. The desk counts the requests of each key by themselves, 12 at once for each, and not with those of the agent account, so that no machine can keep the main one's hands or another machine out. A door that has ended can still be counted there for a minute, until the desk notices that nobody waits for its answer.

**The key says who asks, and the desk knows whose it is.** sshd looks at a key once, when a connection is made, and that can be open for weeks. The key that opened it goes with every request, so as soon as the desk has started with a config that does not have it, nothing that it asks is answered, whatever is called `workshop` by then. Beside that, `machine add` and `machine remove` end every ssh connection of the agent account, each time they are run, so that a second run does what a first one could not; the machines that remain connect anew. They restart the desk as well, so no request outlives them anyway.

The desk hears the key from a process of the agent account, so on the main machine it is that account's word. A session on the main machine could speak for another machine. That is no more than what sessions there can do to each other already (Desk § Who may ask for what). A session on another machine cannot: its key opens only its own door.

**What may be asked through a door** is what hands and sessions need: `next`, `take`, `started`, `failed`, `card`, `ask`, `amend`, `wait`, `hand-in`, `to-try`, `tried` and `untried`. Whatever names a walk is refused unless the walk's card names this machine. Posting, revising and reading the record are not among them. An agent that is asked for something new works on the main machine, where the owner's repos are.

## The other end

On another machine the config has a table `main` (Config), and every program that would ask the desk's socket starts `ssh` in its place. What goes over it is the same line, bundle and answer.

**The hands keep one connection open, and every request travels inside it** as a session of its own. No other program there connects by itself. So the main machine's log has one login and not one for each question, and there is one place that decides when to try again. That matters: an sshd of today shuts out the whole address of somebody who fails to log in too often, and that may be the owner's own address.

- When the main machine cannot be reached, the hands try again after 2 seconds, then after longer, up to 30. When it refuses the key, they try once a minute.
- When the desk refuses their question itself, as with another version, they ask it again after 10 seconds.
- Whatever goes wrong on this side, such as a full disk or a folder that a session has taken away, is a reason to try again and never to stop trying.
- The reason that ssh gave is in the hands' log, once until it changes. It is also what every other program there says when it asks and there is no connection.
- This end gives up a connection on which nothing has been heard for a minute, and the main machine does soon after. A machine that slept, or whose network changed, is back within that time and does not wait for an answer that cannot come.
- ssh is given all of its settings by the program and reads no file of settings. It accepts the host key in the config and no other, offers the one key of the agent account, and never asks anything.

A session's command that waits goes on waiting while there is no connection. One that hands in and is cut off cannot know whether the work arrived. It says so, and to run `lid-homelab walk wait`, which tells whether the walk is still running; then it is handed in again.

The hands, the closed room and the sessions are otherwise the same program on every machine (Runner, Preflight). The checks of a card are tried on the machine that it names, since that is where they have to pass.

**All machines run the same version.** The hands say with each `next` which form of requests they speak, as a number. When it is another than the desk's, the desk gives them nothing to do, neither a walk nor checks to try, and the page and `machine list` say that the machine has to be updated. A machine is updated as it was set up, with `sudo ./install.sh` in a newer checkout, the main one first.

`lid-homelab attach <epic> <walk>` is for the machine that the session is on, and asks for the owner's account there. On the main machine it names the other. What can only be done on the main machine, as posting, `why`, `page`, `trust` and `interview`, says so elsewhere, and names its address.

## When a machine is silent

A machine's hands ask for work every 15 seconds, or are busy with what they were given, which they ask the desk for as well. When nothing has been heard from them for three minutes, the page shows it at each walk that waits for it: one that is approved and could start, and one that is running. The same holds for the main machine's own hands. The walk stays as it is: a machine that was off comes back and brings its sessions back (Runner § A session). Checks that wait for a silent machine are said to wait for it.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who connects | The other machine to the main one | The main machine starts sessions over ssh | The main machine would hold keys to every other, and would have to reach machines that sleep. Its desk already waits for hands that ask. |
| What the key opens | One program that passes a request on | A forwarded socket; an account with a shell | sshd can forbid forwarding to sockets or allow it to all of them, and one of these runs commands on the main machine: that of the sessions' tmux. |
| Which account it opens | The agent account | An account for the doors; one for each machine | The desk allows the agent account the right things already. Another account would keep sessions on the main machine away from the doors, and with them from the agent accounts of other machines. Those hold branches and a login to the same Claude account, as the main machine's does, and nothing else. |
| What a door tells the desk | The key | The machine's name | A name can be given again. A connection that was opened with an old key would then speak for the new machine. |
| Who connects on the other machine | The hands alone | Every program by itself where the hands' connection is down | A few waiting sessions of a machine that is not let in would have sshd shut out their address, and with it whoever else uses it. |
| Different versions | Refused by a number, and said on the page | Older forms understood; nothing said | Understanding older forms has to be tested for ever. Without a word, a machine that is on and connected would seem to be broken. |
| Where requests are judged | In the desk | In the door | One list of who may ask what, and one place to test it. |
| Trusting the host key | Carried in the command that the owner copies | Accepted at first sight | Whoever answers in the main machine's place could give an agent any task. |
| The key's keeper | The agent account | root, with a program that asks for it | Sessions run as that account and have to ask as well. What the key opens is what they may do anyway. |
| Machines in the config | A table each, that a command can write | A list of its own beside the config | One file says what the lab is made of, and an owner reads it there. |
| The owner's repos | On the main machine alone | A clone on each | One place that can be merged into, and nothing to keep in step. |
| Posting from elsewhere | Not possible | Allowed, as on the main machine | A post needs the repo, the lab's rules and the record in view. None of them is there. |

## Relies on

- Accounts, folders and the file's checks (`config` § The file, § Another machine's file; CONFIG-050 to CONFIG-056).
- Who may ask the desk for what, and its limits (`desk` § Who may ask for what; WORK-DESK-026 to WORK-DESK-030).
- What the hands do next, for each machine (`runner` § What the hands are told to do; WORK-RUNNER-081 to WORK-RUNNER-085).
- What the record says of a machine that the config does not have (`record` § A post; WORK-RECORD-014).
- OpenSSH: `Match`, `restrict`, `command=`, `SetEnv` and `sshd -T` (https://man.openbsd.org/sshd_config, https://man.openbsd.org/sshd#AUTHORIZED_KEYS_FILE_FORMAT), `KnownHostsCommand` and `ControlMaster` (https://man.openbsd.org/ssh_config); and bash, which leaves `~/.bashrc` out where `SHLVL` says that it was started by another shell. Pinned by the story `Machines` in `tests/system`, which connects two containers through the real programs.

## Open Questions & Future Decisions

### Deferred
1. Applying changes on another machine. It would need a root helper there, with a copy of the owner's key and a way to follow it from the page.
2. Choosing the machine for a walk by what it needs, such as a graphics card. For now whoever writes the card names it.
3. systemd-logind can clear an account's shared memory when its last login ends (`RemoveIPC`). A connection that ends is such a login, and so is a session that the owner starts with `sudo` on Fedora. What that does to a test which a session on the main machine runs at that moment has not been tried.

## References

- `docs/high-level-design.md` § One machine decides, others may work; § Nothing that decides is writable by the agent account
- `docs/intent/work/desk/desk-design.md` § A request
