# Install specs

Design: `install-design.md`. Code: `install.sh`, `lid_homelab/install.py`. Tests: `tests/test_install.py`, and `tests/system/inside.py`, which `tests/system/run` starts in throwaway containers.

"Unchanged machine" below means: no account, file or folder added, removed or altered, apart from packages.

## Before anything changes

- [x] **INSTALL-001**: If `install.sh`, or the `install` or `uninstall` command, is run by an account other than root, then it shall say so, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-075**: If the `install` command of the installed program is run, which does not hold the plugin, then it shall say where to install from, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-002**: If the system is not Debian 12 or later or Fedora 43 or later by `/etc/os-release`, or its processor is not x86-64 or ARM64, then the installer shall name what it supports, leave the machine unchanged and exit with status 1, also where the system's Python is too old to run it.
- [x] **INSTALL-003**: When `python3` is missing on a supported system, `install.sh` shall install it from the system's packages and go on.
- [x] **INSTALL-004**: When there is no config file, the installer shall take the owner's account from `--owner`, or else from the account that called `sudo`, and the owner's name from `--name`, or else from the system's full name for that account, or else from the account's name.
- [x] **INSTALL-005**: If the owner's account cannot be told, does not exist or is `root`, then the installer shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-006**: When a config file is there, the installer shall use it and not change it; if it is refused by the config loader, or `--owner` or `--name` is given as well, then the installer shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-007**: If the agent account or a group of its name, its home, the state folder, the work folder, the program folder, the program link or the settings file exists and is not in the list of what was made, then the installer shall name each one that does, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-008**: If a folder that would hold the state or the work folder is a link, does not belong to root, or can be written by its group or others, then the installer shall name it, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-091**: If the installer refuses a folder of INSTALL-008 or INSTALL-013 that is a real folder of root's, only because its group or others can write it, then it shall name the command that takes that from them.
- [x] **INSTALL-011**: If the config file names another owner's account, agent account, lab, state or work folder than the list of what was made records, then the installer shall name each key that differs, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-012**: If the state or work folder is, holds or lies in the agent account's home, the program folder, the settings file's folder or the owner's home, or the lab folder is, holds or lies in any of these but the owner's home, then the installer shall name it, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-017**: If the agent account's home, the program folder, the program link or the settings file would lie under a link, or under a folder that does not belong to root or that every account can write, then the installer shall name that folder, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-013**: If `/etc/lid-homelab` is there and is not a real folder that belongs to root and that only root can write, then the installer shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-014**: If Claude Code's package is not installed and the system's package sources name its repository, or its key file is there, with other contents than the installer writes, then the installer shall name the file, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-015**: If another machine-wide Claude Code settings file cannot be read as JSON or sets `strictKnownMarketplaces` or `blockedMarketplaces`, then the installer shall name the file, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-016**: If the list of what was made cannot be read, or holds an account, path or kind that the installer does not make for the accounts and folders it records, then `install` and `uninstall` shall say so, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-009**: When its checks pass, the installer shall print what it will do and go on only after a yes, or at once where `--yes` is given; if there is no terminal to ask on and no `--yes`, then it shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-010**: When the owner's home folder can be entered by every account, the installer shall warn of it and go on.

## What it makes

- [x] **INSTALL-020**: When it installs, the installer shall make the agent account with a home only that account can enter, no usable password and no group but its own.
- [x] **INSTALL-021**: When it installs, the installer shall make the state folder, owned by the owner and closed to every other account, and the work folder, owned by the agent account, readable by the owner's group and closed to others.
- [x] **INSTALL-022**: When Claude Code's package is not installed, the installer shall install it from Anthropic's package repository with signature checks on, using the key kept in this repo; when it is, the installer shall change neither it nor its repository.
- [x] **INSTALL-023**: If the LID it fetched is not at the commit the package names, then the installer shall not put it in place and shall exit with status 1.
- [x] **INSTALL-024**: When it installs, the installer shall leave the agent account's Claude Code with the plugins `linked-intent-dev` and `arrow-maintenance` on, at the version the package names, read from root's copy, before that account has run a session.
- [x] **INSTALL-030**: While the package is installed, Claude Code shall refuse the agent account's attempt to turn one of those plugins off, and shall have it on again after a session when that account has uninstalled it.
- [x] **INSTALL-025**: While the package is installed, the agent account shall be able to write none of these, nor to replace them: the config file, the list of what was made, the programs, LID, the settings file, the state folder and what the root helper keeps.
- [x] **INSTALL-026**: When it finishes, the installer shall check INSTALL-025 as the agent account, that `sudo` allows that account nothing and that it is in no group but its own, and exit with status 1 naming what failed if any of these does not hold.
- [x] **INSTALL-027**: The installer shall add each account, file and folder it makes to the list before making it, apart from the list and the folder holding it, and from packages and the files that set up their repository.
- [x] **INSTALL-028**: When it finishes and the agent account has no Claude Code login, the installer shall tell the owner how to make one with a command that starts no login shell, shall warn the owner not to type their own password into that session, and shall neither ask for nor store a credential.
- [x] **INSTALL-029**: If a step fails, then the installer shall stop there, name the step, say that running it again carries on, and exit with status 1.

