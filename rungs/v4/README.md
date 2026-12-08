# v4 - RAG (Fed archive)

## Base
v2 (not v3).

## What it adds
Memory. Code searches every Fed document in `data/corpus/` that was public before the release (keyword search, BM25; the newest and previous releases excluded): 2 passages for each of up to 6 changes, the best 8 kept. Each passage carries what the Committee did at the next meeting and over the next three, computed by code from the parsed rate path. Code checks every precedent quote against its passage. Code: `run_v4`, `fedwatch/rag.py`.

## What the model receives
Everything v2 receives, plus the numbered archive passages with their dates and "what happened next". System prompt: [`prompt.txt`](prompt.txt) = v2's prompt plus rules for archive passages and a "precedents" field; output limit 8,000 tokens.

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v4 | 48/48 | 37/45 (82%) | 13/17 | 6 | 177/177 | $0.029 | 13.9 |
| Unseen (9 pairs) | v4 | 28/28 | 23/27 (85%) | 5/9 | 3 | 91/91 | $0.024 | 11.4 |

One run per pair; medians for cost and seconds; source: `results/dev_ragfix/summary.md`, `results/holdout_ragfix/summary.md` (re-run Dec 7, 2026 after fixing a rate-path bug that sent wrong and post-release outcomes to the model; the first runs are kept in `results/dev/` and `results/holdout/`). Combined scorecard: `results/summary_final.md`.

The archive did not improve the overall call compared with v2: 13/17 vs 14/17 on development, 5/9 each on unseen meetings.
