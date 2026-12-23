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
- [x] **WORK-PAGE-011**: When the page asks for the changes of a walk that has handed in work, the desk shall give what the work changes on its branch, or has changed once it is merged, without running any program that the repo or git's settings name.
- [x] **WORK-PAGE-012**: Where changes hold a character that cannot be seen, or a carriage return within a line, the desk shall give its number in its place.
- [x] **WORK-PAGE-013**: If changes are larger than 1 MiB, then the desk shall cut them at the end of a line and say so.

## What the owner does

- [x] **WORK-PAGE-020**: When the owner acts on the page, the desk shall carry out the action of the design's table as an event by `owner`, and wake whatever waits for it.
- [x] **WORK-PAGE-021**: If a walk has had another event since the owner's page showed it, then the desk shall refuse an answer, a return and a stop, and change nothing.
- [x] **WORK-PAGE-022**: If the password is wrong, then the page shall say so, apart from every other failure.
- [x] **WORK-PAGE-023**: The page shall empty a password's field after every try, and the desk shall write no password to its log.
- [x] **WORK-PAGE-024**: While the page has not shown the whole card of a walk that is chosen for approval, its button to approve shall not work and shall say which card is unread.

## What the page shows

- [x] **WORK-PAGE-030**: The first screen shall list, before all else, each thing that waits for the owner with its label from the design's table and its question or reason.
- [x] **WORK-PAGE-031**: The page shall show text of the record and of changes as plain text, never as markup.
- [x] **WORK-PAGE-032**: When the record changes, the page shall show it without losing what the owner has typed or chosen, unless the walk or epic it was meant for can no longer take it.
- [x] **WORK-PAGE-033**: While the desk cannot be reached, the page shall say so and since when, and shall go on trying.
- [x] **WORK-PAGE-034**: While no password is set, the first screen shall ask for one before anything else.
- [x] **WORK-PAGE-035**: For a walk with a session, the page shall give the command that attaches to it.
- [x] **WORK-PAGE-036**: When the owner runs `lid-homelab page`, it shall print the ssh command and the address, with the account and the port of this lab, and say that the command is for another computer than the lab.
