# Runner specs

Design: `runner-design.md`. Code: `lid_homelab/merge.py` (taking work back), `lid_homelab/runner.py` (the desk's half), `lid_homelab/hands.py` (the hands and the session's command). Tests: `tests/test_merge.py`, `tests/test_runner.py`, `tests/test_hands.py`.

## Starting

- [x] **WORK-RUNNER-001**: The desk shall offer a walk to the hands only while it is ready, its approval holds, fewer than 3 walks are under way on the machine that its card names, as the design's section "Starting a walk" counts them, and no such walk in the same repo has a scope that overlaps its own.
- [x] **WORK-RUNNER-010**: The desk shall start each walk from, judge its work against and merge it into the repo that the config gives for the name on its card, and no other.
- [x] **WORK-RUNNER-012**: If the folder of a repo, its git folder, a folder of another worktree of it, a folder above one of these or a link on the way there belongs to another account than the owner's and root's, or the agent's or the reader's account can write to it, then the desk shall not use the repo, and shall say why where a walk for it is shown.
- [x] **WORK-RUNNER-011**: When the hands start or bring back a session, Claude Code shall run with the model that was approved for the driver, and with its own default where the approval names none.
- [x] **WORK-RUNNER-002**: If a ready walk's approval does not hold, then the desk shall fail the walk with that reason and not offer it.
- [x] **WORK-RUNNER-003**: When the hands take a walk, the desk shall give what its session is told, as the design's section "While it runs" lists it under `card`, and a bundle that holds only what the walk starts from or merges with.
- [x] **WORK-RUNNER-004**: If the walk's repo or its branch is not there, the config has no such repo or machine, the repo is a shallow clone, or the branch is only another name for one, then the desk shall not offer the walk and shall say why where the walk is shown.
- [x] **WORK-RUNNER-005**: When the hands start a walk, they shall give it a new clone on the branch `walk/<walk>` and move an earlier folder of the walk aside.
- [x] **WORK-RUNNER-006**: If the hands report a start from a commit that is not in what the walk was given to start from, its branch or its epic's gathered work, then the desk shall refuse the report.
- [x] **WORK-RUNNER-008**: When a session starts, its folder shall be marked as trusted for Claude Code, and the rest of the agent account's Claude Code settings shall stay as they are.
- [x] **WORK-RUNNER-009**: The hands shall reach tmux only through the socket `.tmux` in the work folder.
- [x] **WORK-RUNNER-007**: If a session shows no sign of having begun within 60 seconds, then the hands shall end it and report the walk as failed with what its screen showed.

## While it runs

- [x] **WORK-RUNNER-033**: When a session proposes an addendum, its command shall print whether the owner signed it, or declined it with the reason.
- [x] **WORK-RUNNER-034**: When an addendum has been signed, what a session is told of its walk shall have the new card, and work handed in shall be judged by it.
- [x] **WORK-RUNNER-037**: If the approval of a walk, or of the addendum to it, does not hold when its work is about to be merged, then the desk shall hold the work with that reason.
- [x] **WORK-RUNNER-035**: When an addendum has been signed for a walk that had failed, the hands shall bring its session back in the folder it had, told to ask what came.
- [x] **WORK-RUNNER-036**: When `lid-homelab amend` is run with a walk that has failed, it shall propose the addendum in the file for that walk.
- [x] **WORK-RUNNER-020**: When a session asks a question, its command shall print the owner's answer once there is one, after a restart of the desk too.
- [x] **WORK-RUNNER-021**: When a session hands in work, its command shall print whether the work was merged, returned with the reasons, held, or gathered, and in the last case whether the session is now to land the epic or has nothing more to do.
- [x] **WORK-RUNNER-022**: When a walk's session has ended and the walk has not, the hands shall bring the same session back in the same folder.
- [x] **WORK-RUNNER-023**: If a walk's session ends 3 times within an hour, then the hands shall report the walk as failed.
- [x] **WORK-RUNNER-024**: When a walk is stopped, the hands shall end its session and leave its folder.
- [x] **WORK-RUNNER-025**: When the owner attaches to a session, the command shall first say that all it shows comes from the agent account and that no password is to be typed there.
- [x] **WORK-RUNNER-027**: While a walk's session has shown nothing new for 10 minutes and has no command waiting on the desk, the desk shall show the walk as quiet, and shall stop when the session shows something new.
- [x] **WORK-RUNNER-028**: When an answer or a return has come for a walk whose session has no command waiting on the desk and has shown nothing new for a minute, the hands shall bring the session back, told to ask what came.

