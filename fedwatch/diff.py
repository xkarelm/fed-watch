"""v2: exact work done in code, not by the model. Sentence diff, word-level edits, redline, quote checking."""
import difflib
import html
import re

_SENT = re.compile(r'(?<=[.!?])\s+(?=[A-Z"\u201c(\[])')
_HEADER = re.compile(r"^(for release|last update|implementation note|share|\[synthetic)", re.I)


def canon(s: str) -> str:
    """Lowercase, unify quotes/dashes, drop punctuation. Used only for matching, never shown."""
    s = s.lower().replace("\u2019", "'").replace("\u2018", "'")
    s = re.sub(r"[^a-z0-9% ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def split_sentences(text: str) -> list:
    out = []
    for para in re.split(r"\n\s*\n|\n", text):
        para = re.sub(r"\s+", " ", para).strip()
        if not para or _HEADER.match(para):
            continue
        # drop title/date lines (short, no sentence punctuation)
        if len(para.split()) < 12 and not re.search(r"[.!?]$", para):
            continue
        out.extend(s.strip() for s in _SENT.split(para) if s.strip())
    return out


def _tokens(s: str) -> list:
    return re.findall(r"\S+", s)


def word_ops(old: str, new: str) -> list:
    """Word-level edits inside a changed block: [(op, old_words, new_words)] for non-equal spans."""
    a, b = _tokens(old), _tokens(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [(tag, " ".join(a[i1:i2]), " ".join(b[j1:j2]))
            for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]


def compute_diff(new_text: str, prior_text: str) -> dict:
    a, b = split_sentences(prior_text), split_sentences(new_text)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    changes, same = [], 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            same += i2 - i1
            continue
        if tag == "replace" and i2 - i1 == j2 - j1:      # same sentence count: one change per sentence pair
            blocks = [(a[i + i1], b[i + j1]) for i in range(i2 - i1)]
        else:
            blocks = [(" ".join(a[i1:i2]), " ".join(b[j1:j2]))]
        for old, new in blocks:
            kind = "changed" if old and new else ("removed" if old else "added")
            changes.append(dict(id=f"C{len(changes) + 1}", kind=kind, old=old, new=new,
                                ops=word_ops(old, new) if kind == "changed" else []))
    return dict(changes=changes, unchanged=same,
                counts={k: sum(1 for c in changes if c["kind"] == k) for k in ("changed", "added", "removed")})


def format_for_prompt(d: dict) -> str:
    parts = []
    for c in d["changes"]:
        s = f"[{c['id']}] {c['kind'].upper()}\n"
        if c["old"]:
            s += f"PRIOR: {c['old']}\n"
        if c["new"]:
            s += f"NEWEST: {c['new']}\n"
        if c["ops"]:
            edits = "; ".join(f'"{o}" -> "{n}"' if o and n else (f'removed "{o}"' if o else f'added "{n}"')
                              for _, o, n in c["ops"])
            s += f"WORD EDITS: {edits}\n"
        parts.append(s)
    return "\n".join(parts) if parts else "(no differences found)"


def redline_html(d: dict) -> str:
    """HTML for the Redline tab. Deleted words red, inserted words green."""
    DEL = 'style="background:rgba(255,107,107,.16);color:#ff9b9b;text-decoration:line-through;padding:0 2px;border-radius:3px"'
    INS = 'style="background:rgba(94,224,160,.16);color:#7ef0b8;padding:0 2px;border-radius:3px"'
    cards = []
    for c in d["changes"]:
        if c["kind"] == "changed":
            a, b = _tokens(c["old"]), _tokens(c["new"])
            sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
            body = []
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == "equal":
                    body.append(html.escape(" ".join(a[i1:i2])))
                else:
                    if i2 > i1:
                        body.append(f"<del {DEL}>{html.escape(' '.join(a[i1:i2]))}</del>")
                    if j2 > j1:
                        body.append(f"<ins {INS}>{html.escape(' '.join(b[j1:j2]))}</ins>")
            text = " ".join(body)
        elif c["kind"] == "added":
            text = f"<ins {INS}>{html.escape(c['new'])}</ins>"
        else:
            text = f"<del {DEL}>{html.escape(c['old'])}</del>"
        cards.append(
            '<div style="border:1px solid var(--line);border-radius:12px;padding:.8rem .95rem;margin:.5rem 0;'
            'background:var(--card2);line-height:1.65;font-size:.92rem">'
            f'<div style="font-size:.66rem;letter-spacing:.14em;color:var(--muted);font-weight:600;margin-bottom:.35rem">'
            f'{c["id"]} &middot; {c["kind"].upper()}</div>{text}</div>')
    return "".join(cards) or '<div class="empty">No differences found between the two documents.</div>'


# ------------------------------------------------------------------ checks on the model's note
_QUOTE = re.compile(r'["\u201c]([^"\u201d]{4,}?)["\u201d]')


def verify_quotes(note: str, *sources: str) -> dict:
    """Every quoted span in the note must appear verbatim (ignoring case and punctuation) in a source text."""
    canon_src = [canon(s) for s in sources]
    ok, bad = 0, []
    for q in _QUOTE.findall(note):
        pieces = [p for p in re.split(r"\.\.\.|\u2026", q) if len(canon(p)) >= 3]
        if pieces and all(any(canon(p) in s for s in canon_src) for p in pieces):
            ok += 1
        else:
            bad.append(q)
    return dict(total=ok + len(bad), ok=ok, bad=bad)


def coverage(note: str, d: dict) -> dict:
    """Which code-found changes did the note address (by [C#] id)?"""
    ids = {c["id"] for c in d["changes"]}
    cited = {f"C{n}" for n in re.findall(r"\bC(\d+)\b", note)} & ids
    return dict(total=len(ids), cited=len(cited), missing=sorted(ids - cited, key=lambda x: int(x[1:])))


def inline_diff(a: str, b: str):
    """Word-level highlight of two short phrases: (before_html, after_html)."""
    if not a or not b:
        return html.escape(a or ""), html.escape(b or "")
    x, y = _tokens(a), _tokens(b)
    out_a, out_b = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if tag == "equal":
            out_a.append(html.escape(" ".join(x[i1:i2])))
            out_b.append(html.escape(" ".join(y[j1:j2])))
        else:
            if i2 > i1:
                out_a.append(f'<span class="dl">{html.escape(" ".join(x[i1:i2]))}</span>')
            if j2 > j1:
                out_b.append(f'<span class="il">{html.escape(" ".join(y[j1:j2]))}</span>')
    return " ".join(out_a), " ".join(out_b)


def verify_phrases(phrases, *sources: str) -> dict:
    """Same check as verify_quotes, for a list of phrases taken from structured output."""
    canon_src = [canon(s) for s in sources]
    ok, bad = 0, []
    for q in phrases:
        if not q:
            continue
        pieces = [p for p in re.split(r"\.\.\.|\u2026", q) if len(canon(p)) >= 3]
        if pieces and all(any(canon(p) in s for s in canon_src) for p in pieces):
            ok += 1
        else:
            bad.append(q)
    return dict(total=ok + len(bad), ok=ok, bad=bad)


def _paragraphs(text: str) -> list:
    out = []
    for para in re.split(r"\n\s*\n|\n", text):
        para = re.sub(r"\s+", " ", para).strip()
        if not para or _HEADER.match(para):
            continue
        if len(para.split()) < 12 and not re.search(r"[.!?:]$", para):
            continue
        out.append(para)
    return out


def _words_marked(old: str, new: str) -> str:
    a, b = _tokens(old), _tokens(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.ratio() < 0.5:          # mostly rewritten: show old then new, not a word salad
        return f"<del>{html.escape(old)}</del> <ins>{html.escape(new)}</ins>"
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append(html.escape(" ".join(a[i1:i2])))
            continue
        if i2 > i1:
            out.append(f"<del>{html.escape(' '.join(a[i1:i2]))}</del>")
        if j2 > j1:
            out.append(f"<ins>{html.escape(' '.join(b[j1:j2]))}</ins>")
    return " ".join(out)


def _word_redline(old: str, new: str) -> str:
    """Align sentences inside a changed paragraph first, then mark words inside similar sentences."""
    a = [s for s in _SENT.split(old) if s.strip()]
    b = [s for s in _SENT.split(new) if s.strip()]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out.append(html.escape(" ".join(a[i1:i2])))
        elif tag == "insert":
            out.append(f"<ins>{html.escape(' '.join(b[j1:j2]))}</ins>")
        elif tag == "delete":
            out.append(f"<del>{html.escape(' '.join(a[i1:i2]))}</del>")
        elif i2 - i1 == j2 - j1:
            out += [_words_marked(o, n) for o, n in zip(a[i1:i2], b[j1:j2])]
        else:
            out.append(_words_marked(" ".join(a[i1:i2]), " ".join(b[j1:j2])))
    return " ".join(out)


def document_redline(new_text: str, prior_text: str) -> list:
    """Track-changes view of the whole newest document: list of {kind, html} paragraphs."""
    a, b = _paragraphs(prior_text), _paragraphs(new_text)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out += [dict(kind="same", html=html.escape(p)) for p in b[j1:j2]]
        elif tag == "insert":
            out += [dict(kind="added", html=f"<ins>{html.escape(p)}</ins>") for p in b[j1:j2]]
        elif tag == "delete":
            out += [dict(kind="removed", html=f"<del>{html.escape(p)}</del>") for p in a[i1:i2]]
        else:
            pairs = (list(zip(a[i1:i2], b[j1:j2])) if i2 - i1 == j2 - j1
                     else [(" ".join(a[i1:i2]), " ".join(b[j1:j2]))])
            out += [dict(kind="changed", html=_word_redline(o, n)) for o, n in pairs]
    return out
