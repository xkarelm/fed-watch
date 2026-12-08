# Fed-Watch: final scorecard

Official results. v0 comes from `results/*_v0_json/` (v0 sees no documents, so it was not re-run). v1-v5lite come from the final runs in `results/*_final/`: every rung from v1 also gets the latest published release of each other type (statement, minutes, press conference) before the release (v1: the documents; v2 and up: the top 2 passages per change). Earlier runs without that context are in `results/archive/` (scorecard: `results/archive/summary_before_context.md`).

## Development set (14 pairs + 3 controls, one run per pair)

| Rung | Runs | Shifts found | Direction right | Verdict right | Noise (material housekeeping) | Quotes verbatim | $ per note | Seconds | Flagged: mixed pairs / clear pairs | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| v0 | 17 | 0/48 | n/a | 6/17 | 0 | n/a | $0.005 | 5.1 | n/a | `results/dev_v0_json/` |
| v1 | 17 | 44/48 | 34/44 (77%) | 15/17 | 4 | 179/181 | $0.040 | 13.7 | n/a | `results/dev_final/` |
| v2 | 17 | 48/48 | 33/43 (77%) | 14/17 | 6 | 175/176 | $0.022 | 10.9 | n/a | `results/dev_final/` |
| v3 | 17 | 48/48 | 35/43 (81%) | 13/17 | 7 | 173/173 | $0.029 | 21.2 | n/a | `results/dev_final/` |
| v4 | 17 | 48/48 | 34/43 (79%) | 12/17 | 5 | 174/174 | $0.030 | 13.6 | n/a | `results/dev_final/` |
| v5 | 17 | 48/48 | 39/47 (83%) | 14/17 | 7 | 175/175 | $0.032 | 14.1 | 3/5 / 1/12 | `results/dev_final/` |
| v5lite | 17 | 48/48 | 43/48 (90%) | 16/17 | 7 | 176/176 | $0.026 | 13.0 | 4/5 / 0/12 | `results/dev_final/` |

## New meetings (holdout): 9 pairs, labeled before testing, never used to tune the agent, one run per pair

| Rung | Runs | Shifts found | Direction right | Verdict right | Noise (material housekeeping) | Quotes verbatim | $ per note | Seconds | Flagged: mixed pairs / clear pairs | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| v0 | 9 | 0/28 | n/a | 5/9 | 0 | n/a | $0.005 | 5.3 | n/a | `results/holdout_v0_json/` |
| v1 | 9 | 22/28 | 17/22 (77%) | 5/9 | 2 | 89/89 | $0.039 | 13.5 | n/a | `results/holdout_final/` |
| v2 | 9 | 28/28 | 24/27 (89%) | 5/9 | 3 | 93/93 | $0.024 | 10.7 | n/a | `results/holdout_final/` |
| v3 | 9 | 28/28 | 23/28 (82%) | 6/9 | 1 | 96/96 | $0.028 | 25.1 | n/a | `results/holdout_final/` |
| v4 | 9 | 28/28 | 24/28 (86%) | 6/9 | 2 | 96/96 | $0.032 | 13.0 | n/a | `results/holdout_final/` |
| v5 | 9 | 27/28 | 24/27 (89%) | 6/9 | 2 | 83/83 | $0.032 | 12.5 | 2/3 / 1/6 | `results/holdout_final/` |
| v5lite | 9 | 28/28 | 24/27 (89%) | 7/9 | 1 | 95/95 | $0.025 | 10.8 | 2/3 / 1/6 | `results/holdout_final/` |

Pairs X1-X3 (dev set only) are artificial controls (voter list rotated only; correct verdict: No material change). Costs assume $2.00 / $10.00 per million input / output tokens; cost and seconds are medians per note.
Final runs (v1-v5lite, both sets): $4.91 in total.
