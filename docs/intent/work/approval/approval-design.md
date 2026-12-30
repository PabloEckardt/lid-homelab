---
parent: work
prefix: WORK-APPROVAL
---

# Approval

## Context and Design Philosophy

An approval has to be the owner's own act. The agent account cannot write the record, so it cannot forge one. That leaves the owner's own account, where the owner may well run agents of their own, by hand, with all of the owner's rights. A password that is typed for each approval and stored nowhere is what such a program does not have.

So an approval is a signature. The key that makes it is encrypted with the password, and anybody can check the signature without it, which later lets root carry out approved commands without trusting the owner's account (Apply).

## What needs the password

What lets an agent do more needs it: approving walks, signing an addendum, accepting held work, and applying a change to the machine or undoing it. What only informs, stops or tidies does not: revising a draft or sending it back, answering a question, declining an addendum, returning or stopping a walk, a note, closing and trashing. A program running as the owner could do those without the owner. It could not make anything run or merge by it.

## The key

An ed25519 key made by OpenSSH's `ssh-keygen`, in `<paths.state>/key/`: `approval`, encrypted with the password, and `approval.pub`. The folder is open to the owner alone.

The password is 8 to 200 characters, not blank, with no control characters. It reaches `ssh-keygen` through a pipe read by a small helper, `askpass`. It is never an argument or an environment value, because every account can read a program's arguments, and it is never written to a file or a log.

- **Setting it** makes the key, once. When there is a key already it is refused.
- **Changing it** takes the old password and encrypts the same key anew, so earlier approvals still hold. The change is made on a copy that then takes the key's place.
- **A forgotten password** cannot be recovered. The owner moves the `key` folder away and sets a new one. Approvals signed with the old key no longer hold, so walks that had not started need approving again.

## The statement

What is signed is one line of JSON with sorted keys and nothing between them:

```json
{"at":"2026-12-23T10:00:00Z","epic":"photo-backup","format":2,"id":"4f0c…","kind":"approve","walks":{"add-timer":{"asked":"<sha256>","card":"<sha256>","lands":"each","mode":"auto","models":{"driver":"opus","final":"opus","reviewer":"opus","worker":"sonnet"},"preflight":"none","review":"standard","tool":"claude-code","verdict":"auto","way":"merge"}}}
```

| Key | Holds |
|---|---|
| `format` | Which form the statement of this kind has: 2 for `approve` and `amend`, 1 for the others |
| `kind` | `approve`; `amend` for an addendum; `accept` for held work; `apply` or `undo` for a change on the machine |
| `id` | 32 random hexadecimal digits, which name the approval |
| `at` | When it was signed |
| `epic` | The epic's name |
| `walks` | One or more walks. For `approve`, each with what the owner agreed to, below. For `amend`, one walk with the same for the card that results, and the SHA-256 of the card that it changes (`from`). For `accept`, each with its card's SHA-256, the commit that was held, the commit its branch stood at (`tip`), the tree the merge gives the branch (`tree`), and which of the walk's events holds the work (`held`); where the work lands an epic, every walk that lands with it is named, with its own card and the same of everything else. For `apply`, the package's SHA-256 (`package`); for `undo`, the id of the `apply` it undoes and the files that were not as it left them (`changed`). Both are for one walk, and are judged by the root helper (Apply). |

What the owner agrees to with a walk:

| Key | Holds |
|---|---|
| `card` | The card's SHA-256 |
| `asked` | The SHA-256 of the epic's `request` and `done`, which the session is told and which say later what the owner wanted |
| `lands` | How its epic lands: `each` or `together` |
| `mode` | `auto` or `manual` |
| `verdict` | The verdict on the card that the owner was shown: `auto`, `manual` or `none` (Risk) |
| `preflight` | What the preflight had shown: `warned`, `clear` or `none` (Preflight) |
| `review` | The kind of review: `light`, `standard`, `precise` or `security` (Review), or `own` where there is a `skill` |
| `skill` | The repo's own skill for walks, by its name; left out where the config names none (Ways) |
| `tool` | The agent tool; `claude-code` is the only one |
| `models` | A model for each role: `driver`, `reviewer`, `worker`, `final`, by the name the tool takes |
| `way` | How finished work reaches its branch: `merge`, by the desk, or `branch`, handed to the owner on a branch of its own (Ways) |

