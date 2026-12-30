---
parent: work
prefix: WORK-RUNNER
---

# Runner

## Context and Design Philosophy

The runner takes an approved walk to merged work. It has two halves, one on each side of the line between the accounts.

- **The hands** are a service of the agent account. They start sessions, keep them going and give up on them. They decide nothing: they ask the desk what to do, and what they report is no more trusted than a session's word.
- **The desk's half** decides what may start, gives out the branch, and checks and merges what comes back.

So no program of the owner's ever starts one as the agent, and no right to do so has to be given.

## Starting a walk

The desk offers a walk to the hands when it is ready (Record), its approval holds (Approval), fewer than 3 walks are *under way* on the machine that its card names, and no walk under way in the same repo has a scope that overlaps its own. Under way are walks that are running, waiting or checking, and those that are amending and had not failed. Two scopes overlap when a path of one is a path of the other or lies below it. An approval that does not hold fails the walk with that reason.

A repo is the folder that the config gives for the name on the card. The desk does everything below in the repo of the walk's card. git runs programs that a repo's own settings name, so a repo is used only when nobody but the owner and root can write to its folder, to its git folder, to the folders of its other worktrees, and to the folders above any of these, those that a link on the way leads through among them. The desk looks at that anew each time.

The hands then:

1. `take` the walk: what its session is told (*While it runs*), and a bundle of the branch it goes into.
2. Make `<paths.work>/<epic>/<walk>/`, a repo with what the bundle holds and the branch `walk/<walk>` checked out, and beside it `<walk>.json`, which holds what `take` gave and the session's ID. What is there from an earlier try is moved aside to `<walk>.<n>` and never reused.
3. Mark the folder as trusted in the agent account's `~/.claude.json`, the way Claude Code documents, so that no question about it waits at the start.
4. Report `started` with the session ID and the commit it starts from. The desk refuses a commit that is not in what the walk was given to start from, and gives the walk its numbers for new specs (Preflight).
5. Start a tmux session named `<epic>_<walk>`, on a tmux server of the hands' own whose socket is `<paths.work>/.tmux`, running Claude Code in that folder with the driver's model that was approved, in permission mode `auto`, with a session ID the hands chose and a prompt that names the skill for walks, the card and the mode.

A stop of the hands between the last two leaves a walk that is running with no session. It is brought back like any other, and starts from the beginning when Claude Code has no transcript of it.

A `manual` walk starts the same way. Its prompt tells the session to begin by waiting for the owner, who attends.

A session has begun once Claude Code has written a transcript under its ID. One that has not within 60 seconds is ended, and the walk is `failed` with what its screen showed.

## What the hands are told to do

Each machine has hands of its own (`docs/intent/machines/machines-design.md`), and each is told of the walks whose cards name its machine. Each time the hands ask what is `next`, they say which walks have a live session and how long each screen has stood still. The desk compares that with the record and answers with a list:

| The desk finds | The hands are told to |
|---|---|
| A walk it can offer, with no session | `start` it |
| A walk that is running, with no session | `resume` its session |
| A running walk whose session was not told what came, stands still for a minute and has no command waiting | `resume` it, which ends the live session first |
| A session of a walk that was stopped, that the record does not know, or whose card names another machine by now | `end` it |
| A session of a walk that is merged, gathered or failed and stands still for a minute | `end` it |

Neither side has to remember what it told the other, so either can be restarted at any time, and the hands stop at once when they are told to, whatever they are doing.

## While it runs

A session speaks to the desk through one command, `lid-homelab walk`:

| Command | Does |
|---|---|
| `card` | Prints what the session is told, as it is now: the walk's card, its epic's request and done line, what the owner chose when they approved it, the verdict on its card, and whether it is the walk that lands its epic, with the cards of the walks that land with it then; and the reviews that it gets, each with its model, and the path of its report (Review) |
| `ask <question>` | Asks the owner, then waits for the answer and prints it |
| `amend <file>` | Proposes an addendum, then waits for what the owner decides and prints it. The file holds `why` and `changes`, as JSON |
| `hand-in` | Bundles the branch's commits, hands them in, then waits for what became of them and prints it: merged, returned, held, or gathered, which ends the walk's task for now |
| `wait` | Takes up a wait that was cut off |
| `refresh` | Fetches what the work goes into as it is now, for the session to merge |
| `fail <reason>` | Gives the walk up |

It finds its walk from the folder it is run in. `hand-in` refuses while the folder has changes that are not committed, or when the walk has no commit of its own and does not land its epic. A walk that has handed in work 50 times since it was started or its card was last changed is `failed`, since it goes round in a circle.

