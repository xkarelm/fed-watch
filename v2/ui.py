"""Look and feel (dark). No Streamlit import here so the builders can be tested on their own."""
from html import escape

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

:root {
  --bg: #0b0e12; --card: #12161c; --card2: #0e1217; --line: #222934; --ink: #e8eaed; --muted: #8b929c;
  --accent: #4cc2ff; --accent-2: #7c8cff; --accent-soft: rgba(76,194,255,.12);
  --ok: #4ade80; --ok-soft: rgba(74,222,128,.12); --warn: #fbbf24; --warn-soft: rgba(251,191,36,.12);
}

html, body, [class*="css"], .stApp { font-family: 'Inter', -apple-system, system-ui, sans-serif; }
.stApp {
  color: var(--ink);
  background:
    radial-gradient(900px 420px at 85% -8%, rgba(124,140,255,.10), transparent 60%),
    radial-gradient(700px 380px at 5% -10%, rgba(76,194,255,.07), transparent 60%),
    var(--bg);
}

/* hide Streamlit chrome */
#MainMenu, footer, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stDecoration"] { display: none !important; }
.block-container { padding: 1.4rem 2.2rem 2rem; max-width: 100% !important; }
[data-testid="stVerticalBlock"] { gap: .8rem; }

/* sidebar */
[data-testid="stSidebar"] { background: #090c10; border-right: 1px solid var(--line); }
[data-testid="stSidebar"] h3 {
  font-size: .68rem; letter-spacing: .14em; text-transform: uppercase; color: var(--muted); font-weight: 600; margin-top: .6rem; }
[data-testid="stWidgetLabel"] p, label p { color: var(--muted) !important; font-size: .78rem !important; }

/* cards */
[data-testid="stVerticalBlockBorderWrapper"] {
  background: var(--card); border: 1px solid var(--line) !important; border-radius: 14px; box-shadow: none; }
[data-testid="stSidebar"] [data-testid="stVerticalBlockBorderWrapper"],
[data-testid="stForm"] { background: transparent; border: 1px solid var(--line); border-radius: 12px; }

/* inputs */
.stTextInput input, .stTextArea textarea {
  background: var(--card2) !important; color: var(--ink) !important; border: 1px solid var(--line) !important; border-radius: 10px !important; }
.stSelectbox div[data-baseweb="select"] > div {
  background: var(--card2) !important; border: 1px solid var(--line) !important; border-radius: 10px !important; color: var(--ink); }
.stTextInput input:focus { border-color: var(--accent) !important; box-shadow: 0 0 0 3px var(--accent-soft) !important; }
::placeholder { color: #5b626c !important; }

/* buttons */
.stButton > button, .stFormSubmitButton > button {
  border-radius: 10px; font-weight: 600; border: 1px solid var(--line); background: var(--card2); color: var(--ink); }
.stButton > button:hover, .stFormSubmitButton > button:hover { border-color: var(--accent); color: var(--accent); }
.stButton > button[kind="primary"] {
  background: linear-gradient(135deg, #4cc2ff, #7c8cff); border: none; color: #06121c; }
.stButton > button[kind="primary"]:hover { filter: brightness(1.08); color: #06121c; }

/* chat */
[data-testid="stChatInput"] { border-radius: 12px; border: 1px solid var(--line); background: var(--card2); }
[data-testid="stChatInput"]:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
[data-testid="stChatInput"] textarea { background: transparent !important; }
[data-testid="stChatMessage"] { background: transparent; padding: .25rem 0; }

/* alerts */
[data-testid="stAlert"] { border-radius: 10px; }

/* header */
.fw-header { display:flex; align-items:center; justify-content:space-between; margin-bottom: 1.3rem; }
.fw-brand { display:flex; align-items:center; gap:.75rem; }
.fw-logo { width:36px; height:36px; border-radius:10px; color:#06121c; font-weight:700; font-size:1rem;
  background:linear-gradient(135deg,#4cc2ff,#7c8cff); display:flex; align-items:center; justify-content:center; }
.fw-title { font-weight:700; font-size:1.1rem; line-height:1.1; letter-spacing:-.01em; }
.fw-sub { color:var(--muted); font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; margin-top:.15rem; }
.fw-pill { font-size:.74rem; font-weight:600; padding:.32rem .75rem; border-radius:999px; border:1px solid var(--line); white-space:nowrap; }
.fw-pill.live { color: var(--ok); background: var(--ok-soft); border-color: rgba(74,222,128,.25); }
.fw-pill.mock { color: var(--warn); background: var(--warn-soft); border-color: rgba(251,191,36,.25); }
.fw-dot { display:inline-block; width:7px; height:7px; border-radius:50%; background:currentColor; margin-right:.45rem;
  box-shadow: 0 0 8px currentColor; }

.fw-label { font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); font-weight:600; margin:.1rem 0 .55rem; }
.fw-empty { color:var(--muted); font-size:.92rem; padding:.4rem 0 .6rem; line-height:1.55; }
.fw-doc { display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; margin:.55rem 0 .7rem; }
.fw-tag { font-size:.72rem; font-weight:600; padding:.2rem .55rem; border-radius:6px; background:var(--accent-soft); color:var(--accent); }
.fw-tag.grey { background:#1a2029; color:#9aa3af; }

/* behind the scenes */
.bts { background: var(--card2); border:1px solid var(--line); border-radius:14px; padding:1.1rem 1.2rem 1.3rem;
  position:relative; overflow:hidden; }
.bts::before { content:""; position:absolute; left:0; top:0; right:0; height:2px;
  background:linear-gradient(90deg,#4cc2ff,#7c8cff); }
.bts-head { display:flex; justify-content:space-between; align-items:center; gap:.6rem; margin-bottom:1rem; }
.bts-title { font-size:.68rem; letter-spacing:.16em; font-weight:600; color:#c4c9d1; white-space:nowrap; }
.bts-model { font-size:.68rem; color:var(--muted); border:1px solid var(--line); padding:.18rem .55rem; border-radius:999px;
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:60%; }
.chips { display:grid; grid-template-columns:repeat(4,1fr); gap:.4rem; margin-bottom:1.1rem; }
.chip { font-size:.72rem; font-weight:600; padding:.42rem .3rem; border-radius:8px; border:1px solid var(--line);
  color:#555d68; text-align:center; line-height:1.2; }
.chip small { display:block; font-weight:500; font-size:.6rem; opacity:.9; }
.chip.on { background:var(--accent-soft); color:var(--accent); border-color:rgba(76,194,255,.45); }
.metrics { display:grid; grid-template-columns:repeat(3,1fr); gap:.5rem; margin-bottom:1.1rem; }
.metric { border:1px solid var(--line); border-radius:10px; padding:.6rem .7rem; background:var(--card); }
.metric .k { font-size:.58rem; letter-spacing:.12em; color:var(--muted); font-weight:600; text-transform:uppercase; white-space:nowrap; }
.metric .v { font-family:'JetBrains Mono', monospace; font-size:1.1rem; margin-top:.2rem; }
.sec { font-size:.64rem; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); font-weight:600; margin:1rem 0 .5rem; }
.step { display:flex; gap:.6rem; align-items:flex-start; padding:.3rem 0; font-size:.84rem; }
.step .d { width:8px; height:8px; border-radius:50%; margin-top:.4rem; flex:none; }
.d.done { background:var(--ok); box-shadow:0 0 8px rgba(74,222,128,.5); } .d.skip { background:#3a414b; }
.step .n { font-weight:600; } .step .s { color:var(--muted); }
.check { display:flex; justify-content:space-between; align-items:center; gap:.6rem; padding:.45rem 0; border-top:1px solid var(--line); font-size:.84rem; }
.check .desc { color:var(--muted); font-size:.74rem; }
.badge { font-size:.64rem; font-weight:600; padding:.15rem .5rem; border-radius:999px; background:#1a2029; color:#8b929c; white-space:nowrap; }
/* feed buttons + stats strip */
.stButton, [data-testid="stButton"] { width:100% !important; }
.stButton > button { justify-content:flex-start; text-align:left; width:100% !important; padding:.55rem .85rem; }
.stButton > button[kind="primary"] { justify-content:center; }
.stats { display:grid; grid-template-columns:repeat(4,1fr); gap:.8rem; margin-bottom:1.1rem; }
.stat { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:.5rem .9rem; }
.stat .k { font-size:.58rem; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); font-weight:600; }
.stat .v { font-size:1.05rem; font-weight:600; margin-top:.1rem; letter-spacing:-.01em; font-family:'JetBrains Mono', monospace; }
.bts.flat { border:none; background:transparent; padding:.2rem 0 0; }
.bts.flat::before { display:none; }
.howto { display:grid; gap:.6rem; margin:.3rem 0 .4rem; }
.howto .it { display:flex; gap:.8rem; align-items:flex-start; border:1px solid var(--line); border-radius:12px;
  padding:.8rem .95rem; background:var(--card2); }
.howto .n { width:24px; height:24px; border-radius:50%; background:var(--accent-soft); color:var(--accent);
  font-weight:700; font-size:.78rem; display:flex; align-items:center; justify-content:center; flex:none; }
.howto .t { font-size:.9rem; line-height:1.5; color:#c4c9d1; } .howto .t b { color:var(--ink); }
.lbl2 { font-size:.68rem; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); font-weight:600; margin:.2rem 0 .45rem; }
.stat .v small { font-size:.75rem; color:var(--muted); font-weight:500; margin-left:.35rem; }
.rung { border:1px solid var(--line); border-radius:10px; padding:.7rem .8rem; background:var(--card); font-size:.84rem;
  line-height:1.5; color:#c4c9d1; margin-bottom:.4rem; }
.rung b { color:var(--ink); }
.bts pre { background:#080a0d; border:1px solid var(--line); border-radius:10px; padding:.7rem .8rem;
  white-space:pre-wrap; font-family:'JetBrains Mono', monospace; font-size:.73rem; color:#c4c9d1; margin:.3rem 0 .6rem; }
</style>
"""

VERSIONS = [
    ("v0", "Model alone"), ("v1", "Both texts"), ("v2", "Code diff"), ("v3", "Web search"),
    ("v4", "RAG"), ("v5", "Graph"), ("v6", "Self-check"),
]

SCORECARD = [
    ("Grounded", "quotes the documents", "check each quote"),
    ("Complete", "finds every real shift", "score vs your labels"),
    ("Exact", "diff computed by code", "run to see"),
    ("Honest", "says when it can't tell", "read Limits"),
    ("Affordable", "tokens per note", "see above"),
]


def header(live: bool, model: str) -> str:
    pill = (f'<span class="fw-pill live"><span class="fw-dot"></span>Live · {escape(model)}</span>' if live
            else '<span class="fw-pill mock"><span class="fw-dot"></span>Mock mode · no key</span>')
    return (
        '<div class="fw-header"><div class="fw-brand"><div class="fw-logo">F</div>'
        '<div><div class="fw-title">Fed-Watch Agent</div>'
        '<div class="fw-sub">Central-bank briefing desk</div></div></div>'
        f'{pill}</div>'
    )


def doc_tags(doc_type: str, date: str, speaker: str = "") -> str:
    tags = (f'<span class="fw-tag">{escape(doc_type)}</span>'
            f'<span class="fw-tag grey">{escape(date)}</span>')
    if speaker:
        tags += f'<span class="fw-tag grey">{escape(speaker)}</span>'
    return f'<div class="fw-doc">{tags}</div>'


def label(text: str) -> str:
    return f'<div class="fw-label">{escape(text)}</div>'


def empty(text: str) -> str:
    return f'<div class="fw-empty">{escape(text)}</div>'


def version_chips(active: str = "v2") -> str:
    chips = "".join(
        f'<div class="chip{" on" if v == active else ""}">{v}<small>{escape(n)}</small></div>'
        for v, n in VERSIONS)
    return f'<div class="chips">{chips}</div>'


def stats(items) -> str:
    """items: list of (label, value, small_suffix)"""
    tiles = "".join(
        f'<div class="stat"><div class="k">{escape(k)}</div>'
        f'<div class="v">{escape(str(v))}<small>{escape(s)}</small></div></div>'
        for k, v, s in items)
    return f'<div class="stats">{tiles}</div>'


def how_to() -> str:
    items = [
        ("Add two documents", "Open <b>Add documents</b> on the left and load the downloaded corpus, or paste two statements."),
        ("Pick and compare", "The newest is selected for you and the prior one is picked automatically. Change either if needed."),
        ("Analyze", "Press <b>Analyze</b>. Code finds every change, the model interprets them, and code checks the quotes."),
    ]
    rows = "".join(f'<div class="it"><div class="n">{i}</div><div class="t"><b>{escape(t)}.</b> {d}</div></div>'
                   for i, (t, d) in enumerate(items, 1))
    return f'<div class="howto">{rows}</div>'


def bts_top(model_label: str, active: str = "v2", run=None) -> str:
    head = (f'<div class="bts-head"><div class="bts-title">BEHIND THE SCENES</div>'
            f'<div class="bts-model">{escape(model_label)}</div></div>')
    body = version_chips(active)
    if run is not None:
        llm = run.llm
        body += ('<div class="metrics" style="margin-bottom:0">' + _metric("In tokens", llm.input_tokens)
                 + _metric("Out tokens", llm.output_tokens) + _metric("Time", f"{llm.seconds:.1f}s") + '</div>')
    return f'<div class="bts">{head}{body}</div>'


def bts_workflow(run=None) -> str:
    if run is None:
        body = ('<div class="sec">This rung</div>'
                '<div class="rung"><b>v2 &middot; Code diff.</b> Code computes the exact sentence and word changes, the model only '
                'interprets them, and code then checks every quote and every change id.</div>'
                '<div class="rung"><b>Watch for:</b> boilerplate edits flagged as policy shifts, wrong hawkish/dovish tags, '
                'and interpretation that goes beyond the text.</div>'
                '<div class="sec">Up next</div>'
                '<div class="rung"><b>v3</b> adds web search, <b>v4</b> RAG over history, <b>v5</b> a knowledge graph, '
                '<b>v6</b> self-check and escalation.</div>')
        return f'<div class="bts flat">{body}</div>'
    body = ""
    for name, status in run.steps:
        cls = "skip" if ("skipped" in status or "not available" in status) else "done"
        body += (f'<div class="step"><span class="d {cls}"></span>'
                 f'<div><span class="n">{escape(name)}</span> <span class="s">· {escape(status)}</span></div></div>')
    return f'<div class="bts flat">{body}</div>'


def bts_scorecard(run=None) -> str:
    GOOD, WARN = "color:#5ee0a0", "color:#ffb454"
    rows = []
    ex = getattr(run, "extra", None) if run is not None else None
    if ex:
        q, cov = ex["quotes"], ex["cover"]
        qok = q["total"] == q["ok"]
        cok = cov["total"] == cov["cited"]
        rows = [
            ("Grounded", "quotes found in the documents", f"{q['ok']}/{q['total']} verbatim", GOOD if qok else WARN),
            ("Complete", "code-found changes addressed", f"{cov['cited']}/{cov['total']}", GOOD if cok else WARN),
            ("Exact", "diff computed by code", "yes", GOOD),
            ("Honest", "says when it can't tell", "read Limits", ""),
            ("Affordable", "tokens per note", f"{run.llm.input_tokens + run.llm.output_tokens}", ""),
        ]
    else:
        rows = [(n, d, s, "") for n, d, s in SCORECARD]
    body = ""
    for name, desc, state, style in rows:
        body += (f'<div class="check"><span>{escape(name)} <span class="desc">&middot; {escape(desc)}</span></span>'
                 f'<span class="badge" style="{style}">{escape(state)}</span></div>')
    return f'<div class="bts flat">{body}</div>'


def bts_prompt(run=None) -> str:
    if run is None:
        return '<div class="bts flat"><div class="step"><span class="s">Run an analysis to see the exact prompt.</span></div></div>'
    return (f'<div class="bts flat"><div class="lbl2">System</div><pre>{escape(run.system)}</pre>'
            f'<div class="lbl2">User</div><pre>{escape(run.user)}</pre></div>')


def _metric(k: str, v) -> str:
    return f'<div class="metric"><div class="k">{escape(k)}</div><div class="v">{escape(str(v))}</div></div>'