- [x] **INSTALL-031**: While the installer runs the package manager, it shall not be stopped by an interrupt from the terminal or by the loss of it.
- [x] **INSTALL-032**: The installer shall change the owner or mode of no folder that was there before it and is not in the list, and shall leave no file of root's in the checkout it is run from.
- [x] **INSTALL-033**: An owner's own installation of LID in Claude Code shall stay installed and enabled after an install, beside root's copy, and after an uninstall.
- [x] **INSTALL-034**: If a command run as the agent account does not end within three minutes, then the installer shall end it and treat the step as failed.

## Again

- [x] **INSTALL-040**: When run on a machine it installed, or where an earlier run stopped part-way, the installer shall bring programs, LID, settings, owners and modes to what a first run makes, a missing agent account, made again under its old number, and a missing or wrongly owned home folder of it (not what is in the folder) included, and shall not change the config file, the agent account's home other than Claude Code's record of plugins, or the contents of the state and work folders.

## Taking it off

- [x] **INSTALL-050**: When `uninstall` is run, it shall remove the settings file, the programs, their link and LID, and keep the agent account and its home, the state and work folders, what the root helper keeps and the config file, naming what it removes and what it keeps.
- [x] **INSTALL-051**: Where `--with-data` is given, `uninstall` shall also remove the agent account and its home, the state and work folders, what the root helper keeps and the config file, each only if it is in the list of what was made, whatever the agent account put in them, and the agent account's files in the shared temporary, mail and job folders.
- [x] **INSTALL-052**: `uninstall` shall not remove the lab repo or any package, also where `--with-data` is given.
- [x] **INSTALL-053**: If the agent account has a process running, by real or effective account, when `uninstall` starts or when its question has been answered, then `uninstall` shall remove nothing and exit with status 1.
- [x] **INSTALL-054**: `uninstall` shall go on only after a yes, or where `--yes` is given.
- [x] **INSTALL-058**: If an account by the agent account's name exists and is not the one the installer made, then `uninstall --with-data` shall say so, remove nothing and exit with status 1.
- [x] **INSTALL-059**: When nothing the installer made is left after an `uninstall`, it shall remove the list of what was made.
- [x] **INSTALL-056**: If another filesystem is mounted at or below something `uninstall` would remove, then it shall name the place, remove nothing and exit with status 1.
- [x] **INSTALL-057**: If a folder above something `uninstall` would remove is a link, does not belong to root or can be written by every account, then `uninstall` shall not remove that thing and shall exit with status 1.
- [x] **INSTALL-055**: When the installer is run after an `uninstall` without `--with-data`, it shall use the account, folders and config file that were kept.
- [x] **INSTALL-061**: When the installer has finished, sudo shall give every command that runs as the agent account a terminal of its own, whatever sudo's other settings say about `use_pty`, and what it does for other accounts shall be unchanged.
- [x] **INSTALL-062**: When the installer has finished on a machine that systemd runs, with SELinux enforcing or without it, the desk shall run as the owner, the hands as the agent account and the root helper as root, all three shall start at boot, and agents' sessions shall outlive a restart of the hands.
- [x] **INSTALL-063**: While systemd does not run the machine, the installer shall put the services' files in place and print the command that starts them.
- [x] **INSTALL-064**: When `uninstall` finds a process of the agent account other than the hands' service, what that has started itself, and the account's own systemd manager, before or after it stops these, it shall name the process, remove nothing, leave the services running and exit with status 1.
- [x] **INSTALL-065**: If a service does not stay up after the installer has started it, then the installer shall fail and show the last of what that service said itself, or of its log when it said nothing.
- [x] **INSTALL-090**: The desk's service shall ask systemd for the SELinux context `unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023`, and shall start without it where SELinux is off or does not know that context; no other service of this package shall ask for a context.
- [x] **INSTALL-089**: When systemd stops a service of this package, then the service shall end with status 0, also while a thread of it writes to the log.
- [x] **INSTALL-066**: When the lab folder is not there, or is empty and root's, and every folder above it is there, belongs to root and can be written by root alone, the installer shall make it an empty folder that belongs to the owner; it shall change no other lab folder.
- [x] **INSTALL-067**: Where `--with-data` is given, `uninstall` shall remove a lab folder that is empty, and no other.
- [x] **INSTALL-068**: When it finishes and the lab folder holds nothing, the installer shall tell the owner the command that starts the first-run interview.
- [x] **INSTALL-070**: What INSTALL-005 to INSTALL-064 say of making, checking, repairing, keeping and removing the agent account and its home shall hold for the reader's account and its home as well.
- [x] **INSTALL-071**: While the package is installed, the reader's account shall be able to write none of what INSTALL-025 lists, and neither the work folder nor the agent account's home; and neither the agent account nor the owner's shall be able to read the reader's home.
- [x] **INSTALL-072**: When the installer has finished on a machine that systemd runs, the reader shall run as the reader's account and start at boot; and when `uninstall` stops it, no program that it started shall run on.
- [x] **INSTALL-076**: When the installer has finished on a machine that systemd runs, the hands and what they start shall come before programs of other accounts among those that are ended when memory runs out, and the hands shall run on when one that they started is ended for it.
- [x] **INSTALL-073**: When it finishes, the installer shall give the command to log in for each of the two accounts that has no Claude Code login.
- [x] **INSTALL-074**: Where the installer gives a command to log in to Claude Code, it shall say between that and the commands that follow how to leave Claude Code, and that those belong in the terminal.
- [x] **INSTALL-069**: When it finishes and the root helper has no copy of the owner's key, the installer shall name the command that gives it one.

