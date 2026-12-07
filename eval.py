"""Fed-Watch evaluation: run every rung on the labeled statement pairs and score it against the human answer key.

Usage (from the project folder):
    python3 eval.py --dry-run                    # no API calls: checks that everything is wired up (free)
    python3 eval.py --rungs v2 --pairs 14 --out scratch/v2_pair14     # one live run, to measure real cost per run
    python3 eval.py --out scratch/new_run        # all rungs (v0-v4) on all 14 pairs + 3 control pairs
    python3 eval.py --rungs v2,v4 --pairs 12-14 --repeats 3 --out scratch/repeats   # consistency check
    python3 eval.py --rescore --out results/dev  # re-score the frozen dev runs in place (free)

--out is required except with --dry-run: results/dev and results/holdout hold the frozen evaluation, and runs
are appended to the output folder, so nothing is written there unless you name the folder yourself.

Inputs
    data/labels/FedWatch_test_set_labels_DRAFT.xlsx   answer key; a row counts only if column K (reviewer initials) is filled
    data/corpus/                                 the Fed documents (Karel's corpus)
Outputs (the --out folder; scratch/dry-run/ for --dry-run)
    runs.jsonl        one line per run: the agent's full note, tokens, time, errors
    scores.csv        one line per run: the scores below
    summary.md        one table per rung (median over pairs) to paste into ABLATION.md and the deck

What is scored for each run
    found          share of labeled real shifts (Real shift? = Yes) the note mentions
    direction      among those found, share tagged with the same direction as the label
    verdict        does the overall lean match the pair verdict (Hawkish / Dovish / Neutral / No material change)
    noise          housekeeping rows (Real shift? = No) the note presents as material: lower is better
    quotes         share of quoted phrases found verbatim in the documents (code check from diff.py)
    cost_usd       tokens x price (prices below are an assumption: change them if Parley's differ)

A labeled change counts as "found" when a change entry in the note quotes its wording (text match), or,
from v2 on, cites its code-computed id (v2-v4 receive the same code diff that produced the answer key).
"""
import argparse
import csv
import json
import os
import re
import shutil
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from fedwatch import llm  # noqa: E402,F401  (loads .env)
from fedwatch import selfcheck  # noqa: E402  (registers v5 = v4 + self-check, v5lite = v2 + self-check; patches run_rung: before pipeline)
from fedwatch.diff import canon, compute_diff  # noqa: E402
from fedwatch.pipeline import Doc, parse_note, run_rung  # noqa: E402

LABELS_DIR = os.path.join(HERE, "data", "labels")
LABELS = os.path.join(LABELS_DIR, "FedWatch_test_set_labels_DRAFT.xlsx")
CORPUS = os.path.join(HERE, "data", "corpus")
OUT = None   # set from --out (required, except --dry-run)
EXCLUDE = {"2025-08-22"}            # framework-review press release mislabeled as a statement in corpus.csv
PRICE_IN, PRICE_OUT = 2.00, 10.00   # $ per million tokens: assumption from the course slides (Sonnet); check Parley
VERDICT = {"hawkish": "Hawkish", "dovish": "Dovish", "neutral": "Neutral", "neutral / mixed": "Neutral",
           "no material change": "No material change"}


