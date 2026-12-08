"""Downloadable brief (one release, one rung) as PDF or Markdown. PDF needs: pip install reportlab

Both formats follow the app's Brief tab, in the same order for every rung (a section a rung does not have is left out):
  1. Header             document and date, "vs" the previous release (the only place dates of the pair are shown), rung,
                        "Draft for analyst review"; then call · confidence · flag, a one-sentence summary and the checks
                        (quotes, coverage, cost, seconds)
  2. What changed       one row per policy change: tag | short title | only the words that changed; routine edits as a count
  3. What it means, Precedents [v4], Outside context [v3], What the other releases said, Unchanged
                        (other releases: minutes and press conferences first show, per change, the best-matching sentence
                        of the statement they are read with, or "not in the statement: new information"; code only)
  4. How this was made  checks in code, self-check and escalation, model, tokens, cost, run trace, limits
  Appendix              each change in full: why, before/after sentences, wording history over the last 3 releases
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
TYPE_NOUN = {"statement": "statement", "minutes": "minutes", "presser": "press conference", "speech": "speech"}
TAGS = ("HAWKISH", "DOVISH", "NEUTRAL")
DRAFT = "Draft for analyst review"


# ------------------------------------------------------------------ small helpers
def _long(d) -> str:
    try:
        x = date.fromisoformat(str(d))
        return f"{x:%b} {x.day}, {x.year}"
    except (ValueError, TypeError):
        return str(d or "")


def _short_date(d) -> str:
    try:
        x = date.fromisoformat(str(d))
        return f"{x:%b} {x.day}"
    except (ValueError, TypeError):
        return str(d or "")


ROUTINE = re.compile(r"\b(date|dates|attend|attendance|attendees|footnote|routine|format|formatting|boilerplate|typo|effective)\b",
                     re.I)


def _material(c) -> bool:
    """Same rule as the app (web/app.js isMaterial): the model's flag, else a routine topic is housekeeping."""
    m = c.get("material")
    return m if isinstance(m, bool) else not ROUTINE.search(str(c.get("topic") or ""))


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


def _words(s: str, n: int) -> str:
    w = str(s or "").split()
    return " ".join(w) if len(w) <= n else " ".join(w[:n]) + " \u2026"


MAXW = 8


_MONTHS = set("""january february march april may june july august september october november december
monday tuesday wednesday thursday friday saturday sunday noon""".split())
_FILL = set("a an and at by for from in of on or the to through was were with held continued".split())
_NAME_TOK = re.compile(r"[A-Z][a-z\u2019'-]+|[A-Z]\.?|Jr\.?")


def _routine_frag(d: str, i: str) -> bool:
    """A changed fragment that is only dates, times or names (meeting dates, attendance), e.g. "September 15," ->
    "October 27,", "10:30" -> "9:30", "Michelle W. Bowman". A bare number ("3.4" -> "3.1") is not routine."""
    toks = [t for t in (re.sub(r"^[^\w]+|[^\w.]+$", "", w) for w in f"{d} {i}".split()) if t]
    hit = False
    for t in toks:
        tl = t.lower().rstrip(".,")
        if tl in _MONTHS or tl in ("a.m", "p.m") or re.fullmatch(r"\d{1,2}:\d{2}|(19|20)\d\d", tl):
            hit = True
        elif _NAME_TOK.fullmatch(t):
            hit = True
        elif not (tl in _FILL or re.fullmatch(r"[\d.,/\u2013-]+(st|nd|rd|th)?", tl)):
            return False
    return hit


def _edits(old: str, new: str):
    """The word edits between two passages: ([(removed, added, context word after)], reworded?)."""
    a = [w for w in (old or "").split() if w != "\u2026"]
    b = [w for w in (new or "").split() if w != "\u2026"]
    if not a or not b:
        return ([(" ".join(a), " ".join(b), "")] if a or b else []), False
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    j = 0
    while j < len(a) - i and j < len(b) - i and a[-1 - j] == b[-1 - j]:
        j += 1
    D, I = a[i:len(a) - j], b[i:len(b) - j]
    if len(D) <= MAXW and len(I) <= MAXW:                           # one small span
        return [(" ".join(D), " ".join(I), "")], False
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops = sm.get_opcodes()
    edits = [(" ".join(a[i1:i2]), " ".join(b[j1:j2]), a[i2] if k + 1 < len(ops) and ops[k + 1][0] == "equal" else "")
             for k, (t, i1, i2, j1, j2) in enumerate(ops) if t != "equal"]
    return edits, sm.ratio() < 0.4


def _quote_pair(c):
    """The model's own before -> after quotes for a change, about MAXW words a side, starting just before they differ."""
    a, b = (c.get("prior") or "").split(), (c.get("newest") or "").split()
    if not a and not b:
        return None
    p = 0
    while p < len(a) and p < len(b) and a[p] == b[p]:
        p += 1
    s = max(0, p - 2)
    side = lambda w: ("\u2026 " if s and w else "") + _words(" ".join(w[s:]), MAXW) if w else ""
    q = lambda t: f"\u201c{t}\u201d" if t else ""
    return (q(side(a)), q(side(b)), "")


_VOTE_NAME = re.compile(r"[A-Z][a-z\u2019'-]+(?: [A-Z]\.)*(?: [A-Z][a-z\u2019'-]+)+")
_NOT_NAME = {"Chair", "Vice", "Committee", "Federal", "Reserve", "Open", "Market", "Board", "Governors", "System", "Bank",
             "Action", "None", "Note", "Implementation", "Treasury"}


def _votes(text: str):
    """(voted for, voted against, unanimous) from the last policy vote in a statement or minutes: surnames, with
    voted for None when the document gives no list (statements that say only "by a 12-0 vote")."""
    t = re.sub(r"\s+", " ", text or "")
    end = r"(?=Voting against|(?<![A-Z])\.\s|$)"                # a list ends at the next vote or sentence end
    fors = re.findall(r"Voting for (.*?)" + end, t)
    ags = re.findall(r"Voting against (.*?)(?=(?<![A-Z])\.\s|$)", t)
    sur = lambda seg: {n.split()[-1] for n in _VOTE_NAME.findall(seg[:1500]) if not set(n.split()) & _NOT_NAME}
    against = sur(ags[-1]) if ags else set()
    unanimous = not against and bool(fors or re.search(r"\b\d+\s*[\u2013\u2014-]\s*0 vote", t))
    return (sur(fors[-1]) if fors else None), against, unanimous


