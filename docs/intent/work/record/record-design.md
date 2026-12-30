---
parent: work
prefix: WORK-RECORD
---

# Record

## Context and Design Philosophy

The record says what was asked, what was approved, what was done and why. It is what the page shows, what the runner acts on, and what later answers "why is this here?". So nothing in it is changed after it is written: an epic is a list of events that only grows, beside the post and each later revision of it, all of which are kept. Every state is worked out from the events, and none is stored.

It is plain JSON in folders, so that an owner can read it, back it up with the rest of their files, and repair it by hand.

The desk is its only writer. The Record leaf is the code that reads, checks and writes; it knows nothing of sockets, sessions or git.

## A post

A post is one JSON object. Every key is required, and no other key is accepted.

| Key | Holds |
|---|---|
| `name` | The epic's name |
| `request` | What the owner asked for, in their words |
| `done` | How the owner will see that it is done |
| `lands` | `each` or `together` (Runner) |
| `walks` | One to 30 cards |

A card:

| Key | Holds |
|---|---|
| `name` | The walk's name, different from the epic's other walks |
| `repo` | The name of the repo it changes |
| `machine` | The name of the machine its session runs on |
| `waits_on` | Names of walks of the same epic whose work must be there first; may be empty |
| `change` | What changes |
| `why` | Why it matters |
| `validate` | What somebody can run or look at to tell that it works |
| `checks` | Up to 10 commands that tell whether the walk is done, each `{"run": …, "now": …}`. `now` is how the command ends where the walk starts, before it has changed anything: `passes` for one that must go on passing, `fails` for one that only the change can satisfy. May be empty |
| `try` | A real try of the result that can do no harm, as `{"run": …, "on": …}`: the command, and what it works on, such as saved input or a copy, and why that is safe. `null` where there is nothing to try |
| `scope` | A list of one or more paths of the repo the walk may change; a path ending in `/**` covers all below it |
| `merge_into` | The branch the work goes into; not `walk` or one below `walk/`, where the walks' own branches are, nor one that starts with `refs/` |
| `unclear` | What the walk does where a spec can be read in two ways: `ask` the owner, or take the `narrow` reading and write down that it did |
| `questions` | Up to 10 questions that are open, each `{"ask": …, "choices": […], "answer": …}`. `choices` holds up to 6 answers to pick from, and may be empty. `answer` is `null` until the owner has answered |

**Names** are 1 to 50 lower-case letters, digits and hyphens, starting with a letter or digit. They name folders, branches and sessions. A repo or a machine that the config does not have is refused.

**Walks that land together** have the same repo, machine and branch.

**A command**, a question and a choice are one line of text of at most 500 characters, with no blanks around it. So nothing in a question can look like the answer to it.

**Text** has to be readable in full by the person approving it. It is refused when it is empty or blank, or when part of it could go unseen: control characters other than line ends and tabs, characters that are invisible or change the direction of writing, more than two blank lines in a row, more than four marks piled on one letter, or more than 40 white-space characters in a row. The one exception to the last is a line's indent, up to 80. A post is at most 64 KiB.

**Walks that wait** on each other in a circle, on themselves or on a walk that is not in the epic are refused.

**Scope paths** are relative, with no `.` or `..` part, no doubled slash and no leading slash. `**` appears only as the last part. A card has at most 100, each of at most 300 characters.

Every problem of a post is reported at once. An epic's name is never used twice, trashed epics included.

A post carries no mode, no kind of review and no models: those are the owner's to choose (Approval). When the poster is the agent account, at most 20 epics of its may wait unapproved; past that a post is refused, so that a runaway session cannot bury what the owner has to read.

## Revisions

A revision is a whole new post for an epic that is there. Whoever makes it names the revision they started from, and it is refused when that is not the last one, so that nobody takes back what somebody else has just put in. A signed addendum counts as a revision and takes the next number, since the epic's post has the new card from then on. A revision is held to the rules of a post, and to these:

- **A card on which an approval stands cannot change.** A card can be changed, or its walk taken out, while the walk is `posted`, `failed` or `stopped`. A walk whose card has changed is `posted` again, whatever it was, and needs approving like any other. In every other state the card stays as it is, and so does that of a walk whose work is gathered.
- **What the owner asked for is settled by their first approval.** From then on `request`, `done` and `lands` stay as they are.
- **Walks can be added** at any time until the epic is closed or trashed.
- **An answer is the owner's**, and they give it on the page. A post holds none, and an agent's revision only those that the one before it has, to the same question of the same walk.
- A revision that changes nothing is refused, and so is an agent's when the epic has had 20 from agents since the owner last did something with it.

