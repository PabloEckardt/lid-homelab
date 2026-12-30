---
parent: work
prefix: WORK-WAYS
---

# A repo's own way

## Context and Design Philosophy

Some repos have a way of building and landing changes that is older than the lab: a skill that tells an agent how work is done there, a command that makes a fresh copy of the repo ready to work in, a pipeline that every change goes through on its way to the branch. An owner who has agents work in such a repo wants that way kept (`docs/high-level-design.md` § The repos).

Work decides who may work on what: the post, the approval, when a walk starts, its scope, its risk, and what the owner is shown. That is the same for every repo. The repo decides how the work is done and how it reaches its branch. Three keys of the config say so, each by itself:

| Key | Says |
|---|---|
| `repos.<name>.skill` | Which skill of that repo tells a session how to do a walk there |
| `repos.<name>.prepare` | Which command makes a fresh folder ready to work in |
| `repos.<name>.landing` | That finished work is not merged by the desk, and how the owner lands it |

They are in the config and not in the repo, because an agent works in the repo. What says that the desk is to keep its hands off a branch, or which reviews may be left out, must not be something that a walk can change.

**What was signed counts.** The owner signs with each walk whether its work is merged by the desk or handed over, and the name of the repo's skill where there is one (Approval). A walk keeps the skill and the kind of review it was approved with, whatever the config says later. Its work is handed over when the config says so, or its approval, or that of any walk whose work comes with it, since a branch that the desk leaves alone can be merged later, and the other way round it cannot be.

## Its own skill

The session of a walk is told to read `.claude/skills/<skill>/SKILL.md` in its folder and to work as it says, and to load the skill `walk` for the rest:

- **The repo's skill says how to work:** the phases, the tests, what is proven and how, and who reviews where the kind of review is `own`.
- **The skill `walk` says how to deal with the owner and the desk:** the card, questions, addenda, commits, branches and folders, the report, handing in, and landing. A session has no other way to do these. So it does not start the repo's pipeline, does not push, and makes no folder of its own, whatever the repo's skill says of that. Where the owner chose another kind of review than `own`, the reviews are those on the card.

The file is named by its path, so that it is this one which counts and not another skill of the same name in the account's home. Read as a file it gets no arguments, so the session is told that the card stands for them.

A walk is not offered while the branch that its card merges into has no such file, and the draft has a warning.

**A kind of review for it.** The reviews that this package lists (Review) are one way to do the work, and the repo has another. So beside the four kinds there is `own`: the reviews are those that the repo's skill asks for. It can be chosen only for a walk in a repo that names a skill, and it is what is proposed there, unless the paths ask for `security` or `precise`.

A walk of the kind `own` leaves a report like any other. Its table names the reviews that were made, one at the least, and the desk does not ask for a certain one, nor for a planted fault. The report is what the owner reads, and the trail that the next agent finds, so its form is the same everywhere. Where walks land together and all of them are `own`, the joined work gets no review from this package's list; where one is not, it gets those that Review names.

**Who can change what such a skill asks for.** Its folder is among the files that agents obey, so a walk that changes it is proposed as `security` and is held for the owner's look (Runner). Work that is gathered is not held yet. So no walk of the kind `own` is offered while the work that it would start from has changed the skill's folder since it left the branch. Files elsewhere that the skill refers to belong in the repo's own list for `security`, which the owner keeps in the config.

## Making a folder ready

The session runs the command itself, in its folder, before anything else. It often needs the network and may take minutes, and what goes wrong there is seen and dealt with by somebody who can read it. The hands do not run it: they serve every walk of the machine, and would keep the others waiting.

What the command leaves beside the repo's files has to be ignored by git, or work cannot be handed in. The session puts what is not ignored yet into its clone's `.git/info/exclude`.

The checks of a card are tried beforehand in a room without a network (Preflight), where such a command cannot do its work and most checks of such a repo cannot pass. So in a repo that has one no check is tried beforehand, and the draft says why.

## Its own landing

`landing` is what the owner does to land a branch there, in their words or as a command. `{branch}` in it stands for the branch.

