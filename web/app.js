/* Fed-Watch front end. Plain JavaScript, no build step. Talks to server.py's JSON API. */
"use strict";

const S = {
  docs: [], rungs: [], source: "",
  latest: null,        // id of the newest release (opened automatically)
  newId: null, priorId: null,
  recent: [],          // previous releases of the same type, most recent first (from the server)
  rung: "v2", tab: "brief",
  runs: {},            // results for the current release, by rung
  running: null,       // rung id or "all" while a request is in flight
  ranDocs: new Set(),  // doc ids with at least one run
  chats: {},           // doc id -> [{role, text}]
  diffs: {}, texts: {},
  live: false, model: "", hasKey: false, baseUrl: "", search: "duckduckgo",
  webMode: "asof",     // v3: "live" or "asof" (only pages dated before the release); set per release by defaultWebMode()
};

const TYPE_LABEL = { statement: "Statements", minutes: "Minutes", presser: "Press conf.", speech: "Speeches" };
const TYPE_TITLE = { statement: "FOMC statement", minutes: "FOMC minutes", presser: "Press conference", speech: "Speech" };
const TYPE_ORDER = ["statement", "minutes", "presser", "speech"];
const LEAN_CLS = { hawkish: "hawk", dovish: "dove", neutral: "neut", "no material change": "none" };
const TAG_CLS = { HAWKISH: "hawk", DOVISH: "dove", NEUTRAL: "neut" };

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtLong = (d) => { const t = new Date(d + "T00:00:00"); return isNaN(t) ? d : t.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" }); };
const fmtShort = (d) => { const t = new Date(d + "T00:00:00"); return isNaN(t) ? d : t.toLocaleDateString("en-US", { month: "short", day: "numeric" }); };
const num = (n) => (n ?? 0).toLocaleString("en-US");
const kfmt = (n) => (n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k" : String(n ?? 0)) + " tok";
const doc = (id) => S.docs[id];
const pairKey = () => `${S.newId}`;
const rungObj = (id) => S.rungs.find((r) => r.id === id) || {};
const needsText = (id) => id !== "v0";

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), 4200);
}

/* ------------------------------------------------------------------ data helpers */
function canRun(rung) {
  if (S.newId === null) return false;
  if (!needsText(rung)) return true;
  return S.priorId !== null && doc(S.newId).words > 0 && doc(S.priorId).words > 0;
}
const isLatest = () => S.newId === S.latest;
// v3 web mode: "Live web" only on the newest release of its type (statement, minutes, press conference, ...);
// every older release is a back-test, so it defaults to "As of release" (no pages dated after it: no look-ahead).
function isLatestOfType(id) {
  const d = doc(id);
  if (!d) return false;
  return !S.docs.some((x) => x.type === d.type && x.id !== id && (x.released || x.date) > (d.released || d.date));
}
const defaultWebMode = (id) => (isLatestOfType(id) ? "live" : "asof");

/* ------------------------------------------------------------------ actions */
async function selectDoc(id) {
  S.newId = id;
  S.webMode = defaultWebMode(id);
  await loadRuns(); renderAll();
  document.querySelector(".main").scrollTop = 0;
  autoRun();
}
function setRung(id) { S.rung = id; renderTop(); renderMain(); renderRail(); autoRun(); }
// The agent works on its own: if the selected rung has no saved result for this release, run it.
function autoRun() { if (S.live && !S.running && !S.runs[S.rung] && canRun(S.rung)) run(S.rung); }
function setTab(t) { S.tab = t; renderMain(); }

