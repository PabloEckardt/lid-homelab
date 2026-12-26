# Page specs

Design: `page-design.md`. Code: `lid_homelab/page.py` (the server), `lid_homelab/page_files/` (what the browser loads). Tests: `tests/test_page.py`, `tests/page.test.mjs`.

## Who is answered

- [x] **WORK-PAGE-001**: The desk shall answer requests for the page only when the account that connected to its socket is the owner's, and shall open no network port.
- [x] **WORK-PAGE-002**: If a request's `Host` is not `localhost` or `127.0.0.1` with the port of `page.port`, then the desk shall refuse it.
- [x] **WORK-PAGE-003**: If a request that changes something lacks an `Origin` equal to `http://` and its `Host`, or its content type is not JSON, then the desk shall refuse it and change nothing.
- [x] **WORK-PAGE-004**: Every answer shall forbid the browser to load anything from elsewhere, to run a script that is not the page's own file, to show the page inside another and to keep a copy.
- [x] **WORK-PAGE-005**: If a request asks for a path that is not one of the page's own, then the desk shall answer that it does not exist, whatever the path names on the machine.
- [x] **WORK-PAGE-006**: If a request's body is larger than 1 MiB, does not arrive in 30 seconds or does not have exactly the keys of its action, then the desk shall refuse it and go on serving.

## What is given to the page

- [x] **WORK-PAGE-010**: When the page asks for the record with the mark of the record it has, the desk shall answer once something has changed, or after 25 seconds that nothing has.
- [x] **WORK-PAGE-011**: When the page asks for the changes of a walk that has handed in work, the desk shall give what merging it would change on its branch as the branch is now, or what the merge did change once it is made, with the names of all files, without running any program that the repo or git's settings name.
- [x] **WORK-PAGE-012**: Where changes hold a character that cannot be seen, a carriage return within a line or a space other than the plain one, the desk shall give its number in its place; for more than 40 blanks in a row, and for more than four marks on one letter, it shall give how many there are.
- [x] **WORK-PAGE-013**: If changes are larger than 1 MiB, then the desk shall cut them at the end of a line, say so, and give a command that shows all of them.

## What the owner does

- [x] **WORK-PAGE-020**: When the owner acts on the page, the desk shall carry out the action of the design's table as an event by `owner`, and wake whatever waits for it.
- [x] **WORK-PAGE-021**: If a walk has had another event since the owner's page showed it, then the desk shall refuse an answer, a return and a stop, and change nothing.
- [x] **WORK-PAGE-022**: If the password is wrong, then the page shall say so, apart from every other failure.
- [x] **WORK-PAGE-023**: The page shall empty a password's field after every try, and the desk shall write no password to its log.
- [x] **WORK-PAGE-024**: While any part of the card of a walk that is chosen for approval has not been on the screen, its button to approve shall not work and shall say which card is unread.
- [x] **WORK-PAGE-025**: While the changes of held work have not been shown, or were cut and the owner has not said that they looked at the rest, the page's button to accept shall not work and shall say why.
- [x] **WORK-PAGE-040**: Beside each walk that can be approved, the page shall show the verdict on its card with the reasons, or why there is none yet, and shall choose the verdict's mode beforehand, and `manual` while there is none.
- [x] **WORK-PAGE-041**: When a verdict arrives after the owner has chosen a mode for that walk the page shall leave the owner's choice as it is; while a password is being typed, a mode that nobody chose shall change to `manual` with the verdict and never to `auto`.
- [x] **WORK-PAGE-042**: The page shall show the verdict on a change that can be applied, with its reasons, above the change's scripts.
- [x] **WORK-PAGE-039**: When merging held work would change something else than the page first showed for that hold, the page shall say so, and its button to accept shall not work until the owner has said that they looked again.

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
- [x] **WORK-PAGE-045**: Where an epic has more than one walk, its screen shall show them as a graph with what each waits on.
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
