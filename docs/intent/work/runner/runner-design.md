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

The desk offers a walk to the hands when it is ready (Record), its approval holds (Approval), fewer than 3 walks are running, waiting or checking, and no other such walk has a scope that overlaps its own. Two scopes overlap when a path of one is a path of the other or lies below it. An approval that does not hold fails the walk with that reason.

The hands then:

1. `take` the walk: its card, its epic's request, its mode, the verdict on its card, and a bundle of the branch it goes into.
2. Make `<paths.work>/<epic>/<walk>/`, a clone of the bundle with the branch `walk/<walk>` checked out, and beside it `<walk>.json`, which holds what `take` gave and the session's ID. What is there from an earlier try is moved aside to `<walk>.<n>` and never reused.
3. Mark the folder as trusted in the agent account's `~/.claude.json`, the way Claude Code documents, so that no question about it waits at the start.
4. Report `started` with the session ID and the commit it starts from. The desk refuses a commit that is not on the branch.
5. Start a tmux session named `<epic>_<walk>`, on a tmux server of the hands' own whose socket is `<paths.work>/.tmux`, running Claude Code in that folder with in permission mode `auto`, with a session ID the hands chose and a prompt that names the skill for walks, the card and the mode.

A stop of the hands between the last two leaves a walk that is running with no session. It is brought back like any other, and starts from the beginning when Claude Code has no transcript of it.

A `manual` walk starts the same way. Its prompt tells the session to begin by waiting for the owner, who attends.

A session has begun once Claude Code has written a transcript under its ID. One that has not within 60 seconds is ended, and the walk is `failed` with what its screen showed.

## What the hands are told to do

Each time the hands ask what is `next`, they say which walks have a live session and how long each screen has stood still. The desk compares that with the record and answers with a list:

| The desk finds | The hands are told to |
|---|---|
| A walk it can offer, with no session | `start` it |
| A walk that is running, with no session | `resume` its session |
| A running walk whose session was not told what came, stands still for a minute and has no command waiting | `resume` it, which ends the live session first |
| A session of a walk that was stopped, or that the record does not know | `end` it |
| A session of a walk that is merged or failed and stands still for a minute | `end` it |

Neither side has to remember what it told the other, so either can be restarted at any time, and the hands stop at once when they are told to, whatever they are doing.

## While it runs

A session speaks to the desk through one command, `lid-homelab walk`:

| Command | Does |
|---|---|
| `card` | Prints the walk's card, its epic's request, its mode and the verdict on its card |
| `ask <question>` | Asks the owner, then waits for the answer and prints it |
| `hand-in` | Bundles the branch's commits, hands them in, then waits for what became of them and prints it |
| `wait` | Takes up a wait that was cut off |
| `refresh` | Fetches the branch as it is now, for the session to merge |
| `fail <reason>` | Gives the walk up |

It finds its walk from the folder it is run in. `hand-in` refuses while the folder has changes that are not committed.

**When a session ends before its walk does**, as after a restart of the machine, the hands bring it back with the same session ID, and tell it to run `lid-homelab walk wait` if it was waiting, or to go on. A walk whose session ends 3 times within an hour is `failed`.

**When a session stands still.** Claude Code asks for permission when `auto` is not available to the account or its classifier has refused several actions in a row, and nobody is there to answer. The hands report every session whose screen has not changed for 10 minutes and that has no command waiting on the desk. The page shows the walk as *quiet*, with the command to attach. That is not an event, and it is gone once the screen changes.

**When something has come for a session that is not waiting for it**, an answer or the word that its work was returned, and its screen has not changed for a minute, the hands end the session and bring it back, told to run `lid-homelab walk wait`. A session's commands have a time limit, so a wait of hours cannot rest on one of them.

**When the owner stops a walk**, the hands end its session. The folder stays.

## Reaching a session

The page gives the owner a command to copy: `lid-homelab attach <epic> <walk>`. It runs `sudo -u <agent> -H tmux … attach` for that session. `sudo` asks for the owner's password before the agent's program starts and gives that program a terminal of its own, so that it cannot type into the owner's. The installer sees to that with a setting of sudo's for commands run as the agent account (Install).

Everything shown after that comes from the agent account. The command says so before it attaches, with the reminder never to type a password there.

## Taking work back

A bundle handed in for a walk that is `running` is first looked at in *quarantine*. git unpacks it into a folder of its own beside the bundle, from where it can see the lab repo's objects and write none there. It checks every object on the way (`git index-pack --strict`, since older versions of git leave those checks out of a fetch from a bundle). A bundle that is damaged, lacks the branch `walk/<walk>`, takes git longer than a minute at one step or changes more files than git can list in 32 MiB is refused, and the walk goes on. This happens without the desk's lock, one bundle at a time, so that a heavy one holds up nobody but the next.

The work is then judged, with these outcomes:

git is always asked to end before it is made to, since a git that is killed leaves its lock files in the owner's repo, and whatever it started, such as a merge driver of the owner's, is ended with it. Nothing is written to the system's shared temporary folder on the way: another account could fill it, and the desk would stand still.

