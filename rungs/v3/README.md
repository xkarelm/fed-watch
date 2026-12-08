# v3 - Web search

## Base
v2.

## What it adds
Outside context from the web. A planning call (output limit 4,000 tokens) turns the change list into 3 search queries; code searches Tavily (`TAVILY_API_KEY`; without it, v3 runs with no web sources), downloads the pages, ranks official sources first and keeps up to 4. In "As of release" mode only pages dated before the release are kept (the evaluation always uses it; the app uses it by default, and switches to live web only for a release published in the last 24 hours). Web text is marked as untrusted data, and code checks every web quote against its source. Code: `run_v3`, `fedwatch/websearch.py`.

## What the model receives
Everything v2 receives, plus numbered excerpts of the kept web pages (domain, date, text). System prompt: [`prompt.txt`](prompt.txt) = v2's prompt plus rules for web sources and a "context" field; the search queries come from a separate planning call with [`plan_prompt.txt`](plan_prompt.txt); output limit 8,000 tokens.

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v3 | v2's input + web search results | same as v1; web results filtered to "as of the release date" |

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v3 | 48/48 | 35/43 (81%) | 13/17 | 7 | 173/173 | $0.029 | 21.2 |
| Unseen (9 pairs) | v3 | 28/28 | 23/28 (82%) | 6/9 | 1 | 96/96 | $0.028 | 25.1 |

One run per pair; medians for cost and seconds; source: `results/dev_final/summary.md`, `results/holdout_final/summary.md` (final runs, Dec 8, 2026, with the recent Fed context). Combined scorecard: `results/summary_final.md`; earlier runs without the context: `results/archive/`.

Web search gave no consistent gain over v2 (13/17 vs 14/17 on development, 6/9 vs 5/9 on unseen meetings) and is the slowest rung; it was not carried into the deployed version. In the earlier runs without the recent context it was clearly worse (69% direction, 11/17 calls).
