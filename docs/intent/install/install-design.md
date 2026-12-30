---
parent: high-level-design
prefix: INSTALL
---

# Install

## Context and Design Philosophy

Install turns a fresh Debian or Fedora machine into one where the package's programs are in place, agents have an account of their own, and nothing that decides about an agent can be written by it. It also takes all of that off again.

It runs as root on a machine that may already hold somebody's work. So it says what it will do before it does it, it refuses to take over anything it did not make, and it writes down everything it makes. That list is what makes a second run a repair and removal exact.

## Running it

From a checkout of this repo: `sudo ./install.sh`.

`install.sh` is a small shell script, because a minimal Debian has no Python. It checks that it is root on a supported system, installs `python3` from the system's packages when it is missing, and hands over to `bin/lid-homelab install`, which does the rest. Once installed, `sudo lid-homelab install` from a newer checkout's `install.sh` updates the machine and `sudo lid-homelab uninstall` takes the package off.

| Option | Meaning |
|---|---|
| `--owner <account>` | The owner's account. Without it, the account that called `sudo`. |
| `--name <name>` | What to call the owner. Without it, the full name the system has for the account, or the account's name. |
| `--main <address>`, `--host-key <key>`, `--as <name>`, `--port <port>`, `--account <account>` | Sets this machine up as another one of the lab whose main machine has this address, ssh host key, ssh port and agent account, and calls this one so (*Another machine*). `lid-homelab machine invite` prints the command with all that is needed. |
| `--yes` | Do not ask before starting. Needed when there is no terminal to ask on. |

These answers go into a new config file (`docs/intent/config/config-design.md`), with the defaults for everything else. An owner who wants other folders, another port or another agent account writes `/etc/lid-homelab/config.toml` first, from the example. When a config file is there it is used as it is and not rewritten, and `--owner` and `--name` are refused. The options for another machine are refused where they say something else than the file, so that the printed command can be run again.

The accounts and the three folders are settled by the first install. A later run with a config that names others is refused, because a folder that changes its role, or an account that does, would carry one side's files over to the other. To change them, take the package off with its data and install again. The name and the port can change at any time.

## Supported systems

Debian 12 or later and Fedora 43 or later, on x86-64 or ARM64, told by `/etc/os-release`. On any other system it stops before changing anything.

## What it does

First it checks everything it can without changing anything (*What it refuses*). It then prints the plan, and asks. On a yes it does these in order, and stops at the first that fails:

1. **Config.** `/etc/lid-homelab/`, and the config file when there is none.
2. **Packages.** `git`, `tmux`, `sudo`, `util-linux`, `procps`, `bubblewrap`, OpenSSH's `ssh-keygen` and Claude Code, from the system's package manager. Claude Code comes from Anthropic's signed repository, whose key is kept in this repo and checked against the fingerprint Anthropic publishes. A package installed this way belongs to root and does not update itself. When Claude Code's package is there already, neither it nor its repository is touched. This step takes no notice of Ctrl-C or a lost connection, since a package manager stopped half-way leaves the whole system's packages stuck.
3. **The two accounts**: the agent account, and the reader's, which runs the model that reads for risk (Risk). Each has a home of its own that only it can read, a locked password and no other group. On a later run a missing home is made again, and a missing account is made again under its old number, so that its files are still its own. When another account has that number by now, the installer stops.
4. **Folders.** `paths.state`, which belongs to the owner and which nobody else can read, and `paths.work`, which belongs to the agent account and which the owner's group can read. Where the lab folder is not there yet and every folder above it is root's, an empty one is made for the owner, who could not make it there; the lab repo in it is made by Onboarding. `/var/lib/lid-homelab-root`, which root alone can enter, is where the root helper keeps what it carries out (Apply).
5. **LID**, at the version the package names, fetched from its public repository by tag and refused when the commit is not the one the package names. This package's own skills (Skills) are put beside it. The copy's plugin marketplace is renamed `lid-homelab`, so that it does not take the place of a LID that the owner has installed for themselves. Such an owner then has both on, and Claude Code loads the skills of both. At the same version that is only repetition; at different versions it is worth removing one's own.
6. **The programs**, in `/usr/local/lib/lid-homelab/`, with a link at `/usr/local/bin/lid-homelab`.
7. **Claude Code's settings for the whole machine**, in `/etc/claude-code/managed-settings.d/50-lid-homelab.json`. They turn on LID and this package's skills from root's copy. No account can turn off what is set there. They hold for the owner's own Claude Code sessions too, which need LID as much.
8. **LID for the agent account.** Claude Code keeps a record in each account's home of the plugins it has. It fills that in by itself when a session starts, though a session that ends at once can be over before it has. So the installer makes the agent account's record itself.