**Returned**, because the session can put it right:

- it has no commit that the branch does not have already, does not descend from where the walk started, or has more than 1,000 commits;
- a file outside the card's scope is changed; the walk's own folder `changes/<epic>/<walk>/` is always in it;
- it ships a change for the machine that is not sound (Apply);
- it does not merge into the branch as the branch is now. The session is told to `refresh` and merge what that brings.

**Held**, because the owner should look:

- the walk's mode is `manual`;
- the verdict on what the merge changes is `manual` (Risk);
- it changes a file that tools run or obey when a repo is opened: a path with a part named `.claude`, `.vscode`, `.idea`, `.devcontainer`, `.husky` or `.githooks`, or whose last part is `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json`, `.envrc`, `.gitattributes`, `.gitmodules` or `.gitconfig`, whatever the case of its letters;
- it adds a submodule, or a symbolic link that is absolute, leads out of the repo or into its `.git`, or has a `..` after a name, which may stand for another link;
- the files it writes come to more than 200 MiB, each counted under every name it has;
- the owner's checkout has changes of its own in a file the merge would write, files unknown to git among them, or more changes than can be looked at, or the owner is in the middle of a rebase of the branch.

**What is held to the card is both what the commits did and what the merge does.** Each commit of the work is read, so that a file changed and changed back is seen. The merge is then made as a tree, and what that tree changes on the branch is read as well. A history can be built so that no commit of it seems to touch a file that the merge then takes out, and git carries an edit over to a file that the owner has renamed since.

Every reason that applies is given at once. Work that has both kinds of reason is returned, and nothing of returned work has reached the lab repo. For the rest, `handed-in` is written, the one branch is fetched to `refs/lid-homelab/in/<epic>/<walk>`, and the work is judged once more where it now is, since the owner may have done something meanwhile.

Work that cannot be judged after that, because git fails, is held with git's reason.

Work that no reason holds waits, `checking`, until its risk has been read (Risk). It is then judged once more, since the branch may have moved.

## Merging

The merge is a commit with two parents whose tree is the very one that was judged, and whose message names the epic, the walk and the approval. When the branch is checked out, in the lab repo or in another worktree of it, that checkout is moved to it with `git merge --ff-only`, which leaves the owner's other changes alone. Otherwise the branch alone is moved, and only if it still stands where the merge was made from. The files it writes can be read by every account, as the owner's own can, since services have to read them.

`merged` is then written with the merge commit. When the desk was stopped on the way, it goes on from what it finds: a merge on the branch that has the work as its second parent and names this epic, walk and approval is written down and not made again; work it does not have is returned, to be handed in once more; and anything else is judged anew. It does so after it has begun to answer, and again each time the hands ask what is next, so that work that cannot be checked never keeps the desk from starting.

Held work is merged once an `accept` holds for the very merge that would be made (Approval). When the branch has moved since the owner was shown the work, the merge is another one, and the owner is asked to look again. The reasons for returning it are checked again, and neither the owner's checkout nor their rebase is touched, accepted or not.

A lab repo that is not there, is a shallow clone, or does not have the branch under its own name keeps a walk from starting, and the page says so.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who starts sessions | A service of the agent account that asks for work | The desk, through a `sudo` rule; root | Neither the desk nor the owner's account gains a right it can misuse. |
| Out of scope | Returned | Held for the owner | The session can fix it or ask, and the owner is not asked to judge what was never agreed. |
| Where work is first unpacked | A folder that is thrown away | The lab repo | git leaves what it has unpacked behind when it refuses a bundle, and a session could fill the owner's disk with refusals. |
| Files that tools obey | Held | Refused | A walk may be about exactly such a file. |
| The validation of a card | Run by the session, never by the desk | Run by the desk before merging | It would run what the agent wrote as the owner. |
| How an answer reaches a session | A command that waits and prints it | Typed into the session's terminal | What is typed can land in a prompt or a menu that happens to be open. |
| Permission mode | `auto` | `bypassPermissions` | Either is held in by the account. `auto` also stops a session that has gone astray inside its own folders and on the network. |
| Running at once | 3 | A setting | Enough for a small machine. It becomes a setting when somebody needs another number. |

## Relies on

- What may be asked for (`desk` § Who may ask for what), approvals (`approval` § When an approval holds; WORK-APPROVAL-030, WORK-APPROVAL-032).
- `git merge-tree --write-tree`, in git 2.38 and later (https://git-scm.com/docs/git-merge-tree).
- Claude Code's `--session-id`, `--resume`, `--permission-mode auto` and `hasTrustDialogAccepted` (https://code.claude.com/docs/en/cli-reference, https://code.claude.com/docs/en/permissions).
- `sudo` gives a command that runs as the agent account a terminal of its own (`install` § What it does; INSTALL-061).

## References

- `docs/high-level-design.md` § The unit of work is a walk
- `docs/intent/work/work-design.md` § A walk from start to end
