# Results

One folder per evaluation run (`eval.py --out`); each has `runs.jsonl` (saved model responses), `scores.csv` and `summary.md`.

- `dev_final/` and `holdout_final/`: final runs of v1-v5lite on the meetings we built it on (`dev`) and the new meetings (`holdout`), Dec 8, 2026 (156 notes, $4.91). Every rung from v1 gets the recent Fed context: the latest published release of each other type before the release (`fedwatch/context.py`).
- `dev_v0_json/` and `holdout_v0_json/`: v0 with the same JSON note format as the other rungs. v0 sees no documents, so it was not re-run.
- `summary_final.md`: the official tables, built by `python3 results/build_summary.py` from the folders above.
- `archive/`: earlier runs without the recent context, moved here unchanged: `dev/` and `holdout/` (original runs of every rung), `dev_ragfix/` and `holdout_ragfix/` (v4 and v5 re-run after the rate-path fix), and their scorecard `summary_before_context.md`.
