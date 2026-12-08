"""Recent Fed context (fedwatch/context.py): nothing dated on or after the release ever reaches a rung.

Run:  PARLEY_API_KEY= TAVILY_API_KEY= python3 tests/test_recent_context.py      (no model or web calls; reads data/corpus)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import eval as E                                  # noqa: E402  (load_corpus / load_labels only)
from fedwatch import context as C, rag            # noqa: E402

DOCS = E.load_corpus()
STMTS = {d.date: d for d in DOCS if d.doc_type == "statement"}


def _labeled_statements():
    out = set()
    for f in ("dev_labels.xlsx", "unseen_labels.xlsx"):
        E.LABELS = os.path.join(E.LABELS_DIR, f)
        changes, _ = E.load_labels(include_unreviewed=True)
        out |= {str(v["new"]) for v in changes.values()}
    return sorted(out)


LABELED = _labeled_statements()


def _check(new):
    ctx = C.recent_context(DOCS, new)
    rel = rag.available(new)
    for d in ctx:
        assert d.doc_type != new.doc_type, (new.date, d.doc_type)
        same_day_stmt = new.doc_type == "presser" and d.doc_type == "statement" and d.date == new.date
        assert rag.available(d) < rel or same_day_stmt, (new.doc_type, new.date, d.doc_type, d.date, rag.available(d))
        assert (d.date, d.doc_type) not in C.NOT_A_RELEASE
    assert len({d.doc_type for d in ctx}) == len(ctx)            # at most one of each type
    return ctx


def test_labeled_statements_get_nothing_from_on_or_after_the_release():
    assert len(LABELED) >= 20, len(LABELED)                       # dev + unseen statements
    for date in LABELED:
        new = STMTS[date]
        ctx = _check(new)
        assert {d.doc_type for d in ctx} <= {"minutes", "presser"}
        mins = [d for d in DOCS if d.doc_type == "minutes" and rag.available(d) < rag.available(new)]
        if mins:                                                  # the LATEST minutes public before the statement
            got = [d for d in ctx if d.doc_type == "minutes"]
            assert got and rag.available(got[0]) == max(rag.available(d) for d in mins), date


def test_every_release_in_the_corpus():
    for new in DOCS:
        _check(new)


def test_minutes_get_that_meetings_statement_and_press_conference():
    new = next(d for d in DOCS if d.doc_type == "minutes" and d.date == "2026-10-28")   # released Nov 18, 2026
    ctx = {d.doc_type: d for d in _check(new)}
    assert ctx["statement"].date == "2026-10-28", ctx
    if "presser" in ctx:
        assert ctx["presser"].date == "2026-10-28", ctx["presser"].date


def test_press_conference_gets_the_same_day_statement():
    new = next(d for d in DOCS if d.doc_type == "presser" and d.date == "2026-10-28")
    ctx = {d.doc_type: d for d in _check(new)}
    assert ctx["statement"].date == "2026-10-28"
    assert rag.available(ctx["minutes"]) < "2026-10-28"


def test_statement_oct_28_2026():
    ctx = {d.doc_type: d for d in _check(STMTS["2026-10-28"])}
    assert set(ctx) == {"minutes", "presser"}
    assert ctx["presser"].date < "2026-10-28" and rag.available(ctx["minutes"]) < "2026-10-28"


def test_cut_at_sentence_end():
    long = " ".join(f"Sentence number {i} has six words." for i in range(1000))
    body, cut = C.cut_words(long, 100)
    assert cut and len(body.split()) <= 100 and body.endswith("words.")
    assert C.cut_words("Short text.", 100) == ("Short text.", False)


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            n += 1
            print("ok ", k)
    print(f"{n} tests passed")
