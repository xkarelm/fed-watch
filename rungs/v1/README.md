# v1 - Documents

## Base
v0.

## What it adds
The documents and a detailed prompt: use only the documents, quote exact words, tag every change hawkish / dovish / neutral relative to the previous release, answer as a JSON note. The model has to find the changes by reading.

## What the model receives
The full text of the newest release, the previous one and up to two earlier ones of the same type, plus the recent Fed context (the latest release of each other type published before it, whole documents of at most ~3,000 words each, from `fedwatch/context.py`), with the system prompt in [`prompt.txt`](prompt.txt); output limit 8,000 tokens. Code checks the note's quotes, for scoring only. Code: `run_v1`.

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v1 | newest + previous same-type release (full texts) + recent Fed context: whole documents, max ~3,000 words each, cut at sentence ends | context released strictly before the release (press conference: plus the same-day statement) |

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v1 | 44/48 | 34/44 (77%) | 15/17 | 4 | 179/181 | $0.040 | 13.7 |
| Unseen (9 pairs) | v1 | 22/28 | 17/22 (77%) | 5/9 | 2 | 89/89 | $0.039 | 13.5 |

One run per pair; medians for cost and seconds; source: `results/dev_final/summary.md`, `results/holdout_final/summary.md` (final runs, Dec 8, 2026, with the recent Fed context). Combined scorecard: `results/summary_final.md`; earlier runs without the context: `results/archive/`.

Before the final runs v1 saw only the same-type releases (45/48 found, 15/17 calls, $0.023 a note on development). The recent context nearly doubles its cost and did not change its call.
