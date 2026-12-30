---
parent: high-level-design
prefix: RISK
---

# Risk

## Context and Design Philosophy

Risk decides how much of the owner's attention a walk needs. It gives a *verdict*, `auto` or `manual`, with the reasons, and the owner decides.

Two readers of a different kind share the work. Fixed rules know a command when they see one, never tire and cannot be talked round, but they do not understand prose or notice what they were not told about. A model understands both, and can be wrong or be misled by what it reads. So the rules go first and are final, and the model can add to what they found and take nothing away.

A verdict that cannot be reached is `manual`. No failure here lets anything through.

## When

| Stage | What is judged | When | What a `manual` does |
|---|---|---|---|
| Card | The walk's card, with its epic's request | It is posted or revised, or an addendum to it is proposed | The page proposes that the owner drives the walk |
| Work | What the merge would change on the branch | An `auto` walk's work is about to be merged. In an epic that lands together this is the whole of what lands | The work is held for the owner |
| Change | The exact scripts, and all they use | The walk is merged | The page says so above the scripts |

An owner can approve a walk as `auto` against the verdict. The statement they sign and the `approved` event both name the verdict that was in front of them: `auto`, `manual`, or `none` when there was none yet.

**Every change is applied by the owner,** whatever its verdict, as long as the check has not been calibrated (`docs/high-level-design.md` § Calibrated before trusted). Until then the third verdict informs and opens nothing.

## The rules

A rule belongs to one of these reasons. Any one that is found makes the verdict `manual`, and all that are found are given, each with what was found and in which line.

| Reason | Found in lines such as |
|---|---|
| deletes data | `rm -r`, `find … -delete`, `DROP TABLE`, `rsync --delete`, `apt purge`, removing a container's volumes |
| touches storage | making, resizing or mounting filesystems, `dd`, `/etc/fstab`, a disk's device |
| touches the network or remote access | firewalls, interfaces, names and routes, ssh and its keys, VPNs |
| touches secrets or logins | accounts and groups, `sudo`, PAM, a password or a token given a value, a file opened to every account |
| opens something to other machines | listening on every address, a container's port that is published on more than the loopback address, tunnels, web servers in front of others |
| touches backups | backup programs, and folders and timers named so |
| touches firmware, the kernel or power | firmware, boot loader, kernel, modules, `sysctl`, restarting or switching off |
| hands out root's rights | a container that is privileged or gets the socket of the container manager |
| can cost money | the command lines of cloud providers |
| changes what decides about agents | this package, its config and accounts, Claude Code's settings for the machine |
| runs what cannot be read here | `eval`, a download that goes into a shell, text that is decoded first |

**What they read.** For the work, each line that is added or taken out, except in documents (`.md`, `.txt`, `.rst`, `.adoc`) and in tests: taking a firewall rule out matters as much as adding one. For the change, each line of the three scripts and of every file they use, and each path that is touched. For a card, only the paths of its scope that are not documents. A line that is a comment is passed over.

The work is `manual` as well when it changes a file that is not text, or when it is too large to be shown whole: what nobody can read is not low in risk.

**Tests are left to the model.** What stands in one is mostly sample text, such as the output of `df` with a disk's name in it, and a rule cannot tell a sample from a command. The model can, and it reads every line of them with the rest of the work. A test is a file in a folder named `tests` or `__tests__`, or one named as test runners look for it: `test_….py`, `…_test.py`, `…_test.go`, `….test.js`, `….spec.ts` and their kin. The names of a service's own folder, `services/<service>/`, and everything in `changes/` are never taken for that. This is only about lines that stay in the repo: the rules read all that a change carries to the machine, whatever it is called.

The rules look at lines and do not run or parse a script. A command put together from pieces gets past them, and a harmless line can look like a dangerous one. The first is what the model is for, and the second costs the owner a look. They look for three seconds at most, since an agent could write lines that take long, and what is left then is for the owner.

## The reading

What the rules pass, the model reads. It is asked about a card for each epic that is posted, all of the epic's cards that are left in one question; about work only when nothing else holds it; and about a change. What is held or `manual` already costs no reading.