## Another machine

- [x] **INSTALL-080**: When run with `--main`, `--host-key` and `--as`, and `--port` and `--account` or not, on a machine with no config file, the installer shall write one whose table `main` holds them.
- [x] **INSTALL-081**: If only some of `--main`, `--host-key` and `--as` are given, or any of these, `--port` or `--account` where a config file is there that says something else, then the installer shall refuse.
- [x] **INSTALL-082**: When the config has a table `main`, the installer shall make the agent account, the work folder, the programs, LID, the settings, the line for sudo and the hands' service, and no reader's account, state folder, lab folder, root helper's folder or other service.
- [x] **INSTALL-083**: When the config has a table `main`, the installer shall leave the agent account with an Ed25519 ssh key without a passphrase in `~/.ssh/lid-homelab`, which only that account can read, and shall keep one that is there.
- [x] **INSTALL-084**: When it finishes on a machine whose config has a table `main`, the installer shall print the command that lets the machine's key in on the main machine, with the public key in it, and the command that logs the agent account in where it has no login.
- [x] **INSTALL-085**: If the config has a table `main` and the first install was of a main machine, or the other way round, then the installer shall refuse and change nothing.
- [x] **INSTALL-086**: When `uninstall` runs on a machine whose config names others, it shall shut the way in for them and end every ssh connection of the agent account before it looks for running processes again, and shall not refuse because of these; if it refuses all the same, then it shall have let them in again.
- [x] **INSTALL-088**: When the installer has finished, sshd's files shall be those that the config asks for (MACHINES-020, MACHINES-021), and where a key has gone from them every ssh connection of the agent account shall have been ended.
- [x] **INSTALL-087**: When `uninstall` has finished on a machine whose config has a table `main`, nothing of INSTALL-082 but what INSTALL-051 keeps shall be left, and it shall have said how to take the machine out of the main machine's config.
