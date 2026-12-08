# v5-lite - Self-check on v2 (shipped)

**Base:** v2. The same self-check on v4 is [v5](../v5/README.md).

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" (mixed) when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for the analyst when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium.

## What the model sees
| Model sees | Date guard |
|---|---|
| v2's input (own system prompt) | as v2 |

System prompt: [`prompt.txt`](prompt.txt) = v2's prompt with rules A-F before its output format. Code: `run_v5` (`base="v2"`) in `fedwatch/selfcheck.py`.

## Result
| Set | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| Built on (14 pairs + 3 controls) | 48/48 | 43/48 (90%) | 16/17 | 7 | 176/176 | 0.026 | 13.0 | 4/5 · 0/12 |
| New meetings (9 pairs) | 28/28 | 24/27 (89%) | 7/9 | 1 | 95/95 | 0.025 | 10.8 | 2/3 · 1/6 |

One run per meeting; medians for cost and seconds. Source: `results/dev_final/`, `results/holdout_final/`; combined in [`results/summary_final.md`](../../results/summary_final.md).

**Takeaway:** The best meeting verdicts on both sets (16/17, 7/9) at ~80% of v5's cost. The rules were written on the meetings we built it on, so that result is in-sample. The analyst makes the meeting verdict.
