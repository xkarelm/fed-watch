# v4 - RAG (Fed archive)

## Base
v2 (not v3).

## What it adds
Memory. Code searches every Fed document in `data/corpus/` that was public before the release (keyword search, BM25; the newest and previous releases excluded): 2 passages for each of up to 6 changes, the best 8 kept. Each passage carries what the Committee did at the next meeting and over the next three, computed by code from the parsed rate path. Code checks every precedent quote against its passage. Code: `run_v4`, `fedwatch/rag.py`.

## What the model receives
Everything v2 receives, plus the numbered archive passages with their dates and "what happened next". System prompt: [`prompt.txt`](prompt.txt) = v2's prompt plus rules for archive passages and a "precedents" field; output limit 8,000 tokens.

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v4 | v2's input + Fed archive passages (BM25) + what the Committee did next | same as v1; archive documents released before the release; outcomes only from meetings before it |

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v4 | 48/48 | 34/43 (79%) | 12/17 | 5 | 174/174 | $0.030 | 13.6 |
| Unseen (9 pairs) | v4 | 28/28 | 24/28 (86%) | 6/9 | 2 | 96/96 | $0.032 | 13.0 |

One run per pair; medians for cost and seconds; source: `results/dev_final/summary.md`, `results/holdout_final/summary.md` (final runs, Dec 8, 2026, with the recent Fed context). Combined scorecard: `results/summary_final.md`; earlier runs without the context: `results/archive/`.

The archive did not improve the overall call compared with v2: 12/17 vs 14/17 on development, 6/9 vs 5/9 on unseen meetings. v4 and v5 use the rate-path fix of Dec 7, 2026; the runs before and after the fix are in `results/archive/`.
