# Record specs

Design: `record-design.md`. Code: `lid_homelab/record.py`. Tests: `tests/test_record.py`.

## A post

- [x] **WORK-RECORD-001**: When a post meets the rules of the design's "A post", the record shall store it unchanged with a `posted` event naming who posted it.
- [x] **WORK-RECORD-002**: If a post or one of its cards lacks a key of the design's tables, holds another key, or holds a value of another type, then the record shall refuse the post and name the key and the card.
- [x] **WORK-RECORD-003**: If the name of an epic or a walk is not 1 to 50 lower-case letters, digits and hyphens starting with a letter or digit, then the record shall refuse the post.
- [x] **WORK-RECORD-004**: If two cards of a post have the same name, then the record shall refuse the post.
- [x] **WORK-RECORD-005**: If a post holds no card or more than 30, then the record shall refuse it.
- [x] **WORK-RECORD-006**: If a card waits on itself, on a name that is no card of the post, on one name twice, or in a circle, then the record shall refuse the post and name the card.
- [x] **WORK-RECORD-007**: If a text of a post, a question, an answer, a reason or a note is blank or holds something that the design's rule on text refuses, then the record shall refuse it and name the place.
- [x] **WORK-RECORD-008**: If a scope is empty or one of its paths is absolute, holds an empty, `.` or `..` part, or holds `**` anywhere but as its whole last part, then the record shall refuse the post and name the path's card.
- [x] **WORK-RECORD-009**: If `merge_into` is not a branch name git accepts, or is `walk` or begins with `walk/`, then the record shall refuse the post.
- [x] **WORK-RECORD-010**: When a post that is a JSON object has several problems, the record shall report all of them together.
- [x] **WORK-RECORD-011**: If an epic of the post's name exists, in any state or damaged, then the record shall refuse the post and change nothing.
- [x] **WORK-RECORD-012**: If a post is larger than 64 KiB, is not valid JSON or names a key twice in one object, then the record shall refuse it.
- [x] **WORK-RECORD-013**: If the agent account posts while 20 epics it posted have no approved walk and are neither closed nor trashed, then the record shall refuse the post; an owner's post shall not be refused for this.

## Events and states

- [x] **WORK-RECORD-020**: When an event is added that the design's table allows in the epic's and the walk's state, the record shall write it with the time and who caused it, and give the walk the state the table names.
- [x] **WORK-RECORD-021**: If an event is not allowed in the epic's or the walk's state, lacks what its kind adds, holds anything else, or names a walk the epic does not have, then the record shall refuse it and write nothing.
- [x] **WORK-RECORD-022**: The record shall report a walk as ready when it is `approved` and every walk it waits on is `merged`, in an epic that is neither closed nor trashed, and otherwise as not ready.
- [x] **WORK-RECORD-023**: The record shall report an epic's state as the first in the design's table of states that fits.
- [x] **WORK-RECORD-024**: While an epic is closed or trashed, the record shall refuse every event for it but `noted`, `restored` when it is trashed and `judged` when it is closed.
- [x] **WORK-RECORD-025**: When a trashed epic is restored, its walks shall have the states they had before.

## Storage

- [x] **WORK-RECORD-040**: The record shall keep each epic in `record/epics/<name>/` below the state folder, as `post.json` and `events.jsonl`, in folders and files that only their owner can read.
- [x] **WORK-RECORD-041**: If writing a new epic stops part-way, then readers shall not see the epic, and a later post of that name shall succeed.
- [x] **WORK-RECORD-042**: When `events.jsonl` ends in a line without a line end, readers shall ignore that line, and the record shall remove it before it adds another event.
- [x] **WORK-RECORD-043**: If an epic's post or any complete line of its events cannot be read, or its events break the design's table, then the record shall list the epic as damaged with the reason, refuse events for it, and go on showing the other epics.
- [x] **WORK-RECORD-044**: When an event has been added, it shall have been flushed to disk before the record returns.
- [x] **WORK-RECORD-045**: While one process holds the record open for writing, a second that tries to shall be refused.