**When a session ends before its walk does**, as after a restart of the machine, the hands bring it back with the same session ID, and tell it to run `lid-homelab walk wait` if it was waiting, or to go on. A walk whose session ends 3 times within an hour is `failed`.

**When a session stands still.** Claude Code asks for permission when `auto` is not available to the account or its classifier has refused several actions in a row, and nobody is there to answer. The hands report every session whose screen has not changed for 10 minutes and that has no command waiting on the desk. The page shows the walk as *quiet*, with the command to attach. That is not an event, and it is gone once the screen changes.

**When nothing is heard from a machine's hands** for three minutes, the page says so at every walk that is running there or could start there, since neither goes on without them. It also says so where a machine has another version of the package, or is not in the config any more. That is not an event either.

**When something has come for a session that is not waiting for it**, an answer or the word that its work was returned, and its screen has not changed for a minute, the hands end the session and bring it back, told to run `lid-homelab walk wait`. A session's commands have a time limit, so a wait of hours cannot rest on one of them. A note is nothing that comes for a session.

**When an addendum was signed with another model for the driver**, the hands end the session and bring it back with that model. Its command tells the session the mode that was signed, and in `manual` that the owner guides it from there on. The hands keep the model that a session was opened with beside its folder, in `<walk>.model`.

**When the owner stops a walk**, the hands end its session. The folder stays.

**When a walk that had failed goes on with an addendum**, it is running and has no session, and the hands bring its session back in its folder like any other. Any agent can propose the addendum for a walk that has failed, with `lid-homelab amend <epic> <walk> <file>`, since the session itself has ended by then. The owner can write one on the page. The walk goes on at once, whatever else is under way: the owner has just decided so, and files that two walks change are met when the second is merged.

**Beside the sessions** the hands try the checks of cards that are still drafts, one card at a time (Preflight). That runs in a thread of its own, so a check of five minutes keeps no session waiting.

## Reaching a session

The page gives the owner a command to copy, `lid-homelab attach <epic> <walk>`, and names the machine to run it on where that is not the main one. It runs `sudo -u <agent> -H tmux … attach` for that session. `sudo` asks for the owner's password before the agent's program starts and gives that program a terminal of its own, so that it cannot type into the owner's. The installer sees to that with a setting of sudo's for commands run as the agent account (Install).

Everything shown after that comes from the agent account. The command says so before it attaches, with the reminder never to type a password there.

## Taking work back

A bundle handed in for a walk that is `running` is first looked at in *quarantine*. git unpacks it into a folder of its own beside the bundle, from where it can see the repo's objects and write none there. It checks every object on the way (`git index-pack --strict`, since older versions of git leave those checks out of a fetch from a bundle). A bundle that is damaged, lacks the branch `walk/<walk>`, takes git longer than a minute at one step or changes more files than git can list in 32 MiB is refused, and the walk goes on. This happens without the desk's lock, one bundle at a time, so that a heavy one holds up nobody but the next.

git is always asked to end before it is made to, since a git that is killed leaves its lock files in the owner's repo, and whatever it started, such as a merge driver of the owner's, is ended with it. Nothing is written to the system's shared temporary folder on the way: another account could fill it, and the desk would stand still.

The work is then judged, with these outcomes.

**Returned**, because the session can put it right:

- it has no commit that the branch does not have already, does not descend from where the walk started, or has more than 1,000 commits;
- its report is missing or not in its form (Review);
- a file outside the card's scope is changed; the walk's own folder `changes/<epic>/<walk>/` and its report (Review) are always in it;
- it ships a change for the machine that is not sound (Apply);
- it does not merge into the branch as the branch is now. The session is told to `refresh` and merge what that brings.

**Held**, because the owner should look:

- the walk's mode is `manual`;
- its approval does not hold any more, or that of a walk that lands with it (Approval);
- the verdict on what the merge changes is `manual` (Risk);
- it changes a file that tools run or obey when a repo is opened: a path with a part named `.claude`, `.vscode`, `.idea`, `.devcontainer`, `.husky`, `.githooks`, `.github`, `.gitlab`, `.gitea`, `.forgejo`, `.circleci` or `.woodpecker`, or whose last part is `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json`, `.envrc`, `.gitattributes`, `.gitmodules`, `.gitconfig`, `.lfsconfig`, `.gitlab-ci.yml`, `.woodpecker.yml`, `.pre-commit-config.yaml`, `lefthook.yml`, `.lefthook.yml` or `Jenkinsfile`, whatever the case of its letters. Those of a build server run with the repo's secrets as soon as the owner pushes;
- it adds a submodule, or a symbolic link that is absolute, leads out of the repo or into its `.git`, or has a `..` after a name, which may stand for another link;
- the files it writes come to more than 200 MiB, each counted under every name it has;
- the owner's checkout has changes of its own in a file the merge would write, files unknown to git among them, or more changes than can be looked at, or the owner is in the middle of a rebase of the branch.