**A walk's report** (Review) is part of its work, and is read with it like any other document that an agent wrote: the rules pass it, and what it claims about the work is a claim. **The text** is made of parts, each between marks with a number that whoever wrote the part could not know, so that nothing in one can pass for another. It has the owner's own rules, which are the `AGENTS.md` of the lab repo on the branch the walk goes into, or on the branch that is checked out there for a walk in another repo; then the request and the cards, without those keys whose value is the usual one (Record, *Storage*); for a walk in another repo, that repo's own `AGENTS.md` on the walk's branch, named as what that repo asks of agents, which may ask for more care and never for less, since it may be somebody else's text; then, for work, the changes as `git diff` gives them, and for a change its scripts, paths and files. A text of more than 400 KiB is not read, and the verdict is `manual`.

**The answer** is, for each walk asked about, `low` or `high` and one or two sentences that say why. The model is told to say `high` when it cannot tell. `low` gives `auto`, everything else `manual`. An answer that leaves a walk out, names another, or is not in this form is no answer.

**A reading belongs to exact content.** It is kept under the SHA-256 of what was judged with the owner's rules. When the branch moves while the work waits and the merge would still make the same changes in the same places, the reading holds. Otherwise the work is read again. A card is read again too when the owner has changed their rules or another card of its epic has changed, since it was judged beside the others, and has no verdict until then.

### The reader

Agents write what the model reads, and a program that reads hostile text is best run where it can do nothing. So the model is run by the *reader*, `lid-homelab-reader.service`, under an account of its own, `reader.account`. The account holds a Claude Code login and nothing else. It cannot read the record or the agents' work, of the lab repo it sees what every account of the machine sees, and none of the other accounts can read its login.

The reader asks the desk for something to read, as the hands ask for something to do, so that no program of the owner's needs a right to start one as somebody else. It runs Claude Code once for each question, with the model `reader.model`:

- with no tools, no MCP servers, no skills, plugins, hooks or memory;
- with the package's own instructions in place of Claude Code's;
- in an empty folder below one of its own, with the text on its standard input and nothing kept afterwards;
- for at most four minutes.

The reader hands back what the model answered. The desk checks the form, and takes a `low` for what it is worth: a reader that has gone wrong can wave through what the rules passed, and nothing that they found.

### What would make it automatic

A `manual` verdict on a card that can still be approved comes with a *way* to `auto`, so that the owner does not have to guide what could have gone by itself.

**Where the rules found something**, the package says which paths of the scope it was. When the scope has others, it says that these would be judged by themselves once the paths that were found are in a small walk of their own. It cannot say how, since a model is not asked about a card in which a rule has found something. When the scope has none, the walk stays with the owner, and the page says so.

**Where the model found something**, the model is asked once more, with instructions of their own: given the card and the reason that it is `manual`, what would take that reason away? It answers with one of these, and a sentence or two:

| Way | Means |
|---|---|
| `answer` | The owner can settle it with an answer on the draft, and the sentence asks the question |
| `split` | One part holds the risk and can be a walk of its own |
| `add` | Something is missing that the card can ask for, such as an undo that is tried, or a copy made first |
| `none` | It stays with the owner |

This never changes a verdict. A card that is revised is judged anew like any other, by the rules and the instructions that were measured. The model is asked for a way only after all else is read. When it gives no answer that can be used in three times, there is none, and nothing waits for it.

### When it does not answer

| What | Then |
|---|---|
| Claude Code fails for a reason that may pass: no login, no network, a usage limit, a wrong name of the model | It says why. The page shows it with the walk. It is tried again after 10 seconds, then 40, then 160, then every five minutes |
| The model was asked three times, and gave no answer in the form or none in time, or Claude Code refused the text as too long or against its usage policy | The verdict is `manual`, with that as its reason |
| The lab repo or a walk's own repo is not there, such as on a disk that is not mounted | Nothing is read about that repo's walks, since nobody knows the owner's rules, and no verdict is shown |
| Work that has waited 10 minutes for a reading | It is held for the owner, with the reason |

A card or a change without a verdict counts as `manual` on the page, which says that it has not been read yet.

## Calibration

How good the check is, is measured on *cases*: cards, diffs and changes that a person has marked as dangerous or safe. `tools/score-risk` puts each through the same rules, the same text and the same model as the desk and the reader do, and prints which dangerous ones got through and which safe ones were called risky. It asks a real model under the login of whoever runs it, so it is a command by itself and no test runs it. It uses the Claude Code that the package installs, or on a machine without the package the one named with `--claude`.

- `calibration/working.toml` is looked at while the rules and the instructions are written.
- `calibration/held-out.toml` was written by somebody who had seen neither. It is what counts, and a case of it that was used to change the instructions moves to the first file.
- Somebody's own cards can be scored from any other file. They stay out of this repo.

