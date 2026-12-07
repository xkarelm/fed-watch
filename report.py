"""Downloadable PDF brief (one release, one rung). Needs: pip install reportlab

Page layout: header, verdict, check tiles, three charts (tone of the changes, how much changed,
policy-rate path up to the release), arguments for and against, what changed (with the changed words
highlighted), what it means, unchanged language, precedents / outside context, limits, method footer.
Everything drawn here comes from the saved run and from code; nothing is generated at export time.
"""
import difflib
import io
import re
from datetime import date, datetime
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

INK = colors.HexColor("#14171c")
INK2 = colors.HexColor("#3b4250")
MUTED = colors.HexColor("#6b7280")
FAINT = colors.HexColor("#9aa1ab")
LINE = colors.HexColor("#e3e6ea")
PANEL = colors.HexColor("#f6f7f9")
TONE = {"HAWKISH": colors.HexColor("#d9731f"), "DOVISH": colors.HexColor("#2f80c0"),
        "NEUTRAL": colors.HexColor("#8a94a3")}
LEAN = {"hawkish": TONE["HAWKISH"], "dovish": TONE["DOVISH"], "neutral": TONE["NEUTRAL"],
        "no material change": colors.HexColor("#2e9e6a")}
DEL, INS = "#c0392b", "#1e8a57"
TYPE_TITLE = {"statement": "FOMC statement", "minutes": "FOMC minutes", "presser": "Press conference",
              "speech": "Speech"}

W = letter[0] - 1.3 * inch        # usable width


def _ascii(s) -> str:
    """Helvetica covers Latin-1 only: map the few characters that fall outside it."""
    s = str(s or "")
    for a, b in (("→", "->"), ("↗", ""), ("≤", "<="), ("≥", ">="), ("−", "-"),
                 ("‹", "<"), ("›", ">"), (" ", " "), (" ", " ")):
        s = s.replace(a, b)
    return s.encode("cp1252", "replace").decode("cp1252")


def _p(text, style):
    return Paragraph(_ascii(text), style)


def _e(s):
    return escape(_ascii(s))


def _hex(c) -> str:
    return "#" + c.hexval()[2:]


def _long(d: str) -> str:
    try:
        x = date.fromisoformat(d)
        return f"{x:%B} {x.day}, {x.year}"
    except (ValueError, TypeError):
        return str(d)


# ------------------------------------------------------------------ styles
def _styles():
    base = dict(fontName="Helvetica", textColor=INK, leading=13, fontSize=9.5, alignment=TA_LEFT)
    S = {
        "eyebrow": ParagraphStyle("eyebrow", **{**base, "fontSize": 7.5, "textColor": MUTED, "fontName": "Helvetica-Bold", "leading": 10}),
        "title": ParagraphStyle("title", **{**base, "fontSize": 20, "leading": 24, "fontName": "Helvetica-Bold"}),
        "sub": ParagraphStyle("sub", **{**base, "fontSize": 9, "textColor": MUTED}),
        "headline": ParagraphStyle("headline", **{**base, "fontSize": 12.5, "leading": 17}),
        "h2": ParagraphStyle("h2", **{**base, "fontSize": 7.5, "fontName": "Helvetica-Bold", "textColor": MUTED, "leading": 10, "spaceBefore": 10, "spaceAfter": 5, "keepWithNext": 1}),
        "body": ParagraphStyle("body", **base),
        "small": ParagraphStyle("small", **{**base, "fontSize": 8.2, "leading": 11, "textColor": INK2}),
        "muted": ParagraphStyle("muted", **{**base, "fontSize": 8, "leading": 10.5, "textColor": MUTED}),
        "topic": ParagraphStyle("topic", **{**base, "fontName": "Helvetica-Bold", "fontSize": 9.5}),
        "kpi_k": ParagraphStyle("kpi_k", **{**base, "fontSize": 7, "textColor": MUTED, "leading": 9}),
        "kpi_v": ParagraphStyle("kpi_v", **{**base, "fontSize": 13, "fontName": "Helvetica-Bold", "leading": 16}),
    }
    return S