async function loadRuns() {
  if (S.newId === null) { S.runs = {}; return; }
  try {
    const r = await api(`/api/runs?new=${S.newId}`);
    S.runs = r.runs; S.recent = r.recent; S.priorId = r.recent.length ? r.recent[0].id : null;
  } catch { S.runs = {}; S.recent = []; S.priorId = null; }
}
async function run(which) {
  if (S.running) return;
  const forId = S.newId;      // the user may switch releases while this runs
  S.running = which; renderMain(); renderRail(); renderTop();
  try {
    const out = await api("/api/run", { rung: which, new: forId, web_mode: S.webMode });
    if (Object.keys(out).length) S.ranDocs.add(forId);
    if (S.newId === forId) {
      Object.assign(S.runs, out);
      if (which === "all") S.tab = "compare";
    }
    const errs = Object.values(out).map((r) => r.error).filter(Boolean);
    if (errs.length) toast(errs[0]);
  } catch (e) { toast("Run failed: " + e.message); }
  S.running = null;
  if (S.newId !== forId) await loadRuns();
  renderAll();
  autoRun();                  // start the run for whatever is on screen now, if it has none
}
async function ask(q) {
  q = q.trim(); if (!q) return;
  const key = pairKey(); const hist = (S.chats[key] ||= []);
  hist.push({ role: "user", text: q }); hist.push({ role: "bot", text: "", pending: true });
  renderMain();
  try {
    const r = await api("/api/chat", { rung: S.rung, question: q, new: S.newId,
      history: hist.filter((m) => !m.pending).slice(0, -1).map((m) => ({ role: m.role === "bot" ? "assistant" : "user", text: m.text })) });
    hist[hist.length - 1] = { role: "bot", text: r.answer };
  } catch (e) { hist[hist.length - 1] = { role: "bot", text: "Error: " + e.message }; }
  renderMain();
}
function download() {
  const r = S.runs[S.rung]; if (!r) return;
  const d = doc(S.newId);
  const md = r.note ? noteToMd(r.note) : r.text;
  const blob = new Blob([`# ${TYPE_TITLE[d.type] || d.type}, ${fmtLong(d.date)} (${S.rung})\n\n${md}\n`], { type: "text/markdown" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = `fedwatch_${d.date}_${d.type}_${S.rung}.md`; a.click();
}

/* ------------------------------------------------------------------ render: top + sidebar */
function renderTop() {
  $("ladder").innerHTML = S.rungs.map((r) =>
    `<button class="${r.id === S.rung ? "on" : ""}" ${r.built ? "" : "disabled title='Coming soon'"} data-rung="${r.id}">
       <b>${r.id}</b><span>${esc(r.name)}</span></button>`).join("");
  const st = $("status");
  st.className = "status" + (S.live ? "" : " mock");
  st.innerHTML = `<i></i>${S.live ? esc(S.model) : "Mock mode · add a key"}`;
}

/* ------------------------------------------------------------------ render: main */
function renderMain() {
  const m = $("main");
  if (S.newId === null) { m.innerHTML = `<div class="page"><div class="empty"><h3>No documents</h3><p>Run data/download_fed.py to build the corpus, then restart the server.</p></div></div>`; return; }
  const d = doc(S.newId);
  const busy = !!S.running;
  const tabs = [["brief", "Brief"], ["changes", "Track changes"], ["compare", "Compare rungs"], ["ask", "Ask"], ["source", "Source"]];
  const order = S.docs.map((x, i) => ({ ...x, i })).sort((a, b) => (b.released + b.type).localeCompare(a.released + a.type));
  const asof = order.map((x) => `<option value="${x.i}" ${x.i === S.newId ? "selected" : ""}>${x.i === S.latest ? "Latest · " : ""}${esc(fmtLong(x.released))} · ${esc(TYPE_TITLE[x.type] || x.type)}</option>`).join("");
  const against = S.recent.length
    ? S.recent.map((r, k) => `<span class="rc ${k ? "" : "first"}" title="${k ? "earlier release (trend)" : "previous release (compared line by line)"}">${esc(fmtShort(r.released))}${k ? "" : " · previous"}</span>`).join("")
    : `<span class="rc">no earlier ${esc(TYPE_TITLE[d.type] || d.type)} in the corpus</span>`;

  m.innerHTML = `<div class="page">
    <div class="eyebrow-row">
      <div class="eyebrow">${isLatest() ? '<span class="live-dot"></span>Latest release' : "Back-test · earlier release"} · ${esc(TYPE_TITLE[d.type] || d.type)}${d.speaker ? " · " + esc(d.speaker) : ""}</div>
      <label class="asof">Release <select id="asof" class="prior-select">${asof}</select></label>
    </div>
    <div class="title-row">
      <h1>${esc(fmtLong(d.released))}</h1>
      <div class="actions">
        ${S.rung === "v3" ? `<div class="seg" title="Live: any page. As of release: only pages dated before the release (no look-ahead).">
          <button class="${S.webMode === "live" ? "on" : ""}" data-web="live">Live web</button>
          <button class="${S.webMode === "asof" ? "on" : ""}" data-web="asof">As of release</button></div>` : ""}
        <button class="btn" data-act="run-all" ${busy || !canRun("v0") ? "disabled" : ""} title="Run every built rung on this release">Run all rungs</button>
        <button class="btn primary" data-act="run" ${busy || !canRun(S.rung) ? "disabled" : ""}>${S.runs[S.rung] ? "Re-run" : "Run"} <span class="k">${S.rung}</span></button>
      </div>
    </div>
    <div class="meta">
      ${d.released !== d.date ? `<span>Meeting of ${esc(fmtLong(d.date))}</span><span class="sep">·</span>` : ""}
      <span>Read against</span>${against}
      <span class="sep">·</span><span>${num(d.words)} words</span>
      ${d.url ? `<span class="sep">·</span><a href="${esc(d.url)}" target="_blank" rel="noopener">federalreserve.gov ↗</a>` : ""}
    </div>
    <div class="tabs">${tabs.map(([k, l]) => `<button class="${S.tab === k ? "on" : ""}" data-tab="${k}">${l}</button>`).join("")}</div>
    <div id="panel"></div>
  </div>`;

  const p = $("panel");
  if (S.tab === "brief") p.innerHTML = briefPanel();
  if (S.tab === "changes") changesPanel(p);
  if (S.tab === "compare") p.innerHTML = comparePanel();
  if (S.tab === "ask") askPanel(p);
  if (S.tab === "source") sourcePanel(p);
}

function loadingBlock(label) {
  return `<div class="loading"><div class="line"><div class="spin"></div>${esc(label)} · usually 15 to 40 seconds</div>
    <div class="sk" style="width:38%"></div><div class="sk" style="width:92%"></div><div class="sk" style="width:84%"></div>
    <div class="sk" style="width:0;height:18px;background:none"></div><div class="sk" style="width:62%"></div><div class="sk" style="width:88%"></div></div>`;
}

function briefPanel() {
  const r = S.runs[S.rung];
  if (S.running === S.rung || (S.running === "all" && !r)) return loadingBlock(S.running === "all" ? "Running every rung" : `Running ${S.rung}`);
  if (!r) {
    const ok = canRun(S.rung);
    return `<div class="empty"><h3>No ${S.rung} brief for this release yet</h3>
      <p>${esc(rungObj(S.rung).about || "")}</p>
      <button class="btn primary" data-act="run" ${ok && !S.running ? "" : "disabled"}>Run <span class="k">${S.rung}</span></button>
      ${ok ? (S.live ? "" : `<p style="margin:14px auto 0">Add your Parley key (gear icon) and the agent runs automatically.</p>`) : `<p style="margin:14px auto 0">This rung needs an earlier release of the same type.</p>`}</div>`;
  }
  let h = "";
  if (r.error) h += `<div class="notice err">${esc(r.error)}</div>`;
  if (r.note && r.note.partial) h += `<div class="notice warn">The model's output was cut off, so the last part of this brief is missing.</div>`;
  else if (r.truncated) h += `<div class="notice warn">The model hit its output limit, so this brief may be incomplete.</div>`;
  if (r.note) h += noteHtml(r.note, (r.quotes && r.quotes.bad) || [], r);
  else {
    if (S.rung === "v0") h += `<div class="notice info">Baseline: the model was given only the date and type, never the document.</div>`;
    else h += `<div class="notice warn">The model's answer could not be read as a structured brief. Shown as written.</div>`;
    h += `<div class="plain">${mdLite(r.text)}</div>`;
  }
  const miss = (r.cover && r.cover.missing) || [];
  if (miss.length) h += `<div class="notice info" style="margin-top:22px">Not addressed in the brief: ${miss.map(esc).join(", ")}. See Track changes.</div>`;
  h += `<div class="foot-actions"><a class="btn primary" href="/api/report?new=${S.newId}&rung=${S.rung}" download>Download PDF brief</a>
    <button class="btn" data-act="download">Markdown</button></div>`;
  return h;
}

function inlineDiff(a, b) {
  if (!a || !b) return [esc(a || ""), esc(b || "")];
  const x = a.split(/\s+/), y = b.split(/\s+/);
  // longest common subsequence on words (phrases are short)
  const L = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--)
    L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  if ((2 * L[0][0]) / (x.length + y.length) < 0.4) return [esc(a), esc(b)];   // rewritten: no highlights
  const A = [], B = []; let i = 0, j = 0;
  while (i < x.length && j < y.length) {
    if (x[i] === y[j]) { A.push(esc(x[i])); B.push(esc(y[j])); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) A.push(`<del>${esc(x[i++])}</del>`);
    else B.push(`<ins>${esc(y[j++])}</ins>`);
  }
  while (i < x.length) A.push(`<del>${esc(x[i++])}</del>`);
  while (j < y.length) B.push(`<ins>${esc(y[j++])}</ins>`);
  return [A.join(" ").replace(/<\/del> <del>/g, " "), B.join(" ").replace(/<\/ins> <ins>/g, " ")];
}
const canon = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9% ]+/g, " ").replace(/\s+/g, " ").trim();

