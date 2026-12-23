# Runner specs

Design: `runner-design.md`. Code: `lid_homelab/merge.py` (taking work back), `lid_homelab/runner.py` (the desk's half), `lid_homelab/hands.py` (the hands and the session's command). Tests: `tests/test_merge.py`, `tests/test_runner.py`, `tests/test_hands.py`.

## Starting

- [x] **WORK-RUNNER-001**: The desk shall offer a walk to the hands only while it is ready, its approval holds, fewer than 3 walks are running, waiting or checking, and no such walk has a scope that overlaps its own.
- [x] **WORK-RUNNER-002**: If a ready walk's approval does not hold, then the desk shall fail the walk with that reason and not offer it.
- [x] **WORK-RUNNER-003**: When the hands take a walk, the desk shall give its card, its epic's request, its mode and a bundle that holds only the branch it goes into.
- [x] **WORK-RUNNER-004**: If the lab repo or the walk's branch is not there, then the desk shall not offer the walk and shall say why where the walk is shown.
- [x] **WORK-RUNNER-005**: When the hands start a walk, they shall give it a new clone on the branch `walk/<walk>` and move an earlier folder of the walk aside.
- [x] **WORK-RUNNER-006**: If the hands report a start from a commit that is not on the walk's branch in the lab repo, then the desk shall refuse the report.
- [x] **WORK-RUNNER-008**: When a session starts, its folder shall be marked as trusted for Claude Code, and the rest of the agent account's Claude Code settings shall stay as they are.
- [x] **WORK-RUNNER-009**: The hands shall reach tmux only through the socket `.tmux` in the work folder.
- [x] **WORK-RUNNER-007**: If a session shows no sign of having begun within 60 seconds, then the hands shall end it and report the walk as failed with what its screen showed.

## While it runs

- [x] **WORK-RUNNER-020**: When a session asks a question, its command shall print the owner's answer once there is one, after a restart of the desk too.
- [x] **WORK-RUNNER-021**: When a session hands in work, its command shall print whether the work was merged, returned with the reasons, or held.
- [x] **WORK-RUNNER-022**: When a walk's session has ended and the walk has not, the hands shall bring the same session back in the same folder.
- [x] **WORK-RUNNER-023**: If a walk's session ends 3 times within an hour, then the hands shall report the walk as failed.
- [x] **WORK-RUNNER-024**: When a walk is stopped, the hands shall end its session and leave its folder.
- [x] **WORK-RUNNER-025**: When the owner attaches to a session, the command shall first say that all it shows comes from the agent account and that no password is to be typed there.
- [x] **WORK-RUNNER-027**: While a walk's session has shown nothing new for 10 minutes and has no command waiting on the desk, the desk shall show the walk as quiet, and shall stop when the session shows something new.
- [x] **WORK-RUNNER-028**: When an answer or a return has come for a walk whose session has no command waiting on the desk and has shown nothing new for a minute, the hands shall bring the session back, told to ask what came.

- [x] **WORK-RUNNER-029**: When the hands ask what is next, the desk shall answer from the record and the sessions they name alone, by the design's table of what the hands are told to do.

- [x] **WORK-RUNNER-030**: If a session hands in work while its folder has changes that are not committed, or has no commit of its own, then its command shall refuse and say so, and send nothing.
- [x] **WORK-RUNNER-031**: When a session refreshes, its command shall fetch its branch as the lab repo has it now, and change nothing in the folder's files.
- [x] **WORK-RUNNER-032**: While the desk cannot be reached, the hands and a waiting command shall go on trying.

## Taking work back

- [x] **WORK-RUNNER-040**: When work is handed in, the desk shall take from the bundle only the branch `walk/<walk>`, and no other ref of the lab repo shall change by it.
- [x] **WORK-RUNNER-041**: If a bundle is damaged, holds an object git's checks refuse or lacks the branch, then the desk shall refuse it and leave the walk running.
- [x] **WORK-RUNNER-042**: If the work has no commit beyond the walk's start or does not descend from it, then the desk shall return it.
- [x] **WORK-RUNNER-043**: If any commit of the work changes a file outside the card's scope, then the desk shall return it and name the files.
- [x] **WORK-RUNNER-044**: If the work does not merge into its branch as the branch is now, then the desk shall return it and name the files that conflict.
- [x] **WORK-RUNNER-045**: If any commit of the work changes a file that the design lists as run or obeyed by tools, in letters of any case, then the desk shall hold the work and name the files.
- [x] **WORK-RUNNER-046**: If any commit of the work adds a submodule, or a symbolic link that is absolute or leads out of the repo, then the desk shall hold the work and name it.
- [x] **WORK-RUNNER-047**: While a walk's mode is `manual`, the desk shall hold its work.
- [x] **WORK-RUNNER-048**: If the owner's checkout has changes of its own in a file that the merge would write, then the desk shall hold the work and leave the checkout and the branch as they are.
- [x] **WORK-RUNNER-049**: When several reasons apply to work, the desk shall give all of them, and shall return the work when one of them is a reason to return it.
- [x] **WORK-RUNNER-050**: The desk shall run no hook of the lab repo and nothing that the work brings with it.

## Merging

- [x] **WORK-RUNNER-060**: When work is neither returned nor held, or an `accept` holds for held work, the desk shall merge it as a commit with two parents whose message names the epic, the walk and the approval.
- [x] **WORK-RUNNER-061**: When the branch is checked out in the lab repo, the desk shall bring the checkout to the merge and keep the owner's changes in other files.
- [x] **WORK-RUNNER-062**: If the branch has moved since the merge was made, then the desk shall not move it, and shall check and merge the work anew.
- [x] **WORK-RUNNER-063**: When the desk starts and finds a walk in `checking` whose work is merged already, it shall write `merged` with that merge and not merge again; when it is not merged, the desk shall check it anew.
- [x] **WORK-RUNNER-064**: When held work is accepted, the desk shall check the reasons for returning again before it merges.
