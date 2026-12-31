---
parent: work
prefix: WORK-SKILLS
---

# Skills

## Context and Design Philosophy

Three texts tell an agent how to work with the package: `post`, for turning a request into an epic, `walk`, for carrying out a walk, and `change`, for writing what a walk has done on the machine. They are the only part of Work that relies on an agent doing as it is told. So whatever can be enforced is enforced elsewhere: a post is only a draft, a scope is checked when work is handed in, and nothing merges but through the desk. The skills hold what is left, which is judgement.

They are short on purpose, and what only some moments need is in a file beside them. A long session loses the end of a long text, and an agent that follows forty rules follows none of them well. A rule that the desk enforces is mentioned only where knowing it saves a wasted round.

## Where they are

`plugin/` in this repo is a Claude Code plugin named `lid-homelab`. The installer puts it beside LID in root's copy of the marketplace and turns it on for every account (Install). The owner's own sessions have it too, since an owner may well work a request out with their own agent and have it posted.

Such an owner may also hand out work in another way, in repos that this package does not know, with skills of their own for posting epics and carrying out walks. Claude Code picks a skill by its description. So those of `post` and `walk` say which repos and which folder they are for, and that they are for no other.

## `post`

Used when an owner asks for an epic to be posted. What it settles:

- **Only when asked.** An agent may offer. It posts when the owner says so, once for each epic. It revises a draft when the owner has sent it back or asks for it.
- **It stays with its draft.** After posting it waits for the owner's word on the page, revises, and stops when the epic is approved.
- **The request is the owner's words**, copied and not improved. The page shows it as theirs.
- **One checkable change to a walk**, small enough to be read at one sitting.
- **The scope names every file the change must touch**, its design documents included, and nothing for good measure. Work outside it is returned, so the agent reads the repo before it writes the card.
- **What is not settled is a question on the card**, with the answers to pick from and what follows from each, and not decided by the agent. The owner answers on the draft.
- **A check that fails today** is named for each thing that only the change can bring about. A check that passes before the walk has begun does not show that it was done.
- **What the preflight finds is the agent's to follow up,** before the owner reads the draft: it reads each file that a hint names and widens the scope where the walk has to change it, puts right a check that ended otherwise than its card says, and takes the way to `auto` that needs no word of the owner's, such as splitting off a risky part. It does so in one revision.
- **Pushing and landing are no questions.** The skill of a repo with its own way often ends in both. No walk does either, and an agent that reads such a skill and is not told so asks the owner about it.
- **A check needs nothing from outside the repo.** It is tried without a network and away from the machine's services.
- **A lab repo without a commit is not a lab yet.** The owner has to go through the interview first, in a terminal and as themselves. An agent that is not told so sends them to run it inside the session, where it cannot work.

## `walk`

Used by the session the hands start. It relies on LID's own skill for how a phase is done, and says what differs here.

**In `auto` mode** nobody attends, and LID stops for its user at every phase. The owner's approval of the walk as `auto` is what LID calls an authorization to consolidate those stops, for the change on the card and no other. In their place stand the reviews of the walk's kind (Review), which the card's command lists, so that the skill need not say which kind asks for what.

**A cheaper model builds.** The session writes the design and specs and has a fresh agent on the model `worker` write tests and code from them, which also shows whether the specs say enough. A few lines are not worth a handover.

**In `manual` mode** the owner attends in the session itself, and LID's stops stay as they are.

**The reviews have a file of their own,** `reviews.md`, beside the skill: what every reviewer is told, what each review looks for, what the session does with what they find, and how the report is written. A session reads it once, and hands each reviewer two parts of it word for word. A session that puts the task in its own words tells the reviewer what it believes, and then hears that back.

**A finding is mended for its kind.** Four kinds are: something does the wrong thing in a case that will come up; a test cannot fail; a sentence can be built in two ways; somebody can do what they have no right to. Of the findings that past walks mended, about two of three were of another kind: contrived cases, wording and bookkeeping. Those get a line in the report. A reviewer looks again only at what was mended after its finding, three rounds at most, and two where it plays an attacker, since hostile cases never run out.

**A fault is planted.** The last reviewer breaks the work twice in a copy and looks whether the tests notice.

**It asks** when the answer is the owner's to give: the card can be read in two ways that lead to different work, it would go against a design document, or it cannot be undone. Where the card says `narrow`, it takes the narrower of two readings instead and writes that down. **It proposes an addendum** when the change needs a file outside its scope or its checks are wrong, since an answer in words does not widen what the desk lets through. It asks one question, with the choices and what follows from each. It does not ask what it can find out.

**A repo with its own way** (Ways) has a file beside the skill too, `own-way.md`. It says which of the two skills counts for what, and what no skill of a repo changes: the folder, the branch, that nothing is pushed or landed, how the owner is asked, and the report. A session reads it only where its card shows such a way.

**It leaves a report** of one page in the repo, in the form that Review gives, and the desk returns work without it.

## `change`

Used by a walk's session when something has to happen on the machine. It says what the four files of a change are for and how the helper runs them (Apply), with an example that is sound. What it settles beyond that is what no program can check: that `check` would fail without `do`, that `undo` copes with a `do` that stopped half-way, that data is moved aside and not deleted, and that all of it is short enough to be read.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Length | Under 700 words each, beside its examples, and one file more for the reviews | Every case spelled out, with files to read at each stage | The desk enforces what must hold. What remains is judgement, which more words do not improve. |
| What is mended | What is of one of four kinds, whoever found it | What the reviewer marks as critical; all of it | In a sample of what past walks had mended, going by the reviewer's mark would have dropped one of five wrong results and most of the tests that could not fail, and kept a third that did not matter. |
| Who tells the reviewer what to do | The file, word for word | The session, from a rule | A reviewer who is given the session's account looks where the session has looked. |
| Which models review | Those the owner signed | The session's own | The owner pays for them. A record that is kept for years says what was used at the time. |

## Open Questions & Future Decisions

### Deferred
1. Whether the skills work is shown by use, not by a test: no test of this package asks a model. The release test puts them to use, and the walks an owner returns or that fail are the measure after it.

## Relies on

- LID's skill `linked-intent-dev`, at the version the installer names, and what it says of consolidated stops (https://github.com/jszmajda/lid).
- The commands a session has (`runner` § While it runs), what a post holds (`record` § A post; WORK-RECORD-001).
- The reviews of each kind and the form of the report (`review` § What each kind asks for, § The report; WORK-REVIEW-010, WORK-REVIEW-012). Pinned by `tests/test_report.py`.

## References

- `docs/high-level-design.md` § The unit of work is a walk, § Tenets
