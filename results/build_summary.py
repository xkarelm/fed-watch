"""Build results/summary_final.md from the eval summaries: v0 from *_v0_json, v1-v5lite from *_final.

Run:  python3 results/build_summary.py        (reads only results/*/summary.md and scores.csv; no model calls)
"""
import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = [("Development set (14 pairs + 3 controls, one run per pair)", "dev_v0_json", "dev_final"),
        ("New meetings (holdout): 9 pairs, labeled before testing, never used to tune the agent, one run per pair", "holdout_v0_json", "holdout_final")]
ORDER = ["v0", "v1", "v2", "v3", "v4", "v5", "v5lite"]


def rows(folder):
    """{rung: table row cells} from <folder>/summary.md."""
    out, header = {}, None
    for line in open(os.path.join(HERE, folder, "summary.md"), encoding="utf-8"):
        if not line.startswith("| "):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "Rung":
            header = cells
        elif cells[0] in ORDER:
            out[cells[0]] = cells
    return header, out


def total_cost(folder):
    p = os.path.join(HERE, folder, "scores.csv")
    with open(p, newline="", encoding="utf-8") as f:
        return sum(float(r["cost_usd"] or 0) for r in csv.DictReader(f))


def main():
    md = ["# Fed-Watch: final scorecard", "",
          "Official results. v0 comes from `results/*_v0_json/` (v0 sees no documents, so it was not re-run). "
          "v1-v5lite come from the final runs in `results/*_final/`: every rung from v1 also gets the latest "
          "published release of each other type (statement, minutes, press conference) before the release "
          "(v1: the documents; v2 and up: the top 2 passages per change). Earlier runs without that context are in "
          "`results/archive/` (scorecard: `results/archive/summary_before_context.md`).", ""]
    spent = 0.0
    for title, v0, final in SETS:
        h0, r0 = rows(v0)
        h1, r1 = rows(final)
        assert h0 == h1, (h0, h1)
        md += [f"## {title}", "", "| " + " | ".join(h0 + ["Source"]) + " |", "|" + "---|" * (len(h0) + 1)]
        for r in ORDER:
            src, cells = (v0, r0.get(r)) if r == "v0" else (final, r1.get(r))
            if cells:
                md.append("| " + " | ".join(cells + [f"`results/{src}/`"]) + " |")
        md.append("")
        spent += total_cost(final)
    md += ["Pairs X1-X3 (dev set only) are artificial controls (voter list rotated only; correct verdict: No material "
           "change). Costs assume $2.00 / $10.00 per million input / output tokens; cost and seconds are medians per note.",
           f"Final runs (v1-v5lite, both sets): ${spent:.2f} in total."]
    open(os.path.join(HERE, "summary_final.md"), "w", encoding="utf-8").write("\n".join(md) + "\n")
    print("wrote results/summary_final.md")


if __name__ == "__main__":
    main()
