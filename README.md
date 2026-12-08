# Fed-Watch

Fed-Watch reads each FOMC release next to the previous release of the same type. Code finds every changed sentence, and the model tags each change hawkish, dovish or neutral relative to the previous release. The analyst reviews the brief and makes the call. The shipped version is **v5-lite**.

[Deck (PDF)](docs/FedWatch_deck_final.pdf) · Video: *link to come*

## Architecture

```
download        data/download_fed.py -> data/corpus/ (336 statements, minutes, press conferences)
  -> code diff + wording history     numbered changed sentences   (fedwatch/diff.py, pipeline.py)
  -> model                           tags each change vs previous (rungs/<rung>/prompt.txt)
  -> quote/coverage checks           code verifies every quote and change, flags mixed calls
     + self-check                    (fedwatch/selfcheck.py)
  -> brief                           app, PDF or Markdown         (server.py, web/, fedwatch/report.py)
```

```
v0 -> v1 -> v2 -+-> v3              (dropped)
                +-> v4 -> v5
                +-> v5-lite         (shipped)
```

- [v0](rungs/v0/): model only. It sees the release's date and type, never its text.
- [v1](rungs/v1/): + the full release texts.
- [v2](rungs/v2/): + code diff. The model receives the numbered changes; code checks quotes and coverage.
- [v3](rungs/v3/): v2 + web search (Tavily). Dropped: it made calls worse.
- [v4](rungs/v4/): v2 + Fed archive retrieval (BM25), with what the Committee did next.
- [v5](rungs/v5/): v4 + self-check rules in the prompt + escalation flag in code.
- [v5-lite](rungs/v5lite/): v2 + the same self-check. Shipped.

**Prompts.** Each rung's system prompt is plain text in `rungs/<rung>/prompt.txt`, sent exactly as written. `diff rungs/v2/prompt.txt rungs/v5lite/prompt.txt` shows what the self-check adds.

## Setup

```bash
git clone https://github.com/xkarelm/fed-watch.git && cd fed-watch
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add your keys; never commit .env
```

API keys go in `.env`:
- `PARLEY_API_KEY` is for the model (Claude via MIT Parley, course-provided).
- `TAVILY_API_KEY` is only for v3's web search. [Tavily](https://tavily.com) has a free tier: sign up and copy the key into `.env`.

Every other rung, the eval rescore and the tests run without a Tavily key. The app runs in mock mode with no keys at all.

## Usage

```bash
python server.py                                     # app at http://localhost:8000 (--port 8010 if busy)
python eval.py --dry-run                             # free wiring check with a mock model
python eval.py --rungs v5lite --out scratch/run1     # live run on the dev set (paid)
cp -r results/holdout scratch/check                  # rescore saved runs for free (dev: results/dev
python eval.py --rescore --labels unseen_labels.xlsx \
               --out scratch/check                   #   with --labels dev_labels.xlsx)
python tests/test_rate_path.py                       # rate-path tests
```

In the app, pick a release and a rung. Saved runs load instantly. **Run** makes one model call (paid). **Download PDF brief** and **Markdown** export the brief.

## Results

From [`results/summary_final.md`](results/summary_final.md): one run per pair. Cost ($ per note) and seconds are medians per note. Flagged = mixed meetings flagged / clear meetings flagged.

| Dev (14 + 3 controls) | Changes found | Direction right | Overall call | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|
| v0 | 0/48 | n/a | 6/17 | n/a | 0.005 | 5.1 | |
| v1 | 45/48 | 36/45 (80%) | 15/17 | 190/193 | 0.023 | 12.4 | |
| v2 | 48/48 | 33/43 (77%) | 14/17 | 179/180 | 0.018 | 10.6 | |
| v3 | 48/48 | 31/45 (69%) | 11/17 | 173/176 | 0.025 | 22.2 | |
| v4 | 48/48 | 37/45 (82%) | 13/17 | 177/177 | 0.029 | 13.9 | |
| v5 | 48/48 | 41/46 (89%) | 17/17 | 172/172 | 0.041 | 21.5 | 5/5 · 0/12 |
| **v5-lite** | **48/48** | **44/47 (94%)** | **17/17** | **178/178** | **0.029** | **19.2** | **5/5 · 0/12** |

| Unseen (9 pairs) | Changes found | Direction right | Overall call | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|
| v0 | 0/28 | n/a | 5/9 | n/a | 0.005 | 5.3 | |
| v2 | 28/28 | 24/27 (89%) | 5/9 | 89/91 | 0.017 | 9.6 | |
| v4 | 28/28 | 23/27 (85%) | 5/9 | 91/91 | 0.024 | 11.4 | |
| v5 | 28/28 | 24/27 (89%) | 5/9 | 90/90 | 0.025 | 11.1 | 0/3 · 0/6 |
| **v5-lite** | **28/28** | **25/28 (89%)** | **6/9** | **89/89** | **0.019** | **10.7** | **1/3 · 0/6** |

v4 and v5 were re-run after fixing a rate-path bug. The bug sent wrong outcomes, and outcomes from after the release (look-ahead), to the archive rungs. More detail: [ABLATION.md](ABLATION.md) · [results/README.md](results/README.md).

## Limits

- The unseen set is only 9 meetings.
- The 2024 meetings may be in the model's training memory: v0 gets 5/9 calls without seeing the text.
- The flag caught 1 of 3 mixed unseen meetings.
- Minutes and press conferences run in the app but are not evaluated.
- The analyst makes the call.

## Repo map

| Path | Contents |
|---|---|
| `fedwatch/` | agent: diff, pipeline, self-check, archive retrieval, web search, model call, PDF brief |
| `rungs/` | one folder per rung: `README.md` (notes and results) and `prompt.txt` |
| `server.py`, `web/` | local app (standard library server and plain JS) |
| `eval.py` | evaluation and free rescoring |
| `data/` | corpus, answer keys (`labels/`), saved demo runs, downloader |
| `results/` | saved runs and scores; `summary_final.md` has the official tables |
| `docs/` | deck (PPTX and PDF), impact model |
| `tests/` | rate-path tests |

Team: Sacha Elalouf · Karel Moryoussef · Ana Cioata · Ghadi Ghaddaf
