# v0 - Model only

## Base
None: this is the baseline every later rung has to beat.

## What it adds
Nothing. The model works from memory, which shows what it can say about a release without reading it.

## What the model receives
The release's date and type only, never its text. The system prompt ([`prompt.txt`](prompt.txt)) asks for the same JSON note as the other rungs, as a best prior guess; output limit 4,000 tokens. Code enforces what must hold: confidence Low, no changes, no quotes, and limits say the document was not seen. Code: `run_v0` in `fedwatch/pipeline.py`.

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v0 | the release's date and type only | no documents (training memory may still know the meeting) |

## Result
v0 sees no documents, so it was not re-run for the final runs with the recent Fed context.

| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds |
|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v0 | 0/48 | n/a | 6/17 | 0 | n/a | $0.005 | 5.1 |
| Unseen (9 pairs) | v0 | 0/28 | n/a | 5/9 | 0 | n/a | $0.005 | 5.3 |

One run per pair; medians for cost and seconds; source: `results/dev_v0_json/summary.md`, `results/holdout_v0_json/summary.md`.

v0 originally returned plain text, which the scorer could not read; re-run with the JSON format on Dec 6, 2026. The old development row (0/48 found, 0/17 overall call, $0.008 per note) is kept in the change log of `ABLATION.md` and still appears in the frozen `results/archive/dev/summary.md`.

Changes found is 0 by construction: v0 never sees the text. Its overall call is a guess from the date and the model's general knowledge; for meetings inside the model's training period (the unseen set is 2024), that knowledge may include what the Fed actually did.