Work in such a repo is judged like any other: its scope, its risk, its report, and the owner's own look where that is asked for. What differs is the last step. The desk makes the same merge, of the work into the branch as it stands, but leaves that branch and the owner's checkout alone. So changes of the owner's in their checkout, or a rebase they are in the middle of, do not hold it. It puts the merge on a branch of its own in the owner's repo:

`lid-homelab/<epic>/<walk>`, for the walk that hands its work in or lands its epic; with `.2`, `.3` and so on behind it where a branch of that name is there already. The desk never moves a branch that is there.

The walk is then *handed over*, and landing it is the owner's to do. The page names the branch and shows what `landing` says. The desk runs nothing: a pipeline runs the tests of the work, and that would be an agent's code under the owner's account, with nobody having decided it. An owner whose pipeline watches branches can have it watch these.

**The desk sees when it has landed.** Whenever the branch that the card merges into has moved, the desk asks git what the work's changes would still change in the files as they are there now. When that is nothing, the work is there, whether the pipeline merged it, moved its commits or wrote them anew as one, and also when others have changed the same files elsewhere. The walk is then `merged`.

Files are compared and not histories: work that was merged and taken out again is in the branch's history, and still not there. So the desk lets git join the files of the branch and those of its own merge as if both had come from where the branch stood when the work was handed over.

Only the owner's own copy of the branch is looked at. Where the pipeline lands somewhere else, the owner has to pull first, and the page says so. Others often add to the same place, as at the end of a list of changes, before the desk has looked. git cannot join the two then. The desk takes the work to be there all the same when one of the last commits of the branch had all of it, every line that the work adds to such a file is still in it, none that it takes out is back, and the work would change no other file. Where in the file these lines stand is not looked at. When a pipeline changes the work on the way, or others have changed its lines, it cannot tell: the page says that the branch has moved and the work was not found in it, and the owner can say that it has landed. That is refused while the branch has not moved since the work was handed over, because then it certainly has not.

**What counts as the work** afterwards is the desk's merge, which is what was judged and what the owner was shown. It is what `merged` names as its `commit`, for every walk that it brings, and `landed` beside it is the commit that brought it there: the oldest from which on the branch has had the work, along its first parents and as far back as the desk looks, which is 100 commits and a few seconds. On the owner's word it is where the branch stands, whoever's commit that is. So the diff on the page, the trail (Why), and the scripts that are read, signed and applied (Apply) are those that were judged, whatever a pipeline has done to the history. The desk keeps that merge under a ref of its own, `refs/lid-homelab/over/<epic>/<walk>`, because the branch may be deleted by whoever lands it.

**It may come back.** When the pipeline or the owner finds something, the owner asks for changes on the page, as with work that is held, and the session goes on. The desk then removes the branch it had made, so that nobody lands what was sent back, and does the same when the walk is stopped. When the work has landed it waits a day, since the pipeline may still be at work with it. It removes only a branch that still stands where it put it and that is checked out nowhere, and tries again later where one is. Work that lands all the same after it was sent back is not looked for: what the session hands in next is judged against a branch that has it.

**Work that the branch took back** is a trap when it comes back. A pipeline merges the work, a test fails, and the merge is reverted. The work's commits are then in the branch's history, so git takes them for known and leaves them out of the next merge, which would bring the mend alone. So for work whose commits have been on the branch before, the desk also asks, as above, what the merge that was handed over last would still change in the result. Where that is something, the work goes back to the session, with the names of the files and how to bring them back. A session that has the branch as it is now in its own history may have left something out on purpose, as when the owner asked for less. Then the owner is asked instead.

**While it is on its way,** no walk starts in the same repo that changes the same files as any walk whose work is in it, since it would start from a branch without this work, and none of the same epic when that lands together. The session is ended, and comes back when the work does.

**When the repo cannot be looked at,** because it is not in the config any more, is away, or has lost the branch, the walk stays as it is and the page says why. Nothing else waits for it: whatever goes wrong with one walk's work, the desk goes on with the others, and looks at that one again when its branch has moved. The owner can still stop it. When only `landing` has left the config, the page names the branch without a word on how to land it.

**Several walks.** Each walk of an epic lands by itself or all land together, as in any repo. By itself, a walk that waits for another starts only when that has landed, which may take days where a person or a queue is between. So the draft says that landing together is quicker here, where walks of an epic wait for each other.

