# v2 - Code diff

## Base
v1.

## What it adds
Code does the exact work. It diffs the newest release against the previous one sentence by sentence and numbers every change (C1, C2, ...), notes for each change whether the new wording is new or returning, and how long the old wording had been in place, over the last 3 releases, then checks every quote word for word and that every change id is addressed. If nothing changed, code answers and the model is not called. Note: v1 to v2 changes three things at once (change list, wording history, and the newest text plus the change list instead of the previous full text).

## What the model receives
The newest release's full text plus the numbered change list with wording-history notes; not the previous release's full text. System prompt: [`prompt.txt`](prompt.txt); output limit 8,000 tokens. Code: `run_v2`, `fedwatch/diff.py`.

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v2 | 48/48 | 33/43 (77%) | 14/17 | 7 | 179/180 | $0.018 | 10.6 |
| Unseen (9 pairs) | v2 | 28/28 | 24/27 (89%) | 5/9 | 2 | 89/91 | $0.017 | 9.6 |

One run per pair; medians for cost and seconds; source: `results/dev/summary.md`, `results/holdout/summary.md`.
