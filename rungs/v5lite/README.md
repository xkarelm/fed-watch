# v5-lite - Self-check (on v2), deployed

## Base
v2 (code diff, no archive). The same self-check on v4 is [v5](../v5/README.md).

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for analyst review when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium. The model's own review reasons are shown but do not trigger the flag.

## What the model receives
The same input as v2. System prompt: [`prompt.txt`](prompt.txt) = v2's prompt with the self-check rules A-F inserted before its output format. Code: `run_v5` (`base="v2"`).

## What it can see
| Rung | Model sees | Date guard |
|---|---|---|
| v5-lite | v2's input (own prompt with the self-check) | as v2 |

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged: mixed · clear |
|---|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v5-lite | 48/48 | 43/48 (90%) | 16/17 | 7 | 176/176 | $0.026 | 13.0 | 4/5 · 0/12 |
| Unseen (9 pairs) | v5-lite | 28/28 | 24/27 (89%) | 7/9 | 1 | 95/95 | $0.025 | 10.8 | 2/3 · 1/6 |

One run per pair; medians for cost and seconds; source: `results/dev_final/summary.md`, `results/holdout_final/summary.md` (final runs, Dec 8, 2026, with the recent Fed context). Combined scorecard: `results/summary_final.md`; earlier runs without the context: `results/archive/`.

v5-lite is the shipped version and the most accurate rung on both sets in the final runs: 16/17 overall calls on development and 7/9 on unseen meetings (v5: 14/17 and 6/9), at $0.025-0.026 a note vs $0.032 for v5. The rules were written while studying the development set, so the development result is in-sample. The analyst makes the headline call, especially on flagged meetings.