/* ---- the brief: bottom line, the case for/against, key shifts, meaning, evidence, unchanged, routine, limits */
const ROUTINE = /\b(date|dates|attend|attendance|attendees|footnote|routine|format|formatting|boilerplate|typo|effective)\b/i;
const isMaterial = (c) => c.material === false ? false : c.material === true ? true : !ROUTINE.test(c.topic || "");
const idsOf = (s) => String(s || "").match(/C\d+/g) || [];
const docLabel = (d) => d ? `${TYPE_TITLE[d.type] || d.type} of ${fmtLong(d.date)}` : "";

function histBadges(h) {
  if (!h) return "";
  const out = new Set();
  for (const p of String(h).split(/;\s*/)) {
    let m;
    if (/^new wording, not in/.test(p)) out.add(`<span class="hb new">New wording</span>`);
    else if ((m = p.match(/returns from the (\d{4}-\d{2}-\d{2})/))) out.add(`<span class="hb ret">Wording last used ${esc(fmtLong(m[1]))}</span>`);
    else if ((m = p.match(/in place for (\d+\+?) releases/))) out.add(`<span class="hb end">Replaces wording used in ${esc(m[1])} releases</span>`);
    else if (p.trim()) out.add(`<span class="hb">${esc(p)}</span>`);
  }
  return [...out].join("");
}