**What a signature can hold an agent to.** The desk and the hands see to the card, the mode, how the work lands and by whom, the tool and the driver's model. The kind of review and the other three models are what the session is told. The desk asks for a report that names each review and its model (Review), and no program can see whether they were made. The page says so where they are chosen.

**Nothing is approved with a question open,** and an epic that lands together is approved whole: every walk of it that is still `posted` is in the statement.

A card's SHA-256 is taken over the card as JSON in UTF-8 with sorted keys, no spaces and no escapes, and that of what was asked over an object with `request` and `done` in the same form. The signature is made with the namespace `lid-homelab`, so that it cannot pass for a signature made for something else, nor the other way round.

The statement and its signature are stored in the epic's folder as `approvals/<id>.json` and `approvals/<id>.sig`, before the events that name them. One statement can cover several walks, so one password approves an epic.

## When an approval holds

An `approve` holds for a walk when all of these are true:

- its signature verifies against `approval.pub`;
- it names this epic and this walk, with the SHA-256 of the walk's card as it is now, that of what was asked, and how the epic lands;
- the walk's last `approved` or `amended` event names its id, comes after the last change of the walk's card, and says the same of everything else that was agreed to;
- every walk that it names has had an event with its id. The events of one approval are written as one, and a machine that goes down on the way must not start a part of what was signed as a whole.

An `amend` holds in the same way, and has to name in `from` the card that was there before. After it the statement that approved the walk no longer holds, since the card is another one.

A statement of format 1, from the first release, names only the card, the mode and the verdict. It holds for a walk whose card and `approved` event are of that release too, and for no other.

The runner asks at the moment it starts a walk, and again when it is about to merge the work, since an addendum may have come in between. Work whose approval does not hold any more is held for the owner. An `accept` holds in the same way, for the commit the walk's last `handed-in` event names, and for the one merge whose `tip` and `tree` it names. The runner asks at the moment it merges. The owner thus accepts what they were shown and not whatever the same work would do to a branch that has moved since. An acceptance also answers one hold and ends with it. It can be signed and the merge then fail, because the owner's own git is at work for one; when the owner returns or stops the walk after that, their no is the last word, and the same work handed in again is held again.

A walk approved again, after it failed or was stopped, gets a new statement. The earlier one no longer holds, since the last event does not name it.

## Failures

A wrong password is told apart from every other failure, because the owner can do something about it. Where `ssh-keygen` is missing, does not answer within 30 seconds or fails in another way, nothing is approved and the reason is given without the password in it. The same goes when a fresh signature does not verify against `approval.pub`: somebody has changed the key folder.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Form | A signature made with a key the password unlocks | A password hash the desk checks | With a hash, whoever writes the record's files approves. A signature also holds for a reader that does not trust the desk. |
| Tool | OpenSSH's `ssh-keygen` | A Python cryptography package; GnuPG | OpenSSH is on nearly every server and signs files since version 8.0. The other two are a dependency, and a keyring to look after. |
| One statement for | An epic's chosen walks together | Each walk | Unlocking the key is made slow on purpose, about a third of a second each time, and one act of the owner's is one entry to read later. |
| `skill` where there is none | Left out | Empty | Statements signed before a repo had one go on being right. |
| Keys with one value | There from the start | A new form of the statement when there is a second value | The form is checked in several places, and a statement is read years later. A value that is not known is refused either way. |
| What is signed of a choice | All of it, spelled out | Only what differs from the config's defaults | Defaults change, and a statement is read years later. |
| Password for tidying | No | Every act signed | Asking for it at every turn trains an owner to type it without reading. |

## Relies on

- Cards, revisions, addenda, events and the epic's folder (`record` § A post, § Revisions, § An addendum, § Events, § Storage; WORK-RECORD-001, WORK-RECORD-020, WORK-RECORD-040, WORK-RECORD-050, WORK-RECORD-060). Pinned by `test_holds_for_the_card_that_was_signed` in `tests/test_approval.py`.
- A repo's `skill` and `landing` (Config § The file; CONFIG-057). Pinned by `tests/test_ways.py`.
- Signing with `ssh-keygen -Y` and taking a password from `SSH_ASKPASS` (OpenSSH: https://man.openbsd.org/ssh-keygen, https://man.openbsd.org/ssh). Pinned by `tests/test_approval.py`, which runs the real program.

## References

- `docs/intent/work/work-design.md` § Terms
- `docs/high-level-design.md` § Nothing that decides is writable by the agent account
