---
parent: work
prefix: WORK-REVIEW
---

# Review

## Context and Design Philosophy

A review costs about as much as the work it looks at, and most of what it finds in a small safe change is not worth mending. In a change to a format that others read, a missed fault can cost a week. So a walk gets one of four kinds of review, by what it touches.

Who drives a walk and how it is reviewed are two questions. A new firewall rule wants the owner. A new file format may be safe on the machine and still want every step looked at.

## The kinds

| Kind | For |
|---|---|
| `light` | Documents and facts |
| `standard` | Most code |
| `precise` | What others rely on: saved data, file and wire formats, what other repos use |
| `security` | A line between what is trusted and what is not |

In a repo that has a skill of its own for walks there is a fifth, `own`, whose reviews are those that the skill asks for (Ways). What follows here is about the four.

## What each kind asks for

Each kind is a list of reviews, in the order in which they come. A review is one fresh agent that looks once at one thing.

| Review | Looks at | `light` | `standard` | `precise` | `security` |
|---|---|---|---|---|---|
| `design` | The design and its specs, before a test exists | | yes | yes | yes |
| `specs` | The specs, each by itself | | | yes | |
| `edges` | What the change meets that is there already: old data, other parts, other walks | | | yes | |
| `tests` | The tests, before the code exists | | yes | yes | yes |
| `code` | The code, once the tests pass | | yes | yes | yes |
| `hostile` | The place where something of less right is handled by something of more | | | | yes |
| `final` | The whole, against the card, with a fault planted where a test could notice it | yes | yes | yes | yes |

**A walk that lands its epic** has the reviews of its own kind and one more, `whole`, for the joined work of all walks. Before that one it has `edges` when any of these walks is `precise`, itself included, and `hostile` when any is `security`, also when it had them for its own part. The reviews listed after `final` are of the joined work; the others were made of each walk's work before it was gathered.

**A walk that was approved before kinds of review were signed** gets the reviews of `standard`, on the models that its session chooses.

The `final` and the `whole` review run on the model that the owner signed as `final`, the others on the one signed as `reviewer`. The command that shows a session its card lists its reviews with their models, so no session has to work out which it needs. What each reviewer is told is in the skill `walk` (Skills).

**The design and its specs are read once,** but in a `precise` walk. One reader asks all the questions that readers for gaps, for grammar and for second meanings would ask one after another. That was tried on fourteen serious faults that such readers had once found, with the documents as they stood just before. One reader found all five that concerned security and four of the other nine, and four to ten faults in each that were not on the list. A second reader, with other questions and the first one's findings in hand, was given the five that had been missed. It found none of them, and six to eight others in each.

So a reader finds some of the faults that are there, and another finds others. No number of early readers finds a given one for sure, and what they miss is left to the reviews of tests and code. A second and a third early reader are worth their price where a fault is dear, which is what `precise` is for.

## The report

Each walk leaves one page in the repo that it changes, `docs/walks/<epic>/<walk>.md`. It is the paper trail of how the work was done: what changed, which reviews were made and what they found, what was tried and with what fault planted, how an open meaning was read, what was found and left, and what nobody checked.

The desk returns work whose report is missing or is not in its form. It can tell that a review is written down, on which model and with what result. It cannot tell that the review was made, so the page shows the report as the agent's word.

The form: Markdown of at most 32 KiB with the six headings `## What changed`, `## Reviews`, `## Tried`, `## Decided`, `## Left` and `## Not checked`, each once, in this order and with something below it. Under `## Reviews` stands a table with the columns review, model, found and mended, and a row for each review that the walk's kind asks for. Except where all walks that land are `light`, a line under `## Tried` begins with `Planted:` and says which fault was planted and what noticed it, or why none could be.

The headings of the table are part of the form, since the page shows its cells under them. Blanks that line it up do not matter, and a `|` within a cell is written `\|`.

