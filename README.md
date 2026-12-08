# Fed-Watch

Fed-Watch helps a rates strategist brief the desk after a Federal Open Market Committee (FOMC) release. It highlights wording changes and drafts an interpretation for the analyst to review.

## How v5-lite works

1. The app selects the preceding release of the same type from the [Fed corpus](data/corpus/corpus.csv). [fedwatch/diff.py](fedwatch/diff.py) numbers each changed sentence.
2. [fedwatch/pipeline.py](fedwatch/pipeline.py) sends the latest text, numbered changes, and recent wording history to Claude through MIT Parley. Claude tags each change as hawkish, dovish, or neutral relative to the prior release.
3. [fedwatch/selfcheck.py](fedwatch/selfcheck.py) adds self-check instructions and flags mixed signals, missing changes, failed quote checks, or incomplete output. An analyst reviews the brief and owns the headline call.

## Run locally

On macOS or Linux, use Python 3.11 and a GitHub account with repository access.

```bash
git clone https://github.com/DoubleG1999/fed-watch.git
cd fed-watch
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python server.py
```

Open **http://localhost:8000** and select **v5lite**. Under **Release**, choose **October 28, 2026 · FOMC statement**. The saved brief flags mixed signals. Open **Track changes** or **Download PDF brief**. Then try **December 18, 2024 · FOMC statement**. The model called it hawkish and raised no flag. The reviewer labeled it mixed.

Both examples work without a key. For live generation, copy `.env.example` to `.env`, set `PARLEY_API_KEY`, confirm `PARLEY_BASE_URL` and `PARLEY_MODEL` (and `TAVILY_API_KEY` for v3 web search), and restart: keys are read from `.env` only. Nothing runs on its own: **Run** makes one model call and **Run all rungs** one per rung, each costing money.

## Evaluation

On nine held-out statements, v5-lite found **28/28** labeled changes and passed **89/89** quote checks. It matched **6/9** headlines and flagged **1/3** mixed meetings. Only statements were evaluated. Reproduce the [scorecard](results/holdout/summary.md) offline from the saved responses, into a copy so the frozen results stay untouched.

```bash
cp -r results/holdout scratch/holdout_check
python eval.py --rescore --labels FedWatch_holdout_labels_DRAFT.xlsx --out scratch/holdout_check
```

[Version comparisons and failure analysis](ABLATION.md) · [Corpus setup and refresh](data/README.md) · [Desk impact assumptions](docs/impact_model.xlsx) · [Notes and prompts per version](rungs/)

Each rung's exact prompt is rungs/<rung>/prompt.md; diff two files to see what a rung adds.

The early Streamlit prototypes of v0 to v2 were removed from the tree; they remain in git history (folders `v0/` to `v2/` in commit `f93ed8a`).
