# v4 - Fed archive search

**Base:** v2 (not v3).

## What it adds
Memory. Code searches every Fed document in `data/corpus/` public before the release (BM25; the newest and previous releases excluded): 2 passages for each of up to 6 changes, the best 8 kept. Each passage carries what the Committee did at the next meetings, from the parsed rate path. Code checks every precedent quote.

## What the model sees
| Model sees | Date guard |
|---|---|
| v2's input plus the numbered archive passages with dates and what happened next | context released strictly before the release (press conference: plus the same-day statement); archive documents released before the release; outcomes only from meetings before it |

System prompt: [`prompt.txt`](prompt.txt) (v2's prompt plus rules for archive passages). Output limit 8,000 tokens. Code: `run_v4`, `fedwatch/rag.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 48/48 | 34/43 (79%) | 12/17 | 5 | 174/174 | 0.030 | 13.6 |  |
| New meetings (9 pairs) | 28/28 | 24/28 (86%) | 6/9 | 2 | 96/96 | 0.032 | 13.0 |  |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/` (rate-path fix of Dec 7, 2026 included; earlier runs in `results/archive/`); combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** Exact precedent quotes, but no better verdicts than v2 (12/17 vs 14/17; 6/9 vs 5/9).
