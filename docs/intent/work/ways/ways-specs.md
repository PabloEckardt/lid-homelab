# Ways specs

Design: `ways-design.md`. Code: `lid_homelab/ways.py`, `lid_homelab/runner.py`, `lid_homelab/hands.py`. Tests: `tests/test_ways.py`.

## Its own skill

- [x] **WORK-WAYS-001**: When a session is started for a walk that was approved with a skill, its first prompt shall tell it to read `.claude/skills/<skill>/SKILL.md` in its folder and to work as that says, with the card for whatever arguments the skill asks for, and to load the skill `lid-homelab:walk`, which counts for the card, questions, addenda, commits, branches and folders, the report, handing in and landing.
- [x] **WORK-WAYS-002**: Where a walk was approved with a skill and another kind of review than `own`, that prompt shall say that the reviews are those that the card lists.
- [x] **WORK-WAYS-003**: When a session asks for its card, the desk shall tell it the skill that the walk was approved with, and the `prepare` that the config has for its repo now.
- [x] **WORK-WAYS-004**: If the config names a `skill` for a draft card's repo and the branch that the card merges into has no regular file `.claude/skills/<skill>/SKILL.md`, then the draft shall have a warning that names the file and the branch.
- [x] **WORK-WAYS-005**: If a walk was approved with a skill and the commit that it would start from has no regular file `.claude/skills/<skill>/SKILL.md`, then the desk shall not offer the walk, and shall say why where the walk is shown.
- [x] **WORK-WAYS-006**: If a walk was approved as `own` and the folder `.claude/skills/<skill>` in the commit that it would start from differs from the one in the newest commit that this has in common with the branch that the walk's card merges into, then the desk shall not offer the walk, and shall say why where the walk is shown.
- [x] **WORK-WAYS-007**: Where the config names a `skill` for a walk's repo, the package shall propose the kind of review `own`, unless a path of its scope asks for `security` or `precise`.
- [x] **WORK-WAYS-008**: The desk shall ask a walk of the kind `own` for a report in the form of any other with at least one review in its table, shall not ask it for any one review, and shall ask for a line that begins with `Planted:` only where the walk lands work of a walk of the kind `standard`, `precise` or `security`.
- [x] **WORK-WAYS-009**: Where all walks that land together are `own`, the desk shall list no review of the joined work; where one is not, it shall list those that WORK-REVIEW-011 names.

## Making a folder ready

- [x] **WORK-WAYS-010**: When a session is started for a walk in a repo whose config has a `prepare`, its first prompt shall tell it to run that command in its folder before anything else, and to list in `.git/info/exclude` what the command leaves there that git does not ignore.
- [x] **WORK-WAYS-011**: Where the config has a `prepare` for a card's repo, the hands shall be given none of the card's commands to try, and the draft shall say why.

## Its own landing

