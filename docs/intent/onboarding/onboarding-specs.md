# Onboarding specs

Design: `onboarding-design.md`. Code: `lid_homelab/look.py`, `lid_homelab/interview.py`. Tests: `tests/test_look.py`, `tests/test_interview.py`, and `tests/system/inside.py` for what only a real machine shows. "The interview" is `lid-homelab interview`; "the look" is what it reads of the machine.

## Before it asks

- [x] **ONBOARD-001**: If the interview is run by another account than the owner's, or without a terminal, then it shall say so, write nothing and exit with status 1.
- [x] **ONBOARD-002**: If the lab folder is not a folder or holds anything, then the interview shall say so, leave it as it is and exit with status 1.
- [x] **ONBOARD-003**: If the lab folder is not there and the owner cannot make it, or is there and the owner cannot write in it, then the interview shall say so before its first question, with the command that makes one, and exit with status 1.
- [x] **ONBOARD-004**: If LID's template cannot be read, or does not have the parts the interview fills in or leaves out, then the interview shall say so before its first question and exit with status 1.

## The look

- [x] **ONBOARD-010**: When the owner agrees to it, and only then, the interview shall look at the machine.
- [x] **ONBOARD-011**: The look shall run no command as another account and none that changes anything.
- [x] **ONBOARD-012**: If a program the look uses is missing, fails, or takes longer than ten seconds, then the look shall go on and name what it could not see.
- [x] **ONBOARD-013**: The look shall not ask a network share how full it is.
- [x] **ONBOARD-014**: The look shall offer for questions, of what runs or has failed, every container, every service or timer whose file is in `/etc/systemd/system` or the owner's systemd folder, and every other service that listens on a port other machines can reach, except plumbing and this package's own, and shall say which have failed.
- [x] **ONBOARD-015**: The look shall give names with nothing in them but letters, digits, spaces and `. , _ @ : / + - ( )`, and none longer than 100 characters.

## The questions

- [x] **ONBOARD-020**: Before its first question the interview shall say that agents will read the answers and that no password belongs in them.
- [x] **ONBOARD-021**: When the owner answers a question with Enter alone, outside a list, the interview shall take it as not known and go on.
- [x] **ONBOARD-022**: When the owner answers `-` to what a service is for, the interview shall leave that service out of the design and ask no more about it.
- [x] **ONBOARD-023**: If an answer holds a character that cannot be seen, then the interview shall say so and ask again.
- [x] **ONBOARD-024**: When an answer is given, the interview shall keep it in a file that only the owner can read before it asks the next question.
- [x] **ONBOARD-025**: When the interview is run after one that was cut off, it shall keep the answers given then and go on at the first question without one.
- [x] **ONBOARD-026**: If the file of kept answers cannot be read, then the interview shall name it, leave it as it is and exit with status 1.
- [x] **ONBOARD-027**: Before it writes the lab repo, the interview shall show every answer and let the owner answer any of them again.

## The lab repo

- [x] **ONBOARD-030**: When the owner has confirmed the answers, the interview shall make a git repo in the lab folder with one commit on the branch `main` that holds every file it wrote, and the desk shall accept that repo as one that walks can start from.
- [x] **ONBOARD-031**: `AGENTS.md` shall hold every rule the owner gave, and LID's directives with the mode Full and the version the package names, and `CLAUDE.md` shall be a link to it.
- [x] **ONBOARD-032**: The high-level design shall hold every answer that was given, in the owner's words, except the rules.
- [x] **ONBOARD-033**: The high-level design shall name as an open question every question that was not answered, every kind of thing the look could not see, data without a copy, and a copy nothing was ever got back from.
- [x] **ONBOARD-034**: Where a look was made, `docs/found.md` shall hold what it found and what it could not see, with the date.
- [x] **ONBOARD-035**: No answer and no name that was found shall be able to add a heading, a list entry or a line of its own to a file, other than the one it is given.
- [x] **ONBOARD-036**: The interview shall run none of the owner's git hooks and templates, and shall not ask for a signing key.
- [x] **ONBOARD-037**: If writing the repo fails, then the interview shall remove what it wrote, keep the answers, name the reason and exit with status 1.
- [x] **ONBOARD-038**: When the repo is written, the interview shall remove the file of kept answers and say where the repo is, how many questions are open and what to do next.
- [x] **ONBOARD-039**: Every account shall be able to read the files of the new lab repo, and only the owner to write them.
