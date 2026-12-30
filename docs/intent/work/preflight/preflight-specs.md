# Preflight specs

Design: `preflight-design.md`. Code: `lid_homelab/preflight.py`, and the hands' part in `lid_homelab/trial.py`. Tests: `tests/test_preflight.py`; the closed room itself is tried by `tests/system/inside.py`.

## Reading the repo

- [x] **WORK-PREFLIGHT-001**: While a walk can be approved, the desk shall read the repo of its card at the commit of its branch, without holding up any request, and shall keep what it found for that commit and that card.
- [x] **WORK-PREFLIGHT-002**: If no walk could start from the branch of a card, since its repo cannot be used, lacks the branch or is a shallow clone, or the branch is a symbolic name, then the preflight shall warn of it with the reason, for no longer than a minute after it was put right.
- [x] **WORK-PREFLIGHT-003**: If the first part of a check or of the try of a card, or a part that this is piped into, runs a file by a relative path that is not in the repo, and no path in the scope of the card or of a walk that it waits on, directly or through others, covers it, then the preflight shall warn and name the command and the file.
- [x] **WORK-PREFLIGHT-004**: If a walk of another epic has work that is held, or gathered and not landed, in the same repo and branch, and their scopes overlap, then the preflight shall warn and name that walk.
- [x] **WORK-PREFLIGHT-005**: If the scope of a card has more than 12 paths, then the preflight shall warn that the walk is large.
- [x] **WORK-PREFLIGHT-006**: When a walk of another epic that can be approved, is approved or is under way overlaps with a card in the same repo, the preflight shall give a hint that names it.
- [x] **WORK-PREFLIGHT-007**: When files outside a card's scope name programs that the scope covers, the preflight shall give a hint with at most 12 of these files, tests first and then those that name the most of these programs.
- [x] **WORK-PREFLIGHT-008**: When the repo has `docs/high-level-design.md` and a card's scope does not cover it, the preflight shall give a hint that says so.
- [x] **WORK-PREFLIGHT-009**: When an epic lands each walk by itself and two of its walks that can be approved overlap in one repo, the preflight shall say on the epic that they could land together, and name them.
- [x] **WORK-PREFLIGHT-010**: If git does not finish searching a repo within 20 seconds, then the preflight shall say that the repo could not be searched, and shall not search it again for the same commit and card.
- [x] **WORK-PREFLIGHT-012**: The preflight shall name at most 8 walks of other epics to one walk, those of WORK-PREFLIGHT-004 first, and say when there are more; with 20 drafts of 30 walks with 100 paths each, it shall take the desk less than 10 seconds of processor time to work out what it shows of all of them.

## Trying the checks

- [x] **WORK-PREFLIGHT-020**: While a card with checks or a try can be approved and has not been tried as it is now, or was last tried on another commit than its branch has and at least 10 minutes ago, the desk shall offer it to the hands, one card at a time, and shall offer none of an epic that is closed or trashed.
- [x] **WORK-PREFLIGHT-021**: When a card has been tried, the desk shall add a `tried` event with what the design names and the commit that it had given to the hands, unless the last one is for the same card and every command ended as it did then.
- [x] **WORK-PREFLIGHT-022**: If what is said to have been tried is not of the form the design names, does not fit the card's checks, or is for a card that is not the walk's any more, then the desk shall take nothing from it.
- [x] **WORK-PREFLIGHT-023**: When a check ended otherwise than its card says, or did not end in time, the preflight shall warn with the command, how it ended and what it said last; if the card says `passes` and the walk waits on another that is not merged, or the card says `fails` and the check ended with 127 and runs no file in the walk's scope, then it shall give a hint in place of the warning.
- [x] **WORK-PREFLIGHT-024**: If the hands could not try a card, or not try it again, then the preflight shall show their reason beside what it has from before, and the desk shall offer the card again after 10 minutes.
- [x] **WORK-PREFLIGHT-025**: When the hands ask for a card to try and have not said what came of the last one, the desk shall offer that one again, and after three times without an answer shall take it that the card could not be tried, and not offer it again until the card or its branch has changed.
- [x] **WORK-PREFLIGHT-026**: The desk shall give a card to be tried to the hands of the machine that it names and to no others, and shall take how it ended from those alone.
- [x] **WORK-PREFLIGHT-027**: While nothing is heard from the machine that a card names (WORK-RUNNER-084) and its checks have not been tried as the card is, the preflight shall say that they wait for that machine, and shall count as one whose checks could not be tried.
- [x] **WORK-PREFLIGHT-030**: The hands shall run the commands of a card one after another, each inside `bwrap` with a fresh clone of the branch, and with nothing else of the machine in it but `/usr` and `/etc`, the links into `/usr` at its top and the history of that branch, all of these read-only, and without a network but the loopback address or sight of other processes.
- [x] **WORK-PREFLIGHT-031**: The hands shall give a command none of their environment but a search path, a home inside the room and a language, in no place that it can read, and nothing on its standard input.
- [x] **WORK-PREFLIGHT-036**: A command shall be able to write only to its clone, `/tmp` and `/dev/shm`, which are in memory and hold at most 2 GiB, 1 GiB and 64 MiB, and to have at most 1024 processes.
- [x] **WORK-PREFLIGHT-032**: If a command does not end within five minutes, or the commands of a card within fifteen, then the hands shall end it with all that it started, and report that it did not end.
- [x] **WORK-PREFLIGHT-033**: When a card has been tried or could not be, the hands shall remove what they were given of its repo, and also what an earlier run of theirs left; nothing that a command wrote shall be there once it has ended.
- [x] **WORK-PREFLIGHT-034**: If `bwrap` is missing or cannot make the room, then the hands shall run no command of the card and report why.
- [x] **WORK-PREFLIGHT-035**: While checks are being tried, the hands shall start, bring back and end sessions as at any other time; whatever goes wrong with one card, they shall go on to ask for the next.

## Numbers for new specs

- [x] **WORK-PREFLIGHT-040**: When a walk starts, its `started` event shall hold for each prefix of the spec IDs in the files of its scope that end in `-specs.md` a range of 40 numbers above the highest in these files at the commit it starts from, and above every range that was given in the same repo to a walk of an open epic that has started and is not merged.
- [x] **WORK-PREFLIGHT-041**: When a session asks for its card, the desk shall tell it the numbers it was given.

## What it comes to

- [x] **WORK-PREFLIGHT-050**: The preflight of a walk shall be `warned` while there is a warning for it, else `none` while the repo has not been read or could not be searched or a check has not been tried as the card is now or could not be tried again, and else `clear`.
- [x] **WORK-PREFLIGHT-051**: When the owner approves, they shall name for each walk what the preflight had shown; if that is not what it shows now, then the desk shall approve none.
