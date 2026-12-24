---
parent: work
prefix: WORK-RECORD
---

# Record

## Context and Design Philosophy

The record says what was asked, what was approved, what was done and why. It is what the page shows, what the runner acts on, and what later answers "why is this here?". So nothing in it is changed after it is written: an epic is a post that never changes and a list of events that only grows. Every state is worked out from the events, and none is stored.

It is plain JSON in folders, so that an owner can read it, back it up with the rest of their files, and repair it by hand.

The desk is its only writer. The Record leaf is the code that reads, checks and writes; it knows nothing of sockets, sessions or git.

## A post

A post is one JSON object. Every key is required, and no other key is accepted.

| Key | Holds |
|---|---|
| `name` | The epic's name |
| `request` | What the owner asked for, in their words |
| `done` | How the owner will see that it is done |
| `walks` | One to 30 cards |

A card:

| Key | Holds |
|---|---|
| `name` | The walk's name, different from the epic's other walks |
| `waits_on` | Names of walks of the same epic that must have merged first; may be empty |
| `change` | What changes |
| `why` | Why it matters |
| `validate` | What somebody can run or look at to tell that it works |
| `scope` | A list of one or more paths of the lab repo the walk may change; a path ending in `/**` covers all below it |
| `merge_into` | The branch the work goes into; not `walk` or one below `walk/`, where the walks' own branches are |

**Names** are 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit. They name folders, branches and sessions.

**Text** has to be readable in full by the person approving it. It is refused when it is empty or blank, or when part of it could go unseen: control characters other than line ends and tabs, characters that are invisible or change the direction of writing, more than two blank lines in a row, more than four marks piled on one letter, or more than 40 white-space characters in a row. The one exception to the last is a line's indent, up to 80. A post is at most 64 KiB.

**Walks that wait** on each other in a circle, on themselves or on a walk that is not in the epic are refused.

**Scope paths** are relative, with no `.` or `..` part, no doubled slash and no leading slash. `**` appears only as the last part.

Every problem of a post is reported at once. An epic's name is never used twice, trashed epics included.

A post carries no mode. When the poster is the agent account, at most 20 epics of its may wait unapproved; past that a post is refused, so that a runaway session cannot bury what the owner has to read.

## Events

An event is one JSON object: `at` (UTC, to the second), `kind`, `by` (`owner`, `agent` or `desk`), `walk` when it is about one, and what its kind adds.

| Kind | About | Adds | Allowed when | The walk becomes |
|---|---|---|---|---|
| `posted` | epic | | first event, once | `posted` |
| `approved` | walk | `mode`, `approval` (its id), `verdict` (the one the owner was shown) | `posted`, `failed`, `stopped` | `approved` |
| `started` | walk | `session`, `base` (the commit it starts from) | `approved` | `running` |
| `asked` | walk | `question` | `running` | `waiting` |
| `answered` | walk | `answer` | `waiting` | `running` |
| `handed-in` | walk | `commit` | `running` | `checking` |
| `returned` | walk | `reason` | `checking`, `held` | `running` |
| `held` | walk | `reasons`, a list | `checking` | `held` |
| `merged` | walk | `commit`; `change`, true when the walk ships one for the machine | `checking`, `held` | `merged` |
| `failed` | walk | `reason` | `approved`, `running`, `waiting`, `checking` | `failed` |
| `stopped` | walk | | `approved`, `running`, `waiting`, `checking`, `held` | `stopped` |
| `noted` | epic or walk | `text` | always | no change |
| `judged` | walk | a verdict on its risk: `docs/intent/risk/risk-design.md` § In the record | the epic is not trashed | no change |
| `closed` | epic | | no walk is `running`, `waiting`, `checking` or `held` | |
| `trashed` | epic | | as `closed` | |
| `restored` | epic | | `trashed` | |

What becomes of a merged walk's change on the machine has events of its own, which leave the walk `merged`: `docs/intent/apply/apply-design.md` § What the record says.

An event that is not allowed in the state the epic is in is refused and not written. Once an epic is closed or trashed only `noted` is accepted, `restored` for a trashed one, and the events of a change for a closed one. A question, an answer, a reason and a note are text as in a post.

## States

A **walk** has the state its last event gave it. It is *ready* when it is `approved` and every walk it waits on is `merged`.

An **epic** has the first of these that fits:

| State | When |
|---|---|
| `trashed`, `closed` | Its last such event says so |
| `needs-owner` | A walk is `posted`, `waiting`, `held`, `failed` or `stopped`, or its change waits for the owner (Apply), or every walk is `merged`, none has a change under way and the owner has yet to close it |
| `working` | Otherwise |

## Storage

`<paths.state>/record/epics/<name>/` holds `post.json`, `events.jsonl` with one event to a line, and `approvals/` (Approval). Folders are open to the owner alone.

A new epic is written beside the others under a name no epic can have, and renamed into place, so an epic is there whole or not at all. An event is written with its line end and flushed to disk before anything acts on it. When the machine stops in the middle of a line, the part-line at the end of the file is ignored by readers, and cut off before the next event is written. Any other line that cannot be read makes that epic *damaged*: it is listed with the reason, nothing is added to it, and the other epics are not affected. A lock on the record's folder keeps two desks from writing at once.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| States | Worked out from events | Stored beside them | Two copies of a fact come to disagree. The events are needed anyway, to say why. |
| Changing a post | Not possible; trash it and post again | Edits with a history | An approval names exact cards. A card that can change needs approving again, which is a new post by another name. |
| Which repo | The lab repo only | A repo named on each card | The first release has one repo to change. A card then has nothing to get wrong. |
| Hidden text | Refused | Shown with a mark | The owner approves what they can see, and a refusal costs the agent one correction. |

## Open Questions & Future Decisions

### Deferred
1. Walks in other repos than the lab's.
2. Adding a walk to an approved epic. A new epic does the same.

## References

- `docs/intent/work/work-design.md` § The line between the two accounts, § Terms
