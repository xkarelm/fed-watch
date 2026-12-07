"""Known cases for the policy-rate path and "what happened next" (fedwatch/rag.py).

Run:  PARLEY_API_KEY= TAVILY_API_KEY= python3 tests/test_rate_path.py      (no model or web calls; reads data/corpus)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import eval as E                       # noqa: E402  (load_corpus only)
from fedwatch import rag               # noqa: E402

PATH = rag.rate_path(E.load_corpus())
LEVEL = dict(PATH)


def test_sep_2019_next_three_meetings_sum_to_minus_25():
    o = rag.outcome_after(PATH, "2019-09-18", released="2020-12-31")
    assert [s["date"] for s in o["steps"]] == ["2019-10-30", "2019-12-11", "2020-01-29"], o
    assert [s["move"] for s in o["steps"]] == ["-25 bp", "hold", "hold"], o
    assert o["total"] == "-25 bp", o


def test_jul_2026_then_sep_hike_then_oct_hold():
    o = rag.outcome_after(PATH, "2026-07-29", released="2026-11-18")      # e.g. the Nov 18, 2026 minutes
    assert [(s["date"], s["move"]) for s in o["steps"]] == [("2026-09-16", "+25 bp"), ("2026-10-28", "hold")], o
    assert o["next_date"] == "2026-09-16" and o["next"] == "+25 bp" and o["total"] == "+25 bp", o


def test_meetings_on_or_after_the_release_are_not_included():
    o = rag.outcome_after(PATH, "2026-07-29", released="2026-10-28")      # the Oct 28, 2026 statement itself
    assert [s["date"] for s in o["steps"]] == ["2026-09-16"], o           # Oct 28 is the release: not known yet
    assert rag.outcome_after(PATH, "2026-09-16", released="2026-10-28") == {}   # next meeting is the release


def test_path_reads_every_kind_of_rate_decision():
    assert LEVEL["2024-09-18"] == 5.0 and LEVEL["2024-11-07"] == 4.75 and LEVEL["2024-12-18"] == 4.5   # "by 1/4 ... to"
    assert LEVEL["2020-03-03"] == 1.25 and LEVEL["2020-03-23"] == 0.25        # "by 1/2 ..., to" and "range of"
    assert LEVEL["2019-12-11"] == 1.75                                        # non-breaking hyphen
    assert LEVEL["2015-03-18"] == 0.25                                        # hold without the range: carried forward
    assert "2019-10-11" not in LEVEL and "2020-08-27" not in LEVEL           # not meeting statements


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"PASS  {t.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {t.__name__}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed  ·  rate path: {len(PATH)} meetings, {PATH[0][0]} to {PATH[-1][0]}")
    sys.exit(1 if failed else 0)
