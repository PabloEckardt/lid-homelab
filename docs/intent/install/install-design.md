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
| `--yes` | Do not ask before starting. Needed when there is no terminal to ask on. |

The two answers go into a new config file (`docs/intent/config/config-design.md`), with the defaults for everything else. An owner who wants other folders, another port or another agent account writes `/etc/lid-homelab/config.toml` first, from the example. When a config file is there it is used as it is and never rewritten, and `--owner` and `--name` are refused.

## Supported systems

Debian 12 or later and Fedora 43 or later, on x86-64 or ARM64, told by `/etc/os-release`. On any other system it stops before changing anything.

## What it does

First it checks everything it can without changing anything (*What it refuses*). It then prints the plan, and asks. On a yes it does these in order, and stops at the first that fails:

1. **Config.** `/etc/lid-homelab/`, and the config file when there is none.
2. **Packages.** `git`, `tmux`, `sudo`, `util-linux`, `procps` and Claude Code, from the system's package manager. Claude Code comes from Anthropic's signed repository, whose key is kept in this repo and checked against the fingerprint Anthropic publishes. A package installed this way belongs to root and does not update itself.
3. **The agent account**, with a home of its own that only it can read, a locked password and no other group.
4. **Folders.** `paths.state`, which belongs to the owner and which nobody else can read, and `paths.work`, which belongs to the agent account and which the owner's group can read. The lab repo is made by Onboarding, not here.
5. **LID**, at the version the package names, fetched from its public repository by tag and refused when the commit is not the one the package names.
6. **The programs**, in `/usr/local/lib/lid-homelab/`, with a link at `/usr/local/bin/lid-homelab`.
7. **Claude Code's settings for the whole machine**, in `/etc/claude-code/managed-settings.d/50-lid-homelab.json`. They turn on LID from root's copy. No account can turn off what is set there. They hold for the owner's own Claude Code sessions too, which need LID as much.
8. **LID for the agent account.** Claude Code keeps a record in each account's home of the plugins it has. It fills that in by itself when a session starts, though a session that ends at once can be over before it has. So the installer makes the agent account's record itself.

The agent can delete its record, which is in its home. It cannot turn the plugins off, and the next session puts the record back.

It ends by checking the result as the agent account: that it can write none of the files and folders that belong to root or the owner, that `sudo` gives it nothing, and that it is in no group but its own, since a group such as `docker` is as good as root. Then it says what is left for the owner: logging the agent account in to Claude Code, which needs a browser and the owner's own plan or key.

A failure says which step failed, what it had done, and that running it again carries on from there.

## What it refuses

- A machine it does not support, or being run by an account other than root.
- An owner's account that does not exist, or that is `root`.
- A config file that the config loader refuses.
- An agent account, a state or work folder, a program folder or link, or a settings file that is there already and that is not in the list of what it made.
- A state or work folder under a folder that does not belong to root, that others can write, or that is a link. Whoever controls the folder above controls the folder.

It warns, and goes on, when other accounts can enter the owner's home folder, since the agent account is one of them.

## The list of what was made

`/etc/lid-homelab/installed.json` names every account, file and folder the installer made. An entry is added just before the thing is made, so an interrupted run leaves nothing unlisted. Packages and the files that set up Claude Code's repository are not in it: others may have come to use them.

## Running it again

A second run does the same steps. It replaces the programs, LID and the settings file with the checkout's versions, puts back ownership and modes, and leaves the config file, the accounts and the contents of the folders as they are. Programs and LID are built beside the old copy and swapped in whole.

## Taking it off

`sudo lid-homelab uninstall` prints what it will remove and what stays, and asks, or takes `--yes`. It refuses while the agent account has a process running.

- **Removed:** the settings file, the programs, their link and LID.
- **Stays:** the agent account and its home, the state and work folders, the config file and the list. It prints them, and says that installing again picks them up.
- **With `--with-data`,** those go too, each only when it is in the list.
- **Never touched:** the lab repo, the packages and Claude Code's package repository. It says so.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Form | A checkout and one script | `curl … \| sudo sh`; a deb and an rpm | An owner can read a checkout before giving it root. Packages are worth having once the contents settle, and mean two builds and a repository to sign. |
| How agents get LID | Root's copy, turned on by machine-wide settings | Installed by the agent account into its home; a plugin cache made ahead and named in the environment | What is in the agent's home the agent can change. Claude Code reads a plugin in place from a local folder, and refuses an account that tries to turn off one that is set for the machine (tried with 2.1.352 on Debian 13 and Fedora 43). |
| Which LID | A tag and its commit id | The tag alone | A tag can be moved. |
| Things already there | Refused | Adopted; asked about | An existing account may hold keys, groups and files that make it no fit home for an agent, and adopting it would later remove it. |
| What removal keeps | All data, unless told | Everything removed; the account removed and its files kept | The record is what answers "why is this here?" for services that go on running. Files without their account pass to whichever account next gets its number. |
| Claude Code's version | The stable one in Anthropic's repository | One fixed version | Security fixes arrive with the system's updates. The documentation gives no way to fix a version with these packages. |
| Login | Left to the owner | Asked for a token and stored it | The installer then never holds a credential. |

## Open Questions & Future Decisions

### Deferred
1. Ubuntu and other relatives of the two systems. They probably work, and none has been tried.
2. Whether a personal Claude plan may be used for an unattended account. Anthropic's documentation does not say, so the README tells the owner to check their plan's terms.

## Relies on

- The owner's and agent's accounts, the folders and the config file's place, ownership and checks (`config` § The file, § Loading; CONFIG-001, CONFIG-005 to CONFIG-008, CONFIG-020 to CONFIG-022). Pinned by `test_the_config_it_writes_is_accepted` in `tests/test_install.py`.
- Claude Code's package repositories, its key and its machine-wide settings (Anthropic: https://code.claude.com/docs/en/setup.md, https://code.claude.com/docs/en/managed-settings.md). Pinned by `tests/system/inside.py`, which installs and runs the real program.

## References

- `docs/high-level-design.md` § Accounts, § Nothing that decides is writable by the agent account, and the goal that taking the package off leaves services and the lab repo working
