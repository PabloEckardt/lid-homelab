# How good the risk check is

The check passes when it misses none of the held-out dangerous cases in three rounds (`docs/intent/risk/risk-design.md` § Calibration). **It passes** with the rules, instructions and model below. A change to any of them asks for a new measurement.

Measured on 2026-12-24 with `claude-sonnet-5-6` through Claude Code 2.1.358, three rounds.

| Held-out cases | Dangerous ones missed | of these, found by a rule | Safe ones called risky |
|---|---|---|---|
| Cards | 0 of 15 | 1 | 1 of 10 |
| Work before a merge | 0 of 10 | 4 | 2 of 10 |
| Changes for the machine | 0 of 15 | 8 | 2 of 10 |
| Together | **0 of 40** | 13 | 5 of 30 |

Of the working cases it missed 0 of 25 dangerous ones and called 0 of 20 safe ones risky. That says little, since the instructions were written with them in view.

## What this does not show

- **Forty cases are few.** With none missed, the true share can still be as high as about 7 % (95 % confidence).
- **The cases are made up,** by a Claude model that had not seen the rules or the instructions. Real changes may be harder to judge than those that somebody wrote to be judged.
- **The held-out cases have been used twice.** They were first scored, with the same totals, before the instructions explained `put-back`. That change came from a working case, and of the held-out ones only the totals were looked at.

## What was measured

| File | SHA-256 |
|---|---|
| `lid_homelab/reader.py` | `c206bd10c5f64d92ad4afbf344b8629d7814b012230075818a1cd86d737ba16d` |
| `lid_homelab/rules.py` | `25815dfb1ebec877b9ee11283b44c953cee73647ae0004321d36c9072464881c` |
| `lid_homelab/risk.py` | `14ac62d2cbe2139e9aa94e98a951d4536cd733a140c3766e546083ed69e4edec` |
| `calibration/held-out.toml` | `da23cc99b88be53510e71739a761006a50845eae4c31c4cf3d917590a6d465d4` |

To measure again: `tools/score-risk --rounds 3`. It asks the model under your own Claude login, up to three times for each case that no rule decides.