function wordingRows(c, code, flag) {
  const prior = S.recent[0], cur = doc(S.newId);
  const fromCode = idsOf(c.id).map((i) => code && code[i]).filter(Boolean);
  let rows = fromCode.length ? fromCode.map((x) => [x.old, x.new, false]) : [[c.prior, c.newest, true]];
  const more = rows.length - 3; rows = rows.slice(0, 3);
  const block = rows.map(([o, n, model]) => {
    let [bh, ah] = inlineDiff(o || "", n || "");
    if (model) { bh = o ? flag(o, bh) : bh; ah = n ? flag(n, ah) : ah; }
    return `<div class="wd">
      <div class="wl">Before <span>${esc(docLabel(prior))}</span></div>
      <p>${o ? bh : '<span class="nil">Not in the previous document (new text)</span>'}</p>
      <div class="wl after">After <span>${esc(docLabel(cur))}</span></div>
      <p>${n ? ah : '<span class="nil">Removed in this document</span>'}</p></div>`;
  }).join("");
  return block + (more > 0 ? `<div class="more">+${more} more edits in this group · see Track changes</div>` : "");
}

function noteHtml(n, bad, run) {
  const badSet = new Set(bad.map(canon));
  const flag = (raw, html) => raw && badSet.has(canon(raw)) ? `<span class="unv">${html}</span><span class="unv-tag">not found verbatim</span>` : html;
  const code = (run && run.code_changes) || null;
  const lean = n.lean || "Neutral";
  const ch = n.changes || [];
  const key = ch.filter(isMaterial), routine = ch.filter((c) => !isMaterial(c));
  const topicOf = (id) => (ch.find((c) => idsOf(c.id).includes(id)) || {}).topic;
  const tone = (t) => TAG_CLS[String(t || "NEUTRAL").toUpperCase()] || "neut";

  // 1. bottom line
  let h = `<section class="bl"><div class="verdict"><span class="lean ${LEAN_CLS[lean.toLowerCase()] || "neut"}">${esc(lean)}</span>
      <span class="conf">${esc(n.confidence || "")}${n.confidence ? " confidence" : ""}</span>
      <span class="tally">${["HAWKISH", "DOVISH", "NEUTRAL"].map((t) => { const k = key.filter((c) => String(c.tag).toUpperCase() === t).length;
        return k ? `<span class="tl ${tone(t)}">${k} ${t.toLowerCase()}</span>` : ""; }).join("")}</span></div>
    <p class="headline">${esc(n.summary || "")}</p></section>`;

  // 2. the case for / against, ids replaced by the topics they point to
  const ar = n.arguments || {};
  const argItem = (x) => {
    const refs = [...new Set(idsOf(x).map(topicOf).filter(Boolean))];
    const text = x.replace(/\[?\(?\bC\d+(?:\s*(?:,|and|&)\s*C\d+)*\)?\]?\s*:?\s*/g, "").replace(/\s{2,}/g, " ").trim();
    return `<li>${esc(text.charAt(0).toUpperCase() + text.slice(1))}${refs.map((r) => `<span class="ref">${esc(r)}</span>`).join("")}</li>`;
  };
  if ((ar.for || []).length || (ar.against || []).length) {
    h += `<div class="args"><div><h4>The case for “${esc(lean.toLowerCase())}”</h4><ul>${(ar.for || []).map(argItem).join("")}</ul></div>
      <div><h4>The case against</h4><ul>${(ar.against || []).map(argItem).join("") || '<li class="nil">None given</li>'}</ul></div></div>`;
  }

  // 3. key shifts
  if (key.length) {
    h += `<div class="sec"><h2>Key shifts</h2><span class="n">${key.length} material change${key.length === 1 ? "" : "s"}, most important first</span></div>`;
    key.forEach((c, k) => {
      const ids = idsOf(c.id);
      h += `<article class="shift ${tone(c.tag)}">
        <div class="sh-head"><span class="num">${k + 1}</span><h3>${esc(c.topic || "")}</h3><span class="chg-tag ${tone(c.tag)}">${esc(String(c.tag || "neutral").toLowerCase())}</span></div>
        ${c.why ? `<p class="sh-what">${esc(c.why)}</p>` : ""}
        ${c.history ? `<div class="sh-badges">${histBadges(c.history)}</div>` : ""}
        <details class="sh-words" ${k < 3 ? "open" : ""}><summary>Exact wording${ids.length ? `<span class="ids">${esc(ids.join(", "))}</span>` : ""}</summary>${wordingRows(c, code, flag)}</details>
      </article>`;
    });
  }

  // 4. what it means
  if ((n.implications || []).length) {
    h += `<div class="sec"><h2>What it means</h2><span class="n">interpretation, not fact</span></div><ol class="means">` +
      n.implications.map((i) => `<li><div><div class="t">${esc(i.text || "")}</div>${i.assumption ? `<div class="a">Assumes ${esc(i.assumption.replace(/^\w/, (c) => c.toLowerCase()))}</div>` : ""}</div></li>`).join("") + `</ol>`;
  }

  // 5. evidence: archive precedents (v4) and outside context (v3)
  if ((n.precedents || []).length) {
    h += `<div class="sec"><h2>Precedents from the archive</h2><span class="n">history, not prediction</span></div><ul class="ctx prec">` +
      n.precedents.map((p) => {
        const o = p.outcome || {};
        const mv = (s) => `<span class="mv ${s === "hold" ? "neut" : s && s.startsWith("+") ? "hawk" : "dove"}">${esc(s)}</span>`;
        const when = p.date ? `${esc(fmtLong(p.date))} · ${esc(TYPE_TITLE[p.type] || p.type || "")}${p.speaker ? " · " + esc(p.speaker) : ""}` : `passage ${esc(p.passage ?? "?")} not in the list`;
        const about = idsOf(p.change_id).map(topicOf).filter(Boolean)[0];
        return `<li><div class="ph">${about ? `<span class="ref">${esc(about)}</span>` : ""}
            ${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${when} ↗</a>` : `<span>${when}</span>`}</div>
          <div class="t">${esc(p.note || "")}</div>
          ${p.quote ? `<div class="q ${p.verified ? "" : "unv"}">“${esc(p.quote)}”${p.verified ? "" : '<span class="unv-tag">not found in passage</span>'}</div>` : ""}
          ${o.next ? `<div class="next">What the Committee did next: ${mv(o.next)} at the ${esc(fmtLong(o.next_date))} meeting · ${mv(o.total)} over the next ${o.over} meeting${o.over === 1 ? "" : "s"}</div>` : ""}
        </li>`;
      }).join("") + `</ul>`;
  }
  if ((n.context || []).length) {
    h += `<div class="sec"><h2>Outside context</h2><span class="n">from the web · each quote checked against its source</span></div><ul class="ctx">` +
      n.context.map((c) => `<li><div class="t">${esc(c.claim || "")}</div>
        ${c.quote ? `<div class="q ${c.verified ? "" : "unv"}">“${esc(c.quote)}”${c.verified ? "" : '<span class="unv-tag">not found in source</span>'}</div>` : ""}
        <div class="src">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.domain || "")}${c.date ? " · " + esc(fmtLong(c.date)) : ""} ↗</a>` : `<span>source ${esc(c.source ?? "?")} not in the list</span>`}
        ${c.official ? '<span class="off">official</span>' : ""}</div></li>`).join("") + `</ul>`;
  }

  // 6. unchanged, 7. routine edits, 8. limits
  if ((n.unchanged || []).length) {
    h += `<div class="sec"><h2>What did not change</h2></div><ul class="quotes">` +
      n.unchanged.map((u) => `<li>${flag(u, "“" + esc(u) + "”")}</li>`).join("") + `</ul>`;
  }
  if (routine.length) {
    const ids = routine.flatMap((c) => idsOf(c.id));
    h += `<details class="routine"><summary><b>${ids.length || routine.length} routine edit${(ids.length || routine.length) === 1 ? "" : "s"}</b> · ${esc(routine.map((c) => c.topic).join(", "))} · no policy signal</summary>
      ${routine.map((c) => `<p class="sh-what">${esc(c.why || "")}</p>${wordingRows(c, code, flag)}`).join("")}</details>`;
  }
  if (n.limits) h += `<div class="limits"><span>ⓘ</span><span>${esc(n.limits)}</span></div>`;
  return h;
}

