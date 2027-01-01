# Page specs

Design: `page-design.md`. Code: `lid_homelab/page.py` (the server), `lid_homelab/page_files/` (what the browser loads). Tests: `tests/test_page.py`, `tests/page.test.mjs`.

## Who is answered

- [x] **WORK-PAGE-001**: The desk shall answer requests for the page only when the account that connected to its socket is the owner's, and shall open no network port.
- [x] **WORK-PAGE-055**: Where SELinux is on, the desk shall give the page's socket the type `user_tmp_t` at each start and leave the rest of its label as it is; if it cannot read or set the label, then it shall say so in its log and serve the page.
- [x] **WORK-PAGE-002**: If a request's `Host` is not `localhost` or `127.0.0.1` with the port of `page.port`, then the desk shall refuse it.
- [x] **WORK-PAGE-003**: If a request that changes something lacks an `Origin` equal to `http://` and its `Host`, or its content type is not JSON, then the desk shall refuse it and change nothing.
- [x] **WORK-PAGE-004**: Every answer shall forbid the browser to load anything from elsewhere, to run a script that is not the page's own file, to show the page inside another and to keep a copy.
- [x] **WORK-PAGE-005**: If a request asks for a path that is not one of the page's own, then the desk shall answer that it does not exist, whatever the path names on the machine.
- [x] **WORK-PAGE-006**: If a request's body is larger than 1 MiB, does not arrive in 30 seconds or does not have exactly the keys of its action, then the desk shall refuse it and go on serving.

## What is given to the page

- [x] **WORK-PAGE-010**: When the page asks for the record with the mark of the record it has, the desk shall answer once something has changed, or after 25 seconds that nothing has.
- [x] **WORK-PAGE-011**: When the page asks for the changes of a walk that has handed in work, the desk shall give what merging it would change on its branch as the branch is now, or what the merge did change once it is made, and for a walk whose work was gathered and that did not land its epic what that work changed there, with the names of all files, without running any program that the repo or git's settings name.
- [x] **WORK-PAGE-012**: Where changes hold a character that cannot be seen, a carriage return within a line or a space other than the plain one, the desk shall give its number in its place; for more than 40 blanks in a row, and for more than four marks on one letter, it shall give how many there are.
- [x] **WORK-PAGE-013**: If changes are larger than 1 MiB, then the desk shall cut them at the end of a line, say so, and give a command that shows all of them.

## What the owner does

- [x] **WORK-PAGE-020**: When the owner acts on the page, the desk shall carry out the action of the design's table as an event by `owner`, and wake whatever waits for it.
- [x] **WORK-PAGE-021**: If a walk has had another event since the owner's page showed it, then the desk shall refuse an answer, a return and the declining of an addendum, and change nothing; it shall refuse no stop for that.
- [x] **WORK-PAGE-022**: If the password is wrong, then the page shall say so, apart from every other failure.
- [x] **WORK-PAGE-023**: The page shall empty a password's field after every try, and the desk shall write no password to its log.
- [x] **WORK-PAGE-024**: While any part of the card of a walk that is chosen for approval, of the epic's request and done line, or of what the page shows as changed in either has not been on the screen, the button to approve shall not work and shall say what is unread.
- [x] **WORK-PAGE-025**: While the changes of held work have not been shown, or were cut and the owner has not said that they looked at the rest, the page's button to accept shall not work and shall say why.
- [x] **WORK-PAGE-040**: Beside each walk that can be approved, the page shall show the verdict on its card with the reasons, or why there is none yet, and shall choose the verdict's mode beforehand, and `manual` while there is none.
- [x] **WORK-PAGE-041**: When a verdict arrives after the owner has chosen a mode for that walk the page shall leave the owner's choice as it is; while a password is being typed, a mode that nobody chose shall change to `manual` with the verdict and never to `auto`.
- [x] **WORK-PAGE-042**: The page shall show the verdict on a change that can be applied, with its reasons, above the change's scripts.
- [x] **WORK-PAGE-039**: When merging held work would change something else than the page first showed for that hold, the page shall say so, and its button to accept shall not work until the owner has said that they looked again.

