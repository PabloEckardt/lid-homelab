# A repo with its own way

The card's command shows a `skill`, a `prepare` or both when the repo has a way of its own.

**`prepare`** is a command. Run it in this folder before anything else. List what it leaves that git does not ignore in `.git/info/exclude`, or the work cannot be handed in. When it fails and you cannot put that right in this folder, ask the owner.

**`skill`** names the repo's own skill. Read `.claude/skills/<skill>/SKILL.md` in this folder, whole, and the files it sends you to. The card stands for whatever arguments it asks for.

| Go by the repo's skill for | Go by the skill `walk` for |
|---|---|
| The phases and the tests | The card, its scope and addenda to it |
| What has to be proven, and how | Questions to the owner, and where to ask |
| Who reviews, when the card's `review` is `own` | Who reviews, when it is another |
| Whether it uses LID, and how | Commits, the report and handing in |

Whatever the repo's skill says:

- **Stay in this folder and on its branch.** Make no other worktree. Push nothing, and start nothing that lands or publishes work. Your part ends with handing in.
- **What can only be proven by pushing,** as by tests on a server, is not proven here. Say so in the report under *Not checked*.
- **In `auto` mode nobody reads this terminal.** The approved card is the owner's approval of the plan. At any other place where the skill stops for their word, go on, and name it in the report under *Decided*. Ask with `lid-homelab walk ask` only what `walk` would have you ask.
- **Leave the report** that `walk` asks for. With `own`, its table has a row for each review that you had made, by whatever name the repo's skill gives it, and needs no line that begins with `Planted:`. Have at least one made: when the skill asks for none, take `final` from `reviews.md`.
- **When this walk joins the work of its whole epic,** look at the whole the way the skill says, and have the reviews made that the card still lists.
