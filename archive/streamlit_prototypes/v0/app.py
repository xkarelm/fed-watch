"""Fed-Watch agent - v0 interface. Run: streamlit run app.py"""
import os
import re

import streamlit as st

import ui
from pipeline import Doc, chat_v0, run_v0

st.set_page_config(page_title="Fed-Watch Agent", page_icon="F", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

# ---- state -----------------------------------------------------------------
if "feed" not in st.session_state:
    # Placeholder entries: replace with real documents once the corpus exists.
    st.session_state.feed = [
        Doc("2026-11-12", "speech", "Example Governor"),
        Doc("2026-10-28", "statement"),
        Doc("2026-09-16", "statement"),
    ]
st.session_state.setdefault("runs", {})
st.session_state.setdefault("chat", [])
st.session_state.setdefault("sel", 0)

# ---- sidebar: model settings ---------------------------------------------------
with st.sidebar:
    st.markdown("### Model (Parley)")
    api_key = st.text_input("API key", value=os.getenv("PARLEY_API_KEY", ""), type="password")
    base_url = st.text_input("Base URL", value=os.getenv("PARLEY_BASE_URL", ""))
    model = st.text_input("Model", value=os.getenv("PARLEY_MODEL", ""))

live = bool(api_key and base_url and model)
kw = dict(api_key=api_key, base_url=base_url, model=model)


def label_of(x: Doc) -> str:
    return f"{x.date} · {x.doc_type}" + (f" · {x.speaker}" if x.speaker else "")


feed = st.session_state.feed
st.session_state.sel = min(st.session_state.sel, len(feed) - 1)
doc = feed[st.session_state.sel]
key = label_of(doc)
run = st.session_state.runs.get(key)

# ---- header + compact stats ----------------------------------------------------------
st.markdown(ui.header(live, model), unsafe_allow_html=True)
st.markdown(ui.stats([
    ("Documents", len(feed), ""),
    ("Analyses run", len(st.session_state.runs), ""),
    ("Tokens in / out", f"{run.llm.input_tokens} / {run.llm.output_tokens}" if run else "-", ""),
    ("Latency", f"{run.llm.seconds:.1f}s" if run else "-", ""),
]), unsafe_allow_html=True)

feed_col, mid_col, right_col = st.columns([1, 2.15, 1.3], gap="medium")

# ---- left: feed ------------------------------------------------------------------
with feed_col:
    with st.container(border=True):
        st.markdown(ui.label("1 · Choose a document"), unsafe_allow_html=True)
        for i, x in enumerate(feed):
            mark = "●" if i == st.session_state.sel else "○"
            if st.button(f"{mark}  {label_of(x)}", key=f"doc{i}"):
                st.session_state.sel = i
                st.rerun()
        st.markdown(ui.label("2 · Run the agent"), unsafe_allow_html=True)
        if st.button("Analyze selected", type="primary", key="analyze"):
            with st.spinner("Running v0..."):
                st.session_state.runs[key] = run_v0(doc, **kw)
            st.rerun()

    with st.expander("Add a document to the feed"):
        with st.form("add", clear_on_submit=True):
            d = st.text_input("Date (YYYY-MM-DD)")
            t = st.selectbox("Type", ["statement", "minutes", "speech", "transcript"])
            s = st.text_input("Speaker (speeches)")
            if st.form_submit_button("Add to feed") and d:
                st.session_state.feed.insert(0, Doc(d, t, s))
                st.session_state.sel = 0
                st.rerun()

# ---- middle: note / follow-up -----------------------------------------------------
with mid_col:
    with st.container(border=True):
        st.markdown(ui.doc_tags(doc.doc_type, doc.date, doc.speaker), unsafe_allow_html=True)
        tab_note, tab_chat = st.tabs(["Macro note", "Follow-up"])

        with tab_note:
            if run is None:
                st.markdown(ui.how_to(), unsafe_allow_html=True)
            else:
                if run.llm.error:
                    st.warning(run.llm.error)
                st.markdown(run.llm.text)
                fname = re.sub(r"[^A-Za-z0-9_-]+", "_", key).strip("_") + ".md"
                st.download_button("Download note (.md)",
                                   data=f"# Macro note: {key}\n\n{run.llm.text}\n",
                                   file_name=fname, mime="text/markdown")

        with tab_chat:
            box = st.container(height=420, border=False)
            with box:
                if not st.session_state.chat:
                    st.markdown(ui.empty("Ask anything, e.g. who else has used this phrase? At v0 the model "
                                         "has no corpus to search, so expect it to say so."),
                                unsafe_allow_html=True)
                for who, msg in st.session_state.chat:
                    with st.chat_message(who):
                        st.markdown(msg)
            q = st.chat_input("Ask a follow-up...")
            if q:
                st.session_state.chat.append(("user", q))
                st.session_state.chat.append(("assistant", chat_v0(q, **kw).text))
                st.rerun()

# ---- right: behind the scenes ------------------------------------------------------
with right_col:
    st.markdown(ui.bts_top(model or "mock", "v0", run), unsafe_allow_html=True)
    with st.container(border=True):
        t1, t2, t3 = st.tabs(["Workflow", "Scorecard", "Prompt"])
        with t1:
            st.markdown(ui.bts_workflow(run), unsafe_allow_html=True)
        with t2:
            st.markdown(ui.bts_scorecard(), unsafe_allow_html=True)
        with t3:
            st.markdown(ui.bts_prompt(run), unsafe_allow_html=True)
