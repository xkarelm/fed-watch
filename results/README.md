# Results

One folder per evaluation run (`eval.py --out`); each has `runs.jsonl` (saved model responses), `scores.csv` and `summary.md`.

- `dev/` and `holdout/`: original runs of every rung on the development and unseen (held-out) sets; frozen.
- `dev_v0_json/` and `holdout_v0_json/`: fair v0 re-run with the same JSON note format as the other rungs.
- `dev_ragfix/` and `holdout_ragfix/`: v4 and v5 re-run after the rate-path fix (correct outcomes, no post-release meetings).
- `summary_final.md`: the official tables, combining the folders above.
