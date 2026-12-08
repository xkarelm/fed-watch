# v5 - Self-check (on v4)

## Base
v4 (code diff + Fed archive). The same self-check on v2 is [v5-lite](../v5lite/README.md), the deployed version.

## What it adds
Two layers, in `fedwatch/selfcheck.py`. (1) A self-check in the prompt, rules A-F: vote-tally changes alone are neutral; uncertainty wording alone is neutral; every tag is relative to the previous release; lean "Neutral" when material changes point both ways; "High" confidence only if all material changes agree; add a review key. (2) An escalation check in code: the note is flagged for analyst review when it is cut off or unreadable, a quote is not exact, a code-found change is not addressed, or the lean is Neutral with material changes; a flagged note's confidence is capped at Medium. The model's own review reasons are shown but do not trigger the flag.

## What the model receives
The same input as v4. System prompt: [`prompt.txt`](prompt.txt) = v4's prompt with the self-check rules A-F inserted before its output format. Code: `run_v5`.

## Result
| Set | Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged: mixed · clear |
|---|---|---|---|---|---|---|---|---|---|
| Development (14 pairs + 3 controls) | v5 | 48/48 | 41/46 (89%) | 17/17 | 4 | 172/172 | $0.041 | 21.5 | 5/5 · 0/12 |
| Unseen (9 pairs) | v5 | 28/28 | 24/27 (89%) | 5/9 | 1 | 90/90 | $0.025 | 11.1 | 0/3 · 0/6 |

One run per pair; medians for cost and seconds; source: `results/dev_ragfix/summary.md`, `results/holdout_ragfix/summary.md` (re-run Dec 7, 2026 after the rate-path fix, see [v4](../v4/README.md)). Combined scorecard: `results/summary_final.md`.

The rules were written while studying the development set, so the development gain (17/17) is in-sample; on unseen meetings v5 matches its base rung (v4 5/9). v5-lite gets the same or better results for less, so it is the version we ship.