So one walk of an epic can be written anew, and the others go on. The owner makes revisions on the page: an answer to an open question is one, and so is a correction of a card. An agent makes one when the owner has asked for something else, which is an event of its own (`sent-back`). What comes in by a command is an agent's, whoever runs it, since agents work on the owner's account as well.

A walk that is taken out keeps its events in the record. When a later revision has a walk of that name, it goes on from them: with the same card it is what it was, and with another it is `posted`.

**What the owner has seen** of a card is that card as they last left it: as it was when they approved it, sent the epic back or signed an addendum to it, and before any of these as it was first posted. Where they corrected a card or answered a question on it, the parts that they changed are seen as they wrote them, and the others stay as they were seen before. The same goes for `request`, `done`, `lands` and which walks there are. The page marks what differs from it (Page), so that no number of revisions can hide a change among them.

## An addendum

An addendum says why it is needed and gives new values for one or more of a card's `change`, `validate`, `checks`, `try` and `scope`. Whatever else a card holds stays as it was approved. The card that results is held to the rules of a card, and the epic's post with it to the size of a post.

It can be proposed for a walk that is `running`, or that has `failed` after a session of it had begun. The walk is `amending` until the owner decides:

- **Signed**, the walk's card is the new one, and the walk is `running`, also when it had failed: its session goes on where it was.
- **Declined**, with a reason, the walk is what it was before.

**One is signed for each card.** After that a walk that cannot be done as its card says needs a new card, by a revision. Five can be proposed for a card, so that an owner who declines is not asked for ever.

## Events

An event is one JSON object: `at` (UTC, to the second), `kind`, `by` (`owner`, `agent` or `desk`), `walk` when it is about one, and what its kind adds.

| Kind | About | Adds | Allowed when | The walk becomes |
|---|---|---|---|---|
| `posted` | epic | | first event, once | `posted` |
| `revised` | epic | `revision`, its number; the post is 1 | the rules under *Revisions* are kept | `posted`, where its card is new |
| `sent-back` | epic | `text`: what should be different | a walk is `posted`, `failed` or `stopped` | |
| `approved` | walk | `approval` (its id) and what the owner agreed to: `mode`, `verdict` (the one they were shown), `preflight`, `review`, `tool`, `models`, `way`, and `skill` where the repo has one of its own (Ways) | `posted`, `failed`, `stopped`; its card has no question without an answer | `approved` |
| `started` | walk | `session`, `base` (the commit it starts from); `numbers` for new specs, where it gets some (Preflight) | `approved` | `running` |
| `asked` | walk | `question` | `running` | `waiting` |
| `answered` | walk | `answer` | `waiting` | `running` |
| `proposed` | walk | `why`; `changes`, the new values by their keys | `running`, `failed`; the rules under *An addendum* are kept | `amending` |
| `amended` | walk | as `approved` | `amending` | `running` |
| `declined` | walk | `reason` | `amending` | what it was before `proposed` |
| `handed-in` | walk | `commit` | `running` | `checking` |
| `returned` | walk | `reason` | `checking`, `held`, `to-land` | `running` |
| `held` | walk | `reasons`, a list | `checking` | `held` |
| `gathered` | walk | `commit` | `checking`, in an epic that lands together | `gathered` |
| `landing` | walk | | `gathered`; the rule under *States* is kept | `running` |
| `handed-over` | walk | `commit`, `branch`: where the work was put for the repo's own landing (Ways) | `checking`, `held` | `to-land` |
| `merged` | walk | `commit`, the desk's merge; `change`, true when the walk ships one for the machine; `landed`, where the work was handed over: the commit that brought it to its branch (Ways) | `checking`, `held`, `gathered`, `to-land` | `merged` |
| `failed` | walk | `reason` | `approved`, `running`, `waiting`, `amending`, `checking` | `failed` |
| `stopped` | walk | | `approved`, `running`, `waiting`, `amending`, `checking`, `held`, `to-land` | `stopped` |
| `noted` | epic or walk | `text` | always | no change |
| `judged` | walk | a verdict on its risk: `docs/intent/risk/risk-design.md` § In the record | the epic is not trashed | no change |
| `advised` | walk | what would make its card `auto`: `docs/intent/risk/risk-design.md` § In the record | the epic is not trashed | no change |
| `tried` | walk | how its card's checks ended: `docs/intent/work/preflight/preflight-design.md` § In the record | the epic is not trashed | no change |
| `closed` | epic | | no walk is `running`, `waiting`, `checking`, `held` or `to-land`, or `amending` where it was `running` | |
| `trashed` | epic | | as `closed` | |
| `restored` | epic | | `trashed` | |

