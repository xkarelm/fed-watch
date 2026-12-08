# Fed-Watch: ablation log

Final version, Dec 8, 2026. Every number below comes from [`results/summary_final.md`](results/summary_final.md) (built by `results/build_summary.py` from the saved runs), the answer keys in `data/labels/`, or the saved runs themselves.

## 1. What the agent does

Fed-Watch reads an FOMC release next to the previous release of the same type. Code finds every changed sentence. The model tags each change hawkish, dovish or neutral relative to the previous release and gives a meeting verdict. Code then checks every quote word for word and that every change is covered, and flags mixed or unchecked notes. The analyst reviews the brief and makes the call. The shipped version is **v5-lite**. The evaluation covers FOMC statements only.

## 2. Two test sets

| Set | Meetings | Changed sentences | Real shifts | Use |
|---|---|---|---|---|
| Meetings we built it on (folder `dev`) | 17 = 14 statement pairs (statements of Mar 2025 to Oct 2026, each vs the one before) + 3 synthetic no-change controls (voter list rotated only) | 73 | 48 | build and tune prompts and rules |
| New meetings (folder `holdout`) | 9 statement pairs, Dec 2023 to Jan 2025 | 49 | 28 | labeled before testing; never used to tune |

Meeting verdicts: built on: 5 hawkish, 4 dovish, 5 mixed, plus the 3 controls (no material change); new: 1 hawkish, 4 dovish, 3 mixed, 1 no material change.

**Answer key.** Code lists every changed sentence of a pair. Each one is labeled: real shift or housekeeping; direction (hawkish / dovish / neutral, relative to the previous statement); material or minor. Each pair gets a meeting verdict (hawkish, dovish, mixed, no material change). Labels were drafted by an LLM, reviewed and corrected by a team member, and the labeling rules were cross-checked with a second AI model. A row counts only once the reviewer has initialed it.

## 3. Metrics

| Metric | Definition | Column in `results/` |
|---|---|---|
| Changes found | labeled real shifts the note addresses (by cited change id, otherwise by quote match) | Shifts found |
| Each change tagged right | the note's tag matches the label, pooled over the shifts it addressed | Direction right |
| Meeting verdict right | the note's lean matches the pair's verdict (mixed = Neutral) | Verdict right |
| Noise | housekeeping presented as material, unless grouped with a real shift | Noise |
| Quotes exact | quotes found word for word in the Fed text (code check) | Quotes verbatim |
| Flag | mixed meetings flagged · clear meetings flagged (v5, v5-lite only) | Flagged |
| $ per note | median per note, at $2 / $10 per million input / output tokens | $ per note |
| Seconds | median wall time per note | Seconds |

## 4. The rungs and what each sees

```
v0 -> v1 -> v2 -+-> v3              (dropped)
                +-> v4 -> v5
                +-> v5-lite         (shipped)
```

| Rung | Adds | Model sees | Date guard |
|---|---|---|---|
| [v0](rungs/v0/) | model only | the release's date and type | no documents (training memory may still know the meeting) |
| [v1](rungs/v1/) | the documents | newest + previous same-type release + up to 2 earlier ones (full texts) + recent Fed context: whole documents, max ~3,000 words each | context released strictly before the release (press conference: plus the same-day statement) |
| [v2](rungs/v2/) | code diff and checks | newest release + numbered code diff with wording history (last 3 releases) + recent Fed context: top 2 passages per change | as v1 |
| [v3](rungs/v3/) | web search | v2's input + web pages | as v1; web pages dated before the release |
| [v4](rungs/v4/) | Fed archive search | v2's input + archive passages (BM25) + what the Committee did next | as v1; archive documents released before the release; outcomes only from meetings before it |
| [v5](rungs/v5/) | self-check on v4 | v4's input, own prompt | as v4 |
| [v5-lite](rungs/v5lite/) | self-check on v2 | v2's input, own prompt | as v2 |

**Recent Fed context** (every rung from v1, `fedwatch/context.py`): the latest release of each other type published before the release. For a statement, that is the latest minutes and press conference. It is background only: the call stays relative to the previous release of the same type. `tests/test_recent_context.py` checks that nothing dated on or after the release is ever used.

## 5. Results

One run per rung per meeting. v0 from `results/*_v0_json/`; every other rung from the final runs in `results/dev_final/` and `results/holdout_final/` (Dec 8, 2026, 156 notes, $4.91).

**Meetings we built it on (14 pairs + 3 controls)**