- [x] **WORK-WAYS-020**: When work would be merged and its walk or one whose work comes with it was approved with the way `branch`, or the config has a `landing` for its repo, the desk shall make the merge that it would have made, leave the branch that the card merges into and every checkout as they are, put the merge on a new branch of the owner's repo and under `refs/lid-homelab/over/<epic>/<walk>`, and add `handed-over`.
- [x] **WORK-WAYS-021**: The desk shall name that branch `lid-homelab/<epic>/<walk>` or, where the repo has a branch of that name, with `.2` behind it, or the next number that is free; it shall move no branch that is there.
- [x] **WORK-WAYS-022**: Work that is handed over instead of merged shall not be held for changes in the owner's checkout or for a rebase of the owner's.
- [x] **WORK-WAYS-023**: While a walk is `to-land`, the page shall list it among what waits for the owner, name the branch and the repo, show the `landing` that the config has for the repo, if any, with the branch in place of `{branch}`, and say that a landing elsewhere is seen once the owner has pulled.
- [x] **WORK-WAYS-024**: The desk shall run nothing that `landing` or `prepare` says.
- [x] **WORK-WAYS-025**: When the branch that the card merges into has the work of a walk that is `to-land`, which is when joining the files of the desk's merge with those of the commit that the branch stands at, both taken as changes to the first parent of the desk's merge, gives the files of that commit, the desk shall record the walk as `merged` with its own merge as `commit`.
- [x] **WORK-WAYS-026**: While a walk is `to-land` and the branch that its card merges into has moved since the work was handed over, the page shall say that the work was not found there, and while the desk cannot look there, why.
- [x] **WORK-WAYS-027**: When the owner says on the page that work which is `to-land` has landed, the desk shall record the walk as `merged` with its own merge as `commit` and the commit at which the branch stands as `landed`.
- [x] **WORK-WAYS-028**: If the owner says so while the branch stands where it stood when the work was handed over, then the desk shall refuse.
- [x] **WORK-WAYS-029**: When the desk records a walk that landed its epic as `merged`, it shall in the same step record as `merged`, with the same `commit` and `landed`, every other walk whose gathered work is in that merge.
- [x] **WORK-WAYS-030**: When the owner asks for changes to work that is `to-land`, the walk shall be `running` again and its session shall be told what they said.
- [x] **WORK-WAYS-031**: While a walk is not `to-land`, the desk shall remove each branch that it made for the walk's work, once the branch stands where the desk put it and is checked out nowhere; for a walk that is `merged`, not before a day has passed since.
- [x] **WORK-WAYS-032**: While a walk is `to-land`, the desk shall offer no walk of the same repo whose scope overlaps that of any walk whose work it brings, and none of its own epic where that lands together, and shall say why.
- [x] **WORK-WAYS-033**: When a walk has been `to-land` and the screen of its session has stood still for a minute, the desk shall have the session ended, and a session that was ended so shall not count towards WORK-RUNNER-023.
- [x] **WORK-WAYS-034**: When a session hands in work that is handed over, the command shall say on which branch it is, that the owner lands it, and that there is nothing more to do for now.
- [x] **WORK-WAYS-035**: When the desk was stopped after it put a merge on a branch of its own and before it wrote that down, it shall write down that merge and that branch, which no `handed-over` event names and whose files are those of git's merge of its parents, and make no other.
- [x] **WORK-WAYS-036**: While a walk is `to-land`, the page shall show what the desk's merge changes, and after it is `merged` the same.
- [x] **WORK-WAYS-037**: Where walks of a draft in a repo with a `landing` wait for each other and land each by itself, the draft shall have a hint that each waits until the one before has landed, and that landing together does not.
- [x] **WORK-WAYS-038**: While a walk of an epic is `to-land`, closing the epic shall be refused.
- [x] **WORK-WAYS-039**: When the desk records work that it found on the branch as `merged`, `landed` shall be the oldest commit from which on, along the branch's first parents, the branch has had the work; where that is more than 100 commits back or not found within 5 seconds, it may be a later one that has the work.
- [x] **WORK-WAYS-040**: While a walk can be approved, the page shall name the repo's own skill where the config has one, offer the kind of review `own` only then, and say where the work will be put on a branch for the owner to land, by the approval that would be given now and not by an earlier one.
- [x] **WORK-WAYS-041**: Where joining the files as WORK-WAYS-025 says ends in a conflict, the desk shall take the work to be there when it would change no file but those in conflict, each of these is at most 4 MiB, still has every line that the desk's merge adds to it and has none of the lines that it takes out more often than the merge has it, and one of the commits that WORK-WAYS-039 looks at has the work without a conflict.
- [x] **WORK-WAYS-042**: If the branch that a card merges into has the commits of work that was handed over for the same walk before, and files lack something that the last such merge changed, both on that branch and in what merging the work gives, or on that branch alone where it does not merge, then the desk shall name these files, and shall return the work and say how to bring them back, or hold it where the work already has the commit that the branch stands at. A file lacks something when joining that merge's changes with the files, both taken as changes to the merge's first parent, would change it without a conflict.
- [x] **WORK-WAYS-043**: If looking for the landed work of a walk fails in any way, then the desk shall go on with every other walk, and look for this one again when its branch has moved or the desk has been started anew.
