"""v4: retrieval over the Fed archive (statements, minutes, press conferences, speeches).

Everything here is code, no model calls:
  - chunk every document into ~180-word passages tagged with date, type, speaker, source URL
  - date filter BEFORE ranking: a passage is searchable only if it was public before the cutoff
    (minutes are published about three weeks after the meeting date stored in the corpus)
  - keyword ranking with BM25, plus a bonus when the exact changed phrase appears (Fed language repeats)
  - the policy-rate path parsed from the statements, so each precedent can show what the Committee
    actually did at the following meetings (history, not prediction)
"""
import math
import re
from collections import Counter, defaultdict
from datetime import date, timedelta

STOP = set("""a an and are as at be been but by for from has have in into is it its of on or that the their
this to was were will with which would than then there these those not no also our we they he she his her
committee federal reserve percent when what who whom how why did does do about any""".split())
MINUTES_LAG = 21       # days from meeting to published minutes (approximate)
CHUNK_WORDS = 180


def tokens(text: str):
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP and len(t) > 1]


def canon(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9% ]+", " ", (s or "").lower())).strip()


def available(d) -> str:
    """Date a document became public."""
    try:
        day = date.fromisoformat(d.date)
    except ValueError:
        return d.date
    if d.doc_type == "minutes":
        day += timedelta(days=MINUTES_LAG)
    return day.isoformat()


# ------------------------------------------------------------------ policy-rate path
_NUM = r"(\d+-\d/\d|\d/\d|\d+(?:\.\d+)?)"
# Every way a meeting statement states the range: "at X to Y", "to X to Y", "by 1/4 percentage point(,) to X to Y",
# "target range of X to Y" (non-breaking hyphens are normalised first).
_RANGE = re.compile(r"target range (?:for the federal funds rate )?[^.]{0,70}?\b(?:at|to|of),? " + _NUM
                    + r" (?:percent )?to " + _NUM + r" percent", re.I)


def _val(s: str) -> float:
    if "-" in s:
        whole, frac = s.split("-")
        a, b = frac.split("/")
        return int(whole) + int(a) / int(b)
    if "/" in s:
        a, b = s.split("/")
        return int(a) / int(b)
    return float(s)


def rate_path(docs):
    """[(meeting date, upper bound of the target range)] from every FOMC meeting statement.
    Holds that do not restate the range (2014-15) carry the previous level forward; statements that are not meeting
    statements (implementation notes, facility or framework announcements) are skipped."""
    path, last = [], None
    for d in sorted((d for d in docs if d.doc_type == "statement"), key=lambda d: d.date):
        t = re.sub(r"\s+", " ", d.text).replace("\u2011", "-").replace("\u2010", "-")
        if "issues FOMC statement" not in t[:300]:
            continue
        m = _RANGE.search(t)
        if m:
            last = _val(m.group(2))
        elif "target range" not in t:
            continue
        if last is not None:
            path.append((d.date, last))
    return sorted(set(path))


def _move(bp: int) -> str:
    return "hold" if bp == 0 else (f"+{bp} bp" if bp > 0 else f"{bp} bp")


def outcome_after(path, when: str, released: str = None, n: int = 3) -> dict:
    """What the Committee did at the next n meetings after `when` (a date string), counting only meetings held before
    `released` (the release being analysed). {} when the level at `when` is unknown or no such meeting exists.
    Used by v4/v5 (what the model is told), the app and the brief: one function for all three."""
    before = [u for d, u in path if d <= when]
    later = [(d, u) for d, u in path if d > when and (released is None or d < released)][:n]
    if not before or not later:
        return {}
    levels = [before[-1]] + [u for _, u in later]
    steps = [dict(date=d, move=_move(int(round((u - levels[k]) * 100)))) for k, (d, u) in enumerate(later)]
    return dict(next_date=later[0][0], next=steps[0]["move"], over=len(later),
                total=_move(int(round((later[-1][1] - before[-1]) * 100))), steps=steps)


# ------------------------------------------------------------------ index
class Index:
    def __init__(self, docs):
        self.docs = docs
        self.chunks = []           # dicts: doc, date, avail, type, speaker, url, text
        for i, d in enumerate(docs):
            paras = [p.strip() for p in re.split(r"\n\s*\n|\n", d.text) if len(p.split()) >= 8]
            buf = []
            for p in paras:
                buf.append(p)
                if sum(len(x.split()) for x in buf) >= CHUNK_WORDS:
                    self._add(i, d, buf)
                    buf = []
            if buf:
                self._add(i, d, buf)
        self.tf = [Counter(tokens(c["text"])) for c in self.chunks]
        self.len = [sum(t.values()) for t in self.tf]
        self.avgdl = (sum(self.len) / len(self.len)) if self.len else 1.0
        df = defaultdict(int)
        for t in self.tf:
            for w in t:
                df[w] += 1
        n = len(self.chunks)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.path = rate_path(docs)

    def _add(self, i, d, paras):
        text = "\n".join(paras)
        self.chunks.append(dict(doc=i, date=d.date, avail=available(d), type=d.doc_type, speaker=d.speaker,
                                url=d.source_url, text=text, canon=canon(text)))

    def search(self, query: str, cutoff: str = "", exclude=(), k: int = 3, phrase: str = "", inclusive=False,
               min_score: float = 0.5):
        """BM25 over passages public before `cutoff` (or on it, if inclusive), skipping excluded docs."""
        q = tokens(query)
        if not q:
            return []
        k1, b = 1.5, 0.75
        ph = canon(phrase) if phrase and len(phrase.split()) >= 3 else ""
        scored = []
        for j, c in enumerate(self.chunks):
            if c["doc"] in exclude:
                continue
            if cutoff and (c["avail"] > cutoff if inclusive else c["avail"] >= cutoff):
                continue
            tf, dl, s = self.tf[j], self.len[j], 0.0
            for w in q:
                f = tf.get(w)
                if f:
                    s += self.idf.get(w, 0) * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / self.avgdl))
            if s < min_score:
                continue
            if ph and ph in c["canon"]:
                s *= 1.6                       # the exact phrase was used before: strong precedent signal
            scored.append((s, j))
        scored.sort(reverse=True)
        floor = scored[0][0] * 0.3 if scored else 0     # drop weak matches relative to the best one
        out, seen_docs = [], set()
        for s, j in scored:
            if s < floor:
                break
            c = self.chunks[j]
            if c["doc"] in seen_docs:          # one passage per document keeps the list diverse
                continue
            seen_docs.add(c["doc"])
            out.append({**{k_: v for k_, v in c.items() if k_ != "canon"}, "score": round(s, 2), "chunk": j})
            if len(out) >= k:
                break
        return out


_CACHE = {}


def get_index(docs) -> Index:
    key = (id(docs), len(docs))
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = Index(docs)
    return _CACHE[key]


def query_for(change: dict) -> tuple:
    """Search text and exact phrase for one code-found change: the new wording if any, else the removed one."""
    parts = [n for _, o, n in change.get("ops", []) if n]
    added = " ".join(parts)
    base = change.get("new") or change.get("old") or ""
    longest = max(parts, key=lambda s: len(s.split()), default="")
    phrase = longest if len(longest.split()) >= 3 else ""
    return (added + " " + base).strip(), phrase
