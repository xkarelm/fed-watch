"""Recent Fed context: the latest release of each OTHER type published before a release. Code only.

    statement           -> the latest minutes and the latest press conference published before it
    minutes             -> that meeting's statement and press conference (published weeks before the minutes)
    press conference    -> the same-day statement (2:00 p.m., before the 2:30 p.m. press conference)
                           and the latest minutes published before it

recent_context() is the one access function: the rungs (v1: whole documents; v2 and up: passages matched to each
change), the app and the PDF brief all use it. Nothing dated on or after the release is ever returned
(tests/test_recent_context.py).
"""
import re

from . import rag

TYPES = ("statement", "minutes", "presser")
NOT_A_RELEASE = {("2025-08-22", "statement")}   # framework-review press release mislabeled as a statement
MAX_WORDS = 3000                                # v1: each context document is cut at a sentence end below this
PER_CHANGE = 2                                  # v2 and up: BM25 passages per change


def heading(new) -> str:
    return f"RECENT FED CONTEXT (other release types, published before {rag.available(new)})"


def recent_context(corpus, new) -> list:
    """The latest release of each other type published strictly before `new` (a press conference may also use the
    statement released the same day, which comes out first). Ordered statement, minutes, press conference."""
    rel = rag.available(new)

    def public_before(d) -> bool:
        a = rag.available(d)
        same_day_statement = new.doc_type == "presser" and d.doc_type == "statement" and a == rel and d.date == new.date
        return a < rel or same_day_statement

    pool = [d for d in (corpus or []) if d is not new and d.doc_type in TYPES and d.doc_type != new.doc_type
            and (d.date, d.doc_type) not in NOT_A_RELEASE and public_before(d)]
    out = []
    for t in TYPES:
        cands = [d for d in pool if d.doc_type == t]
        if cands:
            out.append(max(cands, key=lambda d: (rag.available(d), d.date)))
    return out


def cut_words(text: str, n: int = MAX_WORDS) -> tuple:
    """(text cut at the last sentence end within n words, cut?)."""
    from .evidence import split_sentences
    if len(text.split()) <= n:
        return text.strip(), False
    out, used = [], 0
    for s in split_sentences(text):
        k = len(s.split())
        if used + k > n:
            break
        out.append(s)
        used += k
    return " ".join(out), True


def _attrs(i: int, d) -> str:
    return (f'id="R{i}" type="{d.doc_type}" date="{d.date}" released="{rag.available(d)}"'
            + (f' speaker="{d.speaker}"' if d.speaker else ""))


def _safe(s: str) -> str:
    return s.replace("<", "‹").replace(">", "›")


def documents_block(new, docs) -> tuple:
    """v1: the whole context documents (each cut at MAX_WORDS). Returns (prompt text, items for the quote check)."""
    if not docs:
        return "", []
    items, parts = [], []
    for i, d in enumerate(docs, 1):
        body, cut = cut_words(d.text)
        items.append(dict(id=f"R{i}", type=d.doc_type, date=d.date, released=rag.available(d), url=d.source_url,
                          text=body, words=len(body.split()), cut=cut))
        parts.append(f"<recent_document {_attrs(i, d)}{' cut_at_words=%d' % MAX_WORDS if cut else ''}>\n"
                     f"{_safe(body)}\n</recent_document>")
    return heading(new) + "\n" + "\n\n".join(parts), items


def passages_block(new, docs, changes) -> tuple:
    """v2 and up: for each code-found change, the top PER_CHANGE BM25 passages from the context documents (existing
    rag.Index, one passage per document). Returns (prompt text, items for the quote check)."""
    if not docs:
        return "", []
    idx = rag.Index(docs)
    items = []
    for ch in changes:
        q, phrase = rag.query_for(ch)
        for h in idx.search(q, k=PER_CHANGE, phrase=phrase):
            if any(h["chunk"] == x["chunk"] for x in items):
                continue
            d = docs[h["doc"]]
            items.append(dict(id=f"R{len(items) + 1}", chunk=h["chunk"], change=ch["id"], type=d.doc_type, date=d.date,
                              released=rag.available(d), url=d.source_url, score=h["score"], text=h["text"]))
    if not items:
        return heading(new) + "\n(no passage of " + ", ".join(f"the {d.doc_type} of {d.date}" for d in docs) + \
            " matched the changes)", []
    parts = [f'<recent_passage id="{x["id"]}" type="{x["type"]}" date="{x["date"]}" released="{x["released"]}" '
             f'for="{x["change"]}">\n{_safe(x["text"])}\n</recent_passage>' for x in items]
    return heading(new) + "\n" + "\n\n".join(parts), items


def check_quotes(note, items) -> dict:
    """Code check of the note's optional "recent" entries: each quote must be in the passage it cites.
    Adds verified / type / date / url to each entry. None when the note has no "recent" entries."""
    from .diff import verify_phrases
    rec = (note or {}).get("recent") or []
    if not rec:
        return None
    by_id = {x["id"]: x for x in items}
    ok = 0
    for r in rec:
        m = re.search(r"\d+", str(r.get("passage") or ""))
        x = by_id.get(f"R{m.group(0)}") if m else None
        r["verified"] = bool(x and r.get("quote") and verify_phrases([r.get("quote")], x["text"])["ok"])
        if x:
            r.update(type=x["type"], date=x["date"], released=x["released"], url=x["url"])
        ok += r["verified"]
    return dict(total=len(rec), ok=ok)


def view(items) -> list:
    """What the app shows under the run trace (no full texts)."""
    return [{k: x.get(k) for k in ("id", "type", "date", "released", "url", "change", "score", "words", "cut")}
            for x in items]
