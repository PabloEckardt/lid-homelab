---
parent: high-level-design
prefix: WHY
---

# Why

## Context and Design Philosophy

`lid-homelab why <thing>` answers "why is this here?" for something on the machine or in the lab repo. It prints the trail from the thing back to what was asked for, with what the owner decided on the way.

Everything it says is in the record or in the lab repo already. So it stores nothing, asks no service and changes nothing, and it answers when the services are stopped too.

**It says how it knows.** That a change lists a file as touched is a fact. That a script names a word is a hint. An owner who takes one for the other removes the wrong thing, so the two are never mixed, and where the record knows nothing the command says so.

## What can be asked about

| The owner types | It is taken for |
|---|---|
| An absolute path | A place on the machine, and where its links lead. What lies below the folder of the lab repo, or of another repo that the config names, is a path in that repo. |
| `<epic>` or `<epic>/<walk>` | That epic's walks, or that walk |
| Any text with a `/` in it | A path in the lab repo. The answer says so, because the owner may have meant one below the folder they are in. |
| A word, such as `jellyfin` | A systemd unit and a program of that name, by the files they come from; a path in the lab repo; and a word in what changes and cards say |
| A number from 1 to 65535 | A word, and the port of that number: the services that use it now, by the files they come from |

One thing can be several of these, and then all of them are looked for. For a unit, systemd is asked for its file, its drop-ins, and the file that a generated unit was made from, as Podman's are. It does not know a unit that is gone, so a touched unit file of that name counts too.

**A port has no file, but what uses it has.** `ss` tells every account in which control group a listening socket was opened, and systemd gives each service of the machine a group of its own that no other account can be in. So a change that touches such a service's files is found for its port as a fact. For a socket that systemd holds itself, the socket unit that names the port is taken. What listens in an account's own part of the tree can call itself anything, and is told by its account and not by a name. When nothing listens there, the command says so: the service may only be stopped.

## What is found

The kinds of finding, the best first. The first three are facts, and the rest are hints:

1. **It is this one.** The walk that was named.
2. **A change touches it.** The path is an entry of the change's `touches`, lies in one, or holds one.
3. **A merge changed it in the lab repo**, or in another repo that the config names. Each merge in the record is compared with what was there before it, wherever it stands in the history by now: a plain `git pull` can move it off the branch's own line. Of an epic that landed together, each walk is told by the merge that gathered its work, and what was changed after that by the walk that landed it. What a commit's message says of an epic is not believed, since anybody who commits can write that.
4. **A change writes the whole path** in a script or a file it uses, and does not list it.
5. **A change names it,** as a whole word. A touched file that merely has this name counts here, since it may be another program's file about it. For a path, its last part is the word, and is looked for only when no merge changed the path and no change that touches it may be in effect. A word is always looked for: what touches a service's settings must not hide what installed it.
6. **The epic has this name.** Whoever posts an epic chooses its name.
7. **A card names it,** or a question, an answer or the epic's request does.

**What may be in effect comes before what is not,** whatever the kind. A change is *in effect* when it is applied, when it is being applied or undone, and when it is broken, also once it was set aside: that changes nothing on the machine. A draft that names a port says less about it than an applied script that does. So walks are ranked by whether their change is in effect or their merge changed the thing, then by whether they are merged, then by the kind of finding, and then the last merged first.

The walks of the best rank and kind are told in full, three at most. The others are listed with a line each, twenty at most, and with how many more there are. `lid-homelab why <epic>/<walk>` tells any of them in full.

Commits of the owner's own to a path in the lab repo are listed with their date, author and subject, as made outside of any walk. What an agent committed on its walk's branch belongs to the walk. So does the commit by which a repo's own landing brought the work to its branch (Ways); where it took several, the ones before it are listed. A merge that only brought in what others had done is left out.

**When the record has nothing,** the command says that no walk brought the thing or names it, and that it was there before or came another way. It then shows where the documents of the lab repo speak of it, five lines at most: the interview has written down what the owner knew of what was there already. When something could not be searched, it draws no conclusion from finding nothing.