def _vote_moves(prior_text: str, new_text: str) -> str:
    """Names that moved between the votes for and against, e.g. "Cook, Hammack: voted for -> dissented"."""
    of, oa, o_all = _votes(prior_text)
    nf, na, _ = _votes(new_text)
    voted_for = lambda x: o_all or (of is not None and x in of)
    out = []
    for names, label in ((sorted(x for x in na - oa if voted_for(x)), "voted for \u2192 dissented"),
                         (sorted(x for x in na - oa if not voted_for(x)), "dissented"),
                         (sorted(x for x in oa - na if nf is None or x in nf), "dissented \u2192 voted for")):
        if names:
            out.append(f"{', '.join(names)}: {label}")
    return " \u00b7 ".join(out)


def _row_words(c, pairs, moves: str = "") -> list:
    """What a policy row shows as its changed words: [(removed, added, context word after)], the last item may be
    (None, "N", "") for edits not shown, or ("=", text, "") for a plain line. Display only.
    - a vote row whose names moved: "Cook, Hammack: voted for -> dissented"
    - routine fragments (dates, times, names) are never shown
    - if the diff is mostly routine, reworded, or more than 3 fragments: the model's own before -> after quotes"""
    text = " ".join(f"{p.get('old') or ''} {p.get('new') or ''}" for p in pairs) + f" {c.get('prior') or ''} {c.get('newest') or ''}"
    if moves and re.search(r"voting against|dissent", text + " " + str(c.get("topic") or ""), re.I):
        return [("=", moves, "")]
    edits, reworded = [], False
    for p in pairs:
        e, rw = _edits(p.get("old") or "", p.get("new") or "")
        edits += e
        reworded = reworded or rw
    keep = [x for x in edits if not _routine_frag(x[0], x[1])]
    if keep and not reworded and len(keep) <= 3 and len(keep) * 2 >= len(edits):
        return [(_words(d, MAXW), _words(i, MAXW), "") for d, i, _ in keep]
    q = _quote_pair(c)
    if q:
        return [q]
    segs = [(_words(d, MAXW), _words(i, MAXW), ctx) for d, i, ctx in keep[:2]]
    return segs + ([(None, str(len(keep) - 2), "")] if len(keep) > 2 else []) or [("=", "see details", "")]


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


EVAL_NOTE = "Not covered by the evaluation (statements only)."


def _context_docs(new, corpus):
    """The latest release of each other type published before this release: fedwatch/context.py, the same access
    function the rungs use (statement -> minutes + press conference; minutes -> statement + press conference;
    press conference -> same-day statement + minutes)."""
    from .context import recent_context
    return recent_context(corpus, new)


ANCHOR_MIN = 2.5        # BM25 score of the best statement sentence below which a change is "not in the statement"
ANCHOR_SHARED = 3       # ... and at least this many shared search words
ANCHOR_COVER = 0.5      # ... and the change's wording covers this share of the sentence (idf-weighted)


def _stem(w: str) -> str:
    """Light suffix stripping for the anchor match only ("raised" / "raise", "hikes" / "hike"); retrieval is unchanged."""
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


_IDF = {}


def _archive_idf(corpus) -> dict:
    """idf over the whole archive (the same BM25 tokens as fedwatch/rag.py), by stem; computed once per corpus."""
    from . import rag
    key = (len(corpus or []), max((d.date for d in corpus or []), default=""))
    if key not in _IDF:
        idf = {}
        for w, v in rag.Index(list(corpus or [])).idf.items():
            idf[_stem(w)] = min(v, idf.get(_stem(w), v))      # a stem is as common as its most common form
        _IDF.clear()
        _IDF[key] = idf
    return _IDF[key]


def _anchor_statement(new, corpus):
    """The FOMC statement a minutes or press-conference release is read with: the statement in its recent Fed context
    (the same meeting's statement for minutes; the same-day 2:00 p.m. statement for a press conference). None for a
    statement (it keeps the latest minutes and press conference)."""
    if new.doc_type == "statement":
        return None
    return next((d for d in _context_docs(new, corpus) if d.doc_type == "statement"), None)


def _query(r, by_id):
    from . import rag
    chs = [by_id[i] for i in r["ids"] if i in by_id]
    if chs:
        return rag.query_for(chs[0])
    return (r["pairs"][0].get("new") or r["pairs"][0].get("old") or ""), ""


def _anchor(rows, diff, new, corpus):
    """For each policy change: the best-matching sentence of the anchor statement (BM25 over its sentences, idf from
    the statement and the other context releases; code only, nothing is sent to the model), or None below the
    threshold ("not in the statement: new information")."""
    import math
    from collections import Counter
    from . import rag
    st = _anchor_statement(new, corpus)
    material = [r for r in rows if not r["housekeeping"]]
    if st is None or not material:
        return None
    full = _archive_idf(corpus)
    from .evidence import split_sentences as display_sentences      # keeps "Beth M. Hammack" in one sentence
    boiler = re.compile(r"^(For release|Federal Reserve issues|Implementation Note|For media inquiries)", re.I)
    sents = [x for x in display_sentences(st.text) if len(x.split()) >= 6 and not boiler.match(x)]
    toks = [Counter(_stem(w) for w in rag.tokens(x)) for x in sents]
    idf = full
    avg = (sum(sum(t.values()) for t in toks) / len(toks)) if toks else 1.0
    k1, b = 1.5, 0.75
    by_id = {c["id"]: c for c in (diff or {}).get("changes", [])}
    items = []
    for r in material:
        # the changed sentences shown for this change (both sides), not the whole passage: a focused query
        q = " ".join(x for p in r["pairs"] for x in (p.get("new"), p.get("old")) if x).replace("\u2026", " ")
        qt = {_stem(w) for w in (rag.tokens(q) or rag.tokens(_query(r, by_id)[0]))}
        best = (0.0, 0.0, None, [])
        for x, tf in zip(sents, toks):
            dl = sum(tf.values())
            sc = sum(idf.get(w, math.log(2)) * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * dl / avg))
                     for w in qt if w in tf)
            cover = sum(idf.get(w, 0) for w in set(tf) & qt) / (sum(idf.get(w, 0) for w in tf) or 1)
            if sc > best[0]:
                best = (sc, cover, x, sorted(set(tf) & qt, key=lambda w: -idf.get(w, 0)))
        sc, cover, x, shared = best
        if x:   # show the statement's own words, not their stems
            words = {}
            for w in rag.tokens(x):
                if _stem(w) in qt:
                    words.setdefault(_stem(w), w)
            shared = [words[w] for w in shared if w in words]
        ok = sc >= ANCHOR_MIN and cover >= ANCHOR_COVER and len(shared) >= ANCHOR_SHARED
        items.append(dict(n=r["n"], topic=r["topic"], tag=r["tag"], score=round(sc, 2), cover=round(cover, 2),
                          sentence=_clip(x, 300) if ok else None, shared=shared[:6] if ok else [],
                          checked=bool(ok and rag.canon(x) in rag.canon(st.text))))
    same = st.date == new.date
    title = f"{'This meeting’s statement' if same else 'Latest statement'} ({_short_date(st.date)})"
    note = ("The statement is released at 2:00 p.m., before the press conference at 2:30 p.m."
            if new.doc_type == "presser" and st.date == new.date else "")
    return dict(title=title, date=st.date, url=st.source_url, items=items, note=note, doc=st)


