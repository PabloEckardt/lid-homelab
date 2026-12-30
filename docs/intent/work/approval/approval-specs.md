# Approval specs

Design: `approval-design.md`. Code: `lid_homelab/approval.py`, `bin/askpass`. Tests: `tests/test_approval.py`, which runs the real `ssh-keygen`.

## The key and the password

- [x] **WORK-APPROVAL-001**: When a password is set and there is no key, approval shall make a key encrypted with it, in a folder that only its owner can enter.
- [x] **WORK-APPROVAL-002**: If a password is set while a key or a part of one exists, then approval shall refuse it and leave the key as it is.
- [x] **WORK-APPROVAL-003**: If a new password is shorter than 8 or longer than 200 characters, is blank or holds a control character, then approval shall refuse it.
- [x] **WORK-APPROVAL-004**: When the password is changed with the right old one, the new password shall sign, the old one shall not, and approvals signed before shall still hold.
- [x] **WORK-APPROVAL-005**: If changing the password fails or stops part-way, then the old password shall still sign.
- [x] **WORK-APPROVAL-006**: Approval shall put the password in no program's arguments or environment, in no file and in no message.
- [x] **WORK-APPROVAL-007**: If a password is wrong, then approval shall say that it is, apart from every other failure, and write nothing.
- [x] **WORK-APPROVAL-008**: If `ssh-keygen` is missing, fails for another reason or does not end within 30 seconds, or the signature it made does not verify against the stored public key, then approval shall fail with the reason and write nothing.

## Approving

- [x] **WORK-APPROVAL-020**: When the owner approves walks of an epic with the right password, approval shall store one signed statement with the keys of the design's tables and add an `approved` event for each walk with the statement's id and what was agreed to.
- [x] **WORK-APPROVAL-021**: If one of the walks cannot be approved in its state, is not in the epic, or has a mode, a preflight, a kind of review, a tool, a model for a role or a way to land that the design's table does not allow, or no walk is named, then approval shall approve none.
- [x] **WORK-APPROVAL-022**: When the owner approves, they shall name each walk with the SHA-256 of the card they were shown; if one differs from the card in the post, then approval shall approve none.
- [x] **WORK-APPROVAL-024**: When the owner approves, they shall name for each walk the verdict on its card that they were shown; if it is not the one that the record has now, then approval shall approve none.
- [x] **WORK-APPROVAL-025**: If one of the walks has an open question on its card, then approval shall approve none and name the question.
- [x] **WORK-APPROVAL-026**: When the owner approves, they shall name how the epic lands as they were shown it; if the epic's post says otherwise, or the epic lands together and a walk of it that is `posted` is not named, then approval shall approve none.
- [x] **WORK-APPROVAL-028**: When the owner approves or signs an addendum, they shall name the SHA-256 of the `request` and `done` that they were shown; if the epic has others now, then approval shall sign nothing.
- [x] **WORK-APPROVAL-037**: When the owner approves or signs an addendum, they shall name for each walk the way its finished work reaches its branch and the repo's own skill, or none, as they were shown them; if one is not what the config has now, then approval shall sign nothing.
- [x] **WORK-APPROVAL-038**: If the owner chooses the kind of review `own` for a walk for which they name no skill, then approval shall sign nothing.
- [x] **WORK-APPROVAL-029**: When the owner accepts work that lands an epic, the statement shall name every walk that lands with it, each with its card's SHA-256.
- [x] **WORK-APPROVAL-027**: When the owner signs an addendum with the right password, approval shall store a signed `amend` statement that names the card before, the card that results and what was agreed to, and add an `amended` event; if the card before, the one that results or its verdict is not what the owner names, then approval shall sign nothing.
- [x] **WORK-APPROVAL-023**: When the owner accepts held work with the right password, approval shall store a signed `accept` statement with the commit that is held, where its branch stands and the tree the merge gives it; if the walk is not held or another commit is held than the owner names, then approval shall store none.

## Whether an approval holds

- [x] **WORK-APPROVAL-030**: Approval shall report that a walk's approval holds, and its mode, only when a stored statement meets all of the design's conditions under "When an approval holds".
- [x] **WORK-APPROVAL-031**: If a statement or its signature is missing, altered, signed with another key or for another namespace, copied from another epic or walk, or not named by the walk's last `approved` or `amended` event, or if the walk's card has changed since that event, then approval shall report that it does not hold.
- [x] **WORK-APPROVAL-034**: When an addendum has been signed, approval shall report that the walk's approval holds for the card that resulted, and shall not report so on the statement that approved the walk before.
- [x] **WORK-APPROVAL-035**: Approval shall report that a statement of format 1 holds only for a walk whose card and `approved` event have the form of the first release.
- [x] **WORK-APPROVAL-036**: If a walk that a statement names has no event with the statement's id, then approval shall report that the statement holds for none.
- [x] **WORK-APPROVAL-032**: Approval shall report a merge of held work as accepted only while a stored `accept` statement that verifies names the walk, its card, the commit of the walk's last `handed-in` event, and the tip and the tree of that merge.
- [x] **WORK-APPROVAL-033**: When held work has been accepted and the walk is then returned or stopped, that acceptance shall not hold for anything handed in afterwards, the same commit included.