## In the record

`handed-over` is an event of a walk that is `checking` or `held`, with the desk's merge as `commit` and the `branch` it was put on (Record). From there a walk becomes `merged`, by the desk or on the owner's word, `returned` to `running`, or `stopped`. While a walk is handed over its epic waits for the owner, and cannot be closed.

A stop of the desk between its branch and the record leaves a branch whose merge names the walk and its approval and has the work as its second parent. The desk finds that one, which no event names, before it makes another. One whose files are others than git's merge of the two is somebody else's by now, such as the owner's who has amended it. Walks that one landing brings are written as `merged` in one step.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Where the repo's way is written down | The config, which is root's | A section in the repo's own instruction file | A file in the repo travels with it, but any walk there can change it, and with it who reviews and what lands. |
| How much of it | Three keys, each by itself | One switch for all; a program of the repo's that the desk calls at each step | A repo may have a skill and no pipeline. A program for each step would run an agent's code as the owner. |
| How a session gets the skill | Its file, by its path | The skill's command as the first prompt; its name alone | Of two skills of one name Claude Code takes the one in the account's home, which any session can write. A skill's own settings could also change the model that the owner signed, run it apart from the session, or hide the command. |
| Who lands | The owner, by the repo's own means | The desk runs the pipeline; the session does | The first runs the agent's code as the owner without a decision. The second needs the owner's right to push in the agent's hands. |
| What is handed over | A branch with the desk's merge | The agent's own branch; a patch | The merge is the tree that was judged, and that the owner accepted where they were asked. |
| When work comes back | The old branch is removed and a new one made | The branch is moved | Whoever has the branch checked out would find the new work undone in their folder, and somebody may have added to it. |
| How it is known that it landed | Its changes would change nothing in the branch as it is now, and the owner can say so | A commit with the same files; that the merge is in the branch's history; only the owner says so; the pipeline tells | The files differ as soon as somebody else has changed one of them too. What is in the history can have been taken out again. An owner forgets a button. A pipeline would have to know this package. |
| Work that was there and is not now | The owner is asked | It counts as landed | Walks that wait for it would start from a branch without it. |
| Work that comes back after the branch took it back | Its session brings it back, by a commit | The desk merges the files and not the history; the owner is asked | A merge that is not git's own would surprise whoever reads the history, and undo others' changes where they overlap. The owner cannot mend it, and the session can. |
| What `merged` names | The desk's merge | The commit on the branch | The commit on the branch may hold only the last part of the work, or the work of others as well. |
| Reviews in a repo with its own skill | A kind of its own, which the owner signs with the skill's name | None are signed; those of this package always | What is signed says everything that was decided. Two lists of reviews for one piece of work cost twice and serve neither. |
| Who makes the folder ready | The session | The hands, before the session begins | See *Making a folder ready*. |
| One folder for all walks of an epic | Each walk has its own; walks that land together build on what was gathered | A folder that the walks take in turn | Work that is not committed would pass from one session to the next, and nobody could say whose it is. |

## Relies on

- The keys and their form (Config § The file; CONFIG-057, CONFIG-058). Pinned by `tests/test_ways.py`.
- What an approval says of a walk (Approval § The statement; WORK-APPROVAL-037, WORK-APPROVAL-038). Pinned by `tests/test_ways.py`.
- The desk's merge and the end of its message (Runner § Merging; WORK-RUNNER-049, WORK-RUNNER-063). Pinned by `tests/test_ways.py`.
- The kinds of review and the report's form (Review § What each kind asks for, § The report; WORK-REVIEW-010, WORK-REVIEW-012). Pinned by `tests/test_ways.py`.
- What a session is told (Runner § Starting a walk) and the skill `walk` (Skills § `walk`). Pinned by `tests/test_skills.py`.
- That the hands of an older version are refused (Desk § A request; WORK-DESK-030), since they would start such a walk without its skill. Pinned by `tests/test_machines.py`.

## Open Questions & Future Decisions

### Deferred
1. A repo whose pipeline lands on a server, seen there without the owner pulling. The desk would have to reach that server with rights of the owner's.

## References

- `docs/high-level-design.md` § The repos; § Nothing that decides is writable by the agent account; § What is signed says everything that was decided