What becomes of a merged walk's change on the machine has events of its own, which leave the walk `merged`: `docs/intent/apply/apply-design.md` § What the record says.

An event that is not allowed in the state the epic is in is refused and not written. Once an epic is closed or trashed only `noted` is accepted, `restored` for a trashed one, and the events of a change for a closed one. A question, an answer, a reason and a note are text as in a post.

## States

A **walk** has the state its last event gave it. It is *ready* when it is `approved` and the work of every walk it waits on is merged or gathered.

A walk's work is *gathered* from its `gathered` event until it is `merged`, whatever its state is in between: when landing the epic fails, the work is still where it was put. A walk can be made to land its epic only when every other walk of the epic that was ever approved is `gathered` or `merged`.

An **epic** has the first of these that fits:

| State | When |
|---|---|
| `trashed`, `closed` | Its last such event says so |
| `needs-owner` | A walk is `waiting`, `amending`, `held` or `to-land`; or one is `posted`, `failed` or `stopped`, and is not with an agent; or a change waits for the owner (Apply); or every walk is `merged`, none has a change under way and the owner has yet to close it |
| `working` | Otherwise |

A walk is *with an agent* when it stood there `posted`, `failed` or `stopped` as the owner sent the epic back, until an agent has revised the epic or the walk has another event. One that fails after that is the owner's to see to.

## Storage

`<paths.state>/record/epics/<name>/` holds `post.json`, `revisions/<n>.json` for each revision by a post from the second on (what a signed addendum changes is in its event), `events.jsonl` with one event to a line, and `approvals/` (Approval). Folders are open to the owner alone. A revision's file is written and flushed before the event that names it, and one that no event names is not part of the record.

**Records of the first release** have posts without `lands`, cards without `repo`, `machine`, `checks`, `try`, `unclear` and `questions`, and `approved` events without `preflight`, `review`, `tool`, `models` and `way`. They are read as they are, and stay as they are. What they lack is taken for what it was then: the lab repo, the main machine, each walk landing by itself, no checks, no try, no question, and `ask`. A card's SHA-256 is always that of the card as it was posted. In a revision, a card that has not changed may keep its old form, and nothing new may have it.

A new epic is written beside the others under a name no epic can have, and renamed into place, so an epic is there whole or not at all. An event is written with its line end and flushed to disk before anything acts on it. When the machine stops in the middle of a line, the part-line at the end of the file is ignored by readers, and cut off before the next event is written. Any other line that cannot be read makes that epic *damaged*: it is listed with the reason, nothing is added to it, and the other epics are not affected. A lock on the record's folder keeps two desks from writing at once.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| States | Worked out from events | Stored beside them | Two copies of a fact come to disagree. The events are needed anyway, to say why. |
| Changing a post | A revision, wherever no approval stands on what changes | Trash it and post again; edits in place | An approval names the SHA-256 of exact cards, so it can never cover a card that came later, and a card that nobody has signed binds nobody. Posting anew loses what was already read and answered. Every version is kept, because the owner may ask what it said before. |
| Changing a card under way | An addendum that the owner signs | An answer to a question that widens the scope; a new card | What an agent may do has to be in what is signed. A new card would throw the work away. |
| How often | Once for a card | As often as needed | A walk that needs its card changed twice was not understood when it was written. |
| What an addendum gives | New values | A patch to the text | A value can be checked by the same rules as a card. The page shows the difference. |
| Records of the first release | Read as they are | Converted when the package is updated | The SHA-256 of a converted card is another one, so no approval of before would hold for it, nor tell anybody later what was signed. |
| How a command should end today | Said on the card | Left to whoever reads the result | A check that passes before the walk has begun cannot tell that it was done. Said beforehand, a program can notice. |
| How often an agent may revise | 20 times between two acts of the owner | So many in all; no limit | An agent that works with its owner is never stopped, and one that has gone astray cannot spend the owner's tokens and attention without end. |
| Hidden text | Refused | Shown with a mark | The owner approves what they can see, and a refusal costs the agent one correction. |

## References

- `docs/intent/work/work-design.md` § The line between the two accounts, § Terms
