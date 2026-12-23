# Install specs

Design: `install-design.md`. Code: `install.sh`, `lid_homelab/install.py`. Tests: `tests/test_install.py`, and `tests/system/inside.py`, which `tests/system/run` starts in throwaway containers.

"Unchanged machine" below means: no account, file or folder added, removed or altered, apart from packages.

## Before anything changes

- [x] **INSTALL-001**: If `install.sh`, or the `install` or `uninstall` command, is run by an account other than root, then it shall say so, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-002**: If the system is not Debian 12 or later or Fedora 43 or later by `/etc/os-release`, or its processor is not x86-64 or ARM64, then the installer shall name what it supports, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-003**: When `python3` is missing on a supported system, `install.sh` shall install it from the system's packages and go on.
- [x] **INSTALL-004**: When there is no config file, the installer shall take the owner's account from `--owner`, or else from the account that called `sudo`, and the owner's name from `--name`, or else from the system's full name for that account, or else from the account's name.
- [x] **INSTALL-005**: If the owner's account cannot be told, does not exist or is `root`, then the installer shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-006**: When a config file is there, the installer shall use it and not change it; if it is refused by the config loader, or `--owner` or `--name` is given as well, then the installer shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-007**: If the agent account, the state folder, the work folder, the program folder, the program link or the settings file exists and is not in the list of what was made, then the installer shall name each one that does, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-008**: If a folder that would hold the state or the work folder is a link, does not belong to root, or can be written by its group or others, then the installer shall name it, leave the machine unchanged and exit with status 1.
- [x] **INSTALL-009**: When its checks pass, the installer shall print what it will do and go on only after a yes, or at once where `--yes` is given; if there is no terminal to ask on and no `--yes`, then it shall leave the machine unchanged and exit with status 1.
- [x] **INSTALL-010**: When accounts other than the owner can enter the owner's home folder, the installer shall warn of it and go on.

## What it makes

- [x] **INSTALL-020**: When it installs, the installer shall make the agent account with a home only that account can enter, no usable password and no group but its own.
- [x] **INSTALL-021**: When it installs, the installer shall make the state folder, owned by the owner and closed to every other account, and the work folder, owned by the agent account, readable by the owner's group and closed to others.
- [x] **INSTALL-022**: When it installs, the installer shall install Claude Code from Anthropic's package repository with signature checks on, using the key kept in this repo.
- [x] **INSTALL-023**: If the LID it fetched is not at the commit the package names, then the installer shall not put it in place and shall exit with status 1.
- [x] **INSTALL-024**: When it installs, the installer shall leave the agent account's Claude Code with the plugins `linked-intent-dev` and `arrow-maintenance` on, at the version the package names, read from root's copy, before that account has run a session.
- [x] **INSTALL-030**: While the package is installed, Claude Code shall refuse the agent account's attempt to turn one of those plugins off, and shall have it on again after a session when that account has uninstalled it.
- [x] **INSTALL-025**: While the package is installed, the agent account shall be able to write none of these, nor to replace them: the config file, the list of what was made, the programs, LID, the settings file and the state folder.
- [x] **INSTALL-026**: When it finishes, the installer shall check INSTALL-025 as the agent account, that `sudo` allows that account nothing and that it is in no group but its own, and exit with status 1 naming what failed if any of these does not hold.
- [x] **INSTALL-027**: The installer shall add each account, file and folder it makes to the list before making it, apart from the list and the folder holding it, and from packages and the files that set up their repository.
- [x] **INSTALL-028**: When it finishes, the installer shall tell the owner how to log the agent account in to Claude Code, and shall neither ask for nor store a credential.
- [x] **INSTALL-029**: If a step fails, then the installer shall stop there, name the step, say that running it again carries on, and exit with status 1.

## Again

- [x] **INSTALL-040**: When run on a machine it installed, or where an earlier run stopped part-way, the installer shall bring programs, LID, settings, owners and modes to what a first run makes, and shall not change the config file, the agent account's home other than Claude Code's record of plugins, or the contents of the state and work folders.

## Taking it off

- [x] **INSTALL-050**: When `uninstall` is run, it shall remove the settings file, the programs, their link and LID, and keep the agent account and its home, the state and work folders and the config file, naming what it removes and what it keeps.
- [x] **INSTALL-051**: Where `--with-data` is given, `uninstall` shall also remove the agent account and its home, the state and work folders and the config file, each only if it is in the list of what was made.
- [x] **INSTALL-052**: `uninstall` shall not remove the lab repo or any package, also where `--with-data` is given.
- [x] **INSTALL-053**: If the agent account has a process running, then `uninstall` shall remove nothing and exit with status 1.
- [x] **INSTALL-054**: `uninstall` shall go on only after a yes, or where `--yes` is given.
- [x] **INSTALL-055**: When the installer is run after an `uninstall` without `--with-data`, it shall use the account, folders and config file that were kept.
