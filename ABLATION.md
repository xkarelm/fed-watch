# Fed-Watch: ablation log

Final version, Dec 8, 2026. We built the agent one capability at a time and scored every version on the same human answer key. A capability stays only if it improves the score. Each rung has its own folder in [`rungs/`](rungs/) (`v0` to `v5`, and `v5lite`): `README.md` with the rung's notes and `prompt.txt` with its exact system prompt.

## The ladder

| Rung | Adds | Status |
|---|---|---|
| v0 | Model only (date and document type, no text) | built, evaluated |
| v1 | + newest and previous statement texts, detailed prompt | built, evaluated |
| v2 | + code diff: changed sentences with ids, quote check, coverage check | built, evaluated |
| v3 | + web search (Tavily; "as of release" date filter so it cannot see later news) | built, evaluated |
| v4 | + RAG over the Fed archive (BM25, documents dated before the release only); builds on v2 | built, evaluated |
| v5 | v4 + self-check rules in the prompt + escalation check in code (`fedwatch/selfcheck.py`) | built, evaluated |
| v5-lite | v2 + the same self-check and escalation (cheaper) | built, evaluated, **deployed** |
| v4b | RAG + web together (archive first, then web) | not built (cut: v3 and v4 did not improve calls) |

**Final runs give every rung from v1 the latest published release of each other type** (statement, minutes, press conference) before the release: v1 the whole documents (max ~3,000 words each, cut at sentence ends), v2 and up the top 2 BM25 passages per change (`fedwatch/context.py`; quotes from it are checked in code). It is background only; the call stays relative to the previous release of the same type. v0 sees no documents and was not re-run.

Numbering: v5 and v5-lite were called v6 and v6-lite until Dec 6, 2026. The knowledge-graph rung planned as v5 was never built, so the ladder was renumbered without a gap; saved runs and results were relabeled, and no number changed.

All rungs judge direction **relative to the previous statement** (a hike followed by a hold is dovish). The note's summary also states the absolute stance (for example "policy remains restrictive").

## How we score

**Answer key.** Code finds every changed sentence between two consecutive statements. Each one is labeled: real shift or housekeeping, direction (hawkish / dovish / neutral, relative to the previous statement), material or minor. Each pair gets an overall verdict (hawkish, dovish, neutral / mixed, no material change). Labels were drafted by an LLM, reviewed and corrected by a team member, and the labeling rules were cross-checked with a second AI model. A row counts only once the reviewer has initialed it.

**Two sets, to avoid tuning on the test.**

| Set | Statements | Changed sentences | Real shifts | Use |
|---|---|---|---|---|
| Development | 14 pairs, Jan 2025 to Oct 2026, + 3 synthetic no-change controls (voter list rotated only) | 73 | 48 | build and tune |
| Unseen (held-out) | 9 pairs, Dec 2023 to Jan 2025 | 49 | 28 | run once, after the agent was frozen |

**Scores.**

| Score | Definition |
|---|---|
| Changes found | labeled real shifts the note addresses (by cited change id, otherwise by quote match) |
| Direction right | tag matches the label, pooled over all shifts the note addressed |
| Overall call right | the note's lean matches the pair verdict |
| Noise | housekeeping presented as material, unless grouped with a real shift |
| Quotes exact | quotes found word for word in the Fed text (code check) |
| Flagged | mixed pairs / clear pairs sent to the analyst (v5, v5-lite) |
| Cost, seconds | median per note; cost at $2 / $10 per million input / output tokens |

## Results: development set (14 pairs + 3 controls, one run per pair)

| Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|---|
| v0 | 0/48 | n/a | 6/17 | 0 | n/a | 0.005 | 5.1 | |
| v1 | 44/48 | 34/44 (77%) | 15/17 | 4 | 179/181 | 0.040 | 13.7 | |
| v2 | 48/48 | 33/43 (77%) | 14/17 | 6 | 175/176 | 0.022 | 10.9 | |
| v3 | 48/48 | 35/43 (81%) | 13/17 | 7 | 173/173 | 0.029 | 21.2 | |
| v4 | 48/48 | 34/43 (79%) | 12/17 | 5 | 174/174 | 0.030 | 13.6 | |
| v5 | 48/48 | 39/47 (83%) | 14/17 | 7 | 175/175 | 0.032 | 14.1 | 3/5 · 1/12 |
| **v5-lite** | **48/48** | **43/48 (90%)** | **16/17** | **7** | **176/176** | **0.026** | **13.0** | **4/5 · 0/12** |

The v0 rows come from `results/dev_v0_json/` and `results/holdout_v0_json/` (v0 re-run with the JSON note format on Dec 6, 2026); every other row from the final runs in `results/dev_final/` and `results/holdout_final/` (Dec 8, 2026, 156 notes, $4.91). Combined scorecard: [`results/summary_final.md`](results/summary_final.md) (built by `results/build_summary.py`). The earlier runs without the recent context are kept unchanged in `results/archive/`; their scorecard is `results/archive/summary_before_context.md`.

## Results: unseen set (9 pairs, frozen agent, one run per pair)

| Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|---|
| v0 | 0/28 | n/a | 5/9 | 0 | n/a | 0.005 | 5.3 | |
| v1 | 22/28 | 17/22 (77%) | 5/9 | 2 | 89/89 | 0.039 | 13.5 | |
| v2 | 28/28 | 24/27 (89%) | 5/9 | 3 | 93/93 | 0.024 | 10.7 | |
| v3 | 28/28 | 23/28 (82%) | 6/9 | 1 | 96/96 | 0.028 | 25.1 | |
| v4 | 28/28 | 24/28 (86%) | 6/9 | 2 | 96/96 | 0.032 | 13.0 | |
| v5 | 27/28 | 24/27 (89%) | 6/9 | 2 | 83/83 | 0.032 | 12.5 | 2/3 · 1/6 |
| **v5-lite** | **28/28** | **24/27 (89%)** | **7/9** | **1** | **95/95** | **0.025** | **10.8** | **2/3 · 1/6** |

v1 and v3 were not run on the unseen set before; the final runs cover every rung on both sets.

## Before and after the recent context (overall call right)

| Rung | Dev before | Dev final | Unseen before | Unseen final |
|---|---|---|---|---|
| v1 | 15/17 | 15/17 | not run | 5/9 |
| v2 | 14/17 | 14/17 | 5/9 | 5/9 |
| v3 | 11/17 | 13/17 | not run | 6/9 |
| v4 | 13/17 | 12/17 | 5/9 | 6/9 |
| v5 | 17/17 | 14/17 | 5/9 | 6/9 |
| v5-lite | 17/17 | 16/17 | 6/9 | 7/9 |

"Before" = `results/archive/summary_before_context.md`. One run per pair each time, so part of every difference is run-to-run noise.

## What we learned

