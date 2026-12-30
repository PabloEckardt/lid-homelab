# Risk specs

Design: `risk-design.md`. Code: `lid_homelab/rules.py`, `lid_homelab/risk.py`, `lid_homelab/reader.py`, `tools/score-risk`. Tests: `tests/test_rules.py`, `tests/test_risk.py`, `tests/test_reader.py`, `tests/test_score.py`.

## Verdicts

- [x] **RISK-001**: When an epic is posted, the desk shall give each of its walks a verdict on the walk's card: `manual` with the rules' reasons where a rule finds something, and otherwise what the reading gives.
- [x] **RISK-002**: When the work of a walk in `auto` mode is about to be merged and neither the owner has accepted that merge nor another reason holds or returns the work, the desk shall merge it only once it has an `auto` verdict on what the merge changes, and shall hold it with the verdict's reasons when that is `manual`.
- [x] **RISK-003**: When work is held for whatever reason, the reasons shall include what the rules find in it.
- [x] **RISK-004**: When a walk is merged and ships a change, the desk shall give a verdict on the change's package.
- [x] **RISK-005**: The desk shall ask for no reading of what a rule has found something in, or of work that is held for another reason.
- [x] **RISK-006**: A verdict of `auto` shall need a reading of `low` for that walk; the desk shall give it for no other reason.
- [x] **RISK-007**: A verdict on a change shall not cause a change to be applied.
- [x] **RISK-008**: When a walk has a verdict on content and the same content is judged again, the desk shall use that verdict and write no second event; when the owner's rules or the content differ, it shall judge anew.
- [x] **RISK-009**: Each verdict shall be an event `judged` with the keys of the design's table, and shall change neither the walk's state nor what its session is told or waits for.

## Rules

- [x] **RISK-030**: When an epic is revised or an addendum is proposed, the desk shall give a verdict anew on each card that can be approved and on the one that the addendum would make, and shall show none that was given beside other cards than the epic has now.
- [x] **RISK-031**: When work is about to land an epic together, the desk shall judge the whole of what lands, and the text of the reading shall hold the cards of all walks that land.
- [x] **RISK-032**: For a walk in another repo than the lab's, the text of a reading shall hold the lab repo's `AGENTS.md` as it is checked out as the owner's rules, and that repo's `AGENTS.md` on the walk's branch as a part of its own that is said to ask for more care and never for less; if either repo is not there, then the desk shall show no verdict on that walk.
- [x] **RISK-033**: If the rules for one card cannot be read, then that card shall have no verdict, and the desk shall judge the other cards all the same.
- [x] **RISK-034**: Where an epic lands together, the text of a reading of its cards shall say so, and when the way in which an epic lands changes, the desk shall judge its cards anew.
- [x] **RISK-035**: Where the rules made a card `manual`, the page and the command `draft` shall name the paths of its scope that a rule found, and say that the others would be judged by themselves without these, or, where there are no others, that the walk stays with the owner.
- [x] **RISK-036**: While the verdict on a card that can be approved is `manual` by the model's reason, the desk shall have the model asked once, with the text of the card's reading, the reason and instructions of their own, for a way that the design's table names, and shall add an `advised` event with the answer.
- [x] **RISK-037**: If the model gave no usable answer for a way in three times, then the desk shall not ask for that way again until it is started anew, and nothing shall wait for it.
- [x] **RISK-038**: An `advised` event shall change no verdict, and the page shall show a way only with the verdict that it was given for.
- [x] **RISK-010**: The rules shall find each reason of the design's table in a line that does what the table names for it, and shall give the reason, what was found and where.
- [x] **RISK-011**: The rules shall find nothing in the scripts, unit file and container file of a plain service that listens on the loopback address.
- [x] **RISK-012**: The rules shall judge added and removed lines of work, except in documents and tests, and not the lines around them.
- [x] **RISK-013**: The rules shall judge every line of a change's scripts and of the files these use, and every path it touches.
- [x] **RISK-014**: The rules shall pass over a line that is a comment.
- [x] **RISK-015**: If work changes a file that is not text or is too large to be shown whole, or a text to be read is larger than 400 KiB, then the verdict shall be `manual` with that reason.
- [x] **RISK-016**: The rules shall judge a card by its scope and not by its words.