9. **sudo.** `/etc/sudoers.d/lid-homelab`, with one line: whatever is run as the agent account gets a terminal of its own (`use_pty`). Without that, a session the owner attaches to could type into the owner's terminal on an older kernel. It changes nothing for other accounts, and `visudo` checks it before it is put in place.
10. **The services**, `lid-homelab-desk.service` as the owner, `lid-homelab-hands.service` as the agent account (Desk, Runner), `lid-homelab-reader.service` as the reader's account (Risk) and `lid-homelab-root.service` as root (Apply). They are enabled and started, and a later run starts them anew; sessions go on meanwhile. A service that is stopped ends at once and in order, whatever its threads do then, so that one which systemd shows as failed has failed. What the hands start is ended before the owner's services when memory runs out, and takes the hands with it no more than any other end would. The first three cannot gain rights they were not started with. The last may divide its control group, so that it can end all that a script starts. Their files start `/usr/bin/python3` with the program as its argument, because with SELinux on, as on Fedora, what a service may do depends on the label of the file that systemd starts. The desk is started in the domain that a login has, `unconfined_t`, because sshd may connect to a socket there and not to one of the desk as a service (`docs/intent/work/page/page-design.md` § Reaching it). It may do no more there to files, accounts or the network, since SELinux holds back neither domain. Where SELinux is off or does not know that domain, the desk starts without it. On a system that systemd does not run at the time, as in a container, the files are put in place and the command to start them is printed.

11. **The way in for other machines**, where the config names any, and none otherwise (`docs/intent/machines/machines-design.md` § The door).

The agent can delete its record, which is in its home. It cannot turn the plugins off, and the next session puts the record back.

It ends by checking the result as each of the two accounts: that it can write none of the files and folders that belong to root or the owner, that `sudo` gives it nothing, that it is in no group but its own, since a group such as `docker` is as good as root, and that the services stay up. Then, for each of the two that has no Claude Code login yet, it says how the owner makes one, which needs a browser and the owner's own plan or key. The command it gives starts Claude Code directly and not through a login shell, which would first run start-up files the agent can write. Claude Code still reads the agent's own settings, which can run commands as well, so everything shown in that session is the agent's word. The installer tells the owner never to type their own password there, and to leave each session with `/exit`: a command for the machine that is typed into Claude Code runs as the agents' account, or is taken for a request. While the lab folder holds nothing, it also names the command that starts the first-run interview.

A failure says which step failed, what it had done, and that running it again carries on from there.

## Another machine

A machine whose config has a table `main` only runs sessions for the main one. There the installer does the same with fewer parts:

- It makes the agent account and no other, and `paths.work` and no other folder.
- It installs ssh's client as well.
- It has the agent account make an ssh key, `~/.ssh/lid-homelab`, unless there is one, and keep it.
- It puts the hands in place and no other service.
- It ends with the command that lets the key in on the main machine, and with the login of the one account.

What it refuses, repairs and lists is the same for the parts that are there. A machine stays of the kind that it was set up as: to change it, take the package off with its data and install again. Removal says that the main machine still knows the key, and how to take it out there.

## What it refuses

- To go on while a change is being applied or undone (Apply); removal refuses this too.
- A machine it does not support, or being run by an account other than root.
- An owner's account that does not exist, or that is `root`.
- A config file that the config loader refuses, one that names other accounts or folders than the first install, or a config folder that others than root can write.
- A state or work folder that is, holds or lies in the home of either of the two accounts, the program folder, the settings file's folder or the owner's home. A lab folder that overlaps any of these but the owner's home.
- A home, program folder, link or settings file whose place lies under a link, or under a folder that is not root's or that every account can write. It could not be removed safely later.
- An account or a group by the name of either of the two, a state or work folder, a program folder or link, or a settings file that is there already and that is not in the list of what it made.
- A state or work folder under a folder that does not belong to root, that others can write, or that is a link. Whoever controls the folder above controls the folder. Where only the mode is wrong, as that of `/` is in Fedora 43's cloud image, it names the command that puts it right, and leaves it to the owner to run it.
- When Claude Code's package is still to be installed: a package source or key for it that is there already and differs from the one this would write. Two entries for one repository can stop the package manager altogether.
- Machine-wide Claude Code settings that cannot be read, or that limit plugin marketplaces, since LID may then not load.

It warns, and goes on, when the owner's home folder is open to every account, since the agent account is one of them.

A folder that was there before keeps its owner and mode. The check at the end tells whether the agent account can write to it.

## The list of what was made

`/etc/lid-homelab/installed.json` names every account, file and folder the installer made. An entry is added just before the thing is made, so an interrupted run leaves nothing unlisted. It also holds the accounts and folders the first install settled, and the numbers of the two accounts, by which a later account of the same name is told apart.

