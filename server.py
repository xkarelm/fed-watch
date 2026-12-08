"""Fed-Watch agent: local web app.

    python server.py            # then open http://localhost:8000

No framework: Python's standard library serves the page in web/ and a small JSON API.
The agent itself lives in pipeline.py (rungs), diff.py (exact work in code) and llm.py (Parley).
"""
import argparse
import csv
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from fedwatch import llm  # noqa: F401  (loads .env on import)
from fedwatch import rag
from fedwatch import selfcheck  # noqa: F401  (registers v5 and v5-lite and patches run_rung: must come before the pipeline import)
from fedwatch.diff import compute_diff, document_redline
from fedwatch.pipeline import RUNGS, Doc, recent_docs, run_rung

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
CORPUS_CSV = os.environ.get("FEDWATCH_CORPUS", os.path.join(HERE, "data", "corpus", "corpus.csv"))

# Rungs shown in the switcher. Built ones come from pipeline.RUNGS; the rest are greyed out.
LADDER = [("v0", "Model only"), ("v1", "+ Documents"), ("v2", "+ Code diff"), ("v3", "+ Web search"),
          ("v4", "+ RAG"), ("v5", "+ Self-check"), ("v5lite", "v2 + Self-check")]
ABOUT = {
    "v0": "The model gets only the document's date and type, never its text. This is the baseline every "
          "later rung has to beat.",
    "v1": "A detailed prompt plus the full text of the newest release, the previous one and two earlier ones. "
          "The model has to find the changes and the trend by reading.",
    "v2": "Code computes every changed sentence and word versus the previous release, and checks each one against "
          "the recent releases (new wording, returning wording, or long-standing wording dropped). The model only "
          "interprets this list, and code checks every quote and that every change was addressed.",
    "v3": "Adds web search. The model proposes queries, code searches, reads the pages and ranks official sources "
          "first, the model adds cited outside context, and code checks every web quote against its source. "
          "As-of mode keeps only pages dated before the release, to avoid look-ahead.",
    "v4": "Adds memory: retrieval over the whole Fed archive. For each change, code searches passages that were "
          "public before the release, attaches what the Committee did at the next meetings, and the model links "
          "precedents to changes. Code checks every precedent quote. Builds on v2; web search is the separate v3.",
    "v5": "v4 plus a self-check: the model checks its tags against explicit rules before writing, and code flags "
          "the note for analyst review when signals are mixed, a quote is not exact, a change was missed or the "
          "note was cut off.",
    "v5lite": "Deployed version. v2 plus the same self-check and escalation as v5, without the archive: the best "
              "calls in our final evaluation, at about 80% of v5's cost.",
}
SEES = {   # what the model can see, one line per rung (README: "What each rung can see")
    "v0": "Sees: the release's date and type only.",
    "v1": "Sees: newest + previous same-type release + up to 2 earlier ones, plus recent Fed context.",
    "v2": "Sees: code diff of the newest release, plus recent Fed context (top 2 passages per change).",
    "v3": "Sees: v2's input plus web pages dated before the release.",
    "v4": "Sees: v2's input plus Fed archive passages public before the release, with what followed.",
    "v5": "Sees: v4's input (archive + recent Fed context).",
    "v5lite": "Sees: v2's input (code diff + recent Fed context passages).",
}

STATE = {
    "docs": [],                     # list[Doc], newest first
    "runs": {},                     # (rung, new_id, prior_id) -> serialized result
    # keys come from .env only (loaded by fedwatch.llm at import); there is no settings screen
    "settings": {"api_key": os.getenv("PARLEY_API_KEY", ""), "base_url": os.getenv("PARLEY_BASE_URL", ""),
                 "model": os.getenv("PARLEY_MODEL", ""), "tavily": os.getenv("TAVILY_API_KEY", "")},
    "source": "",
}
LOCK = threading.Lock()


# ------------------------------------------------------------------ data
DEMO_RUNS_FILE = os.path.join(HERE, "data", "demo_runs.json")
RUNS_FILE = os.path.join(HERE, "scratch", "runs.json")


def _dkey(i):
    d = STATE["docs"][i]
    return f"{d.date}|{d.doc_type}|{d.speaker}"


