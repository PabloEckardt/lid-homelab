---
parent: work
prefix: WORK-REVIEW
---

# Review

## Context and Design Philosophy

A review costs about as much as the work it looks at, and most of what it finds in a small safe change is not worth mending. In a change to a format that others read, a missed fault can cost a week. So a walk gets one of four kinds of review, by what it touches.

Who drives a walk and how it is reviewed are two questions. A new firewall rule wants the owner. A new file format may be safe on the machine and still want every step looked at.

## The kinds

| Kind | For |
|---|---|
| `light` | Documents and facts |
| `standard` | Most code |
| `precise` | What others rely on: saved data, file and wire formats, what other repos use |
| `security` | A line between what is trusted and what is not |

What a session does for each is in the skill `walk` (Skills).

## Which one a walk gets

The package proposes a kind from the paths of the card's scope, the first of these that fits:

1. `security`, when a path is in the repo's own list for it, is a file that tools or agents obey (Runner), or a rule of the risk check finds on a path that it touches the network or remote access, secrets or logins, root's rights, what is open to other machines, or what decides about agents (Risk);
2. `precise`, when a path is in the repo's own list for it, or a rule finds that it touches storage or backups;
3. `light`, when every path is in the repo's own list for it or is a document;
4. `standard`.

A path of a scope that covers a folder is in the list for `security` or `precise` when it lies in an entry of the list, or an entry lies in it. For `light` it has to lie in an entry.

It says which path decided. The owner may choose another kind when they approve, and what they chose is what they sign. A card does not name a kind, and neither does whoever posts it.

**The walk that lands an epic together** gets the strictest kind among the walks that land with it, since it may change what any of them did. From the strictest they are `security`, `precise`, `standard`, `light`.

**A repo's own lists** are in the config, `repos.<name>.security`, `.precise` and `.light`, as paths like those of a scope (Config). There is no way to tell from a file's name alone that others rely on it, so this is where the owner says so.

## Decisions & Alternatives

| Decision | Chosen | Alternatives Considered | Rationale |
|---|---|---|---|
| Who proposes the kind | Rules on paths | Whoever writes the card; a model | Two people who graded the same 30 walks by how much was at stake agreed on 20. A list of paths gives the same answer each time, and the owner can correct it once for all. |
| How many | Four, each with a name | A number of review rounds; a switch for each check | An owner can keep four names apart and say yes to one. |
| When two fit | The one listed first | Both together | A hostile reader also finds what is merely wrong. The owner can choose the other. |
| Where the lists are | The config, which is root's | The repo | An agent works in the repo, and could take its own file off the list. |

## Relies on

- What the rules find on a path (`docs/intent/risk/risk-design.md` § The rules; RISK-010, RISK-016). Pinned by `tests/test_review.py`.
- The lists in the config (`docs/intent/config/config-design.md` § The file; CONFIG-040). Pinned by `tests/test_review.py`.

## References

- `docs/high-level-design.md` § Care follows what is at stake