**Work that comes back** is mended, and the mend is work that nobody has reviewed. So when work is handed in that holds a commit that was returned before and more, and the report still says what it said there, the desk returns it again.

**Each report is one walk's word.** Where walks land together, each leaves the reports of those that were gathered before it as they were, and so does the one that lands them all; the desk returns work that does not. The page shows all of them with the joined work, before and after it is merged.

The path is in the scope of every walk without being named on its card, as the walk's own change is (Apply). Work of a walk that was approved before kinds of review were signed is taken without a report.

The report is not shown to the last reviewer first: it is written after that review, and every reviewer is told to form a view before reading what those who did the work say of it.

## Which one a walk gets

The package proposes a kind from the paths of the card's scope, the first of these that fits:

1. `security`, when a path is in the repo's own list for it, is a file that tools or agents obey (Runner), or a rule of the risk check finds on a path that it touches the network or remote access, secrets or logins, root's rights, what is open to other machines, or what decides about agents (Risk);
2. `precise`, when a path is in the repo's own list for it, or a rule finds that it touches storage or backups;
3. `light`, when every path is in the repo's own list for it or is a document;
4. `standard`.

A path of a scope that covers a folder is in the list for `security` or `precise` when it lies in an entry of the list, or an entry lies in it. For `light` it has to lie in an entry.

It says which path decided. The owner may choose another kind when they approve, and what they chose is what they sign. A card does not name a kind, and neither does whoever posts it.

**A repo's own lists** are in the config, `repos.<name>.security`, `.precise` and `.light`, as paths like those of a scope (Config). There is no way to tell from a file's name alone that others rely on it, so this is where the owner says so.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who proposes the kind | Rules on paths | Whoever writes the card; a model | Two people who graded the same 30 walks by how much was at stake agreed on 20. A list of paths gives the same answer each time, and the owner can correct it once for all. |
| How many | Four, each with a name | A number of review rounds; a switch for each check | An owner can keep four names apart and say yes to one. |
| Who reads the design | One reader, for gaps, contradictions, second meanings and hostile input at once | A reader for each of these; none before the code | Each reader costs a session's tokens and a round of mending, and a second one did not find what the first had missed (§ What each kind asks for). Without any, faults of design would be found in finished code, where they cost a rewrite. |
| The tests | A review of their own, before the code | Read with the design; read with the code | In past walks this review found a test that could not fail in most of its findings. Before the code exists, such a test is cheap to mend, and with the code beside it a reader believes the code. |
| Whether tests can fail | The last reviewer breaks the work and runs them | Trust that they failed before the code was there | They failed then for want of the code. That says little about a wrong one. |
| Reviews of a landing | Those of its own kind, `whole`, and what is special to the kinds of the others | All reviews of the strictest kind among the walks; `whole` alone | Each walk's design, tests and code were read before its work was gathered. What nobody has read yet is what lies between them, and that is most dangerous where data or a line of trust is touched. |
| Whether reviews were made | The session writes them into a report whose form the desk checks | The skill alone; the hands start each reviewer themselves | A session leaves out what nobody asks it about. Reviewers that the hands start would need a way to talk to the session, and could not be told more than the skill tells them. |
| Where the report is | One page in the repo | The message of the last commit; a folder of files for each walk; the desk's record | A message has no room for a table and is hard to find. Several files repeat each other and drift apart. The record is the owner's alone, and the next agent has to be able to read this. |
| When two fit | The one listed first | Both together | A hostile reader also finds what is merely wrong. The owner can choose the other. |
| Where the lists are | The config, which is root's | The repo | An agent works in the repo, and could take its own file off the list. |

## Relies on

- What the rules find on a path (`docs/intent/risk/risk-design.md` § The rules; RISK-010, RISK-016). Pinned by `tests/test_review.py`.
- The lists in the config (`docs/intent/config/config-design.md` § The file; CONFIG-040). Pinned by `tests/test_review.py`.

## References

- `docs/high-level-design.md` § Care follows what is at stake