| Rung | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| v0 | 0/48 | n/a | 6/17 | 0 | n/a | 0.005 | 5.1 | |
| v1 | 44/48 | 34/44 (77%) | 15/17 | 4 | 179/181 | 0.040 | 13.7 | |
| v2 | 48/48 | 33/43 (77%) | 14/17 | 6 | 175/176 | 0.022 | 10.9 | |
| v3 | 48/48 | 35/43 (81%) | 13/17 | 7 | 173/173 | 0.029 | 21.2 | |
| v4 | 48/48 | 34/43 (79%) | 12/17 | 5 | 174/174 | 0.030 | 13.6 | |
| v5 | 48/48 | 39/47 (83%) | 14/17 | 7 | 175/175 | 0.032 | 14.1 | 3/5 · 1/12 |
| **v5-lite** | **48/48** | **43/48 (90%)** | **16/17** | **7** | **176/176** | **0.026** | **13.0** | **4/5 · 0/12** |

**New meetings (9 pairs)**

| Rung | Changes found | Each change tagged right | Meeting verdict right | Noise | Quotes exact | $ per note | Seconds | Flag |
|---|---|---|---|---|---|---|---|---|
| v0 | 0/28 | n/a | 5/9 | 0 | n/a | 0.005 | 5.3 | |
| v1 | 22/28 | 17/22 (77%) | 5/9 | 2 | 89/89 | 0.039 | 13.5 | |
| v2 | 28/28 | 24/27 (89%) | 5/9 | 3 | 93/93 | 0.024 | 10.7 | |
| v3 | 28/28 | 23/28 (82%) | 6/9 | 1 | 96/96 | 0.028 | 25.1 | |
| v4 | 28/28 | 24/28 (86%) | 6/9 | 2 | 96/96 | 0.032 | 13.0 | |
| v5 | 27/28 | 24/27 (89%) | 6/9 | 2 | 83/83 | 0.032 | 12.5 | 2/3 · 1/6 |
| **v5-lite** | **28/28** | **24/27 (89%)** | **7/9** | **1** | **95/95** | **0.025** | **10.8** | **2/3 · 1/6** |

## 6. With vs without the recent Fed context (meeting verdict right)

| Rung | Built on, before | Built on, final | New, before | New, final |
|---|---|---|---|---|
| v1 | 15/17 | 15/17 | not run | 5/9 |
| v2 | 14/17 | 14/17 | 5/9 | 5/9 |
| v3 | 11/17 | 13/17 | not run | 6/9 |
| v4 | 13/17 | 12/17 | 5/9 | 6/9 |
| v5 | 17/17 | 14/17 | 5/9 | 6/9 |
| v5-lite | 17/17 | 16/17 | 6/9 | 7/9 |

"Before" = the earlier runs without the context (`results/archive/summary_before_context.md`). The models cited the context in 46 of 102 notes on the meetings we built it on and 17 of 54 on new meetings; 76 of 77 cited quotes were exact. It moved verdicts by at most one meeting for most rungs (v5: three, on the meetings we built it on), in both directions. With one run per rung, that cannot be told apart from noise. It adds about $0.004 a note for v2 and up, and nearly doubles v1's cost ($0.040 vs $0.023).

## 7. The 2x2: self-check × archive search (meeting verdict right: built on · new; $ per note)

| | Without self-check | With self-check |
|---|---|---|
| Without archive search | v2: 14/17 · 5/9 · $0.022 | **v5-lite: 16/17 · 7/9 · $0.026** |
| With archive search | v4: 12/17 · 6/9 · $0.030 | v5: 14/17 · 6/9 · $0.032 |

## 8. Lessons

1. **The model alone cannot find changes (v0: 0/48).** Its verdict is a guess from the date, yet it gets 6/17, and 5/9 on new meetings (as many as v1 and v2), likely because the 2024 meetings are in its training memory.
2. **The code diff makes the agent complete (48/48 and 28/28, vs 44/48 and 22/28 for v1), and cheaper.** Finding changes is exact work, so code does it.
3. **Web search gave no consistent gain (v3).** 81% vs 77% of changes tagged right on the meetings we built it on, but 13/17 verdicts vs 14/17; 6/9 vs 5/9 on new meetings; and it is the slowest rung (21-25 seconds). Not kept.
4. **The archive gave exact quotes but no better verdicts (v4: 12/17 and 6/9).** Precedent helps wording, not judgment.
5. **The self-check gives the best verdicts, on the simple version.** v5-lite: 16/17 and 7/9, the best of every rung on both sets, at ~80% of v5's cost. Explicit rules for vote tallies, uncertainty wording and mixed signals fix the most common errors. On Oct 28, 2026 (a hold after a hike, two hawkish dissents), v1-v5 called it dovish; v5-lite called it mixed and flagged it. The same rules on v4 (v5) did less well (14/17).
6. **The verdict is not reliable enough to act on alone (7/9 at best on new meetings).** The change list is: every change found, quotes exact.
7. **The recent Fed context did not change the ranking** (section 6).
8. **Decision: ship v5-lite as a change list, with the analyst making the meeting verdict.**

