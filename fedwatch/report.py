"""Downloadable brief (one release, one rung) as PDF or Markdown. PDF needs: pip install reportlab

Both formats follow the same structure, in the same order for every rung (a section a rung does not have is left out):
  1. Header             document and date, the release it is compared with, rung, generated time, "Draft for analyst review"
  2. Bottom line        overall call and a one-sentence reason; if flagged, "Mixed meeting - analyst to confirm"
  3. What changed       # | Previous wording | New wording | Tag | Why; housekeeping grouped last
  4. How this compares with the past
                        wording history over the last 3 releases (v2+); precedents from the archive (v4, v5);
                        outside context from the web (v3)
  5. Checks             quotes, coverage, self-check and escalation
  6. Footer             model, cost, seconds, page numbers
Everything shown comes from the saved run and from code (diff, sentence matching); nothing is generated at export time.
"""
import difflib
import io
import re
from datetime import date, datetime
from xml.sax.saxutils import escape

from .diff import canon, split_sentences
from .evidence import view as _view
from .rag import available as _avail

PRICE_IN, PRICE_OUT = 2.00, 10.00   # $ per million tokens, same assumption as eval.py
TYPE_TITLE = {"statement": "FOMC statement", "minutes": "FOMC minutes", "presser": "Press conference",
              "speech": "Speech"}
RUNG_LABEL = {"v0": "v0: model only", "v1": "v1: + documents", "v2": "v2: + code diff", "v3": "v3: + web search",
              "v4": "v4: + RAG (Fed archive)", "v5": "v5: v4 + self-check", "v5lite": "v5-lite: v2 + self-check"}
TAGS = ("HAWKISH", "DOVISH", "NEUTRAL")
DRAFT = "Draft for analyst review"


# ------------------------------------------------------------------ small helpers
def _long(d) -> str:
    try:
        x = date.fromisoformat(str(d))
        return f"{x:%b} {x.day}, {x.year}"
    except (ValueError, TypeError):
        return str(d or "")


def _ids(s) -> list:
    return re.findall(r"C\d+", str(s or ""))


