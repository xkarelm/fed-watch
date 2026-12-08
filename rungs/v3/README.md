# v3 - Web search

**Base:** v2.

## What it adds
Outside context from the web. A planning call turns the change list into 3 search queries; code searches Tavily, downloads the pages, ranks official sources first and keeps up to 4. Web text is marked as untrusted data, and code checks every web quote against its source. The evaluation always searches "as of release"; the app does too, unless the release came out in the last 24 hours.

## What the model sees
| Model sees | Date guard |
|---|---|
| v2's input plus numbered excerpts of the kept web pages | context released strictly before the release (press conference: plus the same-day statement); web pages dated before the release |

System prompt: [`prompt.txt`](prompt.txt) (v2's prompt plus rules for web sources); queries from [`plan_prompt.txt`](plan_prompt.txt). Output limit 8,000 tokens. Code: `run_v3`, `fedwatch/websearch.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 48/48 | 35/43 (81%) | 13/17 | 7 | 173/173 | 0.029 | 21.2 |  |
| New meetings (9 pairs) | 28/28 | 23/28 (82%) | 6/9 | 1 | 96/96 | 0.028 | 25.1 |  |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/`; combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** No consistent gain over v2 (13/17 vs 14/17; 6/9 vs 5/9) and the slowest rung. Dropped.
