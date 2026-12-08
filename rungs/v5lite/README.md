# v5-lite - Self-check (on v2), deployed

## Base
v2 (code diff, no archive). The same self-check on v4 is [v5](../v5/README.md).

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for analyst review when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium. The model's own review reasons are shown but do not trigger the flag.

## What the model receives
The same input as v2. System prompt: [`prompt.txt`](prompt.txt) = v2's prompt with the self-check rules A-F inserted before its output format. Code: `run_v5` (`base="v2"`).

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged: mixed · clear |
|---|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v5-lite | 48/48 | 44/47 (94%) | 17/17 | 4 | 178/178 | $0.029 | 19.2 | 5/5 · 0/12 |
| Unseen (9 pairs) | v5-lite | 28/28 | 25/28 (89%) | 6/9 | 2 | 89/89 | $0.019 | 10.7 | 1/3 · 0/6 |

One run per pair; medians for cost and seconds; source: `results/dev/summary.md`, `results/holdout/summary.md`. Combined scorecard: `results/summary_final.md`.

v5-lite is the shipped version. On unseen meetings it got the overall call right 6/9 times vs 5/9 for v5, and 25/28 directions vs 24/27, at $0.019 vs $0.025 a note (about 75% of the cost; about 70% on development, $0.029 vs $0.041). The rules were written while studying the development set, so the development gain (17/17 for both) is in-sample; on unseen meetings both are within one meeting of their base rungs (v2 5/9, v4 5/9). The analyst makes the headline call, especially on flagged meetings.
