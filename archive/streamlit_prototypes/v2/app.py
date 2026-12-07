"""Fed-Watch agent - v2 interface (code diff + quote checks). Run: streamlit run app.py"""
import csv
import os
import re

import streamlit as st

import ui
from pipeline import Doc, chat_v1, run_v2

st.set_page_config(page_title="Fed-Watch Agent", page_icon="F", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

# ---- state -----------------------------------------------------------------
st.session_state.setdefault("feed", [])   # list[Doc]; newest first
st.session_state.setdefault("runs", {})   # (new_key, prior_key) -> RunResult
st.session_state.setdefault("chat", [])

# ---- sidebar: model settings ---------------------------------------------------
with st.sidebar:
    st.markdown("### Model (Parley)")
    api_key = st.text_input("API key", value=os.getenv("PARLEY_API_KEY", ""), type="password")
    base_url = st.text_input("Base URL", value=os.getenv("PARLEY_BASE_URL", ""))
    model = st.text_input("Model", value=os.getenv("PARLEY_MODEL", ""))

live = bool(api_key and base_url and model)
kw = dict(api_key=api_key, base_url=base_url, model=model)
HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS_CSV = os.environ.get("FEDWATCH_CORPUS", os.path.join(HERE, "..", "data", "corpus", "corpus.csv"))


def label_of(x: Doc) -> str:
    return f"{x.date} · {x.doc_type}" + (f" · {x.speaker}" if x.speaker else "")


def sort_feed(feed):
    return sorted(feed, key=lambda x: (x.date, x.doc_type), reverse=True)   # newest first


def load_sample_pair():
    out = []
    for fname, date in (("SYNTHETIC_newest_statement.txt", "2099-02-01"),
                        ("SYNTHETIC_prior_statement.txt", "2099-01-01")):
        with open(os.path.join(HERE, "samples", fname), encoding="utf-8") as f:
            out.append(Doc(date, "statement", "", f.read()))
    return out


def load_corpus(csv_path):
    base = os.path.dirname(csv_path)
    docs = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            p = os.path.join(base, r["file"])
            if os.path.exists(p):
                with open(p, encoding="utf-8") as g:
                    docs.append(Doc(r["date"], r["type"], r.get("speaker", ""), g.read()))
    return docs


feed = st.session_state.feed
doc = prior = run = None

# ---- header ----------------------------------------------------------
st.markdown(ui.header(live, model), unsafe_allow_html=True)

feed_col, mid_col, right_col = st.columns([1, 2.15, 1.3], gap="medium")

# ---- left: pick + run ------------------------------------------------------------
with feed_col:
    with st.container(border=True):
        if not feed:
            st.markdown(ui.label("Get started"), unsafe_allow_html=True)
            st.markdown(ui.empty("No documents yet. Load the downloaded Fed corpus, add a document, "
                                 "or try the synthetic test pair below."), unsafe_allow_html=True)
        else:
            st.markdown(ui.label("Newest document"), unsafe_allow_html=True)
            i_new = st.selectbox("Newest", range(len(feed)), index=0, label_visibility="collapsed",
                                 format_func=lambda j: label_of(feed[j]) + ("" if feed[j].text.strip() else " (no text)"))
            doc = feed[i_new]
            # prior = the previous document of the same type; fall back to any other document
            auto = next((j for j, x in enumerate(feed) if j != i_new and x.doc_type == doc.doc_type
                         and x.date < doc.date), None)
            if auto is None:
                auto = next((j for j in range(len(feed)) if j != i_new), None)
            if auto is not None:
                st.markdown(ui.label("Compared with"), unsafe_allow_html=True)
                others = [j for j in range(len(feed)) if j != i_new]
                i_pri = st.selectbox("Prior", others, index=others.index(auto), label_visibility="collapsed",
                                     key=f"prior_{i_new}_{len(feed)}",
                                     format_func=lambda j: label_of(feed[j]) + ("" if feed[j].text.strip() else " (no text)"))
                prior = feed[i_pri]
            ready = bool(doc.text.strip() and prior is not None and prior.text.strip())
            if st.button("Analyze", type="primary", key="analyze", disabled=not ready):
                with st.spinner("Running v2..."):
                    st.session_state.runs[(label_of(doc), label_of(prior))] = run_v2(doc, prior, **kw)
                st.rerun()
            if not ready:
                st.caption("Both documents need text.")
            run = st.session_state.runs.get((label_of(doc), label_of(prior))) if prior is not None else None

    with st.expander("Add documents", expanded=not feed):
        if st.button("Load downloaded corpus", key="corpus"):
            if os.path.exists(CORPUS_CSV):
                st.session_state.feed = sort_feed(load_corpus(CORPUS_CSV))
                st.rerun()
            else:
                st.warning("No corpus found. Run: python data/download_fed.py (from the project folder).")
        if st.button("Load synthetic test pair", key="sample"):
            st.session_state.feed = load_sample_pair()
            st.rerun()
        with st.form("add", clear_on_submit=True):
            d = st.text_input("Date (YYYY-MM-DD)")
            t = st.selectbox("Type", ["statement", "minutes", "presser", "speech"])
            s = st.text_input("Speaker (speeches)")
            up = st.file_uploader("Upload text (.txt / .md)", type=["txt", "md"])
            pasted = st.text_area("...or paste the full text", height=140)
            if st.form_submit_button("Add to feed") and d:
                text = up.getvalue().decode("utf-8", errors="replace") if up is not None else pasted
                st.session_state.feed = sort_feed(st.session_state.feed + [Doc(d, t, s, text)])
                st.rerun()

# ---- middle: note / follow-up -----------------------------------------------------
with mid_col:
    with st.container(border=True):
        if doc is not None:
            st.markdown(ui.doc_tags(doc.doc_type, doc.date, doc.speaker), unsafe_allow_html=True)
        tab_note, tab_red, tab_src, tab_chat = st.tabs(["Macro note", "Redline", "Source texts", "Follow-up"])

        with tab_note:
            if run is None:
                st.markdown(ui.how_to(), unsafe_allow_html=True)
            else:
                if run.llm.error:
                    st.warning(run.llm.error)
                st.markdown(run.llm.text)
                bad = run.extra["quotes"]["bad"]
                miss = run.extra["cover"]["missing"]
                if bad:
                    st.warning("Quotes not found verbatim in the documents: " + "; ".join(f'"{b}"' for b in bad))
                if miss:
                    st.info("Changes the note did not address: " + ", ".join(miss) + " (see Redline tab)")
                fname = re.sub(r"[^A-Za-z0-9_-]+", "_", label_of(doc)).strip("_") + "_v2.md"
                st.download_button("Download note (.md)",
                                   data=f"# Macro note: {label_of(doc)} vs {label_of(prior)}\n\n{run.llm.text}\n",
                                   file_name=fname, mime="text/markdown")

        with tab_red:
            if run is None:
                st.markdown(ui.empty("Run an analysis to see every change found by code, as a redline."),
                            unsafe_allow_html=True)
            else:
                from diff import redline_html
                st.markdown(redline_html(run.extra["diff"]), unsafe_allow_html=True)

        with tab_src:
            if doc is None:
                st.markdown(ui.empty("Add documents to see their text here."), unsafe_allow_html=True)
            else:
                a, b = st.columns(2)
                with a:
                    st.markdown(ui.label("Newest"), unsafe_allow_html=True)
                    st.text_area("newest", doc.text, height=380, disabled=True, label_visibility="collapsed")
                with b:
                    st.markdown(ui.label("Prior"), unsafe_allow_html=True)
                    st.text_area("prior", prior.text if prior else "", height=380, disabled=True,
                                 label_visibility="collapsed")

        with tab_chat:
            box = st.container(height=420, border=False)
            with box:
                if not st.session_state.chat:
                    st.markdown(ui.empty("Ask about the two documents, e.g. what happened to the guidance "
                                         "language? Answers are limited to the two texts."),
                                unsafe_allow_html=True)
                for who, msg in st.session_state.chat:
                    with st.chat_message(who):
                        st.markdown(msg)
            q = st.chat_input("Ask a follow-up...")
            if q:
                if doc is None or prior is None or not (doc.text.strip() and prior.text.strip()):
                    st.session_state.chat += [("user", q), ("assistant", "Add text for both documents first.")]
                else:
                    ans = chat_v1(q, doc, prior, history=st.session_state.chat, **kw).text
                    st.session_state.chat += [("user", q), ("assistant", ans)]
                st.rerun()

# ---- right: behind the scenes ------------------------------------------------------
with right_col:
    st.markdown(ui.bts_top(model or "mock", "v2", run), unsafe_allow_html=True)
    with st.container(border=True):
        t1, t2, t3 = st.tabs(["Workflow", "Scorecard", "Prompt"])
        with t1:
            st.markdown(ui.bts_workflow(run), unsafe_allow_html=True)
        with t2:
            st.markdown(ui.bts_scorecard(run), unsafe_allow_html=True)
        with t3:
            if run is None:
                st.markdown(ui.bts_prompt(None), unsafe_allow_html=True)
            else:
                st.markdown(ui.bts_prompt(run), unsafe_allow_html=True)
