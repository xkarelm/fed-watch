# Fed-Watch

Fed-Watch reads each FOMC release next to the previous release of the same type. Code finds every changed sentence, and the model tags each change hawkish, dovish or neutral relative to the previous release. The analyst reviews the brief and makes the call. The shipped version is **v5-lite**.

[Deck (PDF)](docs/FedWatch_deck_final.pdf) · [1-slide pitch (PDF)](docs/FedWatch_pitch.pdf) · Video: *link to come*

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
- [v1](rungs/v1/): + the full release texts, and the recent Fed context (below).
- [v2](rungs/v2/): + code diff. The model receives the numbered changes; code checks quotes and coverage.
- [v3](rungs/v3/): v2 + web search (Tavily). Dropped: no consistent gain, and the slowest rung.
- [v4](rungs/v4/): v2 + Fed archive retrieval (BM25), with what the Committee did next.
- [v5](rungs/v5/): v4 + self-check rules in the prompt + escalation flag in code.
- [v5-lite](rungs/v5lite/): v2 + the same self-check. Shipped.

**Recent Fed context.** Every rung from v1 also gets the latest release of each other type (statement, minutes, press conference) published before the release: for a statement, the latest minutes and press conference; for minutes, that meeting's statement and press conference; for a press conference, the same-day statement (2:00 p.m., before the 2:30 p.m. press conference) and the latest minutes. One function selects it (`fedwatch/context.py`). It is background only: the call stays relative to the previous release of the same type.

### What each rung can see

| Rung | Model sees | Date guard |
|---|---|---|
| v0 | the release's date and type only | no documents (training memory may still know the meeting) |
| v1 | newest + previous same-type release + up to 2 earlier ones (full texts) + recent Fed context: whole documents, max ~3,000 words each, cut at sentence ends | context released strictly before the release (press conference: plus the same-day statement) |
| v2 | newest release + numbered code diff with wording history (last 3 releases) + recent Fed context: top 2 BM25 passages per change | same as v1 |
| v3 | v2's input + web search results | same as v1; web results filtered to "as of the release date" |
| v4 | v2's input + Fed archive passages (BM25) + what the Committee did next | same as v1; archive documents released before the release; outcomes only from meetings before it |
| v5 | v4's input (own prompt with the self-check) | as v4 |
| v5-lite | v2's input (own prompt with the self-check) | as v2 |

For minutes and press conferences, the user message also tells the model the market already knows that meeting's statement, so the lean reflects what is new; statements are unaffected (prompts byte-identical) and remain the only evaluated release type.

Tests: `tests/test_recent_context.py` checks that no context document is dated on or after the release, for every labeled statement in both sets and every release in the corpus.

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

Every other rung, the eval rescore and the tests run without a Tavily key. With no keys the app still opens: saved runs load, and Run returns placeholder output (mock mode).

## Usage

```bash
python server.py                                     # app at http://localhost:8000 (--port 8010 if busy)
python eval.py --dry-run                             # free wiring check with a mock model
python eval.py --rungs v5lite --out scratch/run1     # live run on the built-on set (paid)
cp -r results/holdout_final scratch/check            # rescore saved runs for free (dev: results/dev_final
python eval.py --rescore --labels unseen_labels.xlsx \
               --out scratch/check                   #   with --labels dev_labels.xlsx)
python tests/test_rate_path.py                       # rate-path tests
python tests/test_recent_context.py                  # recent-context date guard
```

In the app, pick a release and a rung. Saved runs load instantly. **Run** makes one model call (paid). **Download PDF brief** and **Markdown** export the brief.

## Results

From [`results/summary_final.md`](results/summary_final.md): one run per pair; final runs with the recent Fed context for every rung from v1 (v0 from `results/*_v0_json/`). Cost ($ per note) and seconds are medians per note. Flagged = mixed meetings flagged / clear meetings flagged.

The video was recorded on an earlier run (6 of 9 calls); final numbers are here.

| Built on (14 pairs + 3 controls) | Changes found | Each change tagged right | Meeting verdict right | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|
| v0 | 0/48 | n/a | 6/17 | n/a | 0.005 | 5.1 | |
| v1 | 44/48 | 34/44 (77%) | 15/17 | 179/181 | 0.040 | 13.7 | |
| v2 | 48/48 | 33/43 (77%) | 14/17 | 175/176 | 0.022 | 10.9 | |
| v3 | 48/48 | 35/43 (81%) | 13/17 | 173/173 | 0.029 | 21.2 | |
| v4 | 48/48 | 34/43 (79%) | 12/17 | 174/174 | 0.030 | 13.6 | |
| v5 | 48/48 | 39/47 (83%) | 14/17 | 175/175 | 0.032 | 14.1 | 3/5 · 1/12 |
| **v5-lite** | **48/48** | **43/48 (90%)** | **16/17** | **176/176** | **0.026** | **13.0** | **4/5 · 0/12** |

| New meetings (9 pairs) | Changes found | Each change tagged right | Meeting verdict right | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|
| v0 | 0/28 | n/a | 5/9 | n/a | 0.005 | 5.3 | |
| v1 | 22/28 | 17/22 (77%) | 5/9 | 89/89 | 0.039 | 13.5 | |
| v2 | 28/28 | 24/27 (89%) | 5/9 | 93/93 | 0.024 | 10.7 | |
| v3 | 28/28 | 23/28 (82%) | 6/9 | 96/96 | 0.028 | 25.1 | |
| v4 | 28/28 | 24/28 (86%) | 6/9 | 96/96 | 0.032 | 13.0 | |
| v5 | 27/28 | 24/27 (89%) | 6/9 | 83/83 | 0.032 | 12.5 | 2/3 · 1/6 |
| **v5-lite** | **28/28** | **24/27 (89%)** | **7/9** | **95/95** | **0.025** | **10.8** | **2/3 · 1/6** |

The final runs (156 notes) cost $4.91. Earlier runs without the recent context are in [`results/archive/`](results/archive/) (scorecard: `summary_before_context.md`). More detail: [ABLATION.md](ABLATION.md) · [results/README.md](results/README.md).

## Limits

- The new-meetings set is only 9 meetings (Dec 2023-Jan 2025), labeled before testing and never used to tune.
- One run per pair: a difference of one or two meetings between rungs is within run-to-run noise.
- The 2024 meetings may be in the model's training memory: v0 gets 5/9 calls without seeing the text.
- The flag caught 2 of 3 mixed new meetings (and 1 of 6 clear ones).
- Minutes and press conferences run in the app but are not evaluated.
- The analyst makes the call.

## Repo map

| Path | Contents |
|---|---|
| `fedwatch/` | agent: diff, pipeline, self-check, recent Fed context, archive retrieval, web search, model call, PDF brief |
| `rungs/` | one folder per rung: `README.md` (notes and results) and `prompt.txt` |
| `server.py`, `web/` | local app (standard library server and plain JS) |
| `eval.py` | evaluation and free rescoring |
| `data/` | corpus, answer keys (`labels/`), saved demo runs, downloader |
| `results/` | saved runs and scores; `summary_final.md` has the official tables |
| `docs/` | [deck (PDF)](docs/FedWatch_deck_final.pdf), [1-slide pitch (PDF)](docs/FedWatch_pitch.pdf), impact model |
| `tests/` | rate-path and recent-context tests |

Team: Sacha Elalouf · Karel Moryoussef · Ana Cioata · Ghadi Ghaddaf