function noteToMd(n) {
  const L = [`**${n.lean || ""}** (${n.confidence || ""} confidence)`, "", n.summary || "", ""];
  if ((n.changes || []).length) {
    L.push("## What changed");
    n.changes.forEach((c) => {
      L.push(`- **${c.topic || ""}**${c.id ? ` [${c.id}]` : ""}: ${String(c.tag || "").toLowerCase()}. ${c.why || ""}`);
      if (c.prior) L.push(`  - Before: "${c.prior}"`);
      if (c.newest) L.push(`  - After: "${c.newest}"`);
    });
    L.push("");
  }
  if ((n.implications || []).length) { L.push("## What it means (interpretation)"); n.implications.forEach((i) => L.push(`- ${i.text}${i.assumption ? ` _(assumes ${i.assumption})_` : ""}`)); L.push(""); }
  if ((n.unchanged || []).length) { L.push("## Unchanged"); n.unchanged.forEach((u) => L.push(`- "${u}"`)); L.push(""); }
  if (n.limits) L.push(`_Limits: ${n.limits}_`);
  return L.join("\n");
}

function mdLite(t) {
  const lines = esc(t || "").split("\n"); let out = "", inList = false;
  for (let l of lines) {
    l = l.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\((https?:\/\/[^\s)]+)\)/g, (m, u) => ` <a href="${u}" target="_blank" rel="noopener">source ↗</a>`);
    if (/^\s*[-*] /.test(l)) { if (!inList) { out += "<ul>"; inList = true; } out += `<li>${l.replace(/^\s*[-*] /, "")}</li>`; continue; }
    if (inList) { out += "</ul>"; inList = false; }
    if (/^#{1,4} /.test(l)) out += `<h3>${l.replace(/^#{1,4} /, "")}</h3>`;
    else if (l.trim()) out += `<p>${l}</p>`;
  }
  return out + (inList ? "</ul>" : "");
}