- [x] **RISK-018**: The rules shall take a file of the work for a test when a folder it is in is named `tests` or `__tests__`, or its own name is one of those that the design lists; they shall not take the folder `services/<service>` for one because of the service's name, nor anything in `changes/`, and shall judge the files that a change uses whatever they are called.
- [x] **RISK-017**: If the rules have looked at one piece of work or one change for three seconds, then they shall stop, and the verdict shall be `manual` with that reason.

## Readings

- [x] **RISK-020**: The text of a reading about a walk of the lab repo shall hold that repo's `AGENTS.md` on the walk's branch, and any text the epic's request, the cards asked about, and for work and a change all that is judged.
- [x] **RISK-021**: The desk shall ask about all cards of an epic that go into one branch of one repo and that the rules pass in one reading.
- [x] **RISK-022**: If an answer lacks a walk that was asked about, names another or one twice, has a risk other than `low` or `high`, or a reason that is not text as in a post or is longer than 1,000 characters, then the desk shall take nothing from it.
- [x] **RISK-023**: When the model has been asked three times for one reading and gave no answer in the form or none in time, or Claude Code refused the text itself, the verdict shall be `manual` with that and the last failure as its reason.
- [x] **RISK-024**: When the model could not be asked for a reading, or Claude Code failed at no cost and for no reason that lies in the text, the desk shall offer it again after 10 seconds, then 40, then 160, then every 300, and shall show the last reason with each walk it is about.
- [x] **RISK-025**: If work has waited 10 minutes for a reading, then the desk shall hold it with the reason; a branch that moves meanwhile shall not start the time anew.
- [x] **RISK-026**: If an answer comes for a reading that the desk no longer wants, then the desk shall take nothing from it.
- [x] **RISK-027**: The desk shall offer readings of work before those of changes, these before those of cards, and these before questions for a way to `auto`.
- [x] **RISK-028**: When the desk is started again, it shall offer the readings that the record shows to be missing.

- [x] **RISK-029**: The page shall show, and an approval shall name, only the verdict that a card has under the owner's present rules, and none while it is still to be read; the same holds for what the page shows of a change. A session shall be told the verdict that the owner was shown. While the lab repo is not there, nothing shall be read and no verdict shown.

## Calibration

- [x] **RISK-050**: `tools/score-risk` shall judge each case with the rules, the text and the way of asking that the desk and the reader use, and shall count a case as called risky when a rule or the model does so.
- [x] **RISK-051**: If a dangerous case is called low in any round, then `tools/score-risk` shall name it as missed; if a case got no answer in a round, then it shall name it with the reason and count it neither as missed nor as passed; in both cases it shall end with status 1.
- [x] **RISK-052**: Where `--dry` is given, `tools/score-risk` shall ask no model.
- [x] **RISK-054**: `tools/score-risk` shall ask through the program given with `--claude`, by default the reader's; if there is no such program, then it shall say so and end before it asks anything.
- [x] **RISK-053**: Every case in `calibration/` shall have all the keys of its kind and an id of its own, and no test shall ask a model about it.

## The reader

- [x] **RISK-040**: The reader shall run Claude Code for each reading with the model of the config, the options that the design names, the package's own instructions, an empty folder as its place and the text on standard input.
- [x] **RISK-044**: The package's instructions to the model shall say when an undo runs, what `put-back` restores, and that everything else that `do` brings about has to be taken back by the undo itself.
- [x] **RISK-041**: If Claude Code cannot be started, ends with a failure, gives no structured answer or takes longer than four minutes, then the reader shall tell the desk the reason and whether the model was asked, and shall end what it started; when something of that is out of its reach, the reader shall end itself, so that systemd ends all of it.
- [x] **RISK-042**: The desk shall answer requests for readings, and take their results, from the reader's account alone, and shall take nothing else from it.
- [x] **RISK-043**: While the desk cannot be reached, or refuses, the reader shall keep trying, not more often than every two seconds, and shall not end.
