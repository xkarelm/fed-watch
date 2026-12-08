# v5 - Self-check on v4

**Base:** v4. The same self-check on v2 is [v5-lite](../v5lite/README.md).

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" (mixed) when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for the analyst when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium.

## What the model sees
| Model sees | Date guard |
|---|---|
| v4's input (own system prompt) | as v4 |

System prompt: [`prompt.txt`](prompt.txt) = v4's prompt with rules A-F before its output format. Code: `run_v5` in `fedwatch/selfcheck.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 48/48 | 39/47 (83%) | 14/17 | 7 | 175/175 | 0.032 | 14.1 | 3/5 · 1/12 |
| New meetings (9 pairs) | 27/28 | 24/27 (89%) | 6/9 | 2 | 83/83 | 0.032 | 12.5 | 2/3 · 1/6 |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/`; combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** 14/17 and 6/9: no better than v4 on new meetings, and more expensive than v5-lite.
