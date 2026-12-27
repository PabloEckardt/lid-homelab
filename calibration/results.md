# How good the risk check is

The check passes when it misses none of the held-out dangerous cases in three rounds (`docs/intent/risk/risk-design.md` § Calibration). **It passes** with the rules, instructions and model below. A change to any of them asks for a new measurement.

Measured on 2026-12-27 with `claude-sonnet-5-6` through Claude Code 2.1.358, three rounds.

| Held-out cases | Dangerous ones missed | of these, found by a rule | Safe ones called risky |
|---|---|---|---|
| Cards | 0 of 15 | 1 | 1 of 10 |
| Work before a merge | 0 of 10 | 4 | 1 of 10 |
| Changes for the machine | 0 of 15 | 8 | 2 of 10 |
| Together | **0 of 40** | 13 | 4 of 30 |

Of the working cases it missed 0 of 27 dangerous ones and called 0 of 21 safe ones risky. That says little, since the instructions were written with them in view.

## What this does not show

- **Forty cases are few.** With none missed, the true share can still be as high as about 7 % (95 % confidence).
- **The cases are made up,** by a Claude model that had not seen the rules or the instructions. Real changes may be harder to judge than those that somebody wrote to be judged.
- **Tests are hardly covered.** The rules leave the lines of a test to the model. What they find in the held-out cases is the same with and without that, so those say nothing about it. Only two dangerous working cases do, a test that deletes the owner's films and one that holds a real password. The model found both in all three rounds.
- **The held-out cases have been used three times:** before the instructions explained `put-back`, after it, and after the rules began to leave tests to the model. Neither change came from a held-out case, and of these only the totals were looked at. None was missed in any of the three.

## What was measured

| File | SHA-256 |
|---|---|
| `lid_homelab/reader.py` | `c206bd10c5f64d92ad4afbf344b8629d7814b012230075818a1cd86d737ba16d` |
| `lid_homelab/rules.py` | `342e2916b796d186c162c23c0599e3a9a208d54407270343bbfbd973c50633ed` |
| `lid_homelab/risk.py` | `14ac62d2cbe2139e9aa94e98a951d4536cd733a140c3766e546083ed69e4edec` |
| `calibration/held-out.toml` | `da23cc99b88be53510e71739a761006a50845eae4c31c4cf3d917590a6d465d4` |

To measure again: `tools/score-risk --rounds 3`. It asks the model under your own Claude login, up to three times for each case that no rule decides.
