# Machines specs

Design: `machines-design.md`. Code: `lid_homelab/machines.py`, `lid_homelab/wire.py`. Tests: `tests/test_machines.py`, `tests/system/inside.py`.

## Adding and removing

- [x] **MACHINES-001**: When `lid-homelab machine invite <name>` is run on the main machine, it shall print the command that sets another machine up as this name, with the main machine's address, its Ed25519 ssh host key, the port where it is not 22 and the agent account where it is not `lidagent`; the installer shall take that command as it is.
- [x] **MACHINES-002**: `machine invite` shall take the address and the port from `--address` and `--port`, and each that is not given from the ssh session it is run in; if there is no address, then it shall print no command and say that `--address` is needed; if nothing tells the port, then it shall use 22 and say so.
- [x] **MACHINES-003**: If the name given to `machine invite` or `machine add` is `main` or no name by CONFIG-041, or the key given to `machine add` is no key by CONFIG-051 or that of another machine, or the name is that of a machine with another key, then the command shall refuse and change nothing.
- [x] **MACHINES-004**: When root runs `lid-homelab machine add <name> <key>`, the config shall name the machine with this key, everything else in the file shall stay as it was to the byte, sshd shall let the key in through the machine's door, the desk shall know the machine, and the command shall have said that the machine can be given a branch of any repo in the config.
- [x] **MACHINES-005**: When root runs `lid-homelab machine remove <name>`, the config shall name the machine no more, every other key shall have the value that it had, sshd shall refuse its key, every ssh connection of the agent account shall have been ended, and the desk shall answer nothing that is asked with its key.
- [x] **MACHINES-006**: If the config file with a machine more or less would not read as the old one with that machine more or less, then the command shall change nothing and say what to edit by hand.
- [x] **MACHINES-007**: If a step of `machine add` fails, then the command shall put the config and sshd's files back as they were before it, have sshd read them again, and say what failed.
- [x] **MACHINES-013**: If a step of `machine remove`, of the installer or of `uninstall` fails after a key has gone from sshd's files, then the key shall not be put back but by an `uninstall` that refuses; and `machine remove` shall have done the steps that are left, and shall say what failed and whether the machine is still let in.
- [x] **MACHINES-014**: If sshd does not take its configuration, then the package shall not tell it to read its files again, and shall say so.
- [x] **MACHINES-010**: When `machine add` is run with a name and a key that the config has, or `machine remove` with a name that it does not have, the command shall leave the config as it is and do the rest of what MACHINES-004 or MACHINES-005 says.
- [x] **MACHINES-050**: When `machine add` or `machine remove` is run, every ssh connection that the agent account had then shall have been ended, whether or not a key goes; if one cannot be, the command shall say so and end with status 1.
- [x] **MACHINES-011**: When `machine remove` is stopped at any point, the machine's key shall be out of sshd's reach whenever the config does not name the machine.
- [x] **MACHINES-012**: While a `machine` command that changes something or the installer or `uninstall` runs, another of them shall refuse; no account but root shall be able to bring that about.
- [x] **MACHINES-008**: When `lid-homelab machine list` is run on the main machine by the owner or the agent account, it shall print `main` and each machine of the config with the time since its hands were last heard from, or that they were not, and that it has to be updated where its hands speak another form of requests.
- [x] **MACHINES-009**: If a command that needs the record, the page, the root helper or the owner's repos is run on another machine, then it shall do nothing, and say that it belongs on the main machine and give its address.

## The door

- [x] **MACHINES-020**: While the config names other machines, sshd shall take for the agent account only the keys of these machines, wherever the connection comes from, and for each only the command `lid-homelab door` with that key, without a terminal, forwarding of any kind, an agent, X11, `~/.ssh/rc` or `~/.bashrc`.
- [x] **MACHINES-021**: While the config names no other machine, no file of this package shall be among sshd's.
- [x] **MACHINES-022**: If sshd refuses its configuration with the way in, something else than MACHINES-020 would hold for the agent account, it would take a variable of the environment from the other side other than `TERM`, `TZ`, `GIT_PROTOCOL` and those for language and colour, a rule of sshd's on accounts or groups shuts it out, sshd does not ask PAM, or there is no sshd, then `machine add` and the installer shall put sshd's files back as they were and name the setting or what is missing.
- [x] **MACHINES-049**: If something that sshd reads has a `Match` that may hold for some connections of the agent account and not for all, as one on an address, a host or a port, and stands before the package's file, or takes a variable of the environment that MACHINES-022 does not name, then `machine add` and the installer shall put sshd's files back as they were and name the file.
- [x] **MACHINES-023**: When a request comes in, `lid-homelab door <key>` shall pass it to the desk with `machine` set to that key, whatever it held there, and shall pass what follows the line, and the whole answer, on unchanged.
- [x] **MACHINES-024**: If the first line of a request does not come within 30 seconds, is longer than 1 MiB or is not a JSON object, then the door shall answer with a refusal and pass nothing on.
- [x] **MACHINES-025**: When either side closes its end, the door shall pass on what has come from the other side to it and end.
- [x] **MACHINES-026**: While 12 doors of a key are open, a further one shall answer with a refusal and connect to nothing.
- [x] **MACHINES-027**: If the desk cannot be reached, then the door shall answer with a refusal that says so.
- [x] **MACHINES-028**: When nothing has come from the other side of an ssh connection of the agent account for 60 seconds, ssh's own answers included, sshd shall end it within another two minutes.

## The other end

- [x] **MACHINES-040**: When a program of the package asks the desk on another machine, it shall do so over ssh to the config's address, port and account, with the agent account's key for this and no other, no file of settings, and no question to anybody.
- [x] **MACHINES-041**: If the host at the config's address shows another key than the config's, then nothing of a request shall be sent.
- [x] **MACHINES-042**: While the hands run on another machine, they shall keep one connection to the main machine open, and no other program of the package there shall make one.
- [x] **MACHINES-043**: If there is no connection to the main machine, then a request shall fail at once with the reason that ssh gave last.
- [x] **MACHINES-048**: If something on this machine keeps the hands from making or using the connection, such as a full disk or a folder that is gone, then they shall log it and try again as MACHINES-044 says.
- [x] **MACHINES-044**: While the main machine cannot be reached, the hands shall try again after 2 seconds and then after up to 30; while it refuses their key, once in 60 seconds; and they shall write a reason to their log only when it is another than the last.
- [x] **MACHINES-045**: When the hands end, the connection that they keep shall end with them, and when they start, one that is left over shall be ended.
- [x] **MACHINES-046**: When nothing has come from the main machine on the connection for between 60 and 90 seconds, ssh's own answers included, the connection shall end, and what waits on it shall fail.
- [x] **MACHINES-047**: If the connection breaks while work is handed in, then the command shall say that the work may have arrived, and to run `lid-homelab walk wait` before handing it in again.
