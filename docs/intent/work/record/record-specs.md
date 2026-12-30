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
- [x] **WORK-RECORD-008**: If a scope is empty or one of its paths is absolute, holds an empty, `.` or `..` part, or holds `**` anywhere but as its whole last part, or if the card has more paths or a longer one than the design allows, then the record shall refuse the post and name the path's card.
- [x] **WORK-RECORD-009**: If `merge_into` is not a branch name git accepts, is `walk`, or begins with `walk/` or `refs/`, then the record shall refuse the post.
- [x] **WORK-RECORD-010**: When a post that is a JSON object has several problems, the record shall report all of them together.
- [x] **WORK-RECORD-011**: If an epic of the post's name exists, in any state or damaged, then the record shall refuse the post and change nothing.
- [x] **WORK-RECORD-012**: If a post is larger than 64 KiB, is not valid JSON, holds half of a pair of code units or names a key twice in one object, then the record shall refuse it.
- [x] **WORK-RECORD-014**: If a card names a repo or a machine that the record was not opened with, then the record shall refuse the post or the revision that brings it, say which there are and how the owner adds one, and shall go on reading an epic that has it already.
- [x] **WORK-RECORD-015**: If a post that lands together has cards that differ in repo, machine or branch, then the record shall refuse it.
- [x] **WORK-RECORD-016**: If a card's `checks`, `try` or `questions` is not in the form of the design's table of a card, or holds more than the table allows, then the record shall refuse the post and name the card.
- [x] **WORK-RECORD-017**: If a post holds an answer, or an agent's revision one that the epic's last revision does not have for the same walk, the same question and the same choices, then the record shall refuse it.
- [x] **WORK-RECORD-013**: If the agent account posts while 20 epics it posted have no approved walk and are neither closed nor trashed, then the record shall refuse the post; an owner's post shall not be refused for this.

## Events and states

- [x] **WORK-RECORD-020**: When an event is added that the design's table allows in the epic's and the walk's state, the record shall write it with the time and who caused it, and give the walk the state the table names.
- [x] **WORK-RECORD-021**: If an event is not allowed in the epic's or the walk's state, lacks what its kind adds, holds anything else, or names a walk the epic does not have, then the record shall refuse it and write nothing.
- [x] **WORK-RECORD-022**: The record shall report a walk as ready when it is `approved` and every walk it waits on is `merged` or `gathered`, in an epic that is neither closed nor trashed, and otherwise as not ready.
- [x] **WORK-RECORD-023**: The record shall report an epic's state as the first in the design's table of states that fits.
- [x] **WORK-RECORD-024**: While an epic is closed or trashed, the record shall refuse every event for it but `noted`, `restored` when it is trashed and `judged` when it is closed.
- [x] **WORK-RECORD-025**: When a trashed epic is restored, its walks shall have the states they had before.

## Revisions

- [x] **WORK-RECORD-050**: When an epic is revised with a post that keeps the design's rules under "A post" and "Revisions", the record shall keep the new post beside the earlier ones, write a `revised` event with its number, and take its cards for the epic's.
- [x] **WORK-RECORD-051**: If a revision names another revision than the last one as the one it was made from, where each signed addendum counts as a revision, then the record shall refuse it and write nothing.
- [x] **WORK-RECORD-052**: If a revision changes or takes out the card of a walk that is neither `posted`, `failed` nor `stopped`, or whose work is gathered, then the record shall refuse it and name the walk.
- [x] **WORK-RECORD-053**: If a walk of an epic has ever been approved and a revision changes the epic's `request`, `done` or `lands`, then the record shall refuse it.
- [x] **WORK-RECORD-054**: When a revision changes the card of a walk, the walk shall be `posted`, and no approval of before shall hold for it; when it leaves the card as it was, or puts back a walk that had been taken out with the card that it had, the walk shall keep its state.
- [x] **WORK-RECORD-055**: If a revision changes nothing, or an agent revises an epic that agents have revised 20 times since the owner's last event in it, then the record shall refuse it.
- [x] **WORK-RECORD-056**: If writing a revision stops before its event is written, then readers shall see the epic as it was before, and a later revision shall succeed.
- [x] **WORK-RECORD-057**: When the owner sends an epic back, the record shall not report the epic as `needs-owner` for the walks that are `posted`, `failed` or `stopped` then, until an agent has revised it or the walk has another event.
- [x] **WORK-RECORD-058**: The record shall tell of each card, and of an epic's `request`, `done`, `lands` and walks, what the owner has seen, as the design's section "Revisions" defines it.

## Addenda

- [x] **WORK-RECORD-060**: When an addendum is proposed that keeps the design's rules under "An addendum", the walk shall be `amending`; when it is signed, the walk shall be `running` with the card that results; when it is declined, the walk shall have the state and the card it had before.
- [x] **WORK-RECORD-061**: If an addendum gives no new value, gives one for another part of the card than `change`, `validate`, `checks`, `try` and `scope`, or would make a card that the rules of a card refuse, then the record shall refuse it.
- [x] **WORK-RECORD-062**: If a walk's card has had a signed addendum or five proposed ones, or a failed walk has not begun a session since it was last approved, then the record shall refuse an addendum for it.

## Landing together

- [x] **WORK-RECORD-070**: The record shall take the events `gathered` and `landing` only in an epic that lands together, `landing` only when every other walk of the epic that was ever approved is `gathered` or `merged`, and shall report a walk that waits on one whose work is gathered as ready as if that were `merged`, whatever the state of that one is.

## Storage

- [x] **WORK-RECORD-040**: The record shall keep each epic in `record/epics/<name>/` below the state folder, as `post.json` and `events.jsonl`, in folders and files that only their owner can read.
- [x] **WORK-RECORD-041**: If writing a new epic stops part-way, then readers shall not see the epic, and a later post of that name shall succeed.
- [x] **WORK-RECORD-042**: When `events.jsonl` ends in a line without a line end, readers shall ignore that line, and the record shall remove it before it adds another event.
- [x] **WORK-RECORD-043**: If an epic's post or any complete line of its events cannot be read, or its events break the design's table, then the record shall list the epic as damaged with the reason, refuse events for it, and go on showing the other epics.
- [x] **WORK-RECORD-044**: When an event has been added, it shall have been flushed to disk before the record returns.
- [x] **WORK-RECORD-048**: When several events are added as one, the record shall write all of them or, where one is not allowed or the write fails, none.
- [x] **WORK-RECORD-046**: The record shall read an epic of the first release with the values that the design's section "Storage" names for what its post, cards and events lack, shall take each card's SHA-256 over the card as it was posted, and shall leave the epic's files as they are.
- [x] **WORK-RECORD-047**: If a new card, in a post or a revision, has the form of the first release, then the record shall refuse it.
- [x] **WORK-RECORD-045**: While one process holds the record open for writing, a second that tries to shall be refused.
