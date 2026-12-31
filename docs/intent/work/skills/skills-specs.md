# Skills specs

Design: `skills-design.md`. The skills: `plugin/skills/post/SKILL.md`, `plugin/skills/walk/SKILL.md`, `plugin/skills/change/SKILL.md`. Tests: `tests/test_skills.py`.

- [x] **WORK-SKILLS-001**: When the installer has finished, Claude Code shall have the plugin `lid-homelab` with the skills `post`, `walk` and `change` turned on for every account.
- [x] **WORK-SKILLS-002**: Each skill shall have a name and a description that says when to use it, and shall be under 700 words, its examples not counted.
- [x] **WORK-SKILLS-003**: Every command of `lid-homelab` that a skill names shall exist.
- [x] **WORK-SKILLS-004**: The example post in the skill `post` shall be one the record accepts, and shall hold every key of a post and a card.
- [x] **WORK-SKILLS-006**: The skill `post` shall say that a lab repo without a commit needs `lid-homelab interview` first, and that only the owner can run it, in a terminal outside of Claude Code.
- [x] **WORK-SKILLS-007**: The skill `post` shall name the commands that show a draft, wait for the owner's word on it and revise it, and the skill `walk` the one that proposes an addendum, with an example of its file that the record accepts.
- [x] **WORK-SKILLS-008**: The skill `post` shall say that the preflight's hints and warnings and the way to `auto` are to be followed up in one revision before the owner has read the draft, and that a check is tried without a network, and the skill `walk` that new specs take the numbers that the card's command gives.
- [x] **WORK-SKILLS-009**: The file `reviews.md` beside the skill `walk` shall have a part for each review that a walk can get, under the review's name, and one for every reviewer that names the four kinds of finding, a test that cannot fail among them.
- [x] **WORK-SKILLS-010**: The example report in `reviews.md` shall be one that the desk accepts for a walk of the kind `standard`.
- [x] **WORK-SKILLS-011**: The skill `walk` shall send the session to `reviews.md` before the first review, and shall name each review at the stage it comes at.
- [x] **WORK-SKILLS-012**: The skill `post` shall name the command that lists the machines, and say that a walk that has to see the main machine's services or ships a change belongs on `main`.
- [x] **WORK-SKILLS-013**: The skill `walk` shall send a session whose card shows a `skill` or a `prepare` to `own-way.md` beside it, which shall say what of the work each of the two skills decides, that nothing is pushed or landed from the folder, that the owner is asked with `lid-homelab walk ask`, and that a report with at least one review is due.
- [x] **WORK-SKILLS-014**: The skill `post` shall say that a repo's own skill may say how work is done there, and that pushing and landing are the owner's and not to be asked about.
- [x] **WORK-SKILLS-015**: The description of the skill `post` shall say that it is for the lab repo and the repos that `lid-homelab config show` lists, that of the skill `walk` that it is for a walk's folder below the lab's work folder, and each that it is for no other.
- [x] **WORK-SKILLS-005**: The prompt that starts or brings back a session shall name only skills and commands that exist.