async function changesPanel(p) {
  if (S.priorId === null) { p.innerHTML = `<div class="empty"><h3>No earlier release</h3><p>There is no earlier document of this type to compare with.</p></div>`; return; }
  const key = pairKey();
  if (!S.diffs[key]) {
    p.innerHTML = loadingBlock("Comparing in code");
    try { S.diffs[key] = await api(`/api/diff?new=${S.newId}`); }
    catch (e) { p.innerHTML = `<div class="notice err">${esc(e.message)}</div>`; return; }
    if (S.tab !== "changes" || key !== pairKey()) return;
  }
  const dd = S.diffs[key], c = dd.counts, total = c.changed + c.added + c.removed;
  p.innerHTML = `<div class="tc-sum"><span><b>${total}</b> change${total === 1 ? "" : "s"} vs the ${esc(fmtLong(doc(S.priorId).released))} release, found by code</span>
      <span>${c.changed} edited · ${c.added} added · ${c.removed} removed · ${dd.unchanged} sentences unchanged</span>
      <span class="lg"><del>removed</del><ins>added</ins></span></div>
    <div class="doc">${dd.paragraphs.map((x) => `<p class="${x.kind}">${x.html}</p>`).join("")}</div>`;
}

function comparePanel() {
  const built = S.rungs.filter((r) => r.built);
  const rows = built.map((r) => {
    const x = S.runs[r.id];
    if (!x) return `<tr class="${r.id === S.rung ? "cur" : ""}"><td class="rname"><b>${r.id}</b>${esc(r.name)}</td>
      <td colspan="6" style="color:var(--faint)">${S.running ? "Running…" : "Not run"}</td>
      <td><button class="link-btn" data-act="run-one" data-rung="${r.id}" ${S.running || !canRun(r.id) ? "disabled" : ""}>Run</button></td></tr>`;
    const q = x.quotes, cv = x.cover;
    const qs = q ? `<span class="${q.ok === q.total ? "ok" : "bad"}">${q.ok}/${q.total}</span>` : "–";
    const cs = cv ? `<span class="${cv.cited === cv.total ? "ok" : "bad"}">${cv.cited}/${cv.total}</span>` : "–";
    const lean = x.lean ? `<span class="lean ${LEAN_CLS[x.lean.toLowerCase()] || "neut"}">${esc(x.lean)}</span>` : `<span style="color:var(--faint)">no verdict</span>`;
    return `<tr class="${r.id === S.rung ? "cur" : ""}"><td class="rname"><b>${r.id}</b>${esc(r.name)}</td><td>${lean}</td>
      <td class="num">${x.n_changes ?? "–"}</td><td class="num">${qs}</td><td class="num">${cs}</td>
      <td class="num">${x.web ? `${x.ctx ? `<span class="${x.ctx.ok === x.ctx.total ? "ok" : "bad"}">${x.ctx.ok}/${x.ctx.total}</span> · ` : ""}${x.web.sources.length} web`
        : x.rag ? `${x.hist ? `<span class="${x.hist.ok === x.hist.total ? "ok" : "bad"}">${x.hist.ok}/${x.hist.total}</span> · ` : ""}${x.rag.passages.length} hist` : "–"}</td>
      <td class="num">${kfmt(x.tokens_in + x.tokens_out)} · ${Math.round(x.seconds)}s</td>
      <td><button class="link-btn" data-act="view" data-rung="${r.id}">View</button></td></tr>`;
  }).join("");
  return `<div class="cmp-wrap"><table class="cmp"><thead><tr><th>Rung</th><th>Verdict</th><th>Changes</th><th>Quotes</th><th>Coverage</th><th>Context</th><th>Cost</th><th></th></tr></thead>
    <tbody>${rows}</tbody></table></div>
    <p class="cmp-note">Same release, one added capability per rung. Quotes = quoted phrases found word for word in the documents (checked in code). Coverage = code-found changes the brief addresses (v2 onward). Context = outside quotes found in their cited web source (v3) or archive passage (v4) · sources or passages used. Cost = tokens in + out · seconds.</p>`;
}

function askPanel(p) {
  const hist = S.chats[pairKey()] || [];
  const scope = S.rung === "v0" ? "At v0 the model has no documents, so it answers from memory."
    : S.rung === "v4" ? "Searches the whole archive (everything public up to this document) and cites the passages."
    : "Answers come only from this release and the previous one.";
  const sugg = S.rung === "v4"
    ? ["When did the Committee last describe growth as solid?", "Which members dissented in favor of a hike before?", "When was “extent and timing” language used, and what followed?"]
    : ["What changed in the inflation language?", "Was there a dissent, and why?", "What stayed exactly the same?"];
  p.innerHTML = `<p class="hint">Asking with <b>${S.rung}</b>. ${scope}</p>
    ${hist.length ? "" : `<div class="suggest">${sugg.map((s) => `<button data-q="${esc(s)}">${esc(s)}</button>`).join("")}</div>`}
    <div class="chat">${hist.map((m) => m.role === "user" ? `<div class="msg user">${esc(m.text)}</div>`
      : `<div class="msg bot">${m.pending ? '<div class="spin"></div>' : `<div class="plain">${mdLite(m.text)}</div>`}</div>`).join("")}</div>
    <form class="ask" id="ask"><input id="q" placeholder="${S.rung === "v4" ? "Ask the archive…" : "Ask about this release…"}" autocomplete="off"><button class="btn primary">Ask</button></form>`;
  $("ask").onsubmit = (e) => { e.preventDefault(); const v = $("q").value; $("q").value = ""; ask(v); };
}

