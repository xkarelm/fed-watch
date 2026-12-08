# Fed-Watch: final scorecard

Earlier official results (Dec 7, 2026), before the final runs gave every rung from v1 the recent Fed context. Kept for the record; the official tables are in `results/summary_final.md`.
v4 and v5 were re-run on Dec 7, 2026 after fixing a rate-path bug that sent wrong and post-release outcomes to the archive rungs; v0-v3 and v5-lite don't use the archive, so their original runs stand.

## Development set (14 pairs + 3 controls, one run per pair)

| Rung | Runs | Shifts found | Direction right | Verdict right | Noise (material housekeeping) | Quotes verbatim | $ per note | Seconds | Flagged: mixed pairs / clear pairs | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| v0 | 17 | 0/48 | n/a | 6/17 | 0 | n/a | $0.005 | 5.1 | n/a | `results/dev_v0_json/` |
| v1 | 17 | 45/48 | 36/45 (80%) | 15/17 | 5 | 190/193 | $0.023 | 12.4 | n/a | `results/archive/dev/` |
| v2 | 17 | 48/48 | 33/43 (77%) | 14/17 | 7 | 179/180 | $0.018 | 10.6 | n/a | `results/archive/dev/` |
| v3 | 17 | 48/48 | 31/45 (69%) | 11/17 | 6 | 173/176 | $0.025 | 22.2 | n/a | `results/archive/dev/` |
| v4 | 17 | 48/48 | 37/45 (82%) | 13/17 | 6 | 177/177 | $0.029 | 13.9 | n/a | `results/archive/dev_ragfix/` |
| v5 | 17 | 48/48 | 41/46 (89%) | 17/17 | 4 | 172/172 | $0.041 | 21.5 | 5/5 / 0/12 | `results/archive/dev_ragfix/` |
| v5lite | 17 | 48/48 | 44/47 (94%) | 17/17 | 4 | 178/178 | $0.029 | 19.2 | 5/5 / 0/12 | `results/archive/dev/` |

## Unseen set (9 pairs, frozen agent, one run per pair)

| Rung | Runs | Shifts found | Direction right | Verdict right | Noise (material housekeeping) | Quotes verbatim | $ per note | Seconds | Flagged: mixed pairs / clear pairs | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| v0 | 9 | 0/28 | n/a | 5/9 | 0 | n/a | $0.005 | 5.3 | n/a | `results/holdout_v0_json/` |
| v2 | 9 | 28/28 | 24/27 (89%) | 5/9 | 2 | 89/91 | $0.017 | 9.6 | n/a | `results/archive/holdout/` |
| v4 | 9 | 28/28 | 23/27 (85%) | 5/9 | 3 | 91/91 | $0.024 | 11.4 | n/a | `results/archive/holdout_ragfix/` |
| v5 | 9 | 28/28 | 24/27 (89%) | 5/9 | 1 | 90/90 | $0.025 | 11.1 | 0/3 / 0/6 | `results/archive/holdout_ragfix/` |
| v5lite | 9 | 28/28 | 25/28 (89%) | 6/9 | 2 | 89/89 | $0.019 | 10.7 | 1/3 / 0/6 | `results/archive/holdout/` |

Pairs X1-X3 (dev set only) are artificial controls (voter list rotated only; correct verdict: No material change). Costs assume $2.00 / $10.00 per million input / output tokens; cost and seconds are medians per note.
