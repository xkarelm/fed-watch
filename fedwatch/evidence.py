"""Display only: which sentences of a cited chunk actually changed.

The model still receives the full diff chunks (see fedwatch/diff.py); this module only decides what the app, the PDF
and the Markdown brief show as evidence: the sentences that differ, at most one sentence of context on each side,
"…" for everything left out, and about three changed sentences per side.
"""
import difflib
import re

# A full stop after one of these does not end a sentence ("Lisa D. Cook", "U.S.", "Mr.", "2:00 p.m.", "No. 3").
_ABBR = re.compile(
    r"(?:^|[\s(\"“‘-])(?:[A-Z]|U\.S|U\.K|E\.U|Mr|Mrs|Ms|Dr|Prof|No|Nos|St|Jr|Sr|Inc|Co|Corp|Ltd|vs|etc|"
    r"e\.g|i\.e|a\.m|p\.m|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|Gov|Sen|Rep|Fig|approx|est)\.[\"”’)]*$")
_CAND = re.compile(r"[.!?][\"”’)]*(?:\d{1,2}(?=\s))?\s+")     # also "9:00 a.m.1 The staff" (footnote 1)
GAP = "…"


def split_sentences(text: str) -> list:
    """Sentences for display. Paragraph breaks always end a sentence; abbreviations and initials never do."""
    out = []
    for para in re.split(r"\s*\n\s*", str(text or "").strip()):
        para = re.sub(r"\s+", " ", para).strip()
        start = 0
        for m in _CAND.finditer(para):
            nxt = para[m.end():m.end() + 2]
            if not nxt or not re.match(r"[\"“‘(]?[A-Z0-9]", nxt):
                continue
            footnote = bool(re.search(r"\d\s*$", m.group(0)))
            if not footnote and _ABBR.search(para[start:m.end()].rstrip()):
                continue
            out.append(para[start:m.end()].strip())
            start = m.end()
        if para[start:].strip():
            out.append(para[start:].strip())
    return out


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", s.lower()).strip()


def view(old: str, new: str, max_sents: int = 3, ctx: int = 1) -> dict:
    """{old, new, more, trimmed}: the changed sentences of each side, with context and "…" for what is left out.
    more = changed sentences not shown (they are in the full passage)."""
    a, b = split_sentences(old), split_sentences(new)
    if not a or not b:                                   # added or removed text: show its first sentences
        side = a or b
        txt = " ".join(side[:max_sents]) + (f" {GAP}" if len(side) > max_sents else "")
        return dict(old=txt if a else "", new=txt if b else "", more=max(0, len(side) - max_sents),
                    trimmed=len(side) > max_sents)
    sm = difflib.SequenceMatcher(None, [_key(x) for x in a], [_key(x) for x in b], autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
    if not ops:                                          # differs only in spacing or punctuation
        ops = [("replace", i, i + 1, i, i + 1) for i in range(min(len(a), len(b))) if a[i] != b[i]][:1] or \
              [("replace", 0, min(1, len(a)), 0, min(1, len(b)))]
    used_a = used_b = 0
    win_a, win_b, hidden = [], [], 0
    for _, i1, i2, j1, j2 in ops:
        na, nb = i2 - i1, j2 - j1
        if win_a and (used_a + na > max_sents or used_b + nb > max_sents):
            hidden += max(na, nb)
            continue
        # the first change is always shown, cut to max_sents sentences on each side
        i2c, j2c = i1 + min(na, max_sents - used_a), j1 + min(nb, max_sents - used_b)
        hidden += max(na - (i2c - i1), nb - (j2c - j1))
        used_a += i2c - i1
        used_b += j2c - j1
        win_a.append((max(0, i1 - ctx), min(len(a), i2c + ctx)))
        win_b.append((max(0, j1 - ctx), min(len(b), j2c + ctx)))

    def render(sents, wins):
        wins = sorted(wins)
        merged = []
        for s, e in wins:
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        parts = []
        for k, (s, e) in enumerate(merged):
            if s > 0 and (k == 0 or s > merged[k - 1][1]):
                parts.append(GAP)
            parts.append(" ".join(sents[s:e]))
        if merged and merged[-1][1] < len(sents):
            parts.append(GAP)
        return " ".join(parts), merged

    ta, ma = render(a, win_a)
    tb, mb = render(b, win_b)
    trimmed = ma != [(0, len(a))] or mb != [(0, len(b))]
    return dict(old=ta, new=tb, more=hidden, trimmed=trimmed)


def longest_block(views) -> tuple:
    """(words, side, text) of the longest Before or After block among views."""
    best = (0, "", "")
    for v in views:
        for side in ("old", "new"):
            n = len(v[side].replace(GAP, " ").split())
            if n > best[0]:
                best = (n, side, v[side])
    return best