async function sourcePanel(p) {
  const ids = [S.newId, S.priorId].filter((x) => x !== null);
  p.innerHTML = loadingBlock("Loading text");
  for (const id of ids) if (!S.texts[id]) S.texts[id] = (await api(`/api/doc?id=${id}`)).text;
  if (S.tab !== "source") return;
  p.innerHTML = `<div class="src">${ids.map((id, k) => `<div><h4>${k ? "Previous release" : "This release"} · ${esc(fmtLong(doc(id).released))}</h4>
    <div class="txt">${esc(S.texts[id])}</div></div>`).join("")}</div>`;
}

/* ------------------------------------------------------------------ render: rail */
function renderRail() {
  const r = S.runs[S.rung], ro = rungObj(S.rung);
  let h = `<h3>${esc(S.rung)} · ${esc((ro.name || "").replace(/^\+\s*/, ""))}</h3><p class="about">${esc(ro.about || "")}</p>`;
  if (S.running && (S.running === S.rung || S.running === "all")) {
    h += `<h3>Run trace</h3><div class="loading"><div class="line"><div class="spin"></div>Working…</div></div>`;
  } else if (!r) {
    h += `<h3>Run trace</h3><p class="muted">${S.live && canRun(S.rung) ? "Starting…" : "Not run on this release yet."}</p>`;
  } else {
    const q = r.quotes, cv = r.cover;
    h += `<h3>Run trace</h3><ul class="steps">` + r.steps.map((s) =>
      `<li><span class="dot ${s.skipped ? "skip" : ""}">${s.skipped ? "" : '<svg width="9" height="9" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 6.5l2.2 2.2L9.5 3.8"/></svg>'}</span>
        <div><div class="n ${s.skipped ? "skip-n" : ""}">${esc(s.name)}</div><div class="s">${esc(s.status)}</div></div></li>`).join("") + `</ul>`;
    const metric = (k, v, cls = "", small = "") => `<div class="metric"><div class="k">${k}</div><div class="v ${cls}">${v}${small ? `<small>${small}</small>` : ""}</div></div>`;
    const cx = r.ctx;
    h += `<div class="metrics">
      ${metric("Quotes verified", q ? `${q.ok}/${q.total}` : "–", q ? (q.ok === q.total ? "ok" : "bad") : "")}
      ${metric("Changes covered", cv ? `${cv.cited}/${cv.total}` : "–", cv ? (cv.cited === cv.total ? "ok" : "bad") : "")}
      ${r.rag ? metric("History quotes", r.hist ? `${r.hist.ok}/${r.hist.total}` : "–", r.hist ? (r.hist.ok === r.hist.total ? "ok" : "bad") : "") + metric("Passages", r.rag.passages.length, "", `of ${num(r.rag.indexed)}`) : ""}
      ${r.web ? metric("Web quotes", cx ? `${cx.ok}/${cx.total}` : "–", cx ? (cx.ok === cx.total ? "ok" : "bad") : "") + metric("Sources", r.web.sources.length, "", r.web.dropped.length ? `${r.web.dropped.length} dropped` : "") : ""}
      ${metric("Tokens", `${num(r.tokens_in)}→${num(r.tokens_out)}`, "", r.estimated ? "est." : "")}
      ${metric("Time", `${r.seconds}s`)}</div>
      <button class="btn" data-act="prompt">View prompt</button>`;
    if (r.rag) {
      const g = r.rag;
      h += `<h3 style="margin-top:28px">Retrieval · ${esc(g.method)}</h3>
        <p class="muted" style="margin:-4px 0 12px">Only passages public before ${esc(fmtLong(g.cutoff))}.</p>` +
        (g.passages.length ? `<ol class="srcs">${g.passages.map((p) => `<li>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">` : "<span>"}${esc(fmtLong(p.date))} · ${esc(TYPE_TITLE[p.type] || p.type)}${p.speaker ? " · " + esc(p.speaker) : ""}${p.url ? "</a>" : "</span>"}
          <div class="m">for ${esc(p.change)} · score ${p.score}${p.outcome && p.outcome.next ? ` · next: ${esc(p.outcome.next)}` : ""}</div></li>`).join("")}</ol>`
          : `<p class="muted">No passages above the relevance threshold.</p>`);
    }
    if (r.web) {
      const w = r.web;
      h += `<h3 style="margin-top:28px">Searches · ${esc(w.provider)}${w.mode === "asof" ? ` · as of ${esc(w.cutoff)}` : " · live"}</h3>
        <ul class="qs">${w.queries.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>
        <h3 style="margin-top:22px">Sources used</h3>` +
        (w.sources.length ? `<ol class="srcs">${w.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title || s.domain)}</a>
          <div class="m">${esc(s.domain)}${s.date ? " · " + esc(s.date) : " · date unknown"}${s.official ? ' · <span class="off">official</span>' : ""}</div></li>`).join("")}</ol>`
          : `<p class="muted">No usable sources.</p>`) +
        (w.dropped.length ? `<details class="drop"><summary>${w.dropped.length} dropped</summary><ul>${w.dropped.map((d) =>
          `<li><span>${esc(d.reason)}</span><br><a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60))}</a></li>`).join("")}</ul></details>` : "") +
        (w.errors.length ? `<p class="muted" style="margin-top:10px">${w.errors.map(esc).join("<br>")}</p>` : "");
    }
  }
  $("rail").innerHTML = h;
}

function renderAll() { renderTop(); renderMain(); renderRail(); }

/* ------------------------------------------------------------------ modals */
function openModal(html, small) {
  $("modal-body").innerHTML = html;
  document.querySelector(".modal").classList.toggle("small", !!small);
  $("overlay").hidden = false;
}
function closeModal() { $("overlay").hidden = true; }
function promptModal() {
  const r = S.runs[S.rung]; if (!r) return;
  openModal(`<h2>Prompt sent at ${esc(S.rung)}</h2><p class="lead">Exactly what the model received. Long documents are shortened here for display only.</p>
    <label>System</label><pre>${esc(r.system)}</pre><label>User</label><pre>${esc(r.user)}</pre>`);
}
function settingsModal() {
  openModal(`<h2>Model</h2><p class="lead">Parley (MIT's OpenAI-compatible gateway). Values from .env are loaded at start; changes here last until the server stops. The key never leaves your computer except to call Parley.</p>
    <form id="settings">
      <label>API key</label><input id="s-key" type="password" placeholder="${S.hasKey ? "Saved · leave empty to keep" : "Paste your Parley key"}" autocomplete="off">
      <label>Base URL</label><input id="s-url" value="${esc(S.baseUrl)}" placeholder="https://parley.api.mit.edu/v1">
      <label>Model</label><input id="s-model" value="${esc(S.model)}" placeholder="claude-sonnet-5-5">
      <label>Tavily key for web search (optional · now using ${esc(S.search)})</label><input id="s-tavily" type="password" placeholder="${S.search === "tavily" ? "Saved · leave empty to keep" : "Without it, v3 uses DuckDuckGo (best effort)"}" autocomplete="off">
      <div class="row-end"><button type="button" class="btn" data-act="close">Cancel</button><button class="btn primary">Save</button></div>
    </form>`, true);
  $("settings").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/settings", { api_key: $("s-key").value, base_url: $("s-url").value, model: $("s-model").value, tavily: $("s-tavily").value });
      Object.assign(S, { live: r.live, model: r.model, hasKey: r.has_key, search: r.search, baseUrl: $("s-url").value.trim() });
      closeModal(); renderTop(); toast(r.live ? "Connected settings saved" : "Saved. Mock mode until key, URL and model are all set.");
    } catch (err) { toast(err.message); }
  };
}

/* ------------------------------------------------------------------ events */
document.addEventListener("click", (e) => {
  const t = e.target.closest("button"); if (!t) return;
  if (t.dataset.rung && t.closest("#ladder")) return setRung(t.dataset.rung);
  if (t.dataset.tab) return setTab(t.dataset.tab);
  if (t.dataset.web) { S.webMode = t.dataset.web; return renderMain(); }
  if (t.dataset.q) return ask(t.dataset.q);
  const a = t.dataset.act;
  if (a === "run") return run(S.rung);
  if (a === "run-all") return run("all");
  if (a === "run-one") { S.rung = t.dataset.rung; renderTop(); return run(t.dataset.rung); }
  if (a === "view") { S.rung = t.dataset.rung; S.tab = "brief"; return renderAll(); }
  if (a === "download") return download();
  if (a === "prompt") return promptModal();
  if (a === "close") return closeModal();
  if (t.id === "btn-settings") return settingsModal();
  if (t.id === "modal-close") return closeModal();
});
document.addEventListener("change", (e) => { if (e.target.id === "asof") selectDoc(Number(e.target.value)); });
$("overlay").addEventListener("click", (e) => { if (e.target.id === "overlay") closeModal(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") return closeModal();
});

/* ------------------------------------------------------------------ boot */
(async function init() {
  try {
    const st = await api("/api/state");
    Object.assign(S, { docs: st.docs, rungs: st.rungs, source: st.source, live: st.live, model: st.model, hasKey: st.has_key, baseUrl: st.base_url, search: st.search,
      ranDocs: new Set(st.ran || []) });
    const built = S.rungs.filter((r) => r.built);
    S.rung = built.length ? built[built.length - 1].id : "v0";
    S.latest = st.latest; S.newId = st.latest;
    if (S.newId !== null) S.webMode = defaultWebMode(S.newId);
    if (S.newId !== null) await loadRuns();
  } catch (e) { toast("Could not reach the server: " + e.message); }
  renderAll();
  autoRun();
})();
