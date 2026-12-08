# v5 - Self-check (on v4)

## Base
v4 (code diff + Fed archive). The same self-check on v2 is [v5-lite](../v5lite/README.md), the deployed version.

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for analyst review when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium. The model's own review reasons are shown but do not trigger the flag.

## What the model receives
The same input as v4. System prompt: [`prompt.txt`](prompt.txt) = v4's prompt with the self-check rules A-F inserted before its output format. Code: `run_v5`.

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v5 | v4's input (own prompt with the self-check) | as v4 |

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged: mixed · clear |
|---|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v5 | 48/48 | 39/47 (83%) | 14/17 | 7 | 175/175 | $0.032 | 14.1 | 3/5 · 1/12 |
| Unseen (9 pairs) | v5 | 27/28 | 24/27 (89%) | 6/9 | 2 | 83/83 | $0.032 | 12.5 | 2/3 · 1/6 |

One run per pair; medians for cost and seconds; source: `results/dev_final/summary.md`, `results/holdout_final/summary.md` (final runs, Dec 8, 2026, with the recent Fed context). Combined scorecard: `results/summary_final.md`; earlier runs without the context: `results/archive/`.

The rules were written while studying the development set. In the final runs v5 got 14/17 on development (17/17 in the earlier run) and 6/9 on unseen meetings, the same as its base rung v4. v5-lite gets better results for less, so it is the version we ship.