The file is trusted only as far as it makes sense. Everything the installer can make follows from the settled accounts and folders, so a list with anything else in it, such as an entry added by hand, is refused by `install` and by `uninstall`. Packages and the files that set up Claude Code's repository are not in it: others may have come to use them.

## Running it again

A second run does the same steps. It replaces the programs, LID and the settings file with the checkout's versions, puts back ownership and modes, and leaves the config file, the accounts and the contents of the folders as they are. Programs and LID are built beside the old copy and swapped in whole.

## Taking it off

`sudo lid-homelab uninstall` prints what it will remove and what stays, and asks, or takes `--yes`. It refuses while either of the two accounts has a process running, by its real or its effective account, and names it, their own services aside with what these have started, such as a check that is being tried, the ssh connections of other machines, and the manager that systemd starts for an account when `sudo` or ssh is used, as Fedora does. After the answer it shuts the way in for other machines, ends all of these and the desk, and looks again, ten times, for a process that ends and starts anew all the time; when something runs even then, it lets the other machines in again, starts the services and refuses. It also refuses when another filesystem is mounted inside something it would remove, and, with `--with-data`, when an account that goes by the name of either is not the one that was made.

- **Removed:** the services, the line for sudo, the way in for other machines, the settings file, the programs, their link and LID.
- **Stays:** all that has been applied to the machine, the two accounts and their homes, the state and work folders, what the root helper keeps, the config file and the list. It prints them, and says that installing again picks them up.
- **With `--with-data`,** those go too, each only when it is in the list, and with them the two accounts' files in the system's shared temporary, mail and job folders. Files left there would belong to whichever account next gets its number.
- **An empty lab folder** goes with `--with-data`. One that holds anything stays, whatever it holds.
- **Never touched by removal:** the lab repo, the packages and Claude Code's package repository. It says so.

The data goes first and the programs last, so that an uninstall that failed can be run again. Something is removed only when every folder above it is a real folder of root's, and never across into another filesystem.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Form | A checkout and one script | `curl … \| sudo sh`; a deb and an rpm | An owner can read a checkout before giving it root. Packages are worth having once the contents settle, and mean two builds and a repository to sign. |
| How agents get LID | Root's copy, turned on by machine-wide settings | Installed by the agent account into its home; a plugin cache made ahead and named in the environment | What is in the agent's home the agent can change. Claude Code reads a plugin in place from a local folder, and refuses an account that tries to turn off one that is set for the machine (tried with 2.1.352 on Debian 13 and Fedora 43). |
| Which LID | A tag and its commit id | The tag alone | A tag can be moved. |
| Things already there | Refused | Adopted; asked about | An existing account may hold keys, groups and files that make it no fit home for an agent, and adopting it would later remove it. |
| Changing accounts or folders later | Refused | Moved over by the installer | Files made under the old arrangement would keep the old owner: approvals written by an agent could end up inside the record. |
| Packages set up in another way | Refused before anything changes | Overwritten; used as they are | Overwriting loses an owner's choice, and using them would mean trusting a source whose signature checks may be off. |
| What removal keeps | All data, unless told | Everything removed; the account removed and its files kept | The record is what answers "why is this here?" for services that go on running. Files without their account pass to whichever account next gets its number. |
| Claude Code's version | The stable one in Anthropic's repository | One fixed version | Security fixes arrive with the system's updates. The documentation gives no way to fix a version with these packages. |
| Login | Left to the owner | Asked for a token and stored it | The installer then never holds a credential. |

## Open Questions & Future Decisions

### Deferred
1. Ubuntu and other relatives of the two systems. They probably work, and none has been tried.
2. Whether a personal Claude plan may be used for an unattended account. Anthropic's documentation does not say, so the README tells the owner to check their plan's terms.

## Relies on

- The owner's and agent's accounts, the folders and the config file's place, ownership and checks (`config` § The file, § Loading; CONFIG-001, CONFIG-005 to CONFIG-008, CONFIG-020 to CONFIG-022). Pinned by `test_the_config_it_writes_is_accepted` in `tests/test_install.py`.
- SELinux's policy, where it knows the domain `unconfined_t`, lets systemd start a service there that may gain no new rights (`init_t` to `unconfined_t`, `transition` and `nnp_transition`; the same two policies as in Page § Relies on). If it did not, the desk would not start. Not pinned: the containers of `tests/system` have no SELinux, so it takes a virtual machine.
- Claude Code's package repositories, its key and its machine-wide settings (Anthropic: https://code.claude.com/docs/en/setup.md, https://code.claude.com/docs/en/managed-settings.md). Pinned by `tests/system/inside.py`, which installs and runs the real program.

## References

- `docs/high-level-design.md` § Accounts, § Nothing that decides is writable by the agent account, and the goal that taking the package off leaves services and the lab repo working
