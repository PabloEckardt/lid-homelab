# Why specs

Design: `why-design.md`. Code: `lid_homelab/why.py`. Tests: `tests/test_why.py`, and `tests/system/inside.py` for what only a real machine shows. "The command" is `lid-homelab why`.

## Asking

- [x] **WHY-001**: If the command is run by another account than the owner's, root included, then it shall say so and exit with status 1.
- [x] **WHY-002**: The command shall change nothing, take no lock, and need none of the package's services.
- [x] **WHY-003**: If the thing asked about is empty, is longer than 4,096 characters or holds a character that cannot be seen, then the command shall refuse it with status 1.

## Finding

- [x] **WHY-010**: When asked about an absolute path outside the lab folder, the command shall find every walk with a change that touches the path, a folder it is in or something below it, and the same for the place that the path's links lead to, also when that is in the lab repo.
- [x] **WHY-011**: When asked about a word, the command shall ask systemd for the unit of that name, and find the walks whose changes touch the unit's file, its drop-ins, the file it was generated from, or the program of that name, or touch a unit file of that name.
- [x] **WHY-018**: When asked about a number from 1 to 65535, the command shall find, beside what WHY-014 gives, the walks whose changes touch the files of a system service that listens on that TCP or UDP port now, or of the socket unit that systemd holds it for, and shall name that service in its answer.
- [x] **WHY-019**: If what listens on that port is no service of the system, then the command shall name the account it runs as and no name it gives itself; when nothing listens there, the command shall say so; and when that cannot be looked at, it shall name it as not searched.
- [x] **WHY-012**: When asked about a path in the lab repo, relative or below the lab folder, the command shall find the walks whose merges changed it, wherever those stand in the history by now, and list the commits on any branch that changed it outside of any walk.
- [x] **WHY-032**: Where the work of a walk was handed over, the command shall take the commit that the record names as `landed` as one of the walk where the desk found it, and not where the owner said that the work has landed, and compare the merge that it names as `commit`.
- [x] **WHY-028**: When asked about an absolute path below the folder of a repo that the config names, the command shall answer as it does for a path in the lab repo, from that repo, and name the repo.
- [x] **WHY-029**: Of an epic that landed together, the command shall find a path's walks by the merges that gathered their work, and by the merge that landed the epic the walk that landed it, for what it changed beyond the gathered work.
- [x] **WHY-013**: The command shall tell which walk a merge belongs to by the record, whatever the commit's message says.
- [x] **WHY-014**: When asked about a word, or about a path on the machine that no merge changed and no change in effect touches, the command shall find the walks whose change, card, questions, answers or request have the word, or the path's last part, as a whole word in any letter case; it shall always find those whose change has the whole path; and it shall say that these only name it.
- [x] **WHY-015**: When asked about an epic or `<epic>/<walk>` by name, the command shall find that epic's walks, or that walk, beside a path in the lab repo of the same name.
- [x] **WHY-016**: When nothing in the record is found and everything was searched, the command shall say that the thing was there before or came another way, and show up to five lines of the lab repo's documents that hold the word.
- [x] **WHY-017**: If an epic is damaged, a merged change cannot be read, git fails, or the lab repo is not there, then the command shall search the rest, name up to twenty things that it has not searched, give the number of any more, and draw no conclusion from having found nothing.

## The answer

- [x] **WHY-020**: The command shall rank walks whose change may be in effect or whose merge changed the thing first, other merged ones next and the rest last, within that by the kind of finding, and within that the last merged first; it shall tell in full at most three of the best rank and kind, and shall list up to twenty others with a line each and the number of any more.
- [x] **WHY-021**: For a walk told in full, the command shall give how it was found, the request with its date and who posted it, the card's change and reason, the approval, the questions and answers, the merge with a command that shows it and the documents it changed, what became of its change on the machine, and whether its epic is closed or trashed.
- [x] **WHY-031**: Where the merge of a walk told in full brought its report, the command shall name that page by itself, before the documents that the merge changed.
- [x] **WHY-022**: Where the owner approved a walk in another mode than the verdict's, or accepted work that was held, the command shall say so with the reasons that were given against it.
- [x] **WHY-030**: Where the card of a walk was changed by a signed addendum, the command shall tell the card as it is now, that the owner signed the change and when, why it was needed and which parts it changed, and shall check the signature of the approval against the card as it was then.
- [x] **WHY-027**: Where a verdict or held work has more than one reason, the command shall begin each on a line of its own.
- [x] **WHY-023**: If the statement behind the last approval of a walk, the acceptance of its held work, its last apply or its last undo has no signature of the owner's present key or does not fit the record, then the command shall say that its signature could not be checked.
- [x] **WHY-024**: When changes that touch the thing were found and none of them is applied, broken, or being applied or undone, the answer shall begin with that; setting a broken change aside shall not count as taking it back.
- [x] **WHY-025**: The command shall print no control character but line ends, whatever the lab repo holds or git is set to.
- [x] **WHY-026**: In a trail, the command shall mark every line that somebody else wrote, and shall print no such text at the terminal's left edge, whatever the text holds.
