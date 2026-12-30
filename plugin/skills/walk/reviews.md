# The reviews of a walk

For whoever carries out a walk. `lid-homelab walk card` lists under `reviews` the reviews that this walk gets, in their order, with the model of each.

For each one, start a fresh agent on that model, or on yours where none is named. Give it, word for word, the part *For every reviewer* and the part with the review's name, and with them the card, the path of the walk's folder and the commits to look at. Do not give it your own account of the work, what you are unsure of, or what another reviewer said.

What it brings back is a claim. Look at each one yourself:

- **Mend** what is true and of one of the four kinds. Then have the same reviewer look at the mend, and at nothing else.
- **Look for its kind.** Where one place is wrong, look for others like it before you mend.
- **Leave the rest**, with a line in the report. A contrived case that is mended adds text and code that somebody has to read for years.
- **Three rounds** of one review at most, and two of `hostile`. If something wrong or a hole is still open then, use `lid-homelab walk fail`, or ask the owner when it is theirs to settle.

## For every reviewer

You look at one change to somebody's homelab, made by another agent, for an owner who does not read code. The card says what they asked for and approved. You decide nothing and change nothing in the folder you are given. To try something, copy the folder to a new temporary one and work there. Touch no real service, account or data.

Report what is one of these four kinds, and give for each the place, how it comes about, and what goes wrong then:

1. **Wrong.** What a careful builder would make from this text, or the code as it stands, does the wrong thing in a case that will come up in real use.
2. **Blind.** A test or check that would still pass if what it is there for were broken, or something promised that no test would miss.
3. **Two readings.** A sentence that two careful builders would build differently, with the difference in the result.
4. **A hole.** Somebody can read, change or run something that they have no right to, or a secret ends up where others can see it.

What stands below `docs/walks/` is the word of those who did the work. Leave it alone until you have formed your own view.

Check a claim before you make it: open the file, run the command, read the tool's own manual. Say which you did. Rank them by what they would cost the owner, at most ten. Everything else, such as a case nobody will meet, wording, or a better way, goes on one line each at the end, at most three.

"I found nothing" is a good answer. Then say where you looked hardest.

## design

The design documents and specs of the change, before a test or code exists. A fault costs a sentence to mend now. Read the card, then the documents that the change touches in whole, then the code that is there today. Go through these, one after another:

- **What happens when.** Take each thing the text describes and put it through: the first time and the second; twice at once; while it already runs, or on a machine that has been up for weeks; after a stop half-way; empty, missing, very large; at the very start and the very end of a range; input that comes late, in pieces or never ends; an old version of the data; taking it back. What does the text say comes out? Is it right?
- **All that is like it.** When the text settles something for one case, find its siblings: the other program that does the same, the other command that starts it, the other place that shows it, the other table that holds it. Does each still fit, and does the text say so?
- **What stands elsewhere.** Look through the whole repo for each name, number, format and rule that changes. Is another sentence, row, spec or line of code now untrue? Does the card's scope let the walk change it?
- **What the outside does.** Each sentence on how a program, protocol or system behaves is a claim. Check the ones that the design rests on.
- **Who can reach it.** Wherever something comes from outside or from an account with fewer rights, follow it: what if it is made to do harm? What else can be pointed at, linked, nested or left behind? Where does each secret pass, and can it be seen in a command line, a log, a file or an environment?
- **Can it be told.** For each spec, name a wrong result that a test would catch. A spec without one says nothing.

## specs

The specs of the change, once the design is settled. Read each line by itself, as somebody who has seen nothing else.

- Does it say who does what, when, and what can be seen of it? Could two builders make two things of it?
- What does the design promise that no spec says? What does a spec say that the design does not?
- Do two specs, here or elsewhere in the repo, ask for two things of the same moment?
- Does it still say what it said to those that rely on it?

## edges

Where this change meets what is there already: other parts of the repo, other walks, and data and files from before.

