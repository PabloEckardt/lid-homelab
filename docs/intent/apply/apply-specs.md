# Apply specs

Design: `apply-design.md`. Code: `lid_homelab/root.py` (the helper), `lid_homelab/apply.py` (the desk's side), and the page. Tests: `tests/test_root.py`, `tests/test_apply.py`, `tests/browser/`, and `tests/system/inside.py` on a machine. "The helper" is `lid-homelab root`; "a change", "the package" and "a run" are as the design defines them.

## A change

- [x] **APPLY-001**: The desk shall take a walk's own folder `changes/<epic>/<walk>/` to be in its scope, whatever its card says.
- [x] **APPLY-002**: If handed-in work has that folder and the change in it is not sound, then the desk shall return the work with every reason at once.
- [x] **APPLY-003**: The package shall hold the scripts, the touched paths and every used file as they are in the merge commit, and nothing else of the repo.
- [x] **APPLY-004**: When work with a change is merged, the desk shall record that the walk has one.

## Reading and signing

- [x] **APPLY-010**: For a walk with a change, the page shall show all of the package, with a word in place of what cannot be seen.
- [x] **APPLY-011**: While any part of the package has not been on the screen, the page's button to apply shall not work and shall say so.
- [x] **APPLY-012**: When the owner applies a change with the right password, the desk shall sign a statement that names the epic, the walk and the package's SHA-256, record `applying`, and hand statement, signature and package to the helper.
- [x] **APPLY-013**: If the package is not the one the page showed, the password is wrong, the helper cannot be reached, or a run is under way, then the desk shall sign and record nothing and say why.
- [x] **APPLY-014**: If a walk that was merged later touches a path of the change, a path above it or one below it, and is applied, then the desk shall refuse to apply the change and name that walk.
- [x] **APPLY-015**: When the owner sets a change aside, the desk shall record it, and shall let the owner apply the change later.

## The helper

- [x] **APPLY-020**: The helper shall take requests from the owner's account and from no other.
- [x] **APPLY-021**: If the signature does not verify against the helper's copy of the owner's key, or the statement is not an apply or undo of one walk, then the helper shall refuse and run nothing.
- [x] **APPLY-022**: If a statement's id has been used or it was signed more than ten minutes ago, then the helper shall refuse.
- [x] **APPLY-023**: If the package does not have the signed SHA-256, or names another epic or walk than the statement, then the helper shall refuse.
- [x] **APPLY-024**: While a run is under way, the helper shall refuse to begin another.
- [x] **APPLY-025**: When the helper has no copy of a key, it shall keep the first one it is given; when it has one, it shall refuse any other and name `sudo lid-homelab trust`.
- [x] **APPLY-026**: When root runs `lid-homelab trust`, the owner's present public key shall take the place of the helper's copy.

## A run

- [x] **APPLY-030**: When a run begins, the helper shall save every touched path, with contents, owner, mode, times and extended attributes, or that it is not there, before it runs `do`.
- [x] **APPLY-031**: If the touched paths come to more than 200 MiB or 20,000 files, or hold a mounted filesystem, a device or a socket, then the helper shall run nothing and say so.
- [x] **APPLY-032**: The helper shall run the scripts as root with `bash -eu -o pipefail`, in a folder that holds the used files under their paths in the repo, with no input and an environment of its own.
- [x] **APPLY-033**: When `do` and `check` end with status 0, the run shall be `applied`.
- [x] **APPLY-034**: If `do` or `check` ends with another status, or `do` takes longer than 30 minutes or `check` longer than 10, then the helper shall end it with all that it started, and take the change back.
- [x] **APPLY-035**: When a change is taken back, the helper shall run `undo` and then put back every touched path that differs from what was saved, whatever status `undo` ended with.
- [x] **APPLY-036**: When `undo` calls `put-back`, the saved files shall be back in their places before it goes on.
- [x] **APPLY-037**: When a change has been taken back, the run shall be `rolled-back` or `undone` only if `undo` ended with status 0 and every touched path is as it was saved, and otherwise `broken` with the reason.
- [x] **APPLY-038**: When the helper starts and finds a run that had begun `do`, `check` or `undo` and not ended, it shall take the change back; one that was still saving it shall end as not begun.
- [x] **APPLY-039**: The helper shall keep what the scripts say, at most the first and the last 128 KiB, for the owner's account alone, and none of it shall be in the record.

## Undoing later

- [x] **APPLY-040**: When the owner undoes an applied change with the right password, the helper shall take it back with what was saved when it was applied.
- [x] **APPLY-041**: If a touched path is not as the change left it, then the page shall name it, and the helper shall refuse an undo whose statement does not name it.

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