def save_runs():
    """Keep every result on disk so runs survive a restart (run everything before a demo)."""
    rows = [dict(rung=r, new=_dkey(n), prior=_dkey(p) if p is not None else None, result=res)
            for (r, n, p), res in STATE["runs"].items()]
    try:
        os.makedirs(os.path.dirname(RUNS_FILE), exist_ok=True)
        tmp = RUNS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        os.replace(tmp, RUNS_FILE)
    except OSError as e:
        print(f"could not save runs: {e}")


def load_runs():
    index = {_dkey(i): i for i in range(len(STATE["docs"]))}
    # Load the packaged examples first. A local rerun takes precedence on restart.
    for path in (DEMO_RUNS_FILE, RUNS_FILE):
        try:
            with open(path, encoding="utf-8") as stream:
                rows = json.load(stream)
        except (OSError, ValueError):
            continue
        for row in rows:
            n = index.get(row["new"])
            if n is not None and row["prior"] is None:
                rung = selfcheck.OLD_IDS.get(row["rung"], row["rung"])   # old saved runs: v6 -> v5, v6lite -> v5lite
                STATE["runs"][(rung, n, None)] = dict(row["result"], rung=rung)


def load_docs():
    docs = []
    if os.path.exists(CORPUS_CSV):
        base = os.path.dirname(CORPUS_CSV)
        with open(CORPUS_CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                p = os.path.join(base, r["file"])
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as g:
                        docs.append(Doc(r["date"], r["type"], r.get("speaker", ""), g.read(), r.get("source_url", "")))
        STATE["source"] = f"corpus ({len(docs)} documents)"
    if not docs:   # fall back to the synthetic pair so the app always opens
        for fname, date in (("SYNTHETIC_newest_statement.txt", "2099-02-01"),
                            ("SYNTHETIC_prior_statement.txt", "2099-01-01")):
            with open(os.path.join(HERE, "data", "samples", fname), encoding="utf-8") as f:
                docs.append(Doc(date, "statement", "", f.read()))
        STATE["source"] = "synthetic test pair (no corpus found: run data/download_fed.py)"
    docs.sort(key=lambda d: (d.date, d.doc_type), reverse=True)
    STATE["docs"] = docs


def doc_meta(i, d):
    return dict(id=i, date=d.date, type=d.doc_type, speaker=d.speaker, words=len(d.text.split()), url=d.source_url,
                released=rag.available(d))


# Filed as a statement in corpus.csv but not a meeting statement (Aug 22, 2025 framework-review release).
# Never used as a previous release; eval.py excludes it too (EXCLUDE).
NOT_A_PRIOR = {("2025-08-22", "statement")}


def context(new_id):
    """The newest document is read against the previous releases of the same type (most recent first)."""
    docs = STATE["docs"]
    new = docs[new_id]
    recent = recent_docs([d for d in docs if (d.date, d.doc_type) not in NOT_A_PRIOR], new, k=3)
    ids = [next(i for i, d in enumerate(docs) if d is r) for r in recent]
    return new, recent, ids


def report_args(new_id):
    """(new document, keyword arguments for fedwatch/report.py), shared by the brief in the app and the PDF/Markdown."""
    new, recent, _ = context(new_id)
    diff = compute_diff(new.text, recent[0].text) if recent else None
    return new, dict(recent=[rag.available(r) for r in recent], rate_path=rag.rate_path(STATE["docs"]),
                     diff=diff, prior=recent[0] if recent else None, recent_docs=recent,
                     corpus=[d for d in STATE["docs"] if (d.date, d.doc_type) not in NOT_A_PRIOR])


BRIEF_CACHE = {}   # (doc id, rung, seconds, tokens) of a saved run -> display extras; a re-run has a new key


def for_display(res, new_id):
    """A copy of a saved run with display-only extras; the saved run and what the model received are unchanged:
    - code_changes[*].view: the changed sentences of each chunk (fedwatch/evidence.py)
    - note.precedents[*].outcome_true: what the Committee did next, from the true rate path, meetings before the release
    """
    from fedwatch import evidence, report
    out = dict(res)
    if res.get("code_changes"):
        out["code_changes"] = {i: dict(c, view=evidence.view(c.get("old") or "", c.get("new") or ""))
                               for i, c in res["code_changes"].items()}
    note = res.get("note") or {}
    if note.get("precedents"):
        if "true_path" not in STATE:
            STATE["true_path"] = report.true_rate_path([d for d in STATE["docs"] if (d.date, d.doc_type) not in NOT_A_PRIOR])
        released = rag.available(STATE["docs"][new_id])
        precs = []
        for p in note["precedents"]:
            o = report.true_outcome(STATE["true_path"], p.get("date") or "", released)
            precs.append(dict(p, outcome_true=o, outcome_true_text=report._true_outcome_text(o),
                              outcome_saved_text=report._saved_if_different(p.get("outcome") or {}, o)))
        out["note"] = dict(note, precedents=precs)
    key = (new_id, res.get("rung"), res.get("seconds"), res.get("tokens_in"), res.get("tokens_out"))
    if note and key in BRIEF_CACHE:
        out["brief"] = BRIEF_CACHE[key]
    elif note:  # the same code-only extras as the PDF: other releases of other types, wording history
        try:
            new, args = report_args(new_id)
            B = report.brief(new, dict(res, _released=rag.available(new)), "", STATE["settings"]["model"], **args)
            out["brief"] = dict(said=B["said"], said_docs=B["said_docs"], said_note=B["said_note"], anchor=B["anchor"],
                                history=[dict(h, versions=[list(v) for v in h["versions"]]) for h in B["history"]],
                                words=[r["words"] for r in B["rows"] if not r["housekeeping"]], no_match=report.NO_MATCH, vs=B["vs"],
                                signals=[r.get("signal", "") for r in B["rows"] if not r["housekeeping"]],
                                cost=B["cost"])
            BRIEF_CACHE[key] = out["brief"]
        except Exception:                               # noqa: BLE001  display extras only
            pass
    return out


def latest_id():
    docs = STATE["docs"]
    # default selection: the latest FOMC statement (not the newest release of any type)
    ids = [i for i, d in enumerate(docs) if d.doc_type == "statement" and (d.date, d.doc_type) not in NOT_A_PRIOR]
    return max(ids or range(len(docs)), key=lambda i: rag.available(docs[i])) if docs else None


def llm_kwargs():
    s = STATE["settings"]
    return dict(api_key=s["api_key"], base_url=s["base_url"], model=s["model"])


def serialize(rung, r):
    ex = r.extra or {}
    note, q, cov = ex.get("note"), ex.get("quotes"), ex.get("cover")
    user = r.user if len(r.user) <= 6000 else r.user[:6000] + f"\n\n... [{len(r.user) - 6000:,} more characters]"
    return dict(
        rung=rung, note=note, text=r.llm.text, mode=r.llm.mode, error=r.llm.error,
        truncated=getattr(r.llm, "truncated", False), estimated=getattr(r.llm, "estimated", False),
        tokens_in=r.llm.input_tokens, tokens_out=r.llm.output_tokens, seconds=round(r.llm.seconds, 1),
        steps=[dict(name=n, status=s, skipped=("skipped" in s or "not available" in s)) for n, s in r.steps],
        quotes=q, cover=cov, web=ex.get("web"), ctx=ex.get("ctx"), rag=ex.get("rag"), hist=ex.get("hist"),
        # full sentences behind each code-found change id, so the UI can show complete before/after wording
        code_changes={c["id"]: dict(kind=c["kind"], old=c["old"], new=c["new"]) for c in ex["diff"]["changes"]}
        if ex.get("diff") else None,
        system=r.system, user=user,
        lean=(note or {}).get("lean"), n_changes=len((note or {}).get("changes", [])) if note else None,
    )


# ------------------------------------------------------------------ http
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):        # keep the terminal quiet
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        return json.loads(self.rfile.read(n) or b"{}")


    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                return self._static("index.html", "text/html; charset=utf-8")
            if u.path in ("/app.js", "/style.css"):
                return self._static(u.path[1:], "text/javascript" if u.path.endswith(".js") else "text/css")
            if u.path == "/api/state":
                s = STATE["settings"]
                built = {r["id"] for r in RUNGS}
                return self._send(200, dict(
                    docs=[doc_meta(i, d) for i, d in enumerate(STATE["docs"])], source=STATE["source"],
                    ran=sorted({n for (_, n, _) in STATE["runs"]}), latest=latest_id(),
                    rungs=[dict(id=k, name=n, built=k in built, about=ABOUT.get(k, ""), sees=SEES.get(k, "")) for k, n in LADDER],
                    live=bool(s["api_key"] and s["base_url"] and s["model"]), model=s["model"],
                    search="tavily" if s["tavily"] else "none"))
            if u.path == "/api/diff":
                new, recent, _ = context(int(q["new"]))
                if not recent:
                    return self._send(200, dict(counts=dict(changed=0, added=0, removed=0), unchanged=0, paragraphs=[]))
                prior = recent[0]
                dd = compute_diff(new.text, prior.text)
                return self._send(200, dict(counts=dd["counts"], unchanged=dd["unchanged"],
                                            paragraphs=document_redline(new.text, prior.text)))
            if u.path == "/api/report":
                new_id, rung = int(q["new"]), q["rung"]
                res = STATE["runs"].get((rung, new_id, None))
                if not res:
                    return self._send(404, {"error": f"Run {rung} on this release first."})
                try:
                    from fedwatch import report
                except ImportError:
                    return self._send(500, {"error": "PDF export needs reportlab: run  pip install reportlab  and restart."})
                new, args = report_args(new_id)
                name = dict(LADDER).get(rung, rung).removeprefix("+ ")
                base = f"fedwatch_{rag.available(new)}_{new.doc_type}_{rung}"
                if q.get("fmt") == "md":
                    md = report.build_markdown(new, dict(res, _released=rag.available(new)), name,
                                               STATE["settings"]["model"], **args).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="{base}.md"')
                    self.send_header("Content-Length", str(len(md)))
                    self.end_headers()
                    self.wfile.write(md)
                    return
                pdf = report.build_pdf(new, dict(res, _released=rag.available(new)), name, STATE["settings"]["model"], **args)
                fname = f"{base}.pdf"
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(pdf)))
                self.end_headers()
                self.wfile.write(pdf)
                return
            if u.path == "/api/runs":
                new_id = int(q["new"])
                _, recent, ids = context(new_id)
                runs = {rung: for_display(res, new_id) for (rung, n, _p), res in STATE["runs"].items() if n == new_id}
                return self._send(200, dict(runs=runs, recent=[doc_meta(i, STATE["docs"][i]) for i in ids]))
            return self._send(404, {"error": "not found"})
        except Exception as e:                              # noqa: BLE001
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            b = self._body()
            if u.path == "/api/run":
                new_id = int(b["new"])
                new, recent, _ = context(new_id)
                prior = recent[0] if recent else None
                rungs = [r["id"] for r in RUNGS] if b.get("rung") == "all" else [b["rung"]]
                out = {}
                for rung in rungs:
                    needs = next(r["needs_text"] for r in RUNGS if r["id"] == rung)
                    if needs and (prior is None or not new.text.strip() or not prior.text.strip()):
                        continue
                    s = STATE["settings"]
                    res = serialize(rung, run_rung(rung, new, prior, web_mode=b.get("web_mode", "live"),
                                                   search_keys=dict(tavily=s["tavily"]),
                                                   corpus=STATE["docs"], recent=recent,
                                                   **llm_kwargs()))
                    with LOCK:
                        STATE["runs"][(rung, new_id, None)] = res
                        save_runs()
                    out[rung] = for_display(res, new_id)      # display copy; the saved run is unchanged
                return self._send(200, out)
            return self._send(404, {"error": "not found"})
        except Exception as e:                              # noqa: BLE001
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _static(self, name, ctype):
        with open(os.path.join(WEB, name), "rb") as f:
            return self._send(200, f.read(), ctype)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    load_docs()
    load_runs()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://localhost:{a.port}"
    print(f"Fed-Watch running at {url}  ·  data: {STATE['source']}  ·  {len(STATE['runs'])} saved runs  ·  Ctrl+C to stop")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