1. **The model alone cannot find changes (v0: 0/48).** It never sees the text; its overall call is a guess from the date, yet it gets 6/17, and 5/9 on unseen meetings (the same as v1 and v2), likely because the model has seen the 2024 meetings in training.
2. **The code diff makes the agent complete (v2: 48/48 and 28/28, from 44/48 and 22/28 for v1), and cheaper and faster.** Finding changes is exact work, so code does it. With the recent context v1 reads three to four full documents and costs $0.040 a note, vs $0.022 for v2.
3. **Web search gave no consistent gain (v3).** Direction 81% vs 77% for v2 on development, but 13/17 calls vs 14/17; 6/9 vs 5/9 on unseen meetings; and it is the slowest rung (21-25 seconds). In the earlier runs it was clearly worse (69% direction, 11/17 calls). Not kept.
4. **The archive gave exact quotes but no better calls (v4).** 12/17 calls vs 14/17 for v2 on development, 6/9 vs 5/9 on unseen meetings; direction 79% vs 77% and 86% vs 89%. Precedent helps wording, not judgment.
5. **The self-check gives the biggest gain (v5-lite: 90% direction, 16/17 calls on development; 7/9 on unseen meetings, the best of every rung).** Explicit rules for vote tallies, uncertainty wording and mixed signals fix the most common errors. Example: Oct 28, 2026 (hold after a hike, two hawkish dissents): v2 called it dovish; v5-lite called it mixed and flagged it. The same rules on v4 (v5) did less well this time (14/17 on development, down from 17/17), so the earlier 17/17 was partly luck of one run.
6. **On unseen meetings the overall call is still 5-7 of 9, and v0 gets 5/9 without the text.** v5-lite misses one near no-change meeting (Mar 2024, flagged) and one rate cut with hawkish wording (Dec 2024, labeled mixed, called hawkish, not flagged). The flag caught 2 of 3 mixed unseen meetings (May and Nov 2024) and 1 of 6 clear ones.
7. **The recent Fed context did not change the ranking.** The models cited it in 46 of 102 development notes and 17 of 54 unseen notes; 76 of 77 cited quotes were exact. Overall calls moved by at most one meeting for most rungs (v5: three on development), in both directions, which one run per pair cannot separate from noise. It costs little for v2 and up (about 1,200-1,500 more words, roughly $0.004 a note in input tokens) and nearly doubles v1 (about 6,000 more words; $0.040 vs $0.023 a note).
8. **Decision: deploy v5-lite as a change list, with the analyst making the headline call.** It is the most accurate rung on both sets at $0.025-0.026 a note (vs $0.032 for v5), finds every change, and quotes exactly; the overall call is not reliable enough to act on alone.

## Changes made during evaluation (all re-scored for free with `eval.py --rescore`)

- Scoring fixes after reading real runs: merged minor change ids no longer count as misses; when the note cites change ids, those are trusted over text matching; direction is pooled over shifts (the median overstated v1); housekeeping grouped with a real shift is not noise.
- Escalation rule tightened: in development the model's own "review needed" comments fired on 5 of 12 clear meetings for v5 (`results/archive/dev/runs.jsonl`) (often "market pricing is not in the documents"), which made the flag useless. The flag now fires only on what code can verify (cut-off note, inexact quote, missed change, mixed lean). The model's comments are still shown in the note.
- Prompt: one sentence added so that direction and lean are judged relative to the previous statement, and the summary states the absolute stance.
- Final re-run (Dec 8, 2026; 156 paid notes, $4.91, not a rescore): every rung from v1 gets the recent Fed context, and its prompt one paragraph on it (context only, not part of the diff; the call stays relative to the previous same-type release). The earlier folders `results/dev`, `holdout`, `dev_ragfix`, `holdout_ragfix` were moved unchanged to `results/archive/`.
- v0 re-run (Dec 6, 2026; a paid re-run of 26 notes, $0.15, not a rescore): v0 now returns the same JSON note as the other rungs (a best guess from date and type, confidence Low, no changes, no quotes; output limit 4,000 tokens). The old development row, kept for the record (plain text, output limit 800 tokens, unreadable by the scorer, so the overall call could not be scored): | v0 | 0/48 | n/a | 0/17 | 0 | n/a | 0.008 | 8.0 |. Its runs are still in `results/archive/dev/`.

## Limits

- Statements only; minutes and press conferences are untested.
- 23 labeled statements, one run each: small sample, no repeat runs for variance.
- One reviewer for the labels.
- No market pricing (what was expected), so "hawkish vs expectations" is out of scope.
- v4/v5 were re-run after fixing a rate-path bug that sent wrong and post-release outcomes to the archive rungs (`results/archive/*_ragfix/`); the final runs use the fixed code.
- Final runs give every rung from v1 the latest published release of each other type; whether it helps is not settled by one run per pair (see lesson 7).
- The minutes that a statement's context includes quote the previous statement; that is the prior same-type release, which every rung sees anyway.