MATCH_SHARED = 3        # a match in another release is shown only with at least this many shared search words
MATCH_KEY = 12          # ... and if the quoted sentence covers MATCH_COVER of the idf weight of the query's 12 most
MATCH_COVER = 1 / 3     #     distinctive words (BM25 scores grow with query length, so they are not compared)
NO_MATCH = "No close match in the other releases."


def _vs_statement(rows, anchor, new, prior_released):
    """Display only. Minutes and press conferences are read against this meeting's statement, which the market
    already knows: the policy changes split into new (no sentence of the statement matched by code, _anchor) and
    already known (matched), then the full comparison with the previous release of the same type. None for statements."""
    if new.doc_type not in ("minutes", "presser") or not anchor:
        return None
    hit = {it["n"]: it for it in anchor["items"]}
    main = [r for r in rows if not r["housekeeping"]]
    same = anchor["title"].startswith("This meeting")
    noun = TYPE_NOUN.get(new.doc_type, new.doc_type)
    these = "these minutes" if new.doc_type == "minutes" else "this press conference"
    which = "this meeting\u2019s" if same else "the latest"
    return dict(
        new_title=f"What\u2019s new since {which} statement ({_short_date(anchor['date'])})",
        known_title="Already known from the statement",
        diff_title=(f"How {these} changed vs the {_short_date(prior_released)} {noun}" if prior_released
                    else f"How {these} changed"),
        new=[r["n"] for r in main if not (hit.get(r["n"]) or {}).get("sentence")],
        known=[dict(n=r["n"], sentence=hit[r["n"]]["sentence"]) for r in main if (hit.get(r["n"]) or {}).get("sentence")])


def _signalled(rows, said, said_docs, new):
    """Display only. Statements: r["signal"] = "Signalled in the Oct 7 minutes" when the recent-context match
    (_other_releases, weak matches already hidden) found a passage for the change in the latest minutes, else
    "Not signalled in the Oct 7 minutes". Nothing when there is no minutes in the recent context."""
    if new.doc_type != "statement":
        return
    mins = next((d for d in said_docs if d.doc_type == "minutes"), None)
    if mins is None:
        return
    when = _short_date(_avail(mins))
    found = {it["n"] for it in said for h in it["hits"] if h["type"] == TYPE_TITLE["minutes"]}
    for r in rows:
        if not r["housekeeping"]:
            r["signal"] = f"{'Signalled' if r['n'] in found else 'Not signalled'} in the {when} minutes"