**What is held to the card is both what the commits did and what the merge does.** Each commit of the work is read, so that a file changed and changed back is seen. The merge is then made as a tree, and what that tree changes on the branch is read as well. A history can be built so that no commit of it seems to touch a file that the merge then takes out, and git carries an edit over to a file that the owner has renamed since.

Every reason that applies is given at once. Work that has both kinds of reason is returned, and nothing of returned work has reached the repo. For the rest, `handed-in` is written, the one branch is fetched to `refs/lid-homelab/in/<epic>/<walk>`, and the work is judged once more where it now is, since the owner may have done something meanwhile.

Work that cannot be judged after that, because git fails, is held with git's reason; work that was only to be gathered is returned with it.

Work that no reason holds waits, `checking`, until its risk has been read (Risk). It is then judged once more, since the branch may have moved.

## Landing together

The walks of an epic that lands together share one line of work, which the desk keeps in the repo as `refs/lid-homelab/epic/<epic>`, the *gathering ref*. It is no branch of the owner's, and nothing they have checked out moves with it.

**One after another.** At most one walk of such an epic is under way or held at a time, but for one that goes on with an addendum, which waits for no other. The first starts from the branch that the epic goes into, and each one after it from the gathering ref. As long as no work is gathered, and again once all that was gathered is merged, the gathering ref is set to that branch when a walk is taken or refreshes. Otherwise it is set to what was gathered last, since a stop of the desk can leave the work of a walk there that the owner has stopped.

**Gathering.** Work that is handed in is judged as any other, but against the gathering ref. When there is a reason to return it, it is returned. Otherwise it is merged there, and the walk is `gathered`. Nothing is held at this point and no risk is read, since nothing has reached the owner's branch: whatever the owner has to see, they see once, in the whole. That goes for the work of a `manual` walk too. The page shows what each gathered walk brought by itself.

**Landing.** When some work is gathered, and so is that of every walk of the epic that the owner ever approved and that is not merged, the desk gives the one gathered last a second task, `landing`: to look at the joined result, try it and hand it in. Its session is told so and goes on. `refresh` then brings the gathering ref and the branch, and the session merges both. In this phase:

- it may change what any card of the walks that land together allows, since the owner approved them as one;
- the whole is reviewed once more, and most closely where one of these walks is `precise` or `security` (Review);
- its work has to hold everything that is gathered, and need not add to it: a session that finds nothing to mend hands in what is there, with its report brought up to date;
- the change for the machine of every one of these walks has to be sound in the joined result;
- it is judged against the branch, on the whole of what the epic would change there, and is held when any of these walks is `manual`, when it lacks the work of a walk that the owner signed before the landing began, or for any other reason that holds work. Where the walk that lands is not `manual` and another is, the page says which, since the owner did not guide the one they are looking at. The owner signed the walks as a whole, and signs again for less than that. They do so once: a walk that was missing from one landing, and has not been signed anew since that landing began, holds up no later one. A landing begins when its walk is told to land, starts anew, or goes on with an addendum;
- its merge makes every one of these walks `merged`, with that one commit, and none whose work was gathered after it. The walk that landed the epic is written down last, so that a desk that was stopped on the way finds it `checking`, or `held` and accepted, and finishes the rest.

**When the landing walk fails or is stopped,** nothing lands until the owner has approved it again. It then starts in a new folder from the gathering ref, once every other walk that was ever approved is gathered or merged, and still has to land the epic. Its prompt says so.

**A walk that is added later** holds nothing up as long as the owner has not approved it, since an agent can add one. Once it is approved it goes first and the landing walk after it, unless that is under way already. A walk that is approved after the epic has landed starts a new round.

When the last approved walk that was not gathered is taken out by a revision, the epic is ready to land, and the desk sees to it the next time the hands ask what is next.

## Merging

The merge is a commit with two parents whose tree is the very one that was judged, and whose message names the epic, the walk and the approval. When the branch is checked out, in the repo or in another worktree of it, that checkout is moved to it with `git merge --ff-only`, which leaves the owner's other changes alone. Otherwise the branch alone is moved, and only if it still stands where the merge was made from. The files it writes can be read by every account, as the owner's own can, since services have to read them.

