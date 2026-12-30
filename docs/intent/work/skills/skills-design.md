---
parent: work
prefix: WORK-SKILLS
---

# Skills

## Context and Design Philosophy

Three texts tell an agent how to work with the package: `post`, for turning a request into an epic, `walk`, for carrying out a walk, and `change`, for writing what a walk has done on the machine. They are the only part of Work that relies on an agent doing as it is told. So whatever can be enforced is enforced elsewhere: a post is only a draft, a scope is checked when work is handed in, and nothing merges but through the desk. The skills hold what is left, which is judgement.

They are short on purpose. A long session loses the end of a long text, and an agent that follows forty rules follows none of them well. A rule that the desk enforces is mentioned only where knowing it saves a wasted round.

## Where they are

`plugin/` in this repo is a Claude Code plugin named `lid-homelab`. The installer puts it beside LID in root's copy of the marketplace and turns it on for every account (Install). The owner's own sessions have it too, since an owner may well work a request out with their own agent and have it posted.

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
- **A check needs nothing from outside the repo.** It is tried without a network and away from the machine's services.
- **A lab repo without a commit is not a lab yet.** The owner has to go through the interview first, in a terminal and as themselves. An agent that is not told so sends them to run it inside the session, where it cannot work.

## `walk`

Used by the session the hands start. It relies on LID's own skill for how a phase is done, and says what differs here.

**In `auto` mode** nobody attends, and LID stops for its user at every phase. The owner's approval of the walk as `auto` is what LID calls an authorization to consolidate those stops, for the change on the card and no other. In their place:

- The design and specs are reviewed before tests are written, and the whole change before it is handed in. The reviewer is a fresh agent that is given the card, the files and the diff, and not the walk's own account of them. When the verdict on the card is `auto`, the first of the two is left out: low risk costs fewer tokens.
- The session weighs each finding. It mends what would make the change wrong, unsafe or other than what the card says, and leaves the rest with a reason. A third round that still finds such a thing ends the walk with `fail`.

**In `manual` mode** the owner attends in the session itself, and LID's stops stay as they are.

**It asks** when the answer is the owner's to give: the card can be read in two ways that lead to different work, it would go against a design document, or it cannot be undone. Where the card says `narrow`, it takes the narrower of two readings instead and writes that down. **It proposes an addendum** when the change needs a file outside its scope or its checks are wrong, since an answer in words does not widen what the desk lets through. It asks one question, with the choices and what follows from each. It does not ask what it can find out.

**It leaves no report file.** The message of its last commit says what was changed, how it was checked and with what result, and what was left. It is kept with the work for as long as the repo is.

## `change`

Used by a walk's session when something has to happen on the machine. It says what the four files of a change are for and how the helper runs them (Apply), with an example that is sound. What it settles beyond that is what no program can check: that `check` would fail without `do`, that `undo` copes with a `do` that stopped half-way, that data is moved aside and not deleted, and that all of it is short enough to be read.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Length | Under 700 words each, beside its examples | Every case spelled out, with files to read at each stage | The desk enforces what must hold. What remains is judgement, which more words do not improve. |
| Reviews | Two, of the design and of the whole | One at each of LID's six stops | Most of what a review finds shows up in the design or in the finished diff. Each review costs the owner's tokens. |
| Which models review | Those the owner signed | The session's own | The owner pays for them. A record that is kept for years says what was used at the time. |
| The walk's report | The last commit's message | A folder of files for each walk | Files would have to be in every card's scope, and pile up in the owner's repo. |

## Open Questions & Future Decisions

### Deferred
1. Whether the skills work is shown by use, not by a test: no test of this package asks a model. The release test puts them to use, and the walks an owner returns or that fail are the measure after it.

## Relies on

- LID's skill `linked-intent-dev`, at the version the installer names, and what it says of consolidated stops (https://github.com/jszmajda/lid).
- The commands a session has (`runner` § While it runs), what a post holds (`record` § A post; WORK-RECORD-001).

## References

- `docs/high-level-design.md` § The unit of work is a walk, § Tenets