def _other_releases(rows, diff, new, corpus, skip=None):
    """For each material change: the top 1-2 passages in the latest release of each other type (BM25, code only).
    Returns (items, searched documents). Nothing here calls a model."""
    from . import rag
    docs = [d for d in _context_docs(new, corpus) if d is not skip]     # the anchor statement is shown on its own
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
        key = set(sorted(qt, key=lambda w: -idx.idf.get(w, 0))[:MATCH_KEY])   # the query's most distinctive words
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
            both = set(rag.tokens(best)) & qt
            shared = sorted(both, key=lambda w: -idx.idf.get(w, 0))[:6]
            cover = sum(idx.idf.get(w, 0) for w in both & key) / (sum(idx.idf.get(w, 0) for w in key) or 1)
            if not shared:
                continue
            items.append(dict(type=TYPE_TITLE.get(d.doc_type, d.doc_type), date=d.date, released=rag.available(d),
                              url=d.source_url, quote=_clip(best, 240),
                              checked=rag.canon(best) in dc, shared=shared, n_shared=len(both), score=round(h["score"], 2),
                              cover=round(cover, 3)))
        out.append(dict(n=r["n"], topic=r["topic"], tag=r["tag"], hits=items))
    # display only: hide weak matches
    for it in out:
        it["hits"] = [h for h in it["hits"] if h["n_shared"] >= MATCH_SHARED and h["cover"] >= MATCH_COVER]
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
    material = [c for c in changes if _material(c)]
    housekeeping = [c for c in changes if not _material(c)]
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
    moves = _vote_moves(prior.text if prior is not None else "", new.text)
    for r, c in zip(rows, material + housekeeping):
        r["words"] = _row_words(c, r["pairs"], moves)

    anchor = _anchor(rows, diff, new, corpus)
    said, said_docs = _other_releases(rows, diff, new, corpus, skip=anchor["doc"] if anchor else None)
    if anchor:
        anchor = {k: v for k, v in anchor.items() if k != "doc"}
    vs = _vs_statement(rows, anchor, new, recent[0] if recent else prior_date)
    _signalled(rows, said, said_docs, new)

    esc = note.get("escalation") or run.get("escalation") or {}
    reasons = list(esc.get("reasons") or [])
    mixed = any("mixed" in r for r in reasons)
    shown = [re.sub(r"^mixed signals:\s*", "", r) for r in reasons] if mixed else reasons
    bottom = dict(lean=str(note.get("lean") or ""), confidence=note.get("confidence") or "",
                  reason=_first_sentence(note.get("summary")), flagged=bool(esc.get("needed")), mixed=mixed,
                  flag_reason=_first_upper("; ".join(shown)), raw=None if note else (run.get("text") or ""),
                  caveat=note.get("limits") if rung == "v0" else "", self_check=rung in ("v5", "v5lite"))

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
    chips = []
    for label, x, a, b in (("Quotes", q, "ok", "total"), ("Coverage", cv, "cited", "total"),
                           ("Precedent quotes", hs, "ok", "total"), ("Web quotes", cx, "ok", "total")):
        if x and x.get(b):
            chips.append((label, f"{x[a]}/{x[b]}", x[a] == x[b]))
    chips += [("Cost", f"${_cost(run):.3f}", None), ("Time", f"{run.get('seconds') or 0:.0f} sec", None)]
    if not code and changes:
        checks.append(("Changes", "found by the model, not by code (no code diff at this rung)"))

    return dict(
        kind=kind, released=released, meeting=new.date, prior=prior_date, rung=rung,
        prior_released=(recent[0] if recent else prior_date),
        since=(f"since the {_short_date(recent[0] if recent else prior_date)} {TYPE_NOUN.get(new.doc_type, new.doc_type)}"
               if (recent or prior_date) else ""),
        rung_label=RUNG_LABEL.get(rung, f"{rung}: {rung_name}"), generated=datetime.now(), model=model or "model",
        eval_note=EVAL_NOTE if new.doc_type != "statement" else None,
        said_note=("A press conference may use the statement from the same day: the statement is released at 2:00 p.m., "
                   "before the press conference at 2:30 p.m.")
                  if any(d.doc_type == "statement" and _avail(d) == released for d in said_docs) else "",
        ctx_title="Recent Fed context · sent to the model" if rung not in ("", "v0") else "What the other releases said",
        ctx_lead=(f"Sent to the model ({'whole documents' if rung == 'v1' else 'top 2 passages per change'}); matches below found by code."
                  if rung not in ("", "v0") else "Retrieved by code; not used for the call."),
        cited=[c for c in (note.get("recent") or []) if isinstance(c, dict)] if rung not in ("", "v0") else [],
        bottom=bottom, rows=rows, said=said, anchor=anchor, vs=vs, said_docs=[_doc_label(TYPE_TITLE.get(d.doc_type, d.doc_type), d.date,
                                                                    _avail(d)) for d in said_docs],
        history=_wording_history(material, code, new, recent_docs),
        precedents=precedents, context=context, checks=checks, chips=chips,
        implications=[dict(text=i.get("text") or "", assumption=i.get("assumption") or "")
                      for i in (note.get("implications") or []) if isinstance(i, dict)],
        unchanged=[u for u in (note.get("unchanged") or []) if isinstance(u, str)],
        limits=note.get("limits") or "", steps=run.get("steps") or [], self_check=rung in ("v5", "v5lite"),
        tokens_in=run.get("tokens_in") or 0, tokens_out=run.get("tokens_out") or 0, has_code=bool(code),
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


def _n_edits(rows) -> int:
    """Routine edits counted like the app: one per code-found change id, else one per row."""
    return sum(len(r["ids"]) for r in rows) or len(rows)


def _split_more(segs, n=2):
    more = int(segs[-1][1]) if segs and segs[-1][0] is None else 0
    segs = segs[:-1] if more else segs
    return segs[:n], more + max(0, len(segs) - n)


def _md_words(segs, n=2) -> str:
    def one(d, i, ctx):
        if d == "=":
            return i
        if d and i:
            return f"~~{d}~~ \u2192 **{i}**" + (f" {ctx}" if ctx else "")
        return f"*added* **{i}**" if i else f"*removed* ~~{d}~~"
    shown, more = _split_more(segs, n)
    out = " \u00b7 ".join(_md(one(*x)) for x in shown)
    return (out + (f" *+{more} more*" if more else "")) or "*no quote found*"


def _head_line(B) -> str:
    sub = [f"vs {_long(B['prior_released'])}" if B["prior_released"] else "No earlier release to compare with"]
    if B["released"] != B["meeting"]:
        sub.append(f"meeting of {_long(B['meeting'])}")
    return " · ".join(sub + [B["rung_label"], f"generated {B['generated']:%b %d, %Y %H:%M}"])


def _flag_text(b) -> str:
    if not b["flagged"]:
        return "no flag" if b.get("self_check") else ""
    return f"{'Mixed' if b['mixed'] else 'Flagged'} – analyst to confirm"


def build_markdown(new, run: dict, rung_name: str, model: str, **kw) -> str:
    B = brief(new, run, rung_name, model, **kw)
    L = [f"# Fed-Watch brief · {B['kind']} {_long(B['released'])}", "", _head_line(B) + "  ", f"**{DRAFT}**", ""]
    if B["eval_note"]:
        L += [f"*{B['eval_note']}*", ""]

    # 1. header: call, confidence, flag; one sentence; checks
    b = B["bottom"]
    if b["raw"] is not None:
        L += ["> No structured note at this rung. Model output:", ""] + [f"> {x}" for x in b["raw"].splitlines() if x.strip()]
    else:
        head = [f"**{(b['lean'] or 'No call').upper()}**"] + ([f"{b['confidence']} confidence"] if b["confidence"] else [])
        if _flag_text(b):
            head.append(f"**⚑ {_flag_text(b)}** *(self-check)*" if b["flagged"] else f"{_flag_text(b)} *(self-check)*")
        L += [" · ".join(head), ""]
        if b["reason"]:
            L += [b["reason"], ""]
        if b["caveat"]:
            L += [f"*{b['caveat']}*", ""]
    L += [" · ".join(f"{k} {v}" for k, v, _ in B["chips"]), ""]

    # 2. what changed: tag, title, only the changed words
    main = [r for r in B["rows"] if not r["housekeeping"]]
    routine = [r for r in B["rows"] if r["housekeeping"]]
    vs = B.get("vs")
    sig = lambda r: f"<br>*{r['signal']}*" if r.get("signal") else ""
    if vs and B["rows"]:
        by_n = {r["n"]: r for r in main}
        L += [f"## {vs['new_title']}", ""]
        if vs["new"]:
            L += ["| Tag | Change | Changed words |", "|---|---|---|"]
            L += [f"| {by_n[k]['tag'].capitalize()} | {_md(by_n[k]['topic'])} | {_md_words(by_n[k]['words'])} |" for k in vs["new"]]
        else:
            L.append("*No policy change beyond the statement.*")
        L.append("")
        if vs["known"]:
            L += [f"## {vs['known_title']}", "", "| Tag | Change | In the statement |", "|---|---|---|"]
            L += [f"| {by_n[x['n']]['tag'].capitalize()} | {_md(by_n[x['n']]['topic'])} | “{_md(x['sentence'])}” |"
                  for x in vs["known"]]
            L.append("")
    if B["rows"]:
        head = f"## {vs['diff_title']}" if vs else " ".join(x for x in ("## What changed", B["since"]) if x)
        L += [head + (" (v2)" if B["has_code"] else ""), "", "| Tag | Change | Changed words |", "|---|---|---|"]
        L += [f"| {r['tag'].capitalize()} | {_md(r['topic'])} | {_md_words(r['words'])}{sig(r)} |" for r in main]
        L.append("")
        if routine:
            L += [f"*+ {_n_edits(routine)} routine edit{'s' if _n_edits(routine) != 1 else ''} ({', '.join(r['topic'] for r in routine)})"
                  " · no policy signal.*", ""]
        L += ["*Why each change matters, the full before/after sentences and their wording history: see the appendix.*", ""]

    # 3. what it means, precedents, outside context, other releases, unchanged
    if B["implications"]:
        L += ["## What it means", "", "*Interpretation, not fact.*", ""]
        L += [f"{k}. {_md(i['text'])}" + (f" *(assumes {_md(i['assumption'])[:1].lower() + _md(i['assumption'])[1:]})*"
                                           if i["assumption"] else "") for k, i in enumerate(B["implications"], 1)]
        L.append("")
    if B["precedents"]:
        L += ["## Precedents (v4)", "", "*Similar wording in the archive and what followed. Only documents public before "
              f"the release ({_long(B['released'])}); outcomes after the release are not shown.*", ""]
        for p in B["precedents"]:
            when = f"{_long(p['date'])} · {p['type']}"
            when = f"[{when}]({p['url']})" if p.get("url") else when
            L += [f"**{when}**" + (f" – relates to: {_md(p['change'])}" if p["change"] else ""), "",
                  f"> “{_md(p['quote'])}”" + (" ✓ quote checked" if p["checked"] else " (quote not found in passage)"),
                  "", f"- Why it is similar: {_md(p['why'])}", f"- What happened next: {_md(p['next'])}"]
            if p["saved_next"]:
                L.append(f"  *(recomputed in code from the statements; the saved run said: {_md(p['saved_next'])})*")
            L.append("")
    if B["context"]:
        L += ["## Outside context (v3)", ""]
        for c in B["context"]:
            src = f"[{c['source']}]({c['url']})" if c.get("url") else c["source"]
            L.append(f"- {_md(c['claim'])} “{_md(c['quote'])}” ({src})"
                     + ("" if c["checked"] else " *(quote not found in source)*"))
        L.append("")
    an = B["anchor"]
    cited = B["cited"]
    if B["said"] or (an and an["items"]) or cited:
        L += [f"## {B['ctx_title']}", ""]
    if cited:
        L += ["### Cited by the model", ""]
        for c in cited:
            src = _doc_label(TYPE_TITLE.get(c["type"], c["type"]), c.get("date") or "", c.get("released") or "") if c.get("type") else f"passage {c.get('passage')}"
            src = f"[{src}]({c['url']})" if c.get("url") else src
            L.append(f"- {_md(c.get('note') or '')} “{_md(c.get('quote') or '')}” ({src})"
                     + ("" if c.get("verified") else " *(quote not found in passage)*"))
        L.append("")
    if an and an["items"]:
        t = f"[{an['title']}]({an['url']})" if an.get("url") else an["title"]
        L += [f"### {t}", "", "*Found by code; not used for the call.*" + (f" *{an['note']}*" if an["note"] else ""), ""]
        for it in an["items"]:
            L.append(f"- **{_md(it['topic'])}** ({it['tag'].capitalize()}): "
                     + (f"\u201c{_md(it['sentence'])}\u201d" if it["sentence"] else "*Not in the statement: new information*"))
        L.append("")
    if B["said"]:
        L += (["### Other releases", ""] if (an and an["items"]) or cited else []) + [
              f"*{B['ctx_lead']}* Searched: " + "; ".join(B["said_docs"]) + ".", ""]
        for it in B["said"]:
            L += [f"**{_md(it['topic'])}** ({it['tag'].capitalize()})", ""]
            for h in it["hits"]:
                src = _doc_label(h["type"], h["date"], h["released"])
                src = f"[{src}]({h['url']})" if h.get("url") else src
                if h.get("same_as"):
                    L.append(f"- {src}: same passage as above")
                    continue
                L.append(f"- {src}: “{_md(h['quote'])}”" + ("" if h["checked"] else " (quote not found in the document)")
                         + f" — matched on: {', '.join(h['shared'])}")
            if not it["hits"]:
                L.append(f"- *{NO_MATCH}*")
            L.append("")
        if B["said_note"]:
            L += [f"*{B['said_note']}*", ""]
    if B["unchanged"]:
        L += ["## Unchanged", ""] + [f"- “{_md(u)}”" for u in B["unchanged"]] + [""]

    # 4. how this was made
    L += ["## How this was made", ""] + [f"- **{k}:** {_md(v)}" for k, v in B["checks"]]
    L += [f"- **Model:** {B['model']} · {B['tokens_in']:,} tokens in, {B['tokens_out']:,} out · ${B['cost']:.3f} "
          f"(at ${PRICE_IN:.0f} / ${PRICE_OUT:.0f} per million tokens) · {B['seconds']:.0f} sec"]
    if B["steps"]:
        L.append("- **Run trace:** " + " → ".join(f"{s['name']} ({s['status']})" for s in B["steps"]))
    if B["limits"] and B["rung"] != "v0":
        L.append(f"- **Limits:** {_md(B['limits'])}")
    L.append("")

    # appendix: each change in full
    if B["rows"]:
        L += ["## Appendix: each change in full", "", "Added words in **bold**, removed words ~~struck through~~. "
              "Wording history: the sentence in the last 3 releases, oldest first.", ""]
        hist = {h["topic"]: h for h in B["history"]}
        for r in B["rows"]:
            L += [f"### {r['n']}. {_md(r['topic'])} ({r['tag'].capitalize()}" + (", routine" if r["housekeeping"] else "") + ")", ""]
            if r["why"]:
                L += [_md(r["why"]), ""]
            for p in r["pairs"]:
                if not (p.get("old") or p.get("new")):
                    L.append("- *No quote found*")
                    continue
                o, n = _md_marked(p.get("old") or "", p.get("new") or "", 1500)
                mark = " *(unverified)*" if p.get("unverified") else ""
                L += [f"- Before: {o or '*(new text)*'}{mark}", f"- After: {n or '*(removed)*'}{mark}"
                      + (f" *(+{p['more']} more changed sentences in this passage)*" if p.get("more") else "")]
            h = hist.get(r["topic"])
            if h and not r["housekeeping"]:
                L += ["", "Wording history:"]
                prev = None
                for d, s_ in h["versions"]:
                    label = _long(d) + (" (this release)" if d == B["meeting"] else "")
                    L.append(f"- {label}: " + ("*no similar sentence*" if not s_ else _md_marked(prev, s_)[1] if prev
                                                else _md(_clip(s_))))
                    prev = s_ or prev
            L.append("")

    L += ["---", f"{DRAFT}. Quotes and changes are checked in code; the interpretation is not. Not investment advice.", ""]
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
    BAND, BOX, INK, SEC, LINE, META, AMBER = (H(x) for x in ("#0A0A0A", "#141414", "#0A0A0A", "#737373", "#E5E5E5",
                                                             "#A3A3A3", "#F59E0B"))
    SOFT = H("#F5F5F5")
    TONE = {"HAWKISH": "#DC2626", "DOVISH": "#2563EB", "NEUTRAL": "#737373"}
    GREEN, WARN = "#15803D", "#B45309"
    PW, PH = letter
    MX = 0.65 * inch
    W = PW - 2 * MX
    T_SIZE, S_SIZE, B_SIZE, F_SIZE = 22, 14, 10, 8      # the only sizes

    FALLBACK = {"\u2691": "", "→": "->", "✓": "", "−": "-", "‹": "<", "›": ">", " ": " ",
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
        X = [e(w) if k == "equal" else f'<font color="#A3A3A3"><strike>{e(w)}</strike></font>' for k, w in ops if k != "ins"]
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

    def rtag(t):
        return f'  <font size="{F_SIZE}" color="#737373">[{e(t)}]</font>'

    def words_html(segs, n=2):
        gone = lambda x: f'<font color="#A3A3A3"><strike>{e(x)}</strike></font>'

        def one(d, i, ctx):
            if d == "=":
                return e(i)
            if d and i:
                return f"{gone(d)} \u2192 <b>{e(i)}</b>" + (f" {e(ctx)}" if ctx else "")
            return f'<font color="#737373">added</font> <b>{e(i)}</b>' if i else f'<font color="#737373">removed</font> {gone(d)}'
        shown, more = _split_more(segs, n)
        out = '  <font color="#A3A3A3">\u00b7</font>  '.join(one(*x) for x in shown)
        return (out + (f'  <font color="#737373">+{more} more</font>' if more else "")) or '<font color="#A3A3A3">no quote found</font>'

    def section(title, tag=""):
        return P(f"{e(title)}{rtag(tag) if tag else ''}", S["h1"])

    story = [Spacer(1, 1.05 * inch)]          # room for the header band drawn on page 1
    if B["eval_note"]:                        # minutes and press conferences: small note under the header
        story += [P(f"<i>{e(B['eval_note'])}</i>", S["foot"]), Spacer(1, 6)]

    # 1. header box: call, confidence, flag; one sentence; the checks
    b = B["bottom"]
    chips = '  <font color="#737373">\u00b7</font>  '.join(f'<font color="#A3A3A3">{e(k)}</font> '
                       + (f'<font color="{"#4ADE80" if ok else "#FBBF24"}">{e(v)}</font>' if ok is not None else e(v))
                       for k, v, ok in B["chips"])
    if b["raw"] is not None:
        bar = H(TONE["NEUTRAL"])
        inner = [P("<b>No structured note at this rung.</b> Model output:", S["white"])]
        inner += [P(e(re.sub(r"^#+\s*", "", x)).replace("**", ""), S["white"]) for x in b["raw"].splitlines() if x.strip()][:25]
        inner += [Spacer(1, 6), P(chips, S["white"])]
    else:
        lean = b["lean"] or "No call"
        bar = H(TONE.get(lean.upper(), "#16A34A" if lean.lower() == "no material change" else TONE["NEUTRAL"]))
        line = [e(lean.upper())]
        if b["confidence"]:
            line.append(f'<font name="{REG}" size="{B_SIZE}" color="#A3A3A3">{e(b["confidence"])} confidence</font>')
        if b["flagged"]:
            line.append(f'<font size="{B_SIZE}" color="#FBBF24">⚑ {e(_flag_text(b))}</font>'
                        f'<font name="{REG}" size="{F_SIZE}" color="#A3A3A3">  [self-check]</font>')
        elif b.get("self_check"):
            line.append(f'<font name="{REG}" size="{B_SIZE}" color="#A3A3A3">no flag</font>'
                        f'<font name="{REG}" size="{F_SIZE}" color="#737373">  [self-check]</font>')
        inner = [P("    ".join(line), S["call"]), Spacer(1, 4), P(e(b["reason"]), S["white"])]
        if b["caveat"]:
            inner += [Spacer(1, 4), P(f'<font color="#A3A3A3">{e(b["caveat"])}</font>', S["white"])]
        inner += [Spacer(1, 8), P(chips, S["white"])]
    box = Table([[inner]], colWidths=[W])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BOX), ("LINEBEFORE", (0, 0), (0, -1), 5, bar),
                             ("LEFTPADDING", (0, 0), (-1, -1), 16), ("RIGHTPADDING", (0, 0), (-1, -1), 16),
                             ("TOPPADDING", (0, 0), (-1, -1), 12), ("BOTTOMPADDING", (0, 0), (-1, -1), 14)]))
    story.append(box)

    # 2. what changed: one row per policy change, only the words that changed
    main = [r for r in B["rows"] if not r["housekeeping"]]
    routine = [r for r in B["rows"] if r["housekeeping"]]
    vs = B.get("vs")
    sig = lambda r: f'<br/><font color="#737373">{e(r["signal"])}</font>' if r.get("signal") else ""
    if vs and B["rows"]:
        by_n = {r["n"]: r for r in main}
        cw = [0.85 * inch, 2.15 * inch]
        story.append(section(vs["new_title"]))
        if vs["new"]:
            story.append(grid([[P(tag_html(by_n[k]["tag"]), S["body"]), P(f"<b>{e(by_n[k]['topic'])}</b>", S["body"]),
                                P(words_html(by_n[k]["words"]), S["body"])] for k in vs["new"]], cw + [W - sum(cw)], header=False))
        else:
            story.append(P("No policy change beyond the statement.", S["intro"]))
        if vs["known"]:
            story.append(section(vs["known_title"]))
            story.append(grid([[P(tag_html(by_n[x["n"]]["tag"]), S["body"]), P(f"<b>{e(by_n[x['n']]['topic'])}</b>", S["body"]),
                                P(f"<i>“{e(x['sentence'])}”</i>", S["body"])] for x in vs["known"]], cw + [W - sum(cw)], header=False))
    if B["rows"]:
        story.append(section(vs["diff_title"] if vs else " ".join(x for x in ("What changed", B["since"]) if x),
                             "v2" if B["has_code"] else ""))
        if main:
            cw = [0.85 * inch, 2.15 * inch]
            data = [[P(tag_html(r["tag"]), S["body"]), P(f"<b>{e(r['topic'])}</b>", S["body"]), P(words_html(r["words"]) + sig(r), S["body"])]
                    for r in main]
            story.append(grid(data, cw + [W - sum(cw)], header=False))
        note = []
        if routine:
            note.append(f"+ {_n_edits(routine)} routine edit{'s' if _n_edits(routine) != 1 else ''} "
                        f"({', '.join(r['topic'] for r in routine)}) · no policy signal.")
        note.append("Why each change matters, the full before/after sentences and their wording history: see the appendix.")
        story += [Spacer(1, 5), P(e(" ".join(note)), S["foot"])]

    # 3. what it means, precedents, outside context, other releases, unchanged
    if B["implications"]:
        story += [section("What it means"), P("Interpretation, not fact.", S["intro"]), Spacer(1, 3)]
        for k, i in enumerate(B["implications"], 1):
            ass = i["assumption"]
            story.append(P(f"{k}.  {e(i['text'])}" + (f'<br/><font color="#737373">Assumes {e(ass[:1].lower() + ass[1:])}</font>'
                                                      if ass else ""), S["body"]))
            story.append(Spacer(1, 4))
    if B["precedents"]:
        pend = [section("Precedents", "v4"), P("Similar wording in the archive and what followed. Only documents public "
                                                f"before the release ({e(_long(B['released']))}); outcomes after the release "
                                                "are not shown.", S["intro"])]
        for p in B["precedents"]:
            when = f"{_long(p['date'])} · {p['type']}"
            when = f'<link href="{e(p["url"])}" color="#2563EB"><b>{e(when)}</b></link>' if p.get("url") else f"<b>{e(when)}</b>"
            chk = "" if p["checked"] else f'  <font color="{WARN}"><b>quote not found in passage</b></font>'
            rel = f'<font color="#737373">  relates to: {e(p["change"])}</font>' if p["change"] else ""
            inner = [P(when + rel, S["body"]), Spacer(1, 3), P(f"<i>“{e(p['quote'])}”</i>{chk}", S["body"]), Spacer(1, 3),
                     P(f'<font color="#737373">Why it is similar:</font> {e(p["why"])}', S["body"]),
                     P(f'<font color="#737373">What happened next:</font> {e(p["next"])}', S["body"])]
            if p["saved_next"]:
                inner.append(P(f'Recomputed in code from the statements; the saved run said: {e(p["saved_next"])}', S["foot"]))
            card = Table([[inner]], colWidths=[W])
            card.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 12),
                                      ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 9),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
            story.append(KeepTogether(pend + [Spacer(1, 6), card]))
            pend = []
    if B["context"]:
        story.append(section("Outside context", "v3"))
        for c in B["context"]:
            src = f'<link href="{e(c["url"])}" color="#2563EB">{e(c["source"])}</link>' if c.get("url") else e(c["source"])
            ver = "" if c["checked"] else f' <font color="{WARN}">(quote not found in source)</font>'
            story.append(P(f"&bull; {e(c['claim'])} <i>“{e(c['quote'])}”</i>{ver} [{src}]", S["body"]))
            story.append(Spacer(1, 3))
    an = B["anchor"]
    if B["cited"]:
        story.append(section(B["ctx_title"]))
        story.append(P("Cited by the model", S["h2"]))
        for c in B["cited"]:
            src = e(_doc_label(TYPE_TITLE.get(c["type"], c["type"]), c.get("date") or "", c.get("released") or "")) if c.get("type") else f"passage {e(str(c.get('passage')))}"
            src = f'<link href="{e(c["url"])}" color="#2563EB">{src}</link>' if c.get("url") else src
            ver = "" if c.get("verified") else f' <font color="{WARN}">(quote not found in passage)</font>'
            story.append(P(f"&bull; {e(c.get('note') or '')} <i>“{e(c.get('quote') or '')}”</i>{ver} [{src}]", S["body"]))
            story.append(Spacer(1, 3))
    if an and an["items"]:
        t = f'<link href="{e(an["url"])}" color="#2563EB">{e(an["title"])}</link>' if an.get("url") else e(an["title"])
        lead = ([] if B["cited"] else [section(B["ctx_title"])]) + [P(f"<b>{t}</b>", S["h2"]),
                P("<b>Found by code; not used for the call.</b>" + (f" {e(an['note'])}" if an["note"] else ""), S["intro"]),
                Spacer(1, 4)]
        rows = [[P(f"{tag_html(it['tag'])}<br/><b>{e(it['topic'])}</b>", S["body"]),
                 P(f"<i>“{e(it['sentence'])}”</i>" if it["sentence"]
                   else f'<font color="{WARN}">Not in the statement: new information</font>', S["body"])] for it in an["items"]]
        story.append(KeepTogether(lead + [grid(rows, [1.75 * inch, W - 1.75 * inch], header=False)]))
    if B["said"]:
        lead = [P("Other releases", S["h2"]) if (an and an["items"]) or B["cited"] else section(B["ctx_title"]),
                P(f"<b>{e(B['ctx_lead'])}</b> Searched: " + e("; ".join(B["said_docs"])) + "."
                  + (f" {e(B['said_note'])}" if B["said_note"] else ""), S["intro"]), Spacer(1, 4)]
        cw = [1.75 * inch, W - 1.75 * inch]
        for it in B["said"]:
            rows = []
            for h in it["hits"]:
                src = e(_doc_label(h["type"], h["date"], h["released"]))
                src = f'<link href="{e(h["url"])}" color="#2563EB">{src}</link>' if h.get("url") else src
                if h.get("same_as"):
                    rows.append([P(src, S["body"]), P('<font color="#737373">Same passage as above.</font>', S["body"])])
                    continue
                chk = "" if h["checked"] else f'<font color="{WARN}"><b>quote not found in the document</b></font>  '
                rows.append([P(src, S["body"]), P(f"<i>“{e(h['quote'])}”</i><br/>{chk}"
                                                  f'<font color="#737373">Matched on: {e(", ".join(h["shared"]))}</font>', S["body"])])
            head = P(f"{tag_html(it['tag'])}  <b>{e(it['topic'])}</b>", S["body"])
            body = grid(rows, cw, header=False) if rows else P(f'<font color="#737373">{e(NO_MATCH)}</font>', S["body"])
            story.append(KeepTogether(lead + [Spacer(1, 6), head, Spacer(1, 3), body]))
            lead = []
    if B["unchanged"]:
        story.append(section("Unchanged"))
        story += [P(f"&bull; “{e(u)}”", S["body"]) for u in B["unchanged"]]

    # 4. how this was made
    made = [[P(f"<b>{e(k)}</b>", S["body"]), P(e(v), S["sec"])] for k, v in B["checks"]]
    made.append([P("<b>Model</b>", S["body"]),
                 P(e(f"{B['model']} · {B['tokens_in']:,} tokens in, {B['tokens_out']:,} out · ${B['cost']:.3f} "
                     f"(at ${PRICE_IN:.0f} / ${PRICE_OUT:.0f} per million tokens) · {B['seconds']:.0f} sec"), S["sec"])])
    if B["steps"]:
        made.append([P("<b>Run trace</b>", S["body"]),
                     P(e(" → ".join(f"{x['name']} ({x['status']})" for x in B["steps"])), S["sec"])])
    if B["limits"] and B["rung"] != "v0":
        made.append([P("<b>Limits</b>", S["body"]), P(e(B["limits"]), S["sec"])])
    story.append(KeepTogether([section("How this was made"), grid(made, [1.6 * inch, W - 1.6 * inch], header=False)]))

    # appendix: each change in full (why, before/after, wording history)
    if B["rows"]:
        story.append(PageBreak())
        lead = [P("Appendix: each change in full", S["h1"]),
                P("Added words in <b>bold</b>, removed words <strike>struck through</strike>. Wording history: the sentence "
                  "in the last 3 releases, oldest first; differences from the release before are marked.", S["intro"])]
        hist = {h["topic"]: h for h in B["history"]}
        for r in B["rows"]:
            rows = []
            for p in r["pairs"]:
                if not (p.get("old") or p.get("new")):
                    rows.append([P('<font color="#737373">Before / after</font>', S["body"]),
                                 P('<font color="#A3A3A3">No quote found</font>', S["body"])])
                    continue
                o, n = marked(p.get("old") or "", p.get("new") or "", 1500)
                mark = f' <font color="{WARN}" size="{F_SIZE}">(unverified)</font>' if p.get("unverified") else ""
                more = (f'<br/><font color="#A3A3A3" size="{F_SIZE}">+{p["more"]} more changed sentences in this passage'
                        f'</font>' if p.get("more") else "")
                rows.append([P('<font color="#737373">Before</font>', S["body"]),
                             P((o or '<font color="#A3A3A3">(new text)</font>') + mark, S["body"])])
                rows.append([P('<font color="#737373">After</font>', S["body"]),
                             P((n or '<font color="#A3A3A3">(removed)</font>') + mark + more, S["body"])])
            h = hist.get(r["topic"])
            spans = []
            if h and not r["housekeeping"]:
                prev = None
                rows.append([P("<b>Wording history</b>", S["sec"]), ""])
                spans.append(("SPAN", (0, len(rows) - 1), (-1, len(rows) - 1)))
                for d, s_ in h["versions"]:
                    lab = (f'<font color="#737373">{e(_long(d))}</font>'
                           + (f'<br/><font size="{F_SIZE}" color="#737373">this release</font>' if d == B["meeting"] else ""))
                    txt = ('<font color="#A3A3A3">no similar sentence</font>' if not s_
                           else marked(prev, s_)[1] if prev else e(_clip(s_)))
                    rows.append([P(lab, S["body"]), P(txt, S["body"])])
                    prev = s_ or prev
            bar = [("LINEBEFORE", (0, 0), (0, -1), 3, H(TONE.get(r["tag"], TONE["NEUTRAL"])))]
            title = f"{r['n']}. <b>{e(r['topic'])}</b>  {tag_html(r['tag'])}" + ('  <font color="#737373">routine</font>'
                                                                                    if r["housekeeping"] else "")
            head = lead + [Spacer(1, 10), P(title, S["h2"])] + ([P(e(r["why"]), S["intro"])] if r["why"] else [])
            story.append(KeepTogether(head))   # the heading travels with the table below (keepWithNext)
            if rows:                          # a plain table, so a long passage (minutes) can break across pages
                story.append(grid(rows, [1.25 * inch, W - 1.25 * inch], header=False, extra=spans + bar))
            lead = []

    # 1 + 6. header band (page 1) and footer (every page, "page X of Y")
    meta = A(_head_line(B).replace(" \u00b7 ", "  \u00b7  "))
    title = A(f"Fed-Watch brief · {B['kind']} {_long(B['released'])}")
    foot1 = A(f"Fed-Watch · {B['kind']} {_long(B['released'])} · {B['rung_label']}")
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
