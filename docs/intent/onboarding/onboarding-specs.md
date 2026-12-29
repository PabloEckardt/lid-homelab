# Onboarding specs

Design: `onboarding-design.md`. Code: `lid_homelab/look.py`, `lid_homelab/interview.py`. Tests: `tests/test_look.py`, `tests/test_interview.py`, and `tests/system/inside.py` for what only a real machine shows. "The interview" is `lid-homelab interview`; "the look" is what it reads of the machine.

## Before it asks

- [x] **ONBOARD-001**: If the interview is run by another account than the owner's, or without a terminal, then it shall say so, write nothing and exit with status 1.
- [x] **ONBOARD-002**: If the lab folder is not a folder or holds anything, before the first question or when the repo is to be written, then the interview shall say so, leave it as it is and exit with status 1; it shall not suggest emptying a folder that holds a commit or anything an interview does not write.
- [x] **ONBOARD-003**: If the lab folder is not there and the owner cannot make it, or is there and the owner cannot write in it, then the interview shall say so before its first question, with the command that makes one, and exit with status 1.
- [x] **ONBOARD-004**: If LID's template cannot be read, or does not have the parts the interview fills in or leaves out, then the interview shall say so before its first question and exit with status 1.

## The look

- [x] **ONBOARD-010**: When the owner agrees to it, and only then, the interview shall look at the machine.
- [x] **ONBOARD-011**: The look shall run no command as another account and none that changes anything.
- [x] **ONBOARD-012**: If a program the look uses is missing, fails, or takes longer than ten seconds, then the look shall go on and name what it could not see.
- [x] **ONBOARD-013**: The look shall not ask a network share how full it is.
- [x] **ONBOARD-014**: The look shall offer for questions, and say which of them have failed: every container that runs or ended with an error; every service, timer and socket, running or failed, whose file is in `/etc/systemd/system`, `/etc/containers/systemd` or the owner's folders for these, whatever its name, except this package's own; and every other service or socket that listens on a port open to other machines, except plumbing.
- [x] **ONBOARD-015**: The look shall give names with nothing in them but letters, digits, spaces and `. , _ @ : / + - ( ) \`, and none longer than 100 characters.
- [x] **ONBOARD-016**: The look shall name a service as the holder of a port only where the system's systemd or the owner's runs that service, shall name the account for any other port, and shall leave out what other accounts have mounted.

## The questions

- [x] **ONBOARD-020**: Before its first question the interview shall say that agents will read the answers and that no password belongs in them.
- [x] **ONBOARD-021**: When the owner answers a question with Enter alone, outside a list, the interview shall take it as not known and go on.
- [x] **ONBOARD-022**: When the owner answers `-` to what a service is for, the interview shall leave that service out of the design and ask no more about it.
- [x] **ONBOARD-023**: If an answer holds a character that cannot be seen, other than a joiner between two characters, then the interview shall say so and ask again.
- [x] **ONBOARD-024**: When a question is answered for the first time, the interview shall keep the answer in a file that only the owner can read before it asks the next question.
- [x] **ONBOARD-025**: When the interview is run after one that was cut off, it shall keep the answers given then and go on at the first question without one.
- [x] **ONBOARD-026**: If the file of kept answers cannot be read, then the interview shall name it, leave it as it is and exit with status 1.
- [x] **ONBOARD-027**: Before it writes the lab repo, the interview shall show every answer, let the owner answer any of them again, and go on only when the owner types `yes`; if it is stopped while something is answered again, the earlier answers shall still be kept.
- [x] **ONBOARD-028**: While an interview runs, a second one shall say so, change nothing and exit with status 1.
- [x] **ONBOARD-042**: Before it asks what can be reached from the internet, or where a copy is, the interview shall ask whether there is any; it shall take only yes, no, a word for either or that it is not known, ask again for anything else, and ask what or where only after a yes.
- [x] **ONBOARD-043**: When the owner answers a question with words that mean "I don't know", the interview shall take it as Enter alone.
- [x] **ONBOARD-044**: When the owner said that there is a copy and not where, the high-level design shall name that as an open question and shall not ask whether there is one.
- [x] **ONBOARD-029**: When the owner answers `-`, or a word for none, to who else uses the lab, whether something can be reached or copied, or when a copy was last used, the interview shall take it as none; in a list it shall end the list.

## The lab repo

- [x] **ONBOARD-030**: When the owner has confirmed the answers, the interview shall make a git repo in the lab folder with one commit on the branch `main` that holds every file it wrote, and the desk shall accept that repo as one that walks can start from.
- [x] **ONBOARD-031**: `AGENTS.md` shall hold every rule the owner gave, and LID's directives with the mode Full and the version the package names, and `CLAUDE.md` shall be a link to it.
- [x] **ONBOARD-040**: The new lab repo shall have git leave out compiled Python files and the packages that npm fetches, in whatever folder they are.
- [x] **ONBOARD-041**: If the interview is started by another account than the owner's or without a terminal, then what it says shall name a terminal of the owner's own, outside of any Claude Code session, as the place to run it.
- [x] **ONBOARD-032**: The high-level design shall hold every answer that was given, in the owner's words, except the rules.
- [x] **ONBOARD-033**: The high-level design shall name as an open question every question that was not answered, every kind of thing the look could not see, data without a copy, and a copy nothing was ever got back from.
- [x] **ONBOARD-034**: Where a look was made, `docs/found.md` shall hold what it found and what it could not see, with the date.
- [x] **ONBOARD-035**: No answer and no name that was found shall be able to add a heading, a list entry or a line of its own to a file, other than the one it is given.
- [x] **ONBOARD-036**: The interview shall run none of the owner's git hooks and templates, and shall not ask for a signing key.
- [x] **ONBOARD-037**: If writing the repo fails, then the interview shall remove what it wrote, keep the answers, name the reason and exit with status 1.
- [x] **ONBOARD-038**: When the repo is written, the interview shall remove the file of kept answers and say where the repo is, how many questions are open and what to do next.
- [x] **ONBOARD-039**: Every account shall be able to read the files of the new lab repo, and only the owner to write them.