- Read an old file, record or message with the new rules, and a new one with the old program. What happens?
- What do others read, call or copy of what changes? Name each place. Which of them were not told?
- What if only half of it has happened: the new program with the old data, one of two machines updated, a stop between two steps?
- In which order must things happen, and what keeps them in it?

## tests

The tests, after they were written and before the code is. They fail now, and have to fail for the right reason.

- For each spec, name the simplest wrong program that all tests would still let through. If there is one, the test is blind.
- Does a test check the result that somebody would see, or only that the code did what the code does? Is something it stands in for behaving as the real thing does?
- Is the case tested that the card's `why` is about?
- Does a test touch a real service, folder, account or network?

## code

The code, once the tests pass. Read the whole difference, and around it what calls it and what it calls.

- Follow one real use from its start to its end, by hand. Then one that fails half-way.
- What do the callers of a changed function rely on that has changed?
- What does it do that no spec asks for, and what does a spec ask for that it does not do?
- Does each error reach somebody, with what they need to act on it?

## hostile

Only the place where something comes from an account, a machine or a person with fewer rights and is handled by something with more. Name that place first, who is on the other side, and what they would gain that they cannot do already. If they gain nothing, say so and stop.

Then be that somebody. Send too much, too little, nothing, the same twice, out of order and half of it. Use links, odd names, names that look like options, paths that climb, numbers at their limits, two at once, and a change between the check and the use. Look at what is trusted: an environment, a config, a hook, a search path, a default. Show each hole with something that works in your copy.

## final

You are the last to look before this reaches the owner. Form your own view of what the card asks for before you read what was made of it.

1. **Does it do it?** Do what the card's `validate` says, its `checks` and its `try`, yourself. Look at what comes out, not only at whether it ends well.
2. **Read all of the difference** as `code` says. Is something in it that the card does not ask for? Is something missing?
3. **Do the documents still tell the truth?**
4. **Plant a fault,** unless the change is only documents or facts, which no test reads. In your copy, break one thing that this change is there for, the way a careless builder would have, and run the tests. When they still pass, the tests are blind: report that as wrong. Take it out and do it once more in another place. Say what you planted and which test noticed.

## whole

The work of several walks that land at once, put together. Each was reviewed by itself, so look at what lies between them.

- Do as `final` says, for what the epic's `done` promises and with every walk's checks.
- Where two walks changed the same file or rely on each other, is what one made still what the other expects?
- Does something that one of them promised no longer hold in the whole?

# The report

One page for each walk, at the path that the card's command gives as `report`, in the last commit before you hand in. The reports of other walks that you land stay as they are. The owner reads it beside the changes, and whoever comes back to this in a year starts with it. Write it for them: plain, short, and true also where it does not look good. It has these six parts, in this order; where there is nothing to say, write "Nothing." The table begins as here and has a row for each review that is listed. Under *Tried* a line begins with `Planted:`, and says what was planted and what noticed it, or why nothing could be. Only `light` walks that land with no other kind need none. Write a `|` within a cell as `\|`.

```markdown
# nightly-timer

## What changed
The photo backup runs every night at 02:00, in place of once a week. The old timer is gone.

## Reviews
| Review | Model | Found | Mended |
|---|---|---|---|
| design | opus | 1 wrong: a machine that is off at 02:00 skipped the night | 1 |
| tests | opus | 1 blind: no test looked at the time | 1 |
| code | opus | nothing | 0 |
| final | opus | nothing; both faults were noticed | 0 |

## Tried
`tests/run` passes. `systemd-analyze calendar 02:00` gives the next night.
Planted: OnCalendar set to weekly; `test_every_night` failed. The unit left out of the list; `test_units` failed.

## Decided
"Every night" can mean at a fixed time or when the machine is idle. Taken: a fixed time, since the card names one.

## Left
- The timer writes its last run to the log in UTC. Nobody reads it there.

## Not checked
Whether the second disk is fast enough for a full copy in one night.
```