## The trail

For each walk that is told in full:

| Part | From |
|---|---|
| How it was found | The entry that covers the path, or the line that has the word |
| What was asked for, when, and whether the owner or an agent posted it | The epic's request |
| What the walk changes, and why | The card |
| Who approved it, when, in which mode, with which kind of review, and whether there was no verdict or the owner decided against it | The last `approved`, with the reasons of the verdict before it |
| What was changed on its card under way, why, and that the owner signed it | The last `amended` and the `proposed` before it |
| What the agent asked and what the owner answered | `asked` and `answered` |
| Why work was held, each reason on a line of its own, where the owner then accepted it | The last `held` before `merged` |
| The merge, with the command that shows it, the walk's report (Review), and the documents it changed | The merge commit |
| What became of the change on the machine, with each date, and the verdict on it that stood when it was last applied | The events of the change (Apply) |

A text of more than 1,000 characters is cut, and says so.

**What the owner decided is checked.** The stored statement behind an approval, an addendum, an acceptance, the last apply and the last undo has to carry the owner's signature and say what the record says. Where it does not, the trail says that the signature could not be checked with the present key. For decisions from before a new key that is no sign of harm.

**An epic that is closed or trashed is called that.**

**The answer opens with whether anything is in effect** when changes that touch the thing were found. One that was undone, rolled back or never applied is not why something is there. A change that touches a file need not have made it, so the command says "touches".

It does not look whether the file is still as the change left it. Only the root helper can tell, and the page shows it.

## Who can ask

The owner, as themselves. The record is closed to other accounts, and git run as root in a repo that somebody else can write in is a risk of its own. Any other account is told so.

An epic that is damaged is not searched, nor is a change that cannot be read any more. The answer ends with their names, twenty at most, so that "nothing was found" is not said for more than was looked at. When the lab repo is not there, the command goes on with the record alone, and says so.

What the command prints comes in part from agents, who could write what looks like the owner's answer or approval. So every line that somebody else wrote has a line down its side, `│`, in a trail, and the command's own words have none. Text is wrapped to the terminal's width, also when the answer goes to a pager, so that none goes on at its left edge. The record admits no character that acts on a terminal, and what comes from git is cleaned of them (Runner).

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Where the answer comes from | The record and the lab repo, each time | An index that is kept beside them | An index can disagree with what it was made from. Some hundred changes are read in seconds. |
| How it is reached | A command that reads by itself | A request to the desk; a view on the page | The question comes up at a terminal, often when something is broken, and then the desk may be what is broken. |
| Which walk made a commit | The record's merge commits | The trailers in the message | Trailers are text that any commit can have. |
| What comes first | What may be in effect on the machine | The best kind of finding; the latest | An owner asks about a thing that is there. A later change that was never applied touches it as surely, and is not why. |
| Hints from words | Shown, and called that | Left out | A container that was started by hand has no file to go by, and neither has a port that nothing uses at the moment. |
| Who can ask | The owner | Agents too, through the desk | An agent finds the walks behind the lab repo in its history. What the owner answered elsewhere is not for every session. |

## Open Questions & Future Decisions

### Deferred
1. Which system package a file belongs to, when no change touches it.
2. Whether the file is still as the change left it.
3. Renames in the lab repo: a path is looked up under the name that was typed.
4. Whether a merge is still on a branch. One on a branch that was deleted is told like any other.

## Relies on

- Events, their order and their storage, and that a reader needs no lock (`docs/intent/work/record/record-design.md` § Events; WORK-RECORD-043). Pinned by `tests/test_why.py`.
- What a change is and what it touches (`docs/intent/apply/apply-design.md` § A change; APPLY-002). Pinned by `tests/test_why.py`.
- The signed statement (`docs/intent/work/approval/approval-design.md` § The statement; WORK-APPROVAL-030, WORK-APPROVAL-032). Pinned by `tests/test_why.py`.

## References

- `docs/high-level-design.md` § Problem, § Tenets, § Success Metrics
