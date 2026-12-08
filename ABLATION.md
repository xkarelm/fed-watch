# Fed-Watch: ablation log

Final version, Dec 7, 2026. We built the agent one capability at a time and scored every version on the same human answer key. A capability stays only if it improves the score. Each rung has its own folder in [`rungs/`](rungs/) (`v0` to `v5`, and `v5lite`): `README.md` with the rung's notes and `prompt.txt` with its exact system prompt.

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
| v1 | 45/48 | 36/45 (80%) | 15/17 | 5 | 190/193 | 0.023 | 12.4 | |
| v2 | 48/48 | 33/43 (77%) | 14/17 | 7 | 179/180 | 0.018 | 10.6 | |
| v3 | 48/48 | 31/45 (69%) | 11/17 | 6 | 173/176 | 0.025 | 22.2 | |
| v4 | 48/48 | 37/45 (82%) | 13/17 | 6 | 177/177 | 0.029 | 13.9 | |
| v5 | 48/48 | 41/46 (89%) | 17/17 | 4 | 172/172 | 0.041 | 21.5 | 5/5 · 0/12 |
| **v5-lite** | **48/48** | **44/47 (94%)** | **17/17** | **4** | **178/178** | **0.029** | **19.2** | **5/5 · 0/12** |

v0 originally returned plain text, which the scorer could not read; re-run with the JSON format on Dec 6, 2026. The v0 rows come from `results/dev_v0_json/` and `results/holdout_v0_json/`; the v4 and v5 rows from `results/dev_ragfix/` and `results/holdout_ragfix/` (re-run Dec 7, 2026, see Limits); every other row from `results/dev/` and `results/holdout/`. Combined scorecard: [`results/summary_final.md`](results/summary_final.md).

## Results: unseen set (9 pairs, frozen agent, one run per pair)

| Rung | Changes found | Direction right | Overall call right | Noise | Quotes exact | $ per note | Seconds | Flagged |
|---|---|---|---|---|---|---|---|---|
| v0 | 0/28 | n/a | 5/9 | 0 | n/a | 0.005 | 5.3 | |
| v2 | 28/28 | 24/27 (89%) | 5/9 | 2 | 89/91 | 0.017 | 9.6 | |
| v4 | 28/28 | 23/27 (85%) | 5/9 | 3 | 91/91 | 0.024 | 11.4 | |
| v5 | 28/28 | 24/27 (89%) | 5/9 | 1 | 90/90 | 0.025 | 11.1 | 0/3 · 0/6 |
| **v5-lite** | **28/28** | **25/28 (89%)** | **6/9** | **2** | **89/89** | **0.019** | **10.7** | **1/3 · 0/6** |

## What we learned

1. **The model alone cannot find changes (v0: 0/48).** It never sees the text; its overall call is a guess from the date, yet it gets 6/17, and 5/9 on unseen meetings (the same as v2, v4 and v5), likely because the model has seen the 2024 meetings in training.
2. **The code diff makes the agent complete (v2: 48/48, from 45/48), and cheaper and faster.** Finding changes is exact work, so code does it.
3. **Web search made it worse (v3: 69% direction, 11/17 calls).** News about the meeting adds noise and outside opinions.
4. **The archive gave exact quotes but no better calls (v4).** Overall call 13/17 vs 14/17 for v2 on development and 5/9 each on unseen meetings; direction was higher on development (82% vs 77%) but lower on unseen meetings (85% vs 89%). Precedent helps wording, not judgment.
5. **The self-check gave the biggest gain on the development set (v5-lite: 94% direction, 17/17 calls).** Explicit rules for vote tallies, uncertainty wording and mixed signals fixed the most common errors. Example: Oct 28, 2026 (hold after a hike, two hawkish dissents). v2 called it dovish; v5-lite called it mixed and flagged it.
6. **On unseen meetings the overall call drops to 5-6 of 9 for every version, including v0 (5/9), which never sees the text.** The 17/17 did not generalize. Misses: two rate cuts with hawkish wording (Nov and Dec 2024, labeled mixed) and one near no-change meeting (Mar 2024). The flag caught only 1 of 3 mixed unseen meetings.
7. **Decision: deploy v5-lite as a change list, with the analyst making the headline call.** It is as accurate as v5 at about 70% of the cost, finds every change, and quotes exactly; the overall call is not reliable enough to act on alone.

## Changes made during evaluation (all re-scored for free with `eval.py --rescore`)

- Scoring fixes after reading real runs: merged minor change ids no longer count as misses; when the note cites change ids, those are trusted over text matching; direction is pooled over shifts (the median overstated v1); housekeeping grouped with a real shift is not noise.
- Escalation rule tightened: in development the model's own "review needed" comments fired on 5 of 12 clear meetings for v5 (`results/dev/runs.jsonl`) (often "market pricing is not in the documents"), which made the flag useless. The flag now fires only on what code can verify (cut-off note, inexact quote, missed change, mixed lean). The model's comments are still shown in the note.
- Prompt: one sentence added so that direction and lean are judged relative to the previous statement, and the summary states the absolute stance.
- v0 re-run (Dec 6, 2026; a paid re-run of 26 notes, $0.15, not a rescore): v0 now returns the same JSON note as the other rungs (a best guess from date and type, confidence Low, no changes, no quotes; output limit 4,000 tokens). The old development row, kept for the record (plain text, output limit 800 tokens, unreadable by the scorer, so the overall call could not be scored): | v0 | 0/48 | n/a | 0/17 | 0 | n/a | 0.008 | 8.0 |. Its runs are still in `results/dev/`.

## Limits

- Statements only; minutes and press conferences are untested.
- 23 labeled statements, one run each: small sample, no repeat runs for variance.
- One reviewer for the labels.
- No market pricing (what was expected), so "hawkish vs expectations" is out of scope.
- v4/v5 were re-run after fixing a rate-path bug that sent wrong and post-release outcomes to the archive rungs; v0-v3 and v5-lite don't use the archive.
