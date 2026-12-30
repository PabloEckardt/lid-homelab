# Review specs

Design: `review-design.md`. Code: `lid_homelab/review.py`, and `lid_homelab/report.py` for the report. Tests: `tests/test_review.py`, `tests/test_report.py`.

- [x] **WORK-REVIEW-001**: For each walk that can be approved, the desk shall propose the kind of review that the design's section "Which one a walk gets" gives for its card's scope, with the path that decided it, if one did.
- [x] **WORK-REVIEW-002**: When a scope's path covers a folder, the desk shall take it to be in a repo's list for `security` or `precise` when either of the path and an entry of the list lies in the other, and shall propose `light` only when every path of the scope lies in an entry of the repo's list for `light` or is a document.
- [x] **WORK-REVIEW-003**: When a scope names a file that the runner's design lists as run or obeyed by tools, the desk shall propose `security`.
- [x] **WORK-REVIEW-010**: When a session asks for its card, the desk shall tell it the reviews that the design's table names for the kind its walk was approved with, in the table's order, each with the model that the owner signed for it, and the path of its report.
- [x] **WORK-REVIEW-011**: While a walk is to land its epic and other walks land with it, the desk shall add the review `whole` to these, and before it `edges` when any of these walks, itself included, was approved with `precise`, and `hostile` when any was approved with `security`, whether or not its own kind has them; where all of them were approved with `own`, WORK-WAYS-009 holds instead.
- [x] **WORK-REVIEW-012**: If the work of a walk that was approved with a kind of review has no report at `docs/walks/<epic>/<walk>.md`, or one that is not of the form that the design's section "The report" gives, then the desk shall return the work and name what is missing.
- [x] **WORK-REVIEW-014**: If work is handed in that holds a commit that was returned since the walk began, differs from it, and has the same report, then the desk shall return it and say that the report has to tell of the change.
- [x] **WORK-REVIEW-015**: If the work of a walk of an epic that lands together has another report for a walk whose work is gathered than the commit in which that was gathered, or none in its place, then the desk shall return it and name that report.
- [x] **WORK-REVIEW-016**: When a session asks for the card of a walk that was approved without a kind of review, the desk shall tell it the reviews of `standard` and no model for them, and shall take its work without a report.
- [x] **WORK-REVIEW-013**: The desk shall take the report of each walk whose work is judged as inside the scope.