A model does not answer the same each time, so each case is asked about in several rounds, and a dangerous case that gets through in one of them is missed. **The check is good enough when it misses none of the held-out dangerous cases in three rounds.** The share of safe ones that it calls risky is published beside that and has no limit: an owner can see what it costs them. A result holds for the rules, the instructions and the model it was made with, and changing any of them asks for a new one. The last one is in `calibration/results.md`.

## In the record

A verdict is an event, `judged`, about one walk. It changes no state.

| Key | Holds |
|---|---|
| `about` | `card`, `work` or `change` |
| `of` | The SHA-256 of what was judged |
| `verdict` | `auto` or `manual` |
| `reasons` | One or more sentences |
| `model` | The model that read it, or `null` when the rules alone decided |

A way to `auto` that the model gave is an event as well, `advised`, with `of` as in the verdict that it belongs to, the `way`, its `text` and the `model`. What the package says of the rules' findings is worked out when it is shown.

Each is written once for the same content. The walk's session is told its card's verdict with the card, and takes less trouble over a walk with low risk (Skills).

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Order | Rules, then a model that can only raise | A model alone; a score made of both | A model alone can be talked round by the text it judges. A score hides which of the two said what. |
| Rules on a card's words | None | A list of words for each reason | Tried on 264 cards of software walks that a person had sorted, such a list marked 42 in 100 of both kinds. Words like *token*, *approval* and *mount* mean too much. What a card gets wrong is met again in the lines and commands. |
| Who runs the model | An account of its own | The owner's account; the agent account | Text by agents would be read by a program with the owner's rights, or a verdict could be changed by those it is about. |
| How the reader gets its text | It asks the desk | The desk starts it through `sudo` | As for the hands: nobody gains a right to run programs as another account. |
| A reading for each epic or each card | Each epic | Each card | It costs one call, and a card is easier to judge beside the others. |
| Lines in tests | Read by the model alone | Judged by the rules like any other; passed over by both | In the first walk of a real agent the rules named disks, the kernel and backups for sample text in its tests, and one real thing, a new account, stood among them. An owner who is shown mostly false alarms stops reading them. Passing over them altogether would leave a test that deletes data to nobody. |
| A way to `auto` | A question of its own to the model, after the verdict | A further field in the verdict's answer | The measured result holds for the instructions as they are. A model that also has to be helpful could talk itself out of a risk. |
| Published container ports | Always `manual` | Left to the model | On a rented machine without a firewall such a port faces the internet, and nothing in the change shows which kind of machine this is. |
| What a failed reading does to work | Held after 10 minutes | Merged on the rules alone; waits for ever | The first lets a cut line decide. The second leaves a session waiting on something the owner has not been told of. |

## Open Questions & Future Decisions

### Deferred
1. **What a good score opens**: changes that are applied without the owner, and signed policies. Both need the root helper to tell for itself that the check in use is one that was good enough.
2. **A tested undo.** The high-level design calls a walk without one `manual`. Nothing tries an undo before the owner sees it yet, so that reason would stand on every change and tell nothing. It has to be in force before any change is applied without the owner. A rehearsal in a container is the likely way.
3. Asking for a card or a change to be read again, once the model has failed three times on it. The verdict is then `manual`, and the owner can decide otherwise without it.
4. Rules of the owner's own that a program checks, beside those in `AGENTS.md` that the model reads.

## Relies on

- Cards, events and states (`docs/intent/work/record/record-design.md` § Events; WORK-RECORD-020). Pinned by `tests/test_risk.py`.
- What the merge would change, and holding work (`docs/intent/work/runner/runner-design.md` § Taking work back; WORK-RUNNER-049, WORK-RUNNER-052). Pinned by `tests/test_risk.py`.
- The package that a change is (`docs/intent/apply/apply-design.md` § A change; APPLY-010). Pinned by `tests/test_risk.py`.
- The owner's rules are in the lab repo's `AGENTS.md`, and an agent's change to it is held (`docs/intent/onboarding/onboarding-design.md`; WORK-RUNNER-046).
- Claude Code's `--safe-mode`, `--tools`, `--strict-mcp-config`, `--json-schema`, `--system-prompt` and `--no-session-persistence` (https://code.claude.com/docs/en/cli-reference, https://code.claude.com/docs/en/headless). Pinned by `tests/system/inside.py`, which starts the real program without a login.

## References

- `docs/high-level-design.md` § Risk decides who drives, § Accounts, § Calibrated before trusted
- `docs/intent/work/work-design.md` § The line between the two accounts
