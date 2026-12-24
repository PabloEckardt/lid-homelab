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

- [x] **WORK-APPROVAL-020**: When the owner approves walks of an epic with the right password, approval shall store one signed statement with the keys of the design's table and add an `approved` event with its id, the walk's mode and the verdict on its card for each walk.
- [x] **WORK-APPROVAL-021**: If one of the walks cannot be approved in its state, is not in the epic, or has a mode other than `auto` or `manual`, or no walk is named, then approval shall approve none.
- [x] **WORK-APPROVAL-022**: When the owner approves, they shall name each walk with the SHA-256 of the card they were shown; if one differs from the card in the post, then approval shall approve none.
- [x] **WORK-APPROVAL-024**: When the owner approves, they shall name for each walk the verdict on its card that they were shown; if it is not the one that the record has now, then approval shall approve none.
- [x] **WORK-APPROVAL-023**: When the owner accepts held work with the right password, approval shall store a signed `accept` statement with the commit that is held, where its branch stands and the tree the merge gives it; if the walk is not held or another commit is held than the owner names, then approval shall store none.

## Whether an approval holds

- [x] **WORK-APPROVAL-030**: Approval shall report that a walk's approval holds, and its mode, only when a stored statement meets all of the design's conditions under "When an approval holds".
- [x] **WORK-APPROVAL-031**: If a statement or its signature is missing, altered, signed with another key or for another namespace, copied from another epic or walk, or not named by the walk's last `approved` event, then approval shall report that it does not hold.
- [x] **WORK-APPROVAL-032**: Approval shall report a merge of held work as accepted only while a stored `accept` statement that verifies names the walk, its card, the commit of the walk's last `handed-in` event, and the tip and the tree of that merge.
- [x] **WORK-APPROVAL-033**: When held work has been accepted and the walk is then returned or stopped, that acceptance shall not hold for anything handed in afterwards, the same commit included.