def _first_sentence(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    m = re.match(r"(.+?[.!?])(\s|$)", s)
    return m.group(1) if m else s


def _first_upper(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def _clip(s: str, n: int = 420) -> str:
    """Shorten long passages (minutes, press conferences) so a row stays readable; the full text stays in the app."""
    s = s or ""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " \u2026"


def _word_ops(a: str, b: str):
    """[(kind, words)] with kind in equal / del / ins, or None when the sentences are too different to mark."""
    x, y = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    if sm.ratio() < 0.4:
        return None
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append(("equal", " ".join(x[i1:i2])))
            continue
        if i2 > i1:
            out.append(("del", " ".join(x[i1:i2])))
        if j2 > j1:
            out.append(("ins", " ".join(y[j1:j2])))
    return out


def _cost(run) -> float:
    return ((run.get("tokens_in") or 0) * PRICE_IN + (run.get("tokens_out") or 0) * PRICE_OUT) / 1e6


# ------------------------------------------------------------------ the brief, format-neutral
def _best_sentence(target: str, sentences: list):
    """The sentence in `sentences` closest to `target` (word overlap), or None if nothing is close."""
    t = canon(target).split()
    best, score = None, 0.0
    for s in sentences:
        r = difflib.SequenceMatcher(None, t, canon(s).split(), autojunk=False).ratio()
        if r > score:
            best, score = s, r
    return best if score >= 0.5 else None


def _wording_history(material, code, new, recent_docs, k=3):
    """For each material change: the matching sentence in each of the last k releases (oldest first), then the new one."""
    if not code or not recent_docs:
        return []
    docs = list(recent_docs)[:k][::-1]               # oldest first; recent_docs[0] is the prior release
    sents = {id(d): split_sentences(d.text) for d in docs}
    out = []
    for c in material:
        pid = next((i for i in _ids(c.get("id")) if i in code), None)
        if not pid:
            continue
        old, nw = code[pid].get("old") or "", code[pid].get("new") or ""
        versions = [(d.date, _best_sentence(old or nw, sents[id(d)])) for d in docs]
        versions.append((new.date, nw or None))
        out.append(dict(topic=c.get("topic") or pid, tag=str(c.get("tag") or "NEUTRAL").upper(), versions=versions))
    return out


CONTEXT_TYPES = ("statement", "minutes", "presser")
EVAL_NOTE = "Not covered by the evaluation (statements only)."


def _context_docs(new, corpus):
    """The latest release of EACH OTHER type that was public before this release
    (statement -> minutes + press conference; minutes -> statement + press conference; press conference -> statement + minutes)."""
    from .rag import available
    rel = available(new)
    # a press conference starts after the same day's statement (2:30 vs 2:00 p.m.), so that statement was already public
    pool = [d for d in (corpus or []) if available(d) < rel
            or (new.doc_type == "presser" and d.doc_type == "statement" and available(d) == rel)]
    pick = lambda t: max((d for d in pool if d.doc_type == t), key=available, default=None)
    return [d for d in (pick(t) for t in CONTEXT_TYPES if t != new.doc_type) if d is not None]


def _other_releases(rows, diff, new, corpus):
    """For each material change: the top 1-2 passages in the latest release of each other type (BM25, code only).
    Returns (items, searched documents). Nothing here calls a model."""
    from . import rag
    docs = _context_docs(new, corpus)
    material = [r for r in rows if not r["housekeeping"]]
    if not docs or not material:
        return [], docs
    idx = rag.Index(docs)
    by_id = {c["id"]: c for c in (diff or {}).get("changes", [])}
    out = []
    for r in material:
        chs = [by_id[i] for i in r["ids"] if i in by_id]
        if chs:
            q, phrase = rag.query_for(chs[0])
        else:
            q, phrase = (r["pairs"][0].get("new") or r["pairs"][0].get("old") or ""), ""
        qt = set(rag.tokens(q))
        items = []
        hits = idx.search(q, k=2, phrase=phrase)
        hits = [h for h in hits if h["score"] >= 0.6 * hits[0]["score"]] if hits else []   # 2nd only if nearly as strong
        for h in hits:
            d = docs[h["doc"]]
            # transcripts break lines mid-sentence: join the lines, then split on sentence ends; prefer full sentences
            flat = re.sub(r"\s+", " ", h["text"]).strip()
            sents = [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z\u201c\"])", flat) if len(x.split()) >= 8] or [flat]
            dc = rag.canon(d.text)
            sents = [x for x in sents if rag.canon(x) in dc] or sents        # quote only text that is in the document
            best = max(sents, key=lambda x: sum(idx.idf.get(w, 0) for w in set(rag.tokens(x)) & qt))
            shared = sorted(set(rag.tokens(best)) & qt, key=lambda w: -idx.idf.get(w, 0))[:6]
            if not shared:
                continue
            items.append(dict(type=TYPE_TITLE.get(d.doc_type, d.doc_type), date=d.date, released=rag.available(d),
                              url=d.source_url, quote=_clip(best, 240),
                              checked=rag.canon(best) in dc, shared=shared))
        if items:
            out.append(dict(n=r["n"], topic=r["topic"], tag=r["tag"], hits=items))
    seen = {}                                   # a passage already quoted under an earlier change: point back to it
    for it in out:
        for h in it["hits"]:
            k = (h["type"], h["date"], h["quote"])
            if k in seen:
                h["same_as"] = seen[k]
            else:
                seen[k] = it["n"]
    return out, docs


def _doc_label(t: str, d: str, released: str) -> str:
    if released and released != d:
        return f"{t} of the {_long(d)} meeting (released {_long(released)})"
    return f"{t}, {_long(d)}"


def _short(s: str, n: int = 25) -> str:
    w = str(s or "").split()
    return " ".join(w) if len(w) <= n else " ".join(w[:n]).rstrip(",;:.") + " \u2026"


def _outcome_text(o: dict, path_dates: list, released: str, since: str) -> str:
    """What the Committee did after a precedent, limited to meetings held before this release."""
    if not o or not o.get("next"):
        return "Not available."
    if o.get("next_date") and o["next_date"] >= released:
        return "Not yet known at the time of this release."
    text = f"{o['next']} at the next meeting ({_long(o['next_date'])})"
    later = [d for d in path_dates if d > since]
    nth = later[o["over"] - 1] if o.get("over") and len(later) >= o["over"] else None
    if nth and nth < released and o.get("total"):
        text += f"; {o['total']} over the next {o['over']} meetings"
    return text + "."


def true_rate_path(corpus) -> list:
    """The policy-rate path, from fedwatch/rag.py (the same function v4/v5 use for what they tell the model)."""
    from . import rag
    return rag.rate_path(corpus or [])


def true_outcome(path, since: str, released: str, n: int = 3):
    """rag.outcome_after (meetings held before the release only). None: no rate level known at `since`;
    {}: no meeting between `since` and the release."""
    from . import rag
    if not any(d <= since for d, _ in path):
        return None
    return rag.outcome_after(path, since, released=released, n=n)


def _saved_if_different(saved: dict, true) -> str:
    """The saved run's outcome, word for word, when it differs from the recomputed one (else "")."""
    keys = ("next_date", "next", "over", "total")     # (steps are not saved; the four keys decide)
    if not saved or (true and all(saved.get(k) == true.get(k) for k in keys)):
        return ""
    return (f"{saved.get('next')} at the next meeting ({_long(saved['next_date'])}); {saved.get('total')} over the next "
            f"{saved.get('over')} meetings" if saved.get("next_date") else "not available")


def _true_outcome_text(o) -> str:
    if o is None:
        return "Not available."
    if not o:
        return "Not yet known at the time of this release."
    text = " \u00b7 ".join(f"{_long(x['date'])}: {x['move']}" for x in o["steps"])
    if o["over"] > 1:
        text += f" (net {o['total']} over {o['over']} meetings)"
    return text + "."


def brief(new, run: dict, rung_name: str, model: str, recent=(), rate_path=(), diff=None, prior=None, recent_docs=None,
          corpus=None):
    """Collect everything the brief shows, in order. Both renderers read this and nothing else."""
    note = run.get("note") or {}
    released = run.get("_released") or new.date
    rung = run.get("rung") or ""
    kind = TYPE_TITLE.get(new.doc_type, new.doc_type) + (f" \u00b7 {new.speaker}" if getattr(new, "speaker", "") else "")
    prior_date = prior.date if prior is not None else (recent[0] if recent else None)
    code = run.get("code_changes") or {}
    changes = note.get("changes") or []
    material = [c for c in changes if c.get("material") is not False]
    housekeeping = [c for c in changes if c.get("material") is False]
    bad = {canon(b) for b in ((run.get("quotes") or {}).get("bad") or [])}

    def pairs(c):
        """Exact before/after wording for a change: from the code diff when it has the ids, else the model's quotes."""
        # display only: the changed sentences of each cited chunk, with "…" for the rest (no full passage in the brief)
        got = [dict(old=v["old"], new=v["new"], checked=True, more=v["more"],
                    short=_view(code[i].get("old") or "", code[i].get("new") or "", max_sents=1, ctx=0))
               for i in _ids(c.get("id")) if i in code
               for v in [_view(code[i].get("old") or "", code[i].get("new") or "")]]
        if got:
            return got
        return [dict(old=c.get("prior"), new=c.get("newest"), checked=False,
                     unverified=any(q and canon(q) in bad for q in (c.get("prior"), c.get("newest"))))]

    rows = [dict(n=i, topic=c.get("topic") or "", tag=str(c.get("tag") or "NEUTRAL").upper(), why=c.get("why") or "",
                 pairs=pairs(c), housekeeping=c in housekeeping, ids=_ids(c.get("id")))
            for i, c in enumerate(material + housekeeping, 1)]

    said, said_docs = _other_releases(rows, diff, new, corpus)

    esc = note.get("escalation") or run.get("escalation") or {}
    reasons = list(esc.get("reasons") or [])
    mixed = any("mixed" in r for r in reasons)
    shown = [re.sub(r"^mixed signals:\s*", "", r) for r in reasons] if mixed else reasons
    bottom = dict(lean=str(note.get("lean") or ""), confidence=note.get("confidence") or "",
                  reason=_first_sentence(note.get("summary")), flagged=bool(esc.get("needed")), mixed=mixed,
                  flag_reason=_first_upper("; ".join(shown)), raw=None if note else (run.get("text") or ""),
                  caveat=note.get("limits") if rung == "v0" else "")

    path_dates = sorted(d for d, _ in rate_path)
    true_path = true_rate_path(corpus) if corpus else None   # rate path read from the statements, in the brief only
    precedents = []
    topic_of = {i: c.get("topic") for c in changes for i in _ids(c.get("id"))}
    for p in note.get("precedents") or []:
        precedents.append(dict(date=p.get("date"), type=TYPE_TITLE.get(p.get("type"), p.get("type") or ""),
                               url=p.get("url"), quote=p.get("quote") or "", why=p.get("note") or "",
                               change=topic_of.get(p.get("change_id")) or p.get("change_id") or "",
                               next=(_true_outcome_text(true_outcome(true_path, p.get("date") or "", released))
                                     if true_path else _outcome_text(p.get("outcome") or {}, path_dates, released,
                                                                     p.get("date") or "")),
                               saved_next=_saved_if_different(p.get("outcome") or {},
                                                              true_outcome(true_path, p.get("date") or "", released)
                                                              if true_path else p.get("outcome") or {}),
                               checked=bool(p.get("verified"))))
    context = [dict(claim=c.get("claim") or "", quote=c.get("quote") or "", url=c.get("url"),
                    source=" \u00b7 ".join(x for x in (c.get("domain"), c.get("date")) if x) or "source",
                    checked=bool(c.get("verified"))) for c in (note.get("context") or [])]

    q, cv, hs, cx = run.get("quotes"), run.get("cover"), run.get("hist"), run.get("ctx")
    checks = []
    if q and q.get("total"):
        checks.append(("Quotes exact", f"{q['ok']}/{q['total']} found word for word in the Fed text"))
    if cv and cv.get("total"):
        miss = cv.get("missing") or []
        checks.append(("Coverage", f"{cv['cited']}/{cv['total']} code-found changes addressed"
                       + (f" (missing: {', '.join(miss)})" if miss else "")))
    if hs and hs.get("total"):
        checks.append(("Precedent quotes", f"{hs['ok']}/{hs['total']} found word for word in the archive passages"))
    if cx and cx.get("total"):
        checks.append(("Web quotes", f"{cx['ok']}/{cx['total']} found word for word in their sources"))
    if rung in ("v5", "v5lite"):
        rv = note.get("review") if isinstance(note.get("review"), dict) else {}
        own = "; ".join(x for x in (rv.get("reasons") or []) if isinstance(x, str))
        checks.append(("Self-check", "rules A to F applied before writing"
                       + (f"; the model asked for review: {own}" if rv.get("needed") and own else
                          "; the model did not ask for review" if rv else "")))
        checks.append(("Escalation (code)", ("FLAGGED for the analyst: " + "; ".join(reasons)) if esc.get("needed")
                       else "no flag"))
    if run.get("truncated"):
        checks.append(("Output", "the model's answer was cut off"))
    if not code and changes:
        checks.append(("Changes", "found by the model, not by code (no code diff at this rung)"))

    return dict(
        kind=kind, released=released, meeting=new.date, prior=prior_date, rung=rung,
        rung_label=RUNG_LABEL.get(rung, f"{rung}: {rung_name}"), generated=datetime.now(), model=model or "model",
        eval_note=EVAL_NOTE if new.doc_type != "statement" else None,
        said_note=("A press conference may use the statement from the same day: the statement is released at 2:00 p.m., "
                   "before the press conference at 2:30 p.m.")
                  if any(d.doc_type == "statement" and _avail(d) == released for d in said_docs) else "",
        bottom=bottom, rows=rows, said=said, said_docs=[_doc_label(TYPE_TITLE.get(d.doc_type, d.doc_type), d.date,
                                                                    _avail(d)) for d in said_docs],
        history=_wording_history(material, code, new, recent_docs),
        precedents=precedents, context=context, checks=checks,
        cost=_cost(run), seconds=run.get("seconds") or 0, mode=run.get("mode") or "",
        # statements are short: show whole sentences; minutes and press conferences get shorter excerpts
        clip=420 if new.doc_type == "statement" else 240, max_pairs=3 if new.doc_type == "statement" else 2,
        **_main_table(rows, new.doc_type),
    )


MAIN_ROWS = 8


def _main_table(rows, doc_type):
    """The first page shows the policy-relevant changes only (at most 8 rows, the first edit(s) of each); everything else,
    housekeeping included, is listed in full in the appendix."""
    pairs = 3 if doc_type == "statement" else 1
    main = [r for r in rows if not r["housekeeping"]][:MAIN_ROWS]
    if doc_type != "statement":          # long documents: the first changed sentence of each passage (all of it in the appendix)
        main = [dict(r, pairs=[dict(p, old=p["short"]["old"], new=p["short"]["new"], more=0) if p.get("short") else p
                               for p in r["pairs"]]) for r in main]
    shown = sum(min(len(r["pairs"]), pairs) for r in main)
    hidden = sum(len(r["pairs"]) for r in rows) - shown
    return dict(main_rows=main, main_pairs=pairs, main_clip=1500, more=hidden)   # views are already short


# ------------------------------------------------------------------ Markdown
def _md(s) -> str:
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def _md_marked(a: str, b: str, n: int = 420):
    a, b = _clip(a, n), _clip(b, n)
    ops = _word_ops(a, b) if a and b else None
    if ops is None:
        return _md(a), _md(b)
    A = [w if k == "equal" else f"~~{w}~~" for k, w in ops if k != "ins"]
    B = [w if k == "equal" else f"**{w}**" for k, w in ops if k != "del"]
    return _md(" ".join(A)), _md(" ".join(B))


def build_markdown(new, run: dict, rung_name: str, model: str, **kw) -> str:
    B = brief(new, run, rung_name, model, **kw)
    L = [f"# Fed-Watch brief \u00b7 {B['kind']} {_long(B['released'])}", ""]
    sub = [f"Compared with {_long(B['prior'])}" if B["prior"] else "No earlier release to compare with"]
    if B["released"] != B["meeting"]:
        sub.append(f"meeting of {_long(B['meeting'])}")
    L += [" \u00b7 ".join(sub) + "  ", f"Rung {B['rung_label']} \u00b7 generated {B['generated']:%b %d, %Y %H:%M}  ",
          f"**{DRAFT}**", ""]
    if B["eval_note"]:
        L += [f"*{B['eval_note']}*", ""]

    b = B["bottom"]
    L += ["## Bottom line", ""]
    if b["raw"] is not None:
        L += ["> No structured note at this rung. Model output:", ""] + [f"> {x}" for x in b["raw"].splitlines() if x.strip()]
    else:
        L.append(f"> **{b['lean'] or 'No call'}**" + (f" ({b['confidence']} confidence)" if b["confidence"] else "")
                 + (f": {b['reason']}" if b["reason"] else ""))
        if b["flagged"]:
            L += [">", f"> **{'Mixed meeting' if b['mixed'] else 'Flagged'} \u2013 analyst to confirm.** {b['flag_reason']}"]
        if b["caveat"]:
            L += [">", f"> {b['caveat']}"]
    L.append("")

    def md_table(rows, max_pairs, clip):
        out = ["| # | Previous wording | New wording | Tag | Why |", "|---|---|---|---|---|"]
        head = False
        for r in rows:
            if r["housekeeping"] and not head:
                out.append("| | **Housekeeping (no policy signal)** | | | |")
                head = True
            olds, news = [], []
            for p in r["pairs"][:max_pairs]:
                if not (p.get("old") or p.get("new")):
                    olds.append("*No quote found*")
                    news.append("*No quote found*")
                    continue
                o, n = _md_marked(p.get("old") or "", p.get("new") or "", clip)
                mark = " *(unverified)*" if p.get("unverified") else ""
                more = f" *(+{p['more']} more changed sentences in this passage)*" if p.get("more") else ""
                olds.append((o or "*(new text)*") + mark)
                news.append((n or "*(removed)*") + mark + more)
            out.append(f"| {r['n']} | {'<br>'.join(olds)} | {'<br>'.join(news)} | {r['tag'].capitalize()} | "
                       f"**{_md(r['topic'])}.** {_md(r['why'])} |")
        return out + [""]

    if B["rows"]:
        L += ["## What changed", "", "Policy-relevant changes first. Added words in **bold**, removed words "
              "~~struck through~~.", ""]
        L += md_table(B["main_rows"], B["main_pairs"], B["main_clip"])
        if B["more"]:
            L += [f"*+{B['more']} more changes (see appendix)*", ""]

    if B["said"]:
        L += ["## What the other releases said", "",
              "*Retrieved by code; not used for the call.* Searched: " + "; ".join(B["said_docs"]) + ".", ""]
        for it in B["said"]:
            L += [f"**#{it['n']} {_md(it['topic'])}** ({it['tag'].capitalize()})", ""]
            for h in it["hits"]:
                src = _doc_label(h["type"], h["date"], h["released"])
                src = f"[{src}]({h['url']})" if h.get("url") else src
                if h.get("same_as"):
                    L.append(f"- {src}: same passage as #{h['same_as']} \u2014 matched on: {', '.join(h['shared'])}")
                    continue
                L.append(f"- {src}: \u201c{_md(h['quote'])}\u201d" + (" \u2713 quote checked" if h["checked"] else
                                                                       " (quote not found in the document)")
                         + f" \u2014 matched on: {', '.join(h['shared'])}")
            L.append("")
        L += [f"*Only documents public before the release ({_long(B['released'])}) were searched."
              + (f" {B['said_note']}" if B["said_note"] else "") + "*", ""]

    def md_history():
        out = []
        if B["history"]:
            out += ["Each changed sentence as it read in the last 3 releases (oldest first). "
                  "Differences from the release before are marked.", ""]
            for h in B["history"]:
                out.append(f"**{_md(h['topic'])}** ({h['tag'].capitalize()})")
                out.append("")
                prev = None
                for d, s in h["versions"]:
                    label = f"{_long(d)}" + (" (this release)" if d == B["meeting"] else "")
                    if not s:
                        out.append(f"- {label}: *no similar sentence*")
                    elif prev:
                        out.append(f"- {label}: {_md_marked(prev, s)[1]}")
                    else:
                        out.append(f"- {label}: {_md(_clip(s))}")
                    prev = s or prev
                out.append("")
        return out

    if B["history"] or B["precedents"] or B["context"]:
        L += ["## How this compares with the past", ""]
        if B["history"]:
            L += ["*Wording history of each changed sentence (last 3 releases): see the appendix.*", ""]
        if B["precedents"]:
            L += ["### Precedents", "", "Similar wording in the past and what followed.", ""]
            for p in B["precedents"]:
                when = f"{_long(p['date'])} \u00b7 {p['type']}"
                when = f"[{when}]({p['url']})" if p.get("url") else when
                L += [f"**{when}**" + (f" \u2013 relates to: {_md(p['change'])}" if p["change"] else ""), "",
                      f"> \u201c{_md(p['quote'])}\u201d" + (" \u2713 quote checked" if p["checked"] else " (quote not found in passage)"),
                      "", f"- Why it is similar: {_md(p['why'])}", f"- What happened next: {_md(p['next'])}"]
                if p["saved_next"]:
                    L.append(f"  *(recomputed in code from the statements; the saved run said: {_md(p['saved_next'])})*")
                L.append("")
            L += [f"*Only documents public before the release ({_long(B['released'])}) were searched; outcomes after "
                  f"the release are not shown.*", ""]
        if B["context"]:
            L += ["### Outside context (web)", ""]
            for c in B["context"]:
                src = f"[{c['source']}]({c['url']})" if c.get("url") else c["source"]
                L.append(f"- {_md(c['claim'])} \u201c{_md(c['quote'])}\u201d ({src})"
                         + ("" if c["checked"] else " *(quote not found in source)*"))
            L.append("")

    if B["checks"]:
        L += ["## Checks", ""] + [f"- **{k}:** {_md(v)}" for k, v in B["checks"]] + [""]

    if B["rows"] and B["more"]:
        L += ["## Appendix: full list of changes", "", "Every change found, in the order of the table above, "
              "housekeeping last.", ""] + md_table(B["rows"], 10 ** 6, 1500)
    if B["history"]:
        L += ["## Appendix: wording history", ""] + md_history()

    L += ["---", f"Model {B['model']} \u00b7 cost ${B['cost']:.3f} (at ${PRICE_IN:.0f} / ${PRICE_OUT:.0f} per million tokens) \u00b7 "
          f"{B['seconds']:.0f} sec  ", f"{DRAFT}. Quotes and changes are checked in code; the interpretation is not. "
          "Not investment advice.", ""]
    return "\n".join(L)


# ------------------------------------------------------------------ PDF
_FONT = {}


def _font():
    """One embedded font family: Inter if its files are found, else the system Helvetica (embedded), else the
    built-in Helvetica (not embedded). Returns (regular, bold, italic, bold-italic, embedded)."""
    if _FONT:
        return _FONT["f"]
    import glob
    import os
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    here = os.path.join(os.path.dirname(__file__), "fonts")
    dirs = [here, os.path.expanduser("~/Library/Fonts"), "/Library/Fonts", "/usr/share/fonts/truetype/inter"]
    find = lambda name: next((p for d in dirs for p in glob.glob(os.path.join(d, name))), None)
    inter = [find(f"Inter-{s}.ttf") for s in ("Regular", "Bold", "Italic", "BoldItalic")]
    out = None
    try:
        if all(inter):
            faces = [TTFont(n, p) for n, p in zip(("FW", "FW-B", "FW-I", "FW-BI"), inter)]
        else:
            ttc = "/System/Library/Fonts/Helvetica.ttc"
            faces = [TTFont(n, ttc, subfontIndex=i) for n, i in zip(("FW", "FW-B", "FW-I", "FW-BI"), (0, 1, 2, 3))]
        for f in faces:
            pdfmetrics.registerFont(f)
        pdfmetrics.registerFontFamily("FW", normal="FW", bold="FW-B", italic="FW-I", boldItalic="FW-BI")
        for b, i, n in ((0, 0, "FW"), (1, 0, "FW-B"), (0, 1, "FW-I"), (1, 1, "FW-BI")):
            addMapping("FW", b, i, n)
        out = ("FW", "FW-B", "FW-I", "FW-BI", True)
    except Exception:   # noqa: BLE001  no embeddable font on this machine
        out = ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique", False)
    _FONT["f"] = out
    return out


def build_pdf(new, run: dict, rung_name: str, model: str, **kw) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    B = brief(new, run, rung_name, model, **kw)
    REG, BOLD, ITAL, _BI, embedded = _font()
    H = colors.HexColor
    BAND, BOX, INK, SEC, LINE, META, AMBER = (H(x) for x in ("#0B1220", "#111827", "#111827", "#6B7280", "#E5E7EB",
                                                             "#94A3B8", "#F59E0B"))
    SOFT = H("#F8FAFC")
    TONE = {"HAWKISH": "#DC2626", "DOVISH": "#2563EB", "NEUTRAL": "#6B7280"}
    GREEN, WARN = "#15803D", "#B45309"
    PW, PH = letter
    MX = 0.65 * inch
    W = PW - 2 * MX
    T_SIZE, S_SIZE, B_SIZE, F_SIZE = 22, 14, 10, 8      # the only sizes

    FALLBACK = {"→": "->", "✓": "", "−": "-", "‹": "<", "›": ">", " ": " ",
                " ": " ", "‑": "-", "≤": "<=", "≥": ">="}
    if embedded:
        from reportlab.pdfbase import pdfmetrics
        cmap = pdfmetrics.getFont(REG).face.charToGlyph

    def A(s) -> str:
        s = str(s or "")
        if embedded:   # keep every character the embedded font has; map the rest
            return "".join(ch if ord(ch) in cmap or ch in "\n\t" else FALLBACK.get(ch, "?") for ch in s)
        for a, b in (("→", "->"), ("≤", "<="), ("≥", ">="), ("−", "-"), ("‹", "<"),
                     ("›", ">"), (" ", " "), (" ", " "), ("‑", "-"), ("✓", "")):
            s = s.replace(a, b)
        return s.encode("cp1252", "replace").decode("cp1252")

    def e(s):
        return escape(A(s))

    def P(text, st):
        return Paragraph(A(text), st)

    base = dict(fontName=REG, textColor=INK, fontSize=B_SIZE, leading=14, alignment=TA_LEFT)
    S = {
        "h1": ParagraphStyle("h1", **{**base, "fontName": BOLD, "fontSize": S_SIZE, "leading": 18,
                                      "spaceBefore": 18, "spaceAfter": 6, "keepWithNext": 1}),
        "h2": ParagraphStyle("h2", **{**base, "fontName": BOLD, "spaceBefore": 10, "spaceAfter": 3, "keepWithNext": 1}),
        "body": ParagraphStyle("body", **base),
        "sec": ParagraphStyle("sec", **{**base, "textColor": SEC}),
        "white": ParagraphStyle("white", **{**base, "textColor": colors.white}),
        "call": ParagraphStyle("call", **{**base, "fontName": BOLD, "fontSize": S_SIZE, "leading": 18, "textColor": colors.white}),
        "th": ParagraphStyle("th", **{**base, "fontName": BOLD, "textColor": colors.white}),
        "foot": ParagraphStyle("foot", **{**base, "fontSize": F_SIZE, "leading": 10.5, "textColor": SEC}),
        "intro": ParagraphStyle("intro", **{**base, "fontSize": F_SIZE, "leading": 10.5, "textColor": SEC, "keepWithNext": 1}),
    }

    def marked(a, b, n=None):
        a, b = _clip(a, n or B["clip"]), _clip(b, n or B["clip"])
        ops = _word_ops(a, b) if a and b else None
        if ops is None:
            return e(a), e(b)
        X = [e(w) if k == "equal" else f'<font color="#9CA3AF"><strike>{e(w)}</strike></font>' for k, w in ops if k != "ins"]
        Y = [e(w) if k == "equal" else f"<b>{e(w)}</b>" for k, w in ops if k != "del"]
        return " ".join(X), " ".join(Y)

    def tag_html(t):
        return f'<font color="{TONE.get(t, TONE["NEUTRAL"])}"><b>{e(t.capitalize())}</b></font>'

    def grid(data, cw, header=True, extra=()):
        # long rows may break across pages; the header is not repeated (with splitInRow it would also repeat mid-page)
        t = Table(data, colWidths=cw, repeatRows=0, splitInRow=1)
        st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 1 if header else 0), (-1, -1), 0.5, LINE),
              ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
              ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]
        if header:
            st.append(("BACKGROUND", (0, 0), (-1, 0), BAND))
        t.setStyle(TableStyle(st + list(extra)))
        return t

    story = [Spacer(1, 1.05 * inch)]          # room for the header band drawn on page 1
    if B["eval_note"]:                        # minutes and press conferences: small note under the header
        story += [P(f"<i>{e(B['eval_note'])}</i>", S["foot"]), Spacer(1, 6)]

    # 2. bottom line
    b = B["bottom"]
    if b["raw"] is not None:
        bar = H(TONE["NEUTRAL"])
        inner = [P("<b>Bottom line.</b> No structured note at this rung. Model output:", S["white"])]
        inner += [P(e(re.sub(r"^#+\s*", "", x)).replace("**", ""), S["white"]) for x in b["raw"].splitlines() if x.strip()][:25]
    else:
        lean = b["lean"] or "No call"
        bar = H(TONE.get(lean.upper(), "#16A34A" if lean.lower() == "no material change" else TONE["NEUTRAL"]))
        conf = f'  <font name="{REG}" size="{B_SIZE}" color="#94A3B8">{e(b["confidence"])} confidence</font>' if b["confidence"] else ""
        inner = [P(f'<font size="{F_SIZE}" color="#94A3B8"><b>BOTTOM LINE</b></font>', S["white"]), Spacer(1, 2),
                 P(f"{e(lean.upper())}{conf}", S["call"]), Spacer(1, 2), P(e(b["reason"]), S["white"])]
        if b["flagged"]:
            label = "Mixed meeting – analyst to confirm." if b["mixed"] else "Flagged – analyst to confirm."
            inner += [Spacer(1, 6), P(f'<font color="#FBBF24"><b>{e(label)}</b></font> '
                                      f'<font color="#CBD5E1">{e(b["flag_reason"])}</font>', S["white"])]
        if b["caveat"]:
            inner += [Spacer(1, 6), P(f'<font color="#CBD5E1">{e(b["caveat"])}</font>', S["white"])]
    box = Table([[inner]], colWidths=[W])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BOX), ("LINEBEFORE", (0, 0), (0, -1), 5, bar),
                             ("LEFTPADDING", (0, 0), (-1, -1), 16), ("RIGHTPADDING", (0, 0), (-1, -1), 16),
                             ("TOPPADDING", (0, 0), (-1, -1), 12), ("BOTTOMPADDING", (0, 0), (-1, -1), 14)]))
    story.append(box)

    # 3. what changed
    def change_table(rows, max_pairs, clip, short=True, split=False):
        """split=True (appendix): one table row per edit, so a change with many edits can break across pages."""
        cw = [0.32 * inch, 2.2 * inch, 2.2 * inch, 0.78 * inch]
        cw.append(W - sum(cw))
        data = [[P(x, S["th"]) for x in ("#", "Previous wording", "New wording", "Tag", "Why")]]
        extra, head = [], False
        for r in rows:
            if r["housekeeping"] and not head:
                data.append([P("<b>Housekeeping (no policy signal)</b>", S["sec"]), "", "", "", ""])
                k = len(data) - 1
                extra += [("SPAN", (0, k), (-1, k)), ("BACKGROUND", (0, k), (-1, k), SOFT)]
                head = True
            olds, news = [], []
            for p in r["pairs"][:max_pairs]:
                if not (p.get("old") or p.get("new")):
                    olds.append('<font color="#9CA3AF">No quote found</font>')
                    news.append('<font color="#9CA3AF">No quote found</font>')
                    continue
                o, n = marked(p.get("old") or "", p.get("new") or "", clip)
                mark = f' <font color="{WARN}" size="{F_SIZE}">(unverified)</font>' if p.get("unverified") else ""
                more = (f'<br/><font color="#9CA3AF" size="{F_SIZE}">+{p["more"]} more changed sentences in this passage'
                        f'</font>' if p.get("more") else "")
                olds.append((o or '<font color="#9CA3AF">(new text)</font>') + mark)
                news.append((n or '<font color="#9CA3AF">(removed)</font>') + mark + more)
            why = _short(r["why"]) if short else r["why"]
            first = [P(str(r["n"]), S["sec"]), P(tag_html(r["tag"]), S["body"]),
                     P(f"<b>{e(r['topic'])}.</b> <font color=\"#6B7280\">{e(why)}</font>", S["body"])]
            if split:
                for k, (o, n) in enumerate(zip(olds, news)):
                    a, b, c = first if k == 0 else ("", "", "")
                    data.append([a, P(o, S["body"]), P(n, S["body"]), b, c])
                    if k:
                        extra.append(("LINEABOVE", (1, len(data) - 1), (2, len(data) - 1), 0.25, LINE))
                continue
            data.append([first[0], P("<br/><br/>".join(olds), S["body"]), P("<br/><br/>".join(news), S["body"]),
                         first[1], first[2]])
        return grid(data, cw, extra=extra)

    if B["rows"]:
        story.append(P("What changed", S["h1"]))
        story.append(P("Policy-relevant changes first. Added words in <b>bold</b>, removed words <strike>struck through"
                       "</strike>. Tags are relative to the previous release.", S["intro"]))
        story.append(Spacer(1, 4))
        story.append(change_table(B["main_rows"], B["main_pairs"], B["main_clip"]))
        if B["more"]:
            story.append(Spacer(1, 4))
            story.append(P(f"+{B['more']} more changes (see appendix)", S["sec"]))

    # 3b. what the other releases said
    if B["said"]:
        lead = [P("What the other releases said", S["h1"]),          # heading travels with the first card
                P("<b>Retrieved by code; not used for the call.</b> Searched: " + e("; ".join(B["said_docs"])) + ".",
                  S["intro"]), Spacer(1, 4)]
        cw = [1.75 * inch, W - 1.75 * inch]
        for it in B["said"]:
            rows = []
            for h in it["hits"]:
                src = e(_doc_label(h["type"], h["date"], h["released"]))
                src = f'<link href="{e(h["url"])}" color="#2563EB">{src}</link>' if h.get("url") else src
                if h.get("same_as"):
                    rows.append([P(src, S["body"]), P(f'<font color="#6B7280">Same passage as #{h["same_as"]}. '
                                                      f'Matched on: {e(", ".join(h["shared"]))}</font>', S["body"])])
                    continue
                chk = (f'<font color="{GREEN}"><b>quote checked</b></font>' if h["checked"]
                       else f'<font color="{WARN}"><b>quote not found in the document</b></font>')
                rows.append([P(src, S["body"]),
                             P(f"<i>“{e(h['quote'])}”</i><br/>{chk}  "
                               f'<font color="#6B7280">Matched on: {e(", ".join(h["shared"]))}</font>', S["body"])])
            head = P(f"<b>#{it['n']} {e(it['topic'])}</b>  {tag_html(it['tag'])}", S["body"])
            story.append(KeepTogether(lead + [Spacer(1, 6), head, Spacer(1, 3), grid(rows, cw, header=False)]))
            lead = []
        story.append(Spacer(1, 5))
        story.append(P(f"Only documents public before the release ({e(_long(B['released']))}) were searched."
                       + (f" {e(B['said_note'])}" if B["said_note"] else ""), S["foot"]))

    # 4. how this compares with the past
    if B["history"] or B["precedents"] or B["context"]:
        pend = [P("How this compares with the past", S["h1"])]   # headings travel with the first card below them

        def put(flow):
            story.append(KeepTogether(pend + [Spacer(1, 6), flow]))
            pend.clear()

        if B["history"]:
            story.extend(pend)
            pend.clear()
            story.append(P("Wording history of each changed sentence (last 3 releases): see the appendix.", S["sec"]))
            story.append(Spacer(1, 4))
        if B["precedents"]:
            pend += [P("Precedents", S["h2"]), P("Similar wording in the past and what followed.", S["intro"])]
            for p in B["precedents"]:
                when = f"{_long(p['date'])} · {p['type']}"
                when = f'<link href="{e(p["url"])}" color="#2563EB"><b>{e(when)}</b></link>' if p.get("url") else f"<b>{e(when)}</b>"
                chk = (f'<font color="{GREEN}"><b>quote checked</b></font>' if p["checked"]
                       else f'<font color="{WARN}"><b>quote not found in passage</b></font>')
                rel = f'<font color="#6B7280">  relates to: {e(p["change"])}</font>' if p["change"] else ""
                inner = [P(when + rel, S["body"]), Spacer(1, 3),
                         P(f"<i>“{e(p['quote'])}”</i>  {chk}", S["body"]), Spacer(1, 3),
                         P(f'<font color="#6B7280">Why it is similar:</font> {e(p["why"])}', S["body"]),
                         P(f'<font color="#6B7280">What happened next:</font> {e(p["next"])}', S["body"])]
                if p["saved_next"]:
                    inner.append(P(f'Recomputed in code from the statements; the saved run said: {e(p["saved_next"])}',
                                   S["foot"]))
                card = Table([[inner]], colWidths=[W])
                card.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 12),
                                          ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 9),
                                          ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
                put(card)
            story.append(Spacer(1, 5))
            story.append(P(f"Only documents public before the release ({e(_long(B['released']))}) were searched; "
                           "outcomes after the release are not shown.", S["foot"]))
        if B["context"]:
            story.extend(pend)
            pend.clear()
            story.append(P("Outside context (web)", S["h2"]))
            for c in B["context"]:
                src = f'<link href="{e(c["url"])}" color="#2563EB">{e(c["source"])}</link>' if c.get("url") else e(c["source"])
                ver = "" if c["checked"] else f' <font color="{WARN}">(quote not found in source)</font>'
                story.append(P(f"&bull; {e(c['claim'])} <i>“{e(c['quote'])}”</i>{ver} [{src}]", S["body"]))
                story.append(Spacer(1, 3))

    # 5. checks
    if B["checks"]:
        rows = [[P(f"<b>{e(k)}</b>", S["body"]), P(e(v), S["sec"])] for k, v in B["checks"]]
        story.append(KeepTogether([P("Checks", S["h1"]), grid(rows, [1.6 * inch, W - 1.6 * inch], header=False)]))

    # appendix: the full table, then the wording history
    if (B["rows"] and B["more"]) or B["history"]:
        story.append(PageBreak())
    if B["rows"] and B["more"]:
        story.append(P("Appendix: full list of changes", S["h1"]))
        story.append(P("Every change found, in the order of the table above, housekeeping last.", S["intro"]))
        story.append(Spacer(1, 4))
        story.append(change_table(B["rows"], 10 ** 6, 1500, short=False, split=True))
    if B["history"]:
        lead = [P("Appendix: wording history", S["h1"]),
                P("Each changed sentence as it read in the last 3 releases, oldest first. "
                  "Differences from the release before are marked.", S["intro"])]
        for h in B["history"]:
            rows, prev = [], None
            for d, s_ in h["versions"]:
                lab = f"<b>{e(_long(d))}</b>" + (f'<br/><font size="{F_SIZE}" color="#6B7280">this release</font>'
                                                if d == B["meeting"] else "")
                if not s_:
                    txt = '<font color="#9CA3AF">no similar sentence</font>'
                elif prev:
                    txt = marked(prev, s_)[1]
                else:
                    txt = e(_clip(s_))
                rows.append([P(lab, S["body"]), P(txt, S["body"])])
                prev = s_ or prev
            t = grid(rows, [1.15 * inch, W - 1.15 * inch - 14], header=False)
            card = Table([[[P(f"<b>{e(h['topic'])}</b>  {tag_html(h['tag'])}", S["body"]), Spacer(1, 3), t]]],
                         colWidths=[W])
            card.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 3, H(TONE.get(h["tag"], TONE["NEUTRAL"]))),
                                      ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
            story.append(KeepTogether(lead + [Spacer(1, 6), card]))
            lead = []

    # 1 + 6. header band (page 1) and footer (every page, "page X of Y")
    meta = [f"Compared with {_long(B['prior'])}" if B["prior"] else "No earlier release to compare with"]
    if B["released"] != B["meeting"]:
        meta.append(f"meeting of {_long(B['meeting'])}")
    meta += [B["rung_label"], f"generated {B['generated']:%b %d, %Y %H:%M}"]
    meta = A("  ·  ".join(meta))
    title = A(f"Fed-Watch brief · {B['kind']} {_long(B['released'])}")
    foot1 = A(f"Model {B['model']} · cost ${B['cost']:.3f} (at ${PRICE_IN:.0f} / ${PRICE_OUT:.0f} per million tokens) "
              f"· {B['seconds']:.0f} sec")
    foot2 = A(f"{DRAFT}. Quotes and changes are checked in code; the interpretation is not. Not investment advice.")

    def band(c):
        top = 1.35 * inch
        c.setFillColor(BAND)
        c.rect(0, PH - top, PW, top, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont(BOLD, T_SIZE)
        c.drawString(MX, PH - 0.68 * inch, title)
        c.setFillColor(META)
        c.setFont(REG, B_SIZE)
        c.drawString(MX, PH - 0.93 * inch, meta)
        chip = A(DRAFT.upper())
        cw_ = c.stringWidth(chip, BOLD, F_SIZE) + 14
        c.setFillColor(AMBER)
        c.roundRect(MX, PH - 1.2 * inch, cw_, 14, 3, stroke=0, fill=1)
        c.setFillColor(BAND)
        c.setFont(BOLD, F_SIZE)
        c.drawString(MX + 7, PH - 1.2 * inch + 4.2, chip)

    class Numbered(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            k.setdefault("initialFontName", REG)     # no stray reference to the built-in, non-embedded Helvetica
            k.setdefault("initialFontSize", B_SIZE)
            super().__init__(*a, **k)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._pages)
            for st in self._pages:
                self.__dict__.update(st)
                if self._pageNumber == 1:
                    band(self)
                self.setStrokeColor(LINE)
                self.setLineWidth(0.5)
                self.line(MX, 0.62 * inch, PW - MX, 0.62 * inch)
                self.setFont(REG, F_SIZE)
                self.setFillColor(SEC)
                self.drawString(MX, 0.45 * inch, foot1)
                self.drawString(MX, 0.32 * inch, foot2)
                self.drawRightString(PW - MX, 0.45 * inch, f"Page {self._pageNumber} of {n}")
                super().showPage()
            super().save()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=MX, rightMargin=MX, topMargin=0.6 * inch,
                            bottomMargin=0.8 * inch, title=title, author="Fed-Watch agent")
    doc.build(story, canvasmaker=Numbered)
    return buf.getvalue()
