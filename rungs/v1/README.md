# v1 - Documents

## Base
v0.

## What it adds
The documents and a detailed prompt: use only the documents, quote exact words, tag every change hawkish / dovish / neutral relative to the previous release, answer as a JSON note. The model has to find the changes by reading.

## What the model receives
The full text of the newest release, the previous one and up to two earlier ones of the same type, with the system prompt in [`prompt.txt`](prompt.txt); output limit 8,000 tokens. Code checks the note's quotes, for scoring only. Code: `run_v1`.

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v1 | 45/48 | 36/45 (80%) | 15/17 | 5 | 190/193 | $0.023 | 12.4 |
| Unseen (9 pairs) | v1 | not run on this set | | | | | | |

One run per pair; medians for cost and seconds; source: `results/dev/summary.md`, `results/holdout/summary.md`.
