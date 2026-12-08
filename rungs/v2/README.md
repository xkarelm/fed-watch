# v2 - Code diff

**Base:** v1.

## What it adds
Code does the exact work: it diffs the newest release against the previous one sentence by sentence, numbers every change (C1, C2, ...), notes whether each wording is new, returning or long-standing over the last 3 releases, then checks every quote word for word and that every change is addressed. If nothing changed, code answers and the model is not called.

## What the model sees
| Model sees | Date guard |
|---|---|
| newest release + numbered code diff with wording history (not the previous full text), plus recent Fed context: the top 2 passages per change from the latest release of each other type published before it | context released strictly before the release (press conference: plus the same-day statement) |

System prompt: [`prompt.txt`](prompt.txt). Output limit 8,000 tokens. Code: `run_v2` in `fedwatch/pipeline.py`, `fedwatch/diff.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 48/48 | 33/43 (77%) | 14/17 | 6 | 175/176 | 0.022 | 10.9 |  |
| New meetings (9 pairs) | 28/28 | 24/27 (89%) | 5/9 | 3 | 93/93 | 0.024 | 10.7 |  |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/`; combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** Every change found on both sets, and cheaper than v1. v1 to v2 changes three things at once (change list, wording history, no previous full text).