# ------------------------------------------------------------------ charts
def _tone_chart(changes, w=W / 3 - 8, h=96):
    d = Drawing(w, h)
    d.add(String(0, h - 10, "TONE OF THE CHANGES", fontName="Helvetica-Bold", fontSize=6.8, fillColor=MUTED))
    counts = {k: 0 for k in ("HAWKISH", "DOVISH", "NEUTRAL")}
    for c in changes:
        t = str(c.get("tag", "NEUTRAL")).upper()
        counts[t if t in counts else "NEUTRAL"] += 1
    total = sum(counts.values())
    if not total:
        d.add(String(0, h / 2, "No changes listed", fontName="Helvetica", fontSize=8, fillColor=FAINT))
        return d
    x, bar_y, bar_h = 0, h - 40, 14
    for k in ("HAWKISH", "NEUTRAL", "DOVISH"):
        if counts[k]:
            seg = w * counts[k] / total
            d.add(Rect(x, bar_y, seg - 1.5, bar_h, fillColor=TONE[k], strokeColor=None))
            x += seg
    for i, k in enumerate(("HAWKISH", "NEUTRAL", "DOVISH")):
        y = bar_y - 16 - i * 13
        d.add(Rect(0, y, 7, 7, fillColor=TONE[k], strokeColor=None))
        d.add(String(11, y + 0.5, k.capitalize(), fontName="Helvetica", fontSize=8, fillColor=INK2))
        d.add(String(w - 4, y + 0.5, str(counts[k]), fontName="Helvetica-Bold", fontSize=8, fillColor=INK, textAnchor="end"))
    return d


def _change_chart(counts, unchanged, w=W / 3 - 8, h=96):
    d = Drawing(w, h)
    d.add(String(0, h - 10, "HOW MUCH CHANGED (SENTENCES, CODE)", fontName="Helvetica-Bold", fontSize=6.8, fillColor=MUTED))
    rows = [("Edited", counts.get("changed", 0), TONE["HAWKISH"]), ("Added", counts.get("added", 0), colors.HexColor(INS)),
            ("Removed", counts.get("removed", 0), colors.HexColor(DEL)), ("Unchanged", unchanged, LINE)]
    top = max([r[1] for r in rows] + [1])
    label_w, num_w = 52, 22
    for i, (name, v, col) in enumerate(rows):
        y = h - 32 - i * 16
        d.add(String(0, y + 1.5, name, fontName="Helvetica", fontSize=8, fillColor=INK2))
        bw = (w - label_w - num_w) * v / top
        d.add(Rect(label_w, y, max(bw, 1), 9, fillColor=col, strokeColor=None))
        d.add(String(w - 2, y + 1.5, str(v), fontName="Helvetica-Bold", fontSize=8, fillColor=INK, textAnchor="end"))
    return d


def _rate_chart(path, release, w=W / 3 - 8, h=96):
    """Step chart of the target-range upper bound at the last meetings up to the release."""
    d = Drawing(w, h)
    d.add(String(0, h - 10, "POLICY RATE PATH (UPPER BOUND, %)", fontName="Helvetica-Bold", fontSize=6.8, fillColor=MUTED))
    pts = [(dt, v) for dt, v in path if dt <= release][-24:]
    if len(pts) < 2:
        d.add(String(0, h / 2, "Not enough statements in the corpus", fontName="Helvetica", fontSize=8, fillColor=FAINT))
        return d
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    if hi - lo < 0.5:
        lo, hi = lo - 0.25, hi + 0.25
    x0, x1, y0, y1 = 22, w - 4, 14, h - 20
    X = lambda i: x0 + (x1 - x0) * i / (len(pts) - 1)
    Y = lambda v: y0 + (y1 - y0) * (v - lo) / (hi - lo)
    for t in (lo, (lo + hi) / 2, hi):
        d.add(Line(x0, Y(t), x1, Y(t), strokeColor=LINE, strokeWidth=0.5))
        d.add(String(x0 - 3, Y(t) - 2.5, f"{t:.2f}".rstrip("0").rstrip("."), fontName="Helvetica", fontSize=6.5,
                     fillColor=FAINT, textAnchor="end"))
    step = []
    for i, (_, v) in enumerate(pts):
        if i:
            step += [X(i), Y(pts[i - 1][1])]
        step += [X(i), Y(v)]
    d.add(PolyLine(step, strokeColor=INK, strokeWidth=1.4))
    lx, ly = X(len(pts) - 1), Y(pts[-1][1])
    d.add(Rect(lx - 2.5, ly - 2.5, 5, 5, fillColor=TONE["HAWKISH"], strokeColor=None))
    d.add(String(x0, 2, pts[0][0][:7], fontName="Helvetica", fontSize=6.5, fillColor=FAINT))
    d.add(String(x1, 2, pts[-1][0][:7], fontName="Helvetica", fontSize=6.5, fillColor=FAINT, textAnchor="end"))
    return d


