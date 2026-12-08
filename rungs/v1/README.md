# v1 - Documents

**Base:** v0.

## What it adds
The documents and a detailed prompt: use only the documents, quote exact words, tag every change hawkish / dovish / neutral relative to the previous release, answer as a JSON note. The model finds the changes by reading.

## What the model sees
| Model sees | Date guard |
|---|---|
| newest + previous same-type release and up to two earlier ones (full texts), plus recent Fed context: the latest release of each other type published before it, whole documents of at most ~3,000 words each | context released strictly before the release (press conference: plus the same-day statement) |

System prompt: [`prompt.txt`](prompt.txt). Output limit 8,000 tokens. Code checks quotes for scoring only. Code: `run_v1` in `fedwatch/pipeline.py`, context from `fedwatch/context.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 44/48 | 34/44 (77%) | 15/17 | 4 | 179/181 | 0.040 | 13.7 |  |
| New meetings (9 pairs) | 22/28 | 17/22 (77%) | 5/9 | 2 | 89/89 | 0.039 | 13.5 |  |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/`; combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** It misses changes (44/48, 22/28) and, with the recent context, is the most expensive rung ($0.040 a note).
