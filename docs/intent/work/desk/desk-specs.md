# Desk specs

Design: `desk-design.md`. Code: `lid_homelab/desk.py`. Tests: `tests/test_desk.py`.

- [x] **WORK-DESK-001**: When a program connects to the desk's socket, the desk shall take the account the system names for the connection as the one that asks, whatever the request says.
- [x] **WORK-DESK-002**: If an account asks for something that the design's table does not allow it, then the desk shall refuse it and change nothing.
- [x] **WORK-DESK-003**: If an account is neither the owner's nor the agent's, then the desk shall refuse every request of its.
- [x] **WORK-DESK-004**: If a request is not one JSON object with a known verb and exactly the keys of that verb, then the desk shall refuse it, say why, and go on serving.
- [x] **WORK-DESK-005**: If a request's line is longer than 1 MiB or it states a bundle of more than 512 MiB, then the desk shall refuse it without reading the rest.
- [x] **WORK-DESK-006**: If a request's line has not arrived in full within 30 seconds, or its bundle within 10 minutes, then the desk shall drop the connection and keep nothing of it.
- [x] **WORK-DESK-007**: While an account has 32 connections open, the desk shall refuse a further one of that account and go on serving the other account.
- [x] **WORK-DESK-008**: The desk shall carry out one change at a time, and a request that waits shall not hold up others.
- [x] **WORK-DESK-009**: When a waiting request has nothing to be told for 60 seconds, or 15 for `next`, the desk shall answer that there is nothing yet.
- [x] **WORK-DESK-019**: When a program follows an epic, the desk shall answer with the epic once the owner has caused an event of it after the number of events that the program names.
- [x] **WORK-DESK-020**: When `lid-homelab draft` is run, it shall print the epic's post as it now is, its revision, the number of its last event, each walk's state and what the owner has said since an agent last revised it, or since the event that `--after` names; with `--wait`, once there is such an event of the owner's.
- [x] **WORK-DESK-021**: When `lid-homelab revise` is run, it shall have the desk revise the epic that the file names from the revision that is given, and print the revision that resulted.
- [x] **WORK-DESK-022**: When the epic is revised by a command, the desk shall record the revision as an agent's, also when the owner's account ran it.
- [x] **WORK-DESK-023**: The desk shall answer requests for a card to try, and take what came of it, from the agent account alone.
- [x] **WORK-DESK-024**: When an epic is posted or revised by a command, the desk shall wait up to 30 seconds until its repos have been read, and the command shall print the warnings and hints of the preflight, and for each walk a way to `auto` that is known by then.
- [x] **WORK-DESK-025**: The command `draft` shall print the verdict of each walk with its reasons and the way to `auto`, and what the preflight found; with `--wait` it shall also return once nothing of the draft is left to be read or tried and, since the event that it counts from, a check ended otherwise than its card says or the model found a way to `auto` other than `none`.
- [x] **WORK-DESK-010**: When something a waiting request waits for happens, the desk shall answer that request at once.
- [x] **WORK-DESK-011**: When an epic is posted, the desk shall record as its poster the account that asked.
- [x] **WORK-DESK-012**: If another process is writing the record, then the desk shall end at its start with the reason.
- [x] **WORK-DESK-013**: When the desk is told to stop, it shall finish the change it is making and then end.
- [x] **WORK-DESK-015**: When the desk refuses a request before it has read all of it, the program that asked shall still give the desk's reasons.
- [x] **WORK-DESK-016**: When systemd starts the desk, the desk shall tell it that it is ready only once its socket answers.
- [x] **WORK-DESK-014**: If a request fails for a reason that is the desk's own, then the desk shall answer that it failed, without the details, write the details to its log, and go on serving.
- [x] **WORK-DESK-017**: If the desk cannot take a connection, for want of open files or threads, then it shall go on serving, and take connections again once it can.
- [x] **WORK-DESK-018**: If a check that a stop cut short cannot be finished at the desk's start, then the desk shall answer requests all the same.

## Other machines

- [x] **WORK-DESK-026**: If a request holds a `machine` and is not from the agent account, holds one that is not the key of a machine in the config, or asks for something else than `next`, `take`, `started`, `failed`, `card`, `ask`, `amend`, `hand-in`, `wait`, `to-try`, `tried` or `untried`, then the desk shall refuse it.
- [x] **WORK-DESK-027**: If a request holds a `machine` and is about a walk whose card names another or that is not there, then the desk shall refuse both alike and change nothing; the sessions that `next` lists are none that it is about.
- [x] **WORK-DESK-028**: The desk shall admit 32 connections of each account at once; a request that holds the key of a machine in the config shall count not with these but with the others of that key, of which it shall admit 12.
- [x] **WORK-DESK-029**: When asked for `machines`, the desk shall give `main` and every machine of the config, each with the seconds since its hands last asked for anything, or with nothing where they have not since the desk started, and with whether they speak the desk's form of requests.
- [x] **WORK-DESK-030**: If `next` is asked in another form of requests than the desk's, by its number or for want of one, then the desk shall refuse it, say that this machine has to be updated, and keep that for `machines` and the page until `next` is asked in its own; and until then it shall refuse this machine's `take` and `to-try` in the same way.