# ------------------------------------------------------------------ data
def load_corpus():
    docs = []
    with open(os.path.join(CORPUS, "corpus.csv"), newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            p = os.path.join(CORPUS, r["file"])
            if os.path.exists(p) and not (r["type"] == "statement" and r["date"] in EXCLUDE):
                with open(p, encoding="utf-8") as g:
                    docs.append(Doc(r["date"], r["type"], r.get("speaker", ""), g.read(), r.get("source_url", "")))
    return docs


def load_labels(include_unreviewed: bool):
    from openpyxl import load_workbook
    wb = load_workbook(LABELS, data_only=True)
    changes, verdicts = {}, {}
    for r in wb["Changes"].iter_rows(min_row=2, values_only=True):
        pair, prior, new, cid, kind, old_w, new_w, real, direction, importance, reviewer = r[:11]
        if pair is None or (not reviewer and not include_unreviewed):
            continue
        changes.setdefault(pair, dict(prior=prior, new=new, rows=[]))["rows"].append(
            dict(id=cid, kind=kind, old=old_w or "", new=new_w or "", real=(real or "") == "Yes",
                 direction=(direction or "").upper(), material=(importance or "") == "Material"))
    for r in wb["Pairs"].iter_rows(min_row=2, values_only=True):
        if isinstance(r[0], int) and (r[7] or include_unreviewed):
            verdicts[r[0]] = VERDICT.get(str(r[6] or "").strip().lower())
    return changes, verdicts


def control_pairs(docs):
    """3 artificial 'no material change' pairs: the same statement, with only the voter list rotated.
    The correct answer is 'No material change'. Clearly labeled as artificial in all outputs."""
    out = []
    specs = [("2025-06-18", "Jeffrey R. Schmid", "Neel Kashkari"),
             ("2026-01-28", "Anna Paulson", "Austan D. Goolsbee"),
             ("2025-10-29", "Alberto G. Musalem", "Thomas I. Barkin")]
    by_date = {d.date: d for d in docs if d.doc_type == "statement"}
    for k, (date, a, b) in enumerate(specs, 1):
        src = by_date.get(date)
        if not src or a not in src.text:
            continue
        new = Doc(src.date, "statement", "", src.text.replace(a, b), src.source_url)
        prior = Doc(src.date, "statement", "", src.text, src.source_url)
        out.append((f"X{k}", prior, new))
    return out


# ------------------------------------------------------------------ scoring
def _mentions(entry: dict, row: dict, rung: str) -> bool:
    ids = re.findall(r"C\d+", str(entry.get("id") or ""))
    if rung in ("v2", "v3", "v4", "v5", "v5lite") and ids:
        return row["id"] in ids          # the agent cited code ids: trust them, no text guessing
    for q in (entry.get("newest"), entry.get("prior")):
        qc = canon(q or "")
        if len(qc) >= 8 and (qc in canon(row["new"]) or qc in canon(row["old"])):
            return True
    return False


def score(note, rows, verdict, rung, quotes, explain=False):
    real = [r for r in rows if r["real"]]
    noise = [r for r in rows if not r["real"]]
    entries = (note or {}).get("changes", []) if note else []
    found = [r for r in real if any(_mentions(e, r, rung) for e in entries)]
    # Direction: a Minor change the agent merged into a bigger entry (e.g. "C5, C1": vote tally + dissent) takes
    # that entry's tag, so it is left out of the direction score rather than counted as wrong.
    scored, same_dir = [], []
    for r in found:
        hits = [e for e in entries if _mentions(e, r, rung)]
        right = any((e.get("tag") or "").upper() == r["direction"] for e in hits)
        merged = all(len(re.findall(r"C\d+", str(e.get("id") or ""))) > 1 for e in hits)
        if right:
            scored.append(r); same_dir.append(r)
        elif not (merged and not r["material"]):
            scored.append(r)
        if explain:
            print(f"    {r['id']}: label {r['direction']:8} agent {','.join((e.get('tag') or '?') for e in hits):16} "
                  f"{'RIGHT' if right else ('not scored (merged minor)' if r not in scored else 'WRONG')}")
    if explain:
        for r in real:
            if r not in found:
                print(f"    {r['id']}: label {r['direction']:8} NOT FOUND by the agent")
    # Noise = housekeeping presented as material on its own. Housekeeping folded into an entry that also covers
    # a real shift (e.g. roster mechanics inside "Two dissents for a cut") is grouping, not noise.
    noisy = [r for r in noise if any(_mentions(e, r, rung) and e.get("material") is not False
                                     and not any(_mentions(e, x, rung) for x in real) for e in entries)]
    lean = VERDICT.get(str((note or {}).get("lean") or "").strip().lower())
    return dict(
        real_shifts=len(real), found=len(found), found_rate=round(len(found) / len(real), 3) if real else None,
        direction_rate=round(len(same_dir) / len(scored), 3) if scored else None,
        direction_right=len(same_dir), direction_scored=len(scored),
        verdict_label=verdict, verdict_agent=lean, verdict_ok=(lean == verdict) if verdict else None,
        noise=len(noisy), noise_rows=len(noise),
        quotes_ok=(quotes or {}).get("ok"), quotes_total=(quotes or {}).get("total"),
        parsed=note is not None,
        escalated=((note or {}).get("escalation") or {}).get("needed") if note and "escalation" in note else None,
    )


# ------------------------------------------------------------------ main
def parse_pairs(s, available):
    if not s:
        return sorted(available)
    out = set()
    for part in s.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return sorted(p for p in out if p in available)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rungs", default="v0,v1,v2,v3,v4", help="any of v0,v1,v2,v3,v4,v5,v5lite (old ids v6, v6lite are accepted)")
    ap.add_argument("--pairs", default="", help="e.g. 1-14 or 3,7,12 (default: all labeled pairs)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--no-controls", action="store_true", help="skip the 3 artificial no-change pairs")
    ap.add_argument("--max-cost", type=float, default=8.0, help="stop before estimated spend exceeds this ($)")
    ap.add_argument("--dry-run", action="store_true", help="check the wiring offline with a mock model and no web search")
    ap.add_argument("--labels", default=None,
                    help="answer-key file inside data/labels/ (default: FedWatch_test_set_labels_DRAFT.xlsx); "
                         "e.g. FedWatch_holdout_labels_DRAFT.xlsx for the held-out test")
    ap.add_argument("--out", default=None, help="output folder, required except with --dry-run (which uses scratch/dry-run); results/dev and results/holdout hold the frozen evaluation")
    ap.add_argument("--rescore", action="store_true",
                    help="free: re-score the saved runs in <--out>/runs.jsonl with the current labels and rules")
    ap.add_argument("--explain", action="store_true", help="with --rescore: show the decision for every change")
    ap.add_argument("--include-unreviewed", action="store_true", help="also use rows without reviewer initials")
    a = ap.parse_args()
    global LABELS, OUT
    if not a.out and not a.dry_run:
        sys.exit("Refusing to write without --out: results/dev and results/holdout hold the frozen evaluation.\n"
                 "Name the output folder, e.g.  --out scratch/my_run   (or --out results/dev to re-score the frozen runs on purpose).")
    if a.labels:
        LABELS = a.labels if os.path.isabs(a.labels) else os.path.join(LABELS_DIR, a.labels)
    if a.out:
        OUT = os.path.join(HERE, a.out)

    if a.rescore:
        return rescore(a.explain, a.include_unreviewed)
    if a.dry_run:
        os.environ["PARLEY_API_KEY"] = ""
        if not a.out:
            OUT = os.path.join(HERE, "scratch", "dry-run")
            shutil.rmtree(OUT, ignore_errors=True)   # the default dry-run folder starts clean, so its summary counts only this run
    docs = load_corpus()
    stmts = sorted([d for d in docs if d.doc_type == "statement"], key=lambda d: d.date)
    by_date = {d.date: d for d in stmts}
    changes, verdicts = load_labels(a.include_unreviewed or a.dry_run)
    if not changes:
        sys.exit("No reviewed rows yet: put your initials in column K of the Changes tab (or use --include-unreviewed).")
    pairs = parse_pairs(a.pairs, changes)
    rungs = [selfcheck.OLD_IDS.get(r.strip(), r.strip()) for r in a.rungs.split(",") if r.strip()]

    tasks = []   # (pair_id, prior, new, rows, verdict)
    for p in pairs:
        info = changes[p]
        prior, new = by_date.get(str(info["prior"])), by_date.get(str(info["new"]))
        if not prior or not new:
            print(f"  ! pair {p}: statement text missing, skipped")
            continue
        for r in info["rows"]:   # format-change pair: the sheet points to the full text, so match against it
            if r["old"].startswith("(format changed"):
                r["old"], r["new"] = prior.text, new.text
        tasks.append((p, prior, new, info["rows"], verdicts.get(p)))
    if not a.no_controls and not a.pairs and not a.labels:   # the 3 artificial controls belong to the dev set
        for cid, prior, new in control_pairs(docs):
            rows = [dict(id=c["id"], kind=c["kind"], old=c["old"], new=c["new"], real=False, direction="NEUTRAL",
                         material=False) for c in compute_diff(new.text, prior.text)["changes"]]
            tasks.append((cid, prior, new, rows, "No material change"))

    os.makedirs(OUT, exist_ok=True)
    runs_f = open(os.path.join(OUT, "runs.jsonl"), "a", encoding="utf-8")
    scores_path = os.path.join(OUT, "scores.csv")
    new_file = not os.path.exists(scores_path)
    scores_f = open(scores_path, "a", newline="", encoding="utf-8")
    fields = ["time", "rung", "pair", "repeat", "mode", "error", "truncated", "tokens_in", "tokens_out", "seconds",
              "cost_usd", "real_shifts", "found", "found_rate", "direction_rate", "direction_right", "direction_scored", "verdict_label", "verdict_agent",
              "verdict_ok", "noise", "noise_rows", "quotes_ok", "quotes_total", "parsed", "escalated"]
    w = csv.DictWriter(scores_f, fieldnames=fields)
    if new_file:
        w.writeheader()

    n_total = len(tasks) * len(rungs) * a.repeats
    print(f"{len(tasks)} pairs x {len(rungs)} rungs x {a.repeats} repeat(s) = {n_total} runs"
          f"{'  [DRY RUN: no API calls]' if a.dry_run else ''}")
    spent, done = 0.0, 0
    for rep in range(1, a.repeats + 1):
        for rung in rungs:
            for p, prior, new, rows, verdict in tasks:
                earlier = [d for d in stmts if d.date < new.date and d is not new][-3:][::-1]
                recent = [prior] + [d for d in earlier if d is not prior][:2]
                t0 = time.time()
                try:
                    res = run_rung(rung, new, prior, web_mode="offline" if a.dry_run else "asof", search_keys=dict(
                        tavily=os.getenv("TAVILY_API_KEY", "")),
                        corpus=docs, recent=recent)
                except Exception as e:   # noqa: BLE001  keep going; record the failure
                    print(f"  ! {rung} pair {p}: {type(e).__name__}: {e}")
                    continue
                note = (res.extra or {}).get("note") or parse_note(res.llm.text)
                cost = (res.llm.input_tokens * PRICE_IN + res.llm.output_tokens * PRICE_OUT) / 1e6
                spent += cost if res.llm.mode == "live" else 0
                s = score(note, rows, verdict, rung, (res.extra or {}).get("quotes"))
                rec = dict(time=time.strftime("%Y-%m-%d %H:%M"), rung=rung, pair=p, repeat=rep, mode=res.llm.mode,
                           error=res.llm.error, truncated=getattr(res.llm, "truncated", False),
                           tokens_in=res.llm.input_tokens, tokens_out=res.llm.output_tokens,
                           seconds=round(time.time() - t0, 1), cost_usd=round(cost, 4), **s)
                w.writerow(rec)
                scores_f.flush()
                runs_f.write(json.dumps(dict(rec, note=note, text=res.llm.text, steps=res.steps)) + "\n")
                runs_f.flush()
                done += 1
                print(f"  [{done}/{n_total}] {rung} pair {p}: found {s['found']}/{s['real_shifts']}, "
                      f"verdict {s['verdict_agent']} vs {s['verdict_label']}, noise {s['noise']}, "
                      f"${cost:.3f}, {rec['seconds']}s{'  (MOCK)' if res.llm.mode != 'live' else ''}"
                      f"{'  TRUNCATED' if rec['truncated'] else ''}{'  ERROR' if rec['error'] else ''}")
                if spent > a.max_cost:
                    print(f"\nStopped: estimated spend ${spent:.2f} passed --max-cost ${a.max_cost:.2f}.")
                    return summarize()
    print(f"\nDone. Estimated spend this session: ${spent:.2f}")
    summarize()


def rescore(explain=False, include_unreviewed=False):
    """Recompute every score from the saved notes (no API calls), e.g. after a label or scoring-rule change."""
    path = os.path.join(OUT, "runs.jsonl")
    if not os.path.exists(path):
        sys.exit(f"No saved runs yet ({os.path.relpath(path, HERE)}).")
    changes, verdicts = load_labels(include_unreviewed)
    docs = load_corpus()
    by_date = {d.date: d for d in docs if d.doc_type == "statement"}
    ctrl = {cid: [dict(id=c["id"], kind=c["kind"], old=c["old"], new=c["new"], real=False, direction="NEUTRAL",
                       material=False) for c in compute_diff(n.text, p.text)["changes"]]
            for cid, p, n in control_pairs(docs)}
    recs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    fields = ["time", "rung", "pair", "repeat", "mode", "error", "truncated", "tokens_in", "tokens_out", "seconds",
              "cost_usd", "real_shifts", "found", "found_rate", "direction_rate", "direction_right", "direction_scored", "verdict_label", "verdict_agent",
              "verdict_ok", "noise", "noise_rows", "quotes_ok", "quotes_total", "parsed", "escalated"]
    with open(os.path.join(OUT, "scores.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for rec in recs:
            p = rec["pair"]
            if isinstance(p, str) and p.startswith("X"):
                rows, verdict = ctrl.get(p, []), "No material change"
            else:
                info = changes.get(p)
                if not info:
                    continue
                rows, verdict = info["rows"], verdicts.get(p)
                for r in rows:
                    if r["old"].startswith("(format changed"):
                        r["old"], r["new"] = by_date[str(info["prior"])].text, by_date[str(info["new"])].text
            if explain:
                print(f"{rec['rung']} pair {p} (run {rec['time']}): verdict agent {(rec.get('note') or {}).get('lean')}"
                      f" vs label {verdict}")
            q = dict(ok=rec.get("quotes_ok"), total=rec.get("quotes_total"))
            rec["rung"] = selfcheck.OLD_IDS.get(rec["rung"], rec["rung"])   # runs saved before the renumbering
            if rec["rung"] in ("v5", "v5lite") and rec.get("note"):   # re-apply the current escalation rule
                cov = next((d for n, d in rec.get("steps") or [] if n == "Check coverage"), "")
                m = re.search(r"(\d+)/(\d+)", cov)
                missing = int(m.group(2)) - int(m.group(1)) if m else 0
                needed, why = selfcheck.decide(rec["note"], q, rec.get("truncated") in (True, "True"), missing)
                rec["note"]["escalation"] = dict(needed=needed, reasons=why)
            s = score(rec.get("note"), rows, verdict, rec["rung"], q if rec.get("quotes_total") is not None else None,
                      explain=explain)
            w.writerow({k: v for k, v in dict(rec, **s).items() if k in fields})
    print(f"Re-scored {len(recs)} saved runs (no API calls).\n")
    summarize()


def flags(rr):
    """How often the note was flagged for analyst review: on mixed pairs (label Neutral / mixed: should flag)
    versus clear pairs and controls (ideally no flag)."""
    rr = [r for r in rr if r.get("escalated") in ("True", "False")]
    if not rr:
        return "n/a"
    mixed = [r for r in rr if r["verdict_label"] == "Neutral"]
    clear = [r for r in rr if r["verdict_label"] != "Neutral"]
    return (f"{sum(r['escalated'] == 'True' for r in mixed)}/{len(mixed)} / "
            f"{sum(r['escalated'] == 'True' for r in clear)}/{len(clear)}")


def summarize():
    path = os.path.join(OUT, "scores.csv")
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    live = [r for r in rows if r["mode"] in ("live", "code")] or rows
    def med(vals):
        v = [float(x) for x in vals if x not in ("", "None")]
        return statistics.median(v) if v else None
    lines = ["| Rung | Runs | Shifts found | Direction right | Verdict right | Noise (material housekeeping) | "
             "Quotes verbatim | $ per note | Seconds | Flagged: mixed pairs / clear pairs |", "|---|---|---|---|---|---|---|---|---|---|"]
    for rung in sorted({r["rung"] for r in live}):
        rr = [r for r in live if r["rung"] == rung]
        real = sum(int(r["real_shifts"]) for r in rr if not r["pair"].startswith("X"))
        found = sum(int(r["found"]) for r in rr if not r["pair"].startswith("X"))
        vr = [r for r in rr if r["verdict_ok"] in ("True", "False")]
        q_ok = sum(int(r["quotes_ok"]) for r in rr if r["quotes_ok"] not in ("", "None"))
        q_tot = sum(int(r["quotes_total"]) for r in rr if r["quotes_total"] not in ("", "None"))
        d_ok = sum(int(r.get("direction_right") or 0) for r in rr)
        d_n = sum(int(r.get("direction_scored") or 0) for r in rr)
        cost, secs = med(r["cost_usd"] for r in rr), med(r["seconds"] for r in rr)
        lines.append(f"| {rung} | {len(rr)} | {found}/{real} | {f'{d_ok}/{d_n} ({d_ok / d_n:.0%})' if d_n else 'n/a'} | "
                     f"{sum(r['verdict_ok'] == 'True' for r in vr)}/{len(vr)} | "
                     f"{sum(int(r['noise']) for r in rr)} | {f'{q_ok}/{q_tot}' if q_tot else 'n/a'} | "
                     f"{f'${cost:.3f}' if cost is not None else 'n/a'} | {secs if secs is not None else 'n/a'} | "
                     f"{flags(rr)} |")
    note = ("\nPairs X1-X3 (dev set only) are artificial controls (voter list rotated only; correct verdict: No material change). "
            "Costs assume $%.2f / $%.2f per million input / output tokens." % (PRICE_IN, PRICE_OUT))
    open(os.path.join(OUT, "summary.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n" + note + "\n")
    print("\n".join(lines) + note)
    f = os.path.relpath(OUT, HERE)
    print(f"\nSaved: {f}/summary.md, {f}/scores.csv, {f}/runs.jsonl")


if __name__ == "__main__":
    main()