`merged` is then written with the merge commit. When the desk was stopped on the way, it goes on from what it finds: a merge on the branch that has the work as its second parent and names this epic, walk and approval, or on the gathering ref for work that was to be gathered, is written down and not made again; work it does not have is returned, to be handed in once more; and anything else is judged anew. It does so after it has begun to answer, and again each time the hands ask what is next, so that work that cannot be checked never keeps the desk from starting.

Held work is merged once an `accept` holds for the very merge that would be made (Approval). When the branch has moved since the owner was shown the work, the merge is another one, and the owner is asked to look again. The reasons for returning it are checked again, and neither the owner's checkout nor their rebase is touched, accepted or not.

Where the owner lands work by means of their own, the same merge is made and put on a branch of its own, and neither the branch it is for nor a checkout is moved (Ways). `handed-over` is written then, and `merged` once the desk finds the work there.

A repo that is not there or not in the config any more, that somebody else can write to, is a shallow clone, or does not have the branch under its own name keeps a walk from starting, and the page says so. So does a machine that the config does not have any more.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who starts sessions | A service of the agent account that asks for work | The desk, through a `sudo` rule; root | Neither the desk nor the owner's account gains a right it can misuse. |
| Out of scope | Returned | Held for the owner | The session can fix it or ask, and the owner is not asked to judge what was never agreed. |
| Where work is first unpacked | A folder that is thrown away | The repo itself | git leaves what it has unpacked behind when it refuses a bundle, and a session could fill the owner's disk with refusals. |
| Files that tools obey | Held | Refused | A walk may be about exactly such a file. |
| The validation of a card | Run by the session, never by the desk | Run by the desk before merging | It would run what the agent wrote as the owner. |
| How an answer reaches a session | A command that waits and prints it | Typed into the session's terminal | What is typed can land in a prompt or a menu that happens to be open. |
| Permission mode | `auto` | `bypassPermissions` | Either is held in by the account. `auto` also stops a session that has gone astray inside its own folders and on the network. |
| Joined work in between | A ref of the desk's own | A branch of the owner's; one long session that does all walks | A branch would stand among the owner's own and could be checked out or deleted. One session for a whole epic runs out of room, and has nobody who comes to the work fresh. |
| Who lands an epic | The walk that was gathered last | A session of its own; the desk alone | A session that nobody approved would have to be explained and signed. The desk cannot review or try anything. |
| Risk in an epic that lands together | Read once, on the whole | At each walk too | The owner is asked about what reaches their branch, once. Each reading costs a call. |
| A `manual` walk in an epic that lands together | Looked at when the epic lands | Held when its work is gathered as well | The owner would sign twice for the same work. They attended the session, and can look at what it brought at any time. |
| Files that agents obey, in gathered work | The next session of the epic has them | No session starts until the owner has looked | All sessions run as one account, which could write itself such a file anywhere already. The owner sees them before they reach a branch. |
| A walk taken out of an epic that lands together | Allowed, and the landing is held | Refused to agents | An agent may have to write the rest of an epic anew when a walk cannot be done. The owner signed the walks as a whole, and signs again for less than that. |
| Work of a failed walk whose card is changed | Kept, through an addendum | A new start with the new card | Most first failures came from a scope that lacked a file, with the work nearly done. |
| Running at once | 3 on each machine | A setting | Enough for a small machine. It becomes a setting when somebody needs another number. |

## Open Questions & Future Decisions

### Deferred
1. Pushing a branch to its remote after a merge. The owner pushes it. When the desk does it, that is something the owner agrees to with the walk, and a new form of the statement.

## Relies on

- What may be asked for (`desk` § Who may ask for what), approvals (`approval` § When an approval holds; WORK-APPROVAL-030, WORK-APPROVAL-032).
- When work is handed over, and when it counts as landed (`docs/intent/work/ways/ways-design.md` § Its own landing; WORK-WAYS-020, WORK-WAYS-025). Pinned by `tests/test_ways.py`.
- Which walks are ready, amending and gathered (`record` § An addendum, § States; WORK-RECORD-022, WORK-RECORD-060). Pinned by `tests/test_runner.py`.
- The names and folders of repos (`docs/intent/config/config-design.md` § The file; CONFIG-040). Pinned by `tests/test_desk.py`.
- `git merge-tree --write-tree`, in git 2.38 and later (https://git-scm.com/docs/git-merge-tree).
- Claude Code's `--session-id`, `--resume`, `--permission-mode auto` and `hasTrustDialogAccepted` (https://code.claude.com/docs/en/cli-reference, https://code.claude.com/docs/en/permissions).
- `sudo` gives a command that runs as the agent account a terminal of its own (`install` § What it does; INSTALL-061).

## References

- `docs/high-level-design.md` § The unit of work is a walk
- `docs/intent/work/work-design.md` § A walk from start to end
