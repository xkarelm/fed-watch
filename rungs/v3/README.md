# v3 - Web search

## Base
v2.

## What it adds
Outside context from the web. A planning call (output limit 4,000 tokens) turns the change list into 3 search queries; code searches Tavily (`TAVILY_API_KEY`; without it, v3 runs with no web sources), downloads the pages, ranks official sources first and keeps up to 4. In "As of release" mode only pages dated before the release are kept (the evaluation always uses it; the app uses it for every release except the newest of each type). Web text is marked as untrusted data, and code checks every web quote against its source. Code: `run_v3`, `fedwatch/websearch.py`.

## What the model receives
Everything v2 receives, plus numbered excerpts of the kept web pages (domain, date, text). System prompt: [`prompt.txt`](prompt.txt) = v2's prompt plus rules for web sources and a "context" field; the search queries come from a separate planning call with [`plan_prompt.txt`](plan_prompt.txt); output limit 8,000 tokens.

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v3 | 48/48 | 31/45 (69%) | 11/17 | 6 | 173/176 | $0.025 | 22.2 |
| Unseen (9 pairs) | v3 | not run on this set | | | | | | |

One run per pair; medians for cost and seconds; source: `results/dev/summary.md`, `results/holdout/summary.md`.

Web search lowered the overall call (11/17 vs 14/17 for v2); it was not carried into the deployed version.
