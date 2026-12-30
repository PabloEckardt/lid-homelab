# Review specs

Design: `review-design.md`. Code: `lid_homelab/review.py`. Tests: `tests/test_review.py`.

- [x] **WORK-REVIEW-001**: For each walk that can be approved, the desk shall propose the kind of review that the design's section "Which one a walk gets" gives for its card's scope, with the path that decided it, if one did.
- [x] **WORK-REVIEW-002**: When a scope's path covers a folder, the desk shall take it to be in a repo's list for `security` or `precise` when either of the path and an entry of the list lies in the other, and shall propose `light` only when every path of the scope lies in an entry of the repo's list for `light` or is a document.
- [x] **WORK-REVIEW-003**: When a scope names a file that the runner's design lists as run or obeyed by tools, the desk shall propose `security`.
- [x] **WORK-REVIEW-004**: When a walk is to land its epic, the desk shall give its session the strictest kind of review among the walks that land with it.