## 9. Failure cases (expected vs got)

v5-lite, every wrong verdict:

| Set | Meeting | Expected | Got | Flagged |
|---|---|---|---|---|
| Built on | Jun 18, 2025 | mixed | dovish | no |
| New | Mar 20, 2024 | no material change | mixed | yes |
| New | Dec 18, 2024 | mixed (a cut with hawkish wording) | hawkish | no |

The hardest meetings across rungs: Jun 18, 2025, which v1-v5-lite all called dovish (expected mixed); Dec 18, 2024, which every rung from v1 called hawkish except v5 (expected mixed); Oct 28, 2026, which v1-v5 called dovish and only v5-lite got right (mixed). All 3 controls were answered correctly by every rung.

## 10. Limits

- **Small test set:** 9 new meetings, 23 labeled statements in all.
- **One run per rung per meeting:** no repeats, so a difference of one or two meetings is within run-to-run noise.
- **Training memory:** v0 gets 5/9 new (2024) meetings without seeing the text.
- **Statements only:** minutes and press conferences run in the app but are not scored.
- For minutes and press conferences, the user message also tells the model the market already knows that meeting's statement, so the lean reflects what is new; statements are unaffected (prompts byte-identical) and remain the only evaluated release type.
- **The flag** caught 2 of 3 mixed new meetings, and flagged 1 of 6 clear ones.
- **Rate-path fix and re-run:** a bug sent wrong and post-release outcomes to the archive rungs; v4 and v5 were re-run on Dec 7, 2026, and the final runs use the fixed code. Earlier runs are in `results/archive/`.
- **The new meetings were scored more than once** as the agent changed (first run; v4/v5 after the rate-path fix; the final run with the recent context). No prompt rule was written from them, but the last design choices were made knowing their results.
- **Labels and expectations:** one reviewer for the labels, and no market pricing, so "hawkish vs expectations" is out of scope.

## 11. How to reproduce

```bash
pip install -r requirements.txt
# free: rescore the saved runs (results must match results/*_final/summary.md)
cp -r results/dev_final scratch/check_dev
python eval.py --rescore --labels dev_labels.xlsx --out scratch/check_dev
cp -r results/holdout_final scratch/check_new
python eval.py --rescore --labels unseen_labels.xlsx --out scratch/check_new
python3 results/build_summary.py           # rebuilds results/summary_final.md from the saved runs
PARLEY_API_KEY= TAVILY_API_KEY= python tests/test_recent_context.py
PARLEY_API_KEY= TAVILY_API_KEY= python tests/test_rate_path.py
# paid (keys in .env): re-run every rung from v1 (about $3.3 and $1.6)
python eval.py --rungs v1,v2,v3,v4,v5,v5lite --out scratch/rerun_dev
python eval.py --rungs v1,v2,v3,v4,v5,v5lite --labels unseen_labels.xlsx --out scratch/rerun_new
```

## Change log

- **Dec 6, 2026: renumbering.** v5 and v5-lite were called v6 and v6-lite until then; the planned knowledge-graph v5 was never built. Saved runs were relabeled; no number changed.
- **Dec 6, 2026: v0 re-run** (26 notes, $0.15) so that it returns the same JSON note as the other rungs. Its old plain-text runs could not be scored (`results/archive/dev/`).
- **Scoring fixes** (free rescores): merged minor change ids no longer count as misses; cited change ids are trusted over text matching; "each change tagged right" is pooled over shifts; housekeeping grouped with a real shift is not noise.
- **Escalation rule:** the model's own "review needed" comments fired on 5 of 12 clear meetings for v5, so the flag now fires only on what code can verify (cut-off note, inexact quote, missed change, mixed lean).
- **Prompt:** direction and lean are judged relative to the previous release; the summary states the absolute stance.
- **Dec 7, 2026: rate-path fix**; v4 and v5 re-run (`results/archive/*_ragfix/`).
- **Dec 8, 2026: final runs.** Every rung from v1 gets the recent Fed context, plus one prompt paragraph on it (156 notes, $4.91). Earlier folders were moved unchanged to `results/archive/`.