- [x] **WORK-PAGE-060**: When the owner answers an open question, corrects a card, takes a walk out or changes how the epic lands, the page shall send a whole post made from the revision it shows, and the desk shall make it a revision by the owner.
- [x] **WORK-PAGE-061**: If the epic has been revised since the owner's page showed it, then the desk shall refuse the owner's revision, and the page shall keep what they typed.
- [x] **WORK-PAGE-062**: While a walk that is chosen for approval has an open question, the button to approve shall not work and shall say which walk has one.
- [x] **WORK-PAGE-063**: Beside each walk that can be approved, the page shall show the kind of review that is proposed with the path that decided it, and the models that the config proposes, let the owner change both, and say which of them the package sees to.
- [x] **WORK-PAGE-074**: When the epic is revised, or another addendum takes the place of the one that is shown, while the owner's password stands in the field to approve or to sign, the page shall empty the field and say so; if what the owner approves or sends back was made from another revision than the epic's last, then the desk shall refuse it.
- [x] **WORK-PAGE-077**: When the owner has chosen a mode, a kind of review or a model for a card or an addendum, the page shall not carry the choice over to another card or addendum of the same walk.
- [x] **WORK-PAGE-078**: While a walk can be approved, the epic's screen shall show with its card each warning of the preflight, how each check and the try ended and when that was, or that they have not been tried and why, and, folded, the hints; it shall mark a check that ended otherwise than its card says, and never the try; when a warning comes or goes while a password is typed for the approval, the page shall empty it as **WORK-PAGE-074** says.
- [x] **WORK-PAGE-079**: Where a card's verdict is `manual`, the page shall show what would make it `auto`, or that the walk stays with the owner.
- [x] **WORK-PAGE-080**: When the owner chooses to have the agent follow up a warning or a way to `auto`, the page shall put its words into the form that sends the draft back, behind what the owner has typed there, and shall send nothing by itself.
- [x] **WORK-PAGE-081**: The box of a walk that can be approved shall say in the draft's picture how many warnings the preflight has for it.
- [x] **WORK-PAGE-076**: The page shall show each question of a card, each of its choices and its answer on lines of their own, and shall show two cards as different wherever a value of theirs differs.
- [x] **WORK-PAGE-064**: While any of what differs between a card and its addendum has not been on the screen, the button to sign the addendum shall not work and shall say so.

## What the page shows