- [x] **WORK-RUNNER-029**: When the hands ask what is next, the desk shall answer from the record and the sessions they name alone, by the design's table of what the hands are told to do.

- [x] **WORK-RUNNER-030**: If a session hands in work while its folder has changes that are not committed, or, for a walk that does not land its epic, has no commit of its own, then its command shall refuse and say so, and send nothing.
- [x] **WORK-RUNNER-031**: When a session refreshes, its command shall fetch what its work goes into as the walk's repo has it now, and change nothing in the folder's files.
- [x] **WORK-RUNNER-032**: While the desk cannot be reached, the hands and a waiting command shall go on trying.

## On which machine

- [x] **WORK-RUNNER-081**: The desk shall tell the hands of a machine to start and to resume walks whose cards name it, and no others, and shall tell them to end a session of a walk whose card names another machine.
- [x] **WORK-RUNNER-082**: While 3 walks are under way whose cards name one machine, the desk shall offer no other walk that names it, and shall offer those of other machines.
- [x] **WORK-RUNNER-083**: While a walk that is under way has a scope that overlaps that of another in the same repo, the desk shall not offer the other, whichever machines the two name.
- [x] **WORK-RUNNER-084**: While the hands of a machine have not asked the desk for anything for 180 seconds, since the desk started where they have not asked at all, speak another form of requests than the desk, or are on a machine that the config does not know, the page shall say which of these it is at each walk that names the machine and is running, or is approved and waits for nothing else.
- [x] **WORK-RUNNER-085**: When the owner runs `lid-homelab attach` on the main machine for a walk whose card names another, the command shall name that machine and attach to nothing.
- [x] **WORK-RUNNER-086**: The desk shall tell which walks are quiet for each machine from what its own hands last said, whatever those of another say since.

## Taking work back

- [x] **WORK-RUNNER-040**: When work is handed in, the desk shall take from the bundle only the branch `walk/<walk>`, and no other ref of the lab repo shall change by it.
- [x] **WORK-RUNNER-041**: If a bundle is damaged, holds an object git's checks refuse, lacks the branch, takes git longer than a minute at one step or changes more files than git can list in 32 MiB, then the desk shall refuse it and leave the walk running.
- [x] **WORK-RUNNER-042**: If the work of a walk that does not land its epic has no commit that what it goes into does not have already, or does not descend from the walk's start, then the desk shall return it.
- [x] **WORK-RUNNER-043**: If any commit of the work changes a file outside the card's scope, the walk's own change and its report, then the desk shall return it and name the files.
- [x] **WORK-RUNNER-044**: If the work does not merge into its branch as the branch is now, then the desk shall return it and name the files that conflict.
- [x] **WORK-RUNNER-045**: If any commit of work that is to reach a branch changes a file that the design lists as run or obeyed by tools, in letters of any case, then the desk shall hold the work and name the files.
- [x] **WORK-RUNNER-046**: If any commit of work that is to reach a branch adds a submodule, or a symbolic link that is absolute, leads out of the repo or into its `.git`, or has a `..` after a name, then the desk shall hold the work and name it.
- [x] **WORK-RUNNER-047**: While a walk's mode is `manual`, the desk shall hold its work when that is to reach a branch.
- [x] **WORK-RUNNER-048**: If the owner's checkout has changes of its own in a file that the merge would write, then the desk shall hold the work and leave the checkout and the branch as they are.
- [x] **WORK-RUNNER-049**: When several reasons apply to work, the desk shall give all of them, and shall return the work when one of them is a reason to return it.
- [x] **WORK-RUNNER-050**: The desk shall run no hook of the lab repo and nothing that the work brings with it.
- [x] **WORK-RUNNER-051**: When a bundle is refused or its work is returned on being handed in, the lab repo shall have no object and no ref that it did not have before.
- [x] **WORK-RUNNER-052**: The desk shall hold what the merge changes on the branch to the same reasons as what the work's commits change, and shall merge no other tree than the one it judged.
- [x] **WORK-RUNNER-053**: If the work has more than 1,000 commits, then the desk shall return it; if the files it writes come to more than 200 MiB, one that has several names counted under each, then the desk shall hold it.
- [x] **WORK-RUNNER-054**: If work that is in the repo cannot be judged or merged because of a fault, then the desk shall hold it with the reason, or return it where it was to be gathered, and when the record could not be written, shall take the walk up again the next time the hands ask what is next.
- [x] **WORK-RUNNER-057**: If the record refuses what would settle a walk, then the desk shall hold that walk's work, or return it where it was to be gathered, and go on with the others.
- [x] **WORK-RUNNER-058**: If a walk has handed in work 50 times since it was last started or an addendum to it was signed, then the desk shall fail it when it hands in more.
- [x] **WORK-RUNNER-055**: While the owner is in the middle of a rebase of the branch, the desk shall hold the work.
- [x] **WORK-RUNNER-056**: When the desk stops git, it shall stop all that git started as well; and the desk's use of git shall leave no process running, no file open and nothing written in the system's shared temporary folder.

