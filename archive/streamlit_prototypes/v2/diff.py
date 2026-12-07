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