- [x] **WORK-PAGE-030**: The first screen shall list, before all else, each thing that waits for the owner with its label from the design's table and its question or reason.
- [x] **WORK-PAGE-031**: The page shall show text of the record and of changes as plain text, never as markup.
- [x] **WORK-PAGE-032**: When the record changes, the page shall show it without losing what the owner has typed or chosen, unless the walk or epic it was meant for can no longer take it.
- [x] **WORK-PAGE-033**: While the desk cannot be reached, the page shall say so and since when, and shall go on trying.
- [x] **WORK-PAGE-034**: While no password is set, the first screen shall ask for one before anything else.
- [x] **WORK-PAGE-035**: For a walk with a session, the page shall give the command that attaches to it.
- [x] **WORK-PAGE-037**: While the record changes without pause, the page shall redraw at most about once a second, never while a pointer is down, and shall keep what is on the screen in its place.
- [x] **WORK-PAGE-038**: The page shall wrap the lines of changes, so that no part of them stands beyond the edge of the screen.
- [x] **WORK-PAGE-043**: An epic's card on the first screen shall show each of its walks in the colour of its state, in the order in which they can run, with walks that wait on none of each other in one step together, and shall mark those that the owner guides.
- [x] **WORK-PAGE-044**: With every walk, the page shall say in one sentence what the owner has to do next, or that there is nothing to do, worked out from its state, its mode and its change and not from what an agent wrote.
- [x] **WORK-PAGE-045**: An epic's screen shall show its walks as a graph with what each waits on.
- [x] **WORK-PAGE-075**: The page shall ask the rules about a path of a card once, and not at all for an epic that is closed or trashed.
- [x] **WORK-PAGE-065**: While a walk of an epic can be approved, its box in the graph shall say who the risk check proposes should drive it and the first reason, the kind of review, how many of its questions are open, and its repo and machine where they are not `lab` and `main`.
- [x] **WORK-PAGE-066**: Where an epic lands together, its graph shall have a frame around its walks with the branch they land on.
- [x] **WORK-PAGE-067**: Where the card of a walk that can be approved, or the epic's request, done line or way of landing, differs from what the owner has seen of it (`record` § Revisions), the page shall show the old and the new text of each part that differs; where a walk is new or was taken out since then, it shall say so.
- [x] **WORK-PAGE-068**: While a walk is amending, its screen shall show why the addendum is needed, each part of the card that differs with its old and new text, and the verdict on the card that would result.
- [x] **WORK-PAGE-071**: When an addendum is shown for signing, the page shall choose beforehand the stricter mode and the stricter kind of review of those that were approved and those that would be proposed for the card that results.
- [x] **WORK-PAGE-072**: Where walks that land together can be approved, the page shall say that the walk done last may change the files of all of them and that the whole is reviewed once more.
- [x] **WORK-PAGE-073**: Where an epic with gathered work that is not merged can be closed or trashed, the page shall say beside the button that this work will not reach the branch.
- [x] **WORK-PAGE-069**: While work of an epic that lands together has been gathered for two days and is not on its branch, the first screen shall list the epic among what waits for the owner.
- [x] **WORK-PAGE-082**: Where the work of a walk that is shown has a report, the page shall show all that it says before the files, its reviews as a table, and say that it is the agent's own word; and where the work of others landed or lands with what is shown, their reports after it, each under the name of its walk.
- [x] **WORK-PAGE-083**: The page shall name the machine of a walk whose card names another than `main`, in the graph of its epic while it can be approved, on its card, and beside the command that attaches to its session, as the machine to run that on.
- [x] **WORK-PAGE-084**: Where the config names other machines, the form that corrects a card shall let the owner name the machine.
- [x] **WORK-PAGE-070**: When the owner has sent a draft back, the page shall say that an agent has to revise it, with the command that starts one on this lab machine.
- [x] **WORK-PAGE-046**: The page shall show each state in words, not by its colour alone.
- [x] **WORK-PAGE-047**: The page shall set scripts and changes without ligatures, and load its typefaces from the desk alone.
- [x] **WORK-PAGE-048**: While a walk that the owner guides is running, the first screen shall list it among what waits for the owner.
- [x] **WORK-PAGE-049**: While there is no epic, the first screen shall say how to ask an agent for something, with the command that starts one on this lab machine.
- [x] **WORK-PAGE-050**: Beside each term that the design's section on plain words has explained, the page shall have a button that shows and hides the explanation, by pointer, touch and keyboard, with a name of its own for a screen reader.
- [x] **WORK-PAGE-051**: While an explanation is open, the page shall keep it at its term when it draws anew, and shall close it on Escape, on a click elsewhere, when another is opened and when the term is gone.
- [x] **WORK-PAGE-052**: When an action of the owner's has been carried out, the page shall say what came of it where it can be seen without scrolling.
- [x] **WORK-PAGE-053**: While the owner has chosen to let an agent work alone on a walk that the risk check calls risky or has not judged, the page shall say so beside that choice.
- [x] **WORK-PAGE-054**: Beside each button that starts an agent, adds work, runs or undoes scripts, stops a walk or closes an epic, the page shall say in sight what it brings about.
- [x] **WORK-PAGE-036**: When the owner runs `lid-homelab page`, it shall print the ssh command and the address, with the account and the port of this lab, and say that the command is for another computer than the lab.
- [x] **WORK-PAGE-085**: The ssh command that `lid-homelab page` prints shall stay in its terminal, listen on `127.0.0.1` alone, and end with an error when it cannot listen there; the address it prints shall be on `127.0.0.1`.
- [x] **WORK-PAGE-086**: Beside the command, `lid-homelab page` shall say that an error that the port is in use means that something on that computer has it already; that if it is an earlier run of this command and the address opens the page, the page is there through it; and that otherwise ending that program and running the command again lets it through.