## Landing together

- [x] **WORK-RUNNER-070**: While a walk of an epic that lands together is under way or held, the desk shall offer no other walk of that epic.
- [x] **WORK-RUNNER-071**: When a walk of an epic that lands together is taken, the desk shall give the gathered work of the epic to start from, and the branch as it is while nothing is gathered.
- [x] **WORK-RUNNER-072**: When work of an epic that lands together is handed in and is not returned, the desk shall merge it into the epic's gathering ref, make the walk `gathered`, and change no branch of the repo and no checkout; it shall hold nothing and ask for no reading of risk.
- [x] **WORK-RUNNER-073**: When work of an epic that lands together is gathered, and every other walk of it that was ever approved is gathered or merged, the desk shall make the walk that was gathered last land the epic.
- [x] **WORK-RUNNER-079**: While another walk of an epic that lands together has ever been approved and is neither gathered nor merged, the desk shall not offer the walk that lands the epic, and shall say which it waits for.
- [x] **WORK-RUNNER-074**: When the walk that lands an epic refreshes, the desk shall give both the gathered work and the branch.
- [x] **WORK-RUNNER-075**: The desk shall judge the work of the walk that lands an epic by the whole of what it changes on the branch, against the scopes of all walks that land with it and with the change of each held to its form, and shall hold it when one of those is `manual`, has an approval that does not hold, or when a walk that the owner approved or signed an addendum for, after the last landing of the epic began and before this one did, does not land with it, taken out of the epic and put back or not.
- [x] **WORK-RUNNER-087**: When the work of a walk that lands an epic and is not `manual` itself is held because others that land with it are, the reason shall name these.
- [x] **WORK-RUNNER-076**: If the work of the walk that lands an epic lacks something that is gathered, then the desk shall return it.
- [x] **WORK-RUNNER-077**: When an epic lands, the desk shall make one merge on the branch and write `merged` with it for every walk whose gathered work is in it and for no other, for the one that landed it last, also when it was stopped on the way with the landing walk `checking` or `held`.
- [x] **WORK-RUNNER-078**: While no work of an epic is gathered that is not merged, a walk of it shall start from the branch as it then is; when a walk of an epic that lands together is taken and none is being checked, the gathering ref shall hold what was gathered last and nothing that a stop of the desk left there.
- [x] **WORK-RUNNER-080**: When an addendum is signed with another model for the driver than a session was opened with, the hands shall end that session and bring it back with that model; when a session is told of a signed addendum, it shall be told the mode that was signed.

## Merging

- [x] **WORK-RUNNER-060**: When work is neither returned nor held, or an `accept` holds for held work, the desk shall merge it as a commit with two parents whose message names the epic, the walk and the approval.
- [x] **WORK-RUNNER-061**: When the branch is checked out, in the lab repo or in another worktree of it, the desk shall bring that checkout to the merge, keep the owner's changes in other files, and give new files the modes that git gives them by default.
- [x] **WORK-RUNNER-062**: If the branch has moved since the work was judged, then the desk shall not move it, and shall judge and merge the work anew.
- [x] **WORK-RUNNER-063**: When the desk finds a walk in `checking` after a stop, it shall write `merged` when the branch has a merge of the work that names this epic, walk and approval; write `gathered` when the epic's gathering ref has such a merge; return the work when the repo does not have it; and otherwise judge it anew.
- [x] **WORK-RUNNER-064**: When held work is accepted, the desk shall check the reasons for returning again before it merges.
- [x] **WORK-RUNNER-065**: If the merge of held work would be another than the one the owner accepted, because the branch has moved or the tree differs, then the desk shall not make it, and shall ask the owner to look again.
