# Apply specs

Design: `apply-design.md`. Code: `lid_homelab/root.py` (the helper), `lid_homelab/apply.py` (the desk's side), and the page. Tests: `tests/test_root.py`, `tests/test_apply.py`, `tests/browser/`, and `tests/system/inside.py` on a machine. "The helper" is `lid-homelab root`; "a change", "the package" and "a run" are as the design defines them.

## A change

- [x] **APPLY-001**: The desk shall take a walk's own folder `changes/<epic>/<walk>/` to be in its scope, whatever its card says.
- [x] **APPLY-002**: If handed-in work has that folder and the change in it is not sound, then the desk shall return the work with every reason at once.
- [x] **APPLY-003**: The package shall hold the scripts, the touched paths and every used file as they are in the merge commit, and nothing else of the repo.
- [x] **APPLY-004**: When work with a change is merged, the desk shall record that the walk has one.
- [x] **APPLY-005**: If a folder on the way to a touched path is a link, does not belong to root, or can be written by others than root, then the desk shall return the work and the helper shall run nothing, each naming that folder.

## Reading and signing

- [x] **APPLY-010**: For a walk with a change, the page shall show all of the package, with a word in place of what cannot be seen.
- [x] **APPLY-011**: While any part of the package has not been on the screen, the page's button to apply shall not work and shall say so.
- [x] **APPLY-012**: When the owner applies a change with the right password, the desk shall sign a statement that names the epic, the walk and the package's SHA-256, record `applying`, and hand statement, signature and package to the helper.
- [x] **APPLY-013**: If the package is not the one the page showed, the password is wrong, the helper cannot be reached, or a run is under way, then the desk shall sign and record nothing and say why.
- [x] **APPLY-016**: The package shall name the repo that its walk is for and `main` as the machine it is for.
- [x] **APPLY-014**: If a walk that was merged later, by the repo's history, by the order in which the work of two that landed together was gathered, or, on another branch or in another repo, by the time of its merge, touches a path of the change, a path above it or one below it, and is applied, then the desk shall refuse to apply the change and name that walk, also when the other's repo is not there or the config does not name it any more; if neither its repo nor the root helper can tell what the other touched, then the desk shall refuse as well.
- [x] **APPLY-015**: When the owner sets a change aside, the desk shall record it, and shall let the owner apply the change later.

## The helper

- [x] **APPLY-020**: The helper shall take requests from the owner's account and from no other.
- [x] **APPLY-021**: If the signature does not verify against the helper's copy of the owner's key, or the statement is not an apply or undo of one walk, then the helper shall refuse and run nothing.
- [x] **APPLY-022**: If a statement's id has been used or it was signed more than ten minutes ago, then the helper shall refuse.
- [x] **APPLY-023**: If the package does not have the signed SHA-256, names another epic or walk than the statement, or is for another machine than `main`, then the helper shall refuse.
- [x] **APPLY-024**: While a run is under way, the helper shall refuse to begin another.
- [x] **APPLY-025**: If the helper has no copy of the owner's key, or the key it is given is another one, then it shall refuse, keep its copy as it is and name `sudo lid-homelab trust`.
- [x] **APPLY-026**: When root runs `lid-homelab trust` and gives the password that opens the owner's present key, its public key shall take the place of the helper's copy.
- [x] **APPLY-027**: If the password given to `trust` is wrong, the key is not encrypted or opens with another password, or it does not belong to the owner's public key, then `trust` shall change nothing and say so.
- [x] **APPLY-028**: While the helper does not know the owner's key, the page shall name the command to run in place of a button that applies or undoes.
- [x] **APPLY-029**: When the desk records that a statement was not begun, the helper shall refuse that statement from then on.

## A run

- [x] **APPLY-030**: When a run begins, the helper shall save every touched path, with contents, owner, mode, times and extended attributes, or that it is not there, before it runs `do`.
- [x] **APPLY-031**: If the touched paths come to more than 200 MiB or 20,000 files, or a filesystem is mounted at one or below it, or one holds a device, a socket or a file with another name outside them, then the helper shall run nothing and say so.
- [x] **APPLY-032**: The helper shall run the scripts as root with `bash -eu -o pipefail`, in a folder that holds the used files under their paths in the repo, with no input and an environment of its own.
- [x] **APPLY-033**: When `do` and `check` end with status 0, the run shall be `applied`.
- [x] **APPLY-034**: If `do` or `check` ends with another status, or `do` takes longer than 30 minutes or `check` longer than 10, then the helper shall end it and take the change back.
- [x] **APPLY-035**: When a change is taken back, the helper shall run `undo` and then put back every touched path that differs from what was saved, whatever status `undo` ended with.
- [x] **APPLY-036**: When `undo` calls `put-back`, the saved files shall be back in their places before it goes on.
- [x] **APPLY-037**: When a change has been taken back, the run shall be `rolled-back` or `undone` only if `undo` ended with status 0 and every touched path is as it was saved, and otherwise `broken` with the reason.
- [x] **APPLY-038**: When the helper starts and finds a run that had begun `do`, `check` or `undo` and not ended, it shall take the change back; one that was still saving it shall end as not begun.
- [x] **APPLY-039**: The helper shall keep what the scripts say, at most the first and the last 128 KiB, for the owner's account alone, and none of it shall be in the record.
- [x] **APPLY-042**: When a script has ended or is ended, the helper shall end everything that it started and that runs in no unit of its own, before anything else is run or put back.
- [x] **APPLY-043**: While a filesystem is mounted at a touched path or below it, the helper shall neither remove nor replace that path, and the run shall end `broken`, naming the place.
- [x] **APPLY-044**: If the disk is full, then a change that has begun shall still be taken back, one that has not shall end as not begun, and the desk shall be told how the run ended.
- [x] **APPLY-045**: If `undo` has been cut off twice in a run, then the helper shall not run it again, shall put the files back and end the run as `broken`.
- [x] **APPLY-046**: If a file that a touched link leads to is not listed and differs after a change was taken back, then the run shall be `broken` and name it.
- [x] **APPLY-047**: When the helper meets an error it does not foresee, every run it was carrying out shall end as `broken`, and shall not be taken up at a later start.

## Undoing later

- [x] **APPLY-040**: When the owner undoes an applied change with the right password, the helper shall take it back with what was saved when it was applied.
- [x] **APPLY-041**: If a touched path is not as the change left it, then the page shall name it, and the helper shall refuse an undo whose statement does not name it.
- [x] **APPLY-048**: While a change that was applied later and touches a path of this one, above or below it, is applied, the page and the helper shall refuse to undo this one and name the later one.

## The record

- [x] **APPLY-050**: The desk shall record how a run ended, also when the desk was restarted while it ran.
- [x] **APPLY-051**: If the helper does not know a run that is recorded as under way, then the desk shall record that it was not begun.
- [x] **APPLY-052**: The record shall accept the events of a change in the states the design's table gives, in a closed epic too, and not in a trashed one.
- [x] **APPLY-053**: While a change is being applied or undone, its epic shall not be closed or trashed.
- [x] **APPLY-054**: While a change is to be applied, was rolled back or is broken, its epic shall be one that needs the owner.

## On the machine

- [x] **APPLY-060**: When the installer has finished, the helper shall run as root, start at boot, and be reachable by the owner's account.
- [x] **APPLY-061**: The agent account shall be able neither to reach the helper nor to read or write what it keeps.
- [x] **APPLY-062**: While a run is under way, `install` and `uninstall` shall say so, change nothing and exit with status 1.
- [x] **APPLY-063**: When the package is taken off, what has been applied shall stay as it is.
- [x] **APPLY-064**: A skill shall tell agents how to write a change, with an example that the desk finds sound.
- [x] **APPLY-065**: That skill shall tell agents to have `do` make each folder it writes into that may be missing on the machine without changing one that is there, and to name in `touches` the files in it and not the folder.