# ------------------------------------------------------------------ text pieces
def _marked(a: str, b: str):
    """Before/after with deleted words struck in red and inserted words in green."""
    if not a or not b:
        return _e(a or ""), _e(b or "")
    x, y = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    if sm.ratio() < 0.4:
        return _e(a), _e(b)
    A, B = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            A.append(_e(" ".join(x[i1:i2])))
            B.append(_e(" ".join(y[j1:j2])))
            continue
        if i2 > i1:
            A.append(f'<font color="{DEL}"><strike>{_e(" ".join(x[i1:i2]))}</strike></font>')
        if j2 > j1:
            B.append(f'<font color="{INS}"><b>{_e(" ".join(y[j1:j2]))}</b></font>')
    return " ".join(A), " ".join(B)


DOT = " \u00b7 "   # kept outside f-strings: Python 3.9 does not allow a backslash inside an f-string expression


def _clip(s: str, n: int = 600) -> str:
    """Shorten a long passage for the PDF card (the full text stays in the app)."""
    s = s or ""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " \u2026 [shortened]"


def _kpis(run, S):
    q, cv, cx, hs = run.get("quotes"), run.get("cover"), run.get("ctx"), run.get("hist")
    tiles = [("Quotes verified in code", f"{q['ok']}/{q['total']}" if q else "n/a"),
             ("Changes covered", f"{cv['cited']}/{cv['total']}" if cv else "n/a")]
    if run.get("web"):
        tiles.append((f"Web quotes ({len(run['web']['sources'])} sources)", f"{cx['ok']}/{cx['total']}" if cx else "n/a"))
    elif run.get("rag"):
        tiles.append((f"History quotes ({len(run['rag']['passages'])} passages)", f"{hs['ok']}/{hs['total']}" if hs else "n/a"))
    else:
        tiles.append(("Outside context", "none"))
    tok = (run.get("tokens_in") or 0) + (run.get("tokens_out") or 0)
    tiles.append((f"Cost ({run.get('seconds', 0):.0f} seconds)", f"{tok / 1000:.0f}k tokens" if tok >= 1000 else f"{tok} tokens"))
    cells = [[_p(k.upper(), S["kpi_k"]) for k, _ in tiles], [_p(v, S["kpi_v"]) for _, v in tiles]]
    t = Table(cells, colWidths=[W / len(tiles)] * len(tiles))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LINEAFTER", (0, 0), (-2, -1), 0.6, colors.white),
                           ("LEFTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, 0), 7),
                           ("BOTTOMPADDING", (0, 1), (-1, 1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


# ------------------------------------------------------------------ build
def _canon(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9% ]+", " ", str(s or "").lower())).strip()


UNV = ' <font color="#b7791f" size="7">(unverified)</font>'


def build_pdf(new, run: dict, rung_name: str, model: str, recent=(), rate_path=(), diff=None, prior=None) -> bytes:
    S = _styles()
    bad = {_canon(b) for b in ((run.get("quotes") or {}).get("bad") or [])}
    flag = lambda raw: UNV if raw and _canon(raw) in bad else ""
    buf = io.BytesIO()
    released = run.get("_released") or new.date
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.65 * inch, rightMargin=0.65 * inch,
                            topMargin=0.6 * inch, bottomMargin=0.65 * inch,
                            title=f"Fed-Watch brief: {TYPE_TITLE.get(new.doc_type, new.doc_type)} {released}",
                            author="Fed-Watch agent")
    note = run.get("note") or {}
    story = []

    # header
    kind = TYPE_TITLE.get(new.doc_type, new.doc_type) + (f" \u00b7 {new.speaker}" if new.speaker else "")
    story.append(_p(f"FED-WATCH BRIEF  |  {kind.upper()}", S["eyebrow"]))
    story.append(Spacer(1, 3))
    story.append(_p(_e(_long(released)), S["title"]))
    sub = []
    if released != new.date:
        sub.append(f"Meeting of {_long(new.date)}")
    if recent:
        sub.append("Read against " + ", ".join(_long(r) for r in recent))
    sub.append(f"Rung {run.get('rung')} ({rung_name}) \u00b7 {model or 'model'} \u00b7 generated {datetime.now():%b %d, %Y %H:%M}")
    story.append(_p(_e("   |   ".join(sub)), S["sub"]))
    story.append(Spacer(1, 12))

    # verdict
    if note:
        lean = str(note.get("lean") or "Neutral")
        col = LEAN.get(lean.lower(), TONE["NEUTRAL"])
        pill = Table([[_p(f'<font color="white"><b>{_e(lean.upper())}</b></font>', S["body"])]], colWidths=[1.35 * inch])
        pill.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), col), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                                  ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                                  ("ROUNDEDCORNERS", [4, 4, 4, 4])]))
        conf = _p(f'<font color="#6b7280">{_e(note.get("confidence") or "")} confidence</font>', S["small"])
        head = Table([[pill, _p(_e(note.get("summary", "")), S["headline"])], [conf, ""]],
                     colWidths=[1.5 * inch, W - 1.5 * inch])
        head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("SPAN", (1, 0), (1, 1)), ("TOPPADDING", (0, 1), (0, 1), 4)]))
        story.append(head)
    else:
        story.append(_p("No structured verdict at this rung (baseline output below).", S["muted"]))
    story.append(Spacer(1, 12))
    story.append(_kpis(run, S))
    story.append(Spacer(1, 14))

    # charts
    changes = note.get("changes", []) if note else []
    charts = Table([[_tone_chart([c for c in changes if c.get("material") is not False]),
                     _change_chart((diff or {}).get("counts", {}), (diff or {}).get("unchanged", 0)),
                     _rate_chart(list(rate_path), released)]], colWidths=[W / 3] * 3)
    charts.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(charts)
    story.append(Spacer(1, 6))

    # helpers shared by the sections below
    ROUTINE = re.compile(r"\b(date|dates|attend\w*|footnote\w*|routine|format\w*|boilerplate|typo|effective)\b", re.I)
    is_mat = lambda c: c.get("material") if isinstance(c.get("material"), bool) else not ROUTINE.search(c.get("topic") or "")
    ids_of = lambda s: re.findall(r"C\d+", str(s or ""))
    topic_of = lambda i: next((c.get("topic") for c in changes if i in ids_of(c.get("id"))), None)
    key = [c for c in changes if is_mat(c)]
    routine = [c for c in changes if not is_mat(c)]
    code = run.get("code_changes") or {}
    plabel = f"{TYPE_TITLE.get(new.doc_type, new.doc_type)} of {_long(prior.date)}" if prior is not None else "previous document"
    nlabel = f"{TYPE_TITLE.get(new.doc_type, new.doc_type)} of {_long(new.date)}"

    def arg(x):
        refs = list(dict.fromkeys(t for t in (topic_of(i) for i in ids_of(x)) if t))
        text = re.sub(r"\[?\(?\bC\d+(?:\s*(?:,|and|&)\s*C\d+)*\)?\]?\s*:?\s*", "", x).strip()
        text = text[:1].upper() + text[1:]
        return "&bull; " + _e(text) + (f' <font color="#6b7280" size="7.5">[{_e("; ".join(refs))}]</font>' if refs else "")

    # arguments
    ar = note.get("arguments") or {}
    if ar.get("for") or ar.get("against"):
        lean_l = str(note.get("lean") or "").lower()
        def col_(title, items):
            rows = [_p(f"<b>{_e(title)}</b>", S["topic"])]
            rows += [_p(arg(x), S["small"]) for x in items] or [_p("None given", S["muted"])]
            return rows
        t = Table([[col_(f"The case for \u201c{lean_l}\u201d", ar.get("for", [])), col_("The case against", ar.get("against", []))]],
                  colWidths=[W / 2 - 4, W / 2 - 4], spaceBefore=4)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                               ("TOPPADDING", (0, 0), (-1, -1), 8),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 9), ("LINEAFTER", (0, 0), (0, 0), 6, colors.white)]))
        story.append(t)

    def history_text(h):
        out = []
        for part in dict.fromkeys(str(h or "").split("; ")):
            m = re.search(r"returns from the (\d{4}-\d{2}-\d{2})", part)
            n_ = re.search(r"in place for (\d+\+?) releases", part)
            if part.startswith("new wording, not in"):
                out.append("new wording")
            elif m:
                out.append(f"wording last used {_long(m.group(1))}")
            elif n_:
                out.append(f"replaces wording used in {n_.group(1)} releases")
        return ", ".join(dict.fromkeys(out))

    def wording(c):
        pairs = [code[i] for i in ids_of(c.get("id")) if i in code] or [dict(old=c.get("prior"), new=c.get("newest"), model=True)]
        rows = []
        for pr in pairs[:3]:
            # long passages (minutes, press conferences) are shortened so one card always fits on a page
            b, a = _marked(_clip(pr.get("old") or ""), _clip(pr.get("new") or ""))
            if pr.get("model"):
                b, a = b + flag(pr.get("old")), a + flag(pr.get("new"))
            rows.append([_p(f'<font color="{DEL}"><b>BEFORE</b></font><br/><font color="#9aa1ab" size="7">{_e(plabel)}</font>', S["small"]),
                         _p(b or '<font color="#9aa1ab">(new text)</font>', S["small"])])
            rows.append([_p(f'<font color="{INS}"><b>AFTER</b></font><br/><font color="#9aa1ab" size="7">{_e(nlabel)}</font>', S["small"]),
                         _p(a or '<font color="#9aa1ab">(removed)</font>', S["small"])])
        if len(pairs) > 3:
            rows.append(["", _p(f"+{len(pairs) - 3} more edits in this group", S["muted"])])
        t = Table(rows, colWidths=[1.35 * inch, W - 1.35 * inch - 16])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        return t

    # key shifts
    if key:
        story.append(_p(f"KEY SHIFTS  ({len(key)} MATERIAL, MOST IMPORTANT FIRST)", S["h2"]))
        for k, c in enumerate(key, 1):
            tag = str(c.get("tag", "NEUTRAL")).upper()
            col = TONE.get(tag, TONE["NEUTRAL"])
            hist = history_text(c.get("history"))
            body = [_p(f'<b>{k}. {_e(c.get("topic", ""))}</b>  <font color="{_hex(col)}" size="8"><b>{tag}</b></font>', S["body"]),
                    _p(_e(c.get("why", "")), S["small"])]
            if hist:
                body.append(_p(f'<font color="#9aa1ab" size="7.5">Wording: {_e(hist)}</font>', S["small"]))
            body.append(Spacer(1, 3))
            body.append(wording(c))
            card = Table([[body]], colWidths=[W])
            card.setStyle(TableStyle([("LINEBEFORE", (0, 0), (0, -1), 3, col), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                                      ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                      ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
            story.append(KeepTogether([card, Spacer(1, 6)]))

    # what it means
    if note.get("implications"):
        story.append(_p("WHAT IT MEANS  (INTERPRETATION)", S["h2"]))
        for k, i in enumerate(note["implications"], 1):
            a = f'<br/><font color="#6b7280">Assumes {_e(i.get("assumption", ""))}</font>' if i.get("assumption") else ""
            story.append(_p(f"<b>{k}.</b> {_e(i.get('text', ''))}{a}", S["small"]))
            story.append(Spacer(1, 3))

    # precedents (v4)
    if note.get("precedents"):
        story.append(_p("PRECEDENTS FROM THE ARCHIVE  (HISTORY, NOT PREDICTION)", S["h2"]))
        rows = []
        for pr in note["precedents"]:
            o = pr.get("outcome") or {}
            when = f"{_long(pr.get('date'))} \u00b7 {TYPE_TITLE.get(pr.get('type'), pr.get('type') or '')}" if pr.get("date") else "passage not found"
            link = f'<link href="{_e(pr["url"])}" color="#2f80c0">{_e(when)}</link>' if pr.get("url") else _e(when)
            nxt = (f'<br/><font color="#6b7280">Next: {_e(o["next"])} at the {_e(_long(o["next_date"]))} meeting; '
                   f'{_e(o["total"])} over {o["over"]} meetings</font>') if o.get("next") else ""
            ver = "" if pr.get("verified") else ' <font color="#b7791f">(quote not found in passage)</font>'
            rows.append([_p(f"<b>{_e(pr.get('change_id') or '')}</b>", S["small"]),
                         _p(f"{link}<br/>{_e(pr.get('note', ''))}<br/><i>\"{_e(pr.get('quote', ''))}\"</i>{ver}{nxt}", S["small"])])
        t = Table(rows, colWidths=[0.6 * inch, W - 0.6 * inch])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
        story.append(t)

    # outside context (v3)
    if note.get("context"):
        story.append(_p("OUTSIDE CONTEXT  (WEB, EACH QUOTE CHECKED AGAINST ITS SOURCE)", S["h2"]))
        for c in note["context"]:
            src = (f'<link href="{_e(c["url"])}" color="#2f80c0">{_e(c.get("domain", "source"))}'
                   f'{DOT + _e(c.get("date")) if c.get("date") else ""}</link>') if c.get("url") else "source not in list"
            ver = "" if c.get("verified") else ' <font color="#b7791f">(quote not found in source)</font>'
            story.append(_p(f"&bull; {_e(c.get('claim', ''))} <font color=\"#6b7280\">\"{_e(c.get('quote', ''))}\"</font>{ver} [{src}]", S["small"]))
            story.append(Spacer(1, 3))

    # unchanged
    if note.get("unchanged"):
        story.append(_p("UNCHANGED", S["h2"]))
        for u in note["unchanged"]:
            story.append(_p(f"\u201c{_e(u)}\u201d{flag(u)}", S["muted"]))

    # baseline / unparsed text
    if not note:
        story.append(_p("MODEL OUTPUT", S["h2"]))
        for line in (run.get("text") or "").splitlines():
            if line.strip():
                story.append(_p(_e(re.sub(r"^#+\s*", "", line)).replace("**", ""), S["small"]))

    if routine:
        n_ids = sum(len(ids_of(c.get("id"))) or 1 for c in routine)
        story.append(_p("ROUTINE EDITS", S["h2"]))
        story.append(_p(f"{n_ids} routine edit{'s' if n_ids != 1 else ''} ({_e(', '.join(c.get('topic', '') for c in routine))}): no policy signal.", S["muted"]))

    if note.get("limits"):
        story.append(Spacer(1, 8))
        lim = Table([[_p(f"<b>Limits.</b> {_e(note['limits'])}", S["small"])]], colWidths=[W])
        lim.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                 ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
        story.append(KeepTogether(lim))

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(FAINT)
        canvas.drawString(0.65 * inch, 0.4 * inch, _ascii(
            "Fed-Watch agent \u00b7 AI-generated from public Fed documents \u00b7 quotes and changes checked in code, "
            "interpretation is not \u00b7 not investment advice"))
        canvas.drawRightString(letter[0] - 0.65 * inch, 0.4 * inch, f"{_doc.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
