# v0 - Model only

**Base:** none: the baseline every later rung has to beat.

## What it adds
Nothing. The model works from memory, which shows what it can say about a release without reading it.

## What the model sees
| Model sees | Date guard |
|---|---|
| the release's date and type only, never its text | no documents (training memory may still know the meeting) |

System prompt: [`prompt.txt`](prompt.txt): the same JSON note as the other rungs, as a best prior guess; code enforces confidence Low, no changes, no quotes. Output limit 4,000 tokens. Code: `run_v0` in `fedwatch/pipeline.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 0/48 | n/a | 6/17 | 0 | n/a | 0.005 | 5.1 |  |
| New meetings (9 pairs) | 0/28 | n/a | 5/9 | 0 | n/a | 0.005 | 5.3 |  |

One run per meeting; medians for cost and seconds. Source: `results/dev_v0_json/`, `results/holdout_v0_json/` (v0 sees no documents, so it was not re-run with the recent context); combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** Changes found is 0 by construction. The verdict is a guess from the date; for 2024 meetings the model may remember what the Fed did, which is why it gets 5/9 new meetings.
