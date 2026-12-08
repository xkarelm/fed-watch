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
  diffs: {},
  live: false, model: "", search: "none",   // keys come from .env only
  webMode: "asof",     // v3: "live" or "asof" (only pages dated before the release); set per release by defaultWebMode()
};

const TYPE_LABEL = { statement: "Statements", minutes: "Minutes", presser: "Press conf.", speech: "Speeches" };
const TYPE_TITLE = { statement: "FOMC statement", minutes: "FOMC minutes", presser: "Press conference", speech: "Speech" };
const TYPE_NOUN = { statement: "statement", minutes: "minutes", presser: "press conference", speech: "speech" };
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
// v3 web search: "As of release" (only pages dated before the release) unless the release came out in the last 24 hours
const defaultWebMode = (id) => {
  const d = S.docs[id], rel = d && (d.released || d.date);
  const t = rel ? Date.parse(`${rel}T14:00:00-05:00`) : NaN;          // Fed releases: 2:00 p.m. ET
  return !isNaN(t) && Date.now() - t >= 0 && Date.now() - t < 864e5 ? "live" : "asof";
};

/* ------------------------------------------------------------------ actions */
async function selectDoc(id) {
  S.newId = id;
  S.webMode = defaultWebMode(id);
  await loadRuns(); renderAll();
  document.querySelector(".main").scrollTop = 0;
}
// Nothing runs on its own: a model call happens only on "Run" or "Run all rungs".
function setRung(id) { S.rung = id; renderTop(); renderMain(); renderRail(); }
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
}
function download() {
  // same brief as the PDF, built by fedwatch/report.py
  if (!S.runs[S.rung]) return;
  const a = document.createElement("a");
  a.href = `/api/report?new=${S.newId}&rung=${S.rung}&fmt=md`; a.download = ""; a.click();
}

/* ------------------------------------------------------------------ render: top + sidebar */
function renderTop() {
  $("ladder").innerHTML = S.rungs.map((r) =>
    `<button class="${r.id === S.rung ? "on" : ""}" ${r.built ? "" : "disabled title='Coming soon'"} data-rung="${r.id}">
       <b>${r.id}</b><span>${esc(r.name)}</span></button>`).join("");
  const st = $("status");
  st.className = "status" + (S.live ? "" : " mock");
  st.innerHTML = `<i></i>${S.live ? esc(S.model) : "Saved runs"}`;
}

/* ------------------------------------------------------------------ render: main */
function renderMain() {
  const m = $("main");
  if (S.newId === null) { m.innerHTML = `<div class="page"><div class="empty"><h3>No documents</h3><p>Run data/download_fed.py to build the corpus, then restart the server.</p></div></div>`; return; }
  const d = doc(S.newId);
  const busy = !!S.running;
  const tabs = [["brief", "Brief"], ["changes", "Track changes"], ["compare", "Compare rungs"]];
  // every release (statements, minutes, press conferences), newest first; each option shows its type
  const order = S.docs.map((x, i) => ({ ...x, i }))
    .sort((a, b) => (b.released + b.type).localeCompare(a.released + a.type));
  const asof = order.map((x) => `<option value="${x.i}" ${x.i === S.newId ? "selected" : ""}>${x.i === S.latest ? "Latest · " : ""}${esc(fmtLong(x.released))} · ${esc(TYPE_TITLE[x.type] || x.type)}</option>`).join("");
  const against = S.recent.length
    ? `<span title="compared line by line with the previous ${esc(TYPE_TITLE[d.type] || d.type)}">vs ${esc(fmtShort(S.recent[0].released))}</span>`
    : `<span>no earlier ${esc(TYPE_TITLE[d.type] || d.type)} in the corpus</span>`;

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
      ${against}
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
  if (S.openAll === "1") p.querySelectorAll("details").forEach((x) => (x.open = true));
  else if (S.openAll) p.querySelectorAll(`details.fold[data-k^="${S.openAll}"]`).forEach((x) => (x.open = true));
  sizeTags(p);
}
function sizeTags(root) {
  const tags = [...root.querySelectorAll(".crow-h .chg-tag")];
  if (!tags.length) return;
  const w = Math.ceil(Math.max(...tags.map((t) => t.getBoundingClientRect().width)));
  root.style.setProperty("--tagw", `${w}px`);
}
window.addEventListener("resize", () => { const p = $("panel"); if (p) sizeTags(p); });
if (document.fonts) document.fonts.ready.then(() => { const p = $("panel"); if (p) sizeTags(p); });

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
      ${ok ? `<p style="margin:14px auto 0">${S.live ? "Run makes one model call (Run all rungs: one per rung)." : "Saved runs: running a new note needs an API key."}</p>` : `<p style="margin:14px auto 0">This rung needs an earlier release of the same type.</p>`}</div>`;
  }
  let h = "";
  if (r.error) h += `<div class="notice err">${esc(r.error)}</div>`;
  if (r.note && r.note.partial) h += `<div class="notice warn">The model's output was cut off, so the last part of this brief is missing.</div>`;
  else if (r.truncated) h += `<div class="notice warn">The model hit its output limit, so this brief may be incomplete.</div>`;
  if (r.note) h += noteHtml(r.note, (r.quotes && r.quotes.bad) || [], r);
  else {
    if (S.rung === "v0") h += `<div class="notice info">Baseline: the model was given only the date and type, never the document.</div>`;
    else h += `<div class="notice warn">The model's answer could not be read as a structured brief. Shown as written.</div>`;
    h += `<div class="chips">${checkChips(r)}</div><div class="plain">${mdLite(r.text)}</div>`;
    h += `<div class="folds">${fold("How this was made", null, "", madeHtml(r, null), "made")}</div>`;
  }
  h += `<div class="foot-actions"><a class="btn primary" href="/api/report?new=${S.newId}&rung=${S.rung}" download>Download PDF brief</a>
    <button class="btn" data-act="download">Markdown</button></div>`;
  return h;
}

/* ---- the brief: header (call, flag, summary, checks), what changed, then collapsed sections */
const ROUTINE = /\b(date|dates|attend|attendance|attendees|footnote|routine|format|formatting|boilerplate|typo|effective)\b/i;
const isMaterial = (c) => c.material === false ? false : c.material === true ? true : !ROUTINE.test(c.topic || "");
const idsOf = (s) => String(s || "").match(/C\d+/g) || [];
const PRICE_IN = 2.0, PRICE_OUT = 10.0;   // $ per million tokens, same assumption as eval.py and the PDF
const costOf = (r) => ((r.tokens_in || 0) * PRICE_IN + (r.tokens_out || 0) * PRICE_OUT) / 1e6;
const rungTag = (t) => `<span class="rt">${esc(t)}</span>`;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const firstSentence = (s) => { const m = String(s || "").trim().match(/^(.+?[.!?])(\s|$)/); return m ? m[1] : String(s || "").trim(); };

// code-side checks of a run, as small chips (header, side panel and Compare rungs share them)
function checkChips(r, long = true) {
  const chip = (k, v, ok) => `<span class="ck ${ok === undefined ? "" : ok ? "ok" : "bad"}">${long ? `<i>${k}</i>` : ""}${v}</span>`;
  const out = [];
  const q = r.quotes, cv = r.cover, hs = r.hist, cx = r.ctx;
  if (q && q.total) out.push(chip("quotes", `${q.ok}/${q.total}`, q.ok === q.total));
  if (cv && cv.total) out.push(chip("coverage", `${cv.cited}/${cv.total}`, cv.cited === cv.total));
  if (hs && hs.total) out.push(chip("precedent quotes", `${hs.ok}/${hs.total}`, hs.ok === hs.total));
  if (cx && cx.total) out.push(chip("web quotes", `${cx.ok}/${cx.total}`, cx.ok === cx.total));
  if (long) out.push(chip("cost", `$${costOf(r).toFixed(3)}`), chip("time", `${Math.round(r.seconds || 0)}s`));
  return out.join("");
}
// self-check escalation (v5, v5-lite): computed in code after the model answers
function flagOf(r) {
  const e = (r.note && r.note.escalation) || r.escalation;
  if (!e) return null;
  const reasons = e.reasons || [];
  return { needed: !!e.needed, mixed: reasons.some((x) => /mixed/.test(x)), why: reasons.join("; ") };
}
function flagChip(f) {
  if (!f) return "";
  return f.needed ? `<span class="flag" title="${esc(f.why)}">⚑ ${f.mixed ? "mixed" : "flagged"} – analyst to confirm</span>`
    : `<span class="flag off">no flag</span>`;
}

// word-level diff, longest common subsequence: [[kind, word]] with kind equal / del / ins, or null if rewritten
function wordOps(a, b) {
  const x = a.split(/\s+/).filter(Boolean), y = b.split(/\s+/).filter(Boolean);
  const L = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--)
    L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  if ((2 * L[0][0]) / (x.length + y.length || 1) < 0.4) return null;
  const ops = []; let i = 0, j = 0;
  while (i < x.length && j < y.length) {
    if (x[i] === y[j]) { ops.push(["equal", x[i]]); i++; j++; }
    else if (L[i + 1][j] >= L[i][j + 1]) ops.push(["del", x[i++]]);
    else ops.push(["ins", y[j++]]);
  }
  while (i < x.length) ops.push(["del", x[i++]]);
  while (j < y.length) ops.push(["ins", y[j++]]);
  return ops;
}
function inlineDiff(a, b) {
  if (!a || !b) return [esc(a || ""), esc(b || "")];
  const ops = wordOps(a, b);
  if (!ops) return [esc(a), esc(b)];                       // rewritten: no highlights
  const A = ops.filter(([k]) => k !== "ins").map(([k, w]) => k === "del" ? `<del>${esc(w)}</del>` : esc(w));
  const B = ops.filter(([k]) => k !== "del").map(([k, w]) => k === "ins" ? `<ins>${esc(w)}</ins>` : esc(w));
  return [A.join(" ").replace(/<\/del> <del>/g, " "), B.join(" ").replace(/<\/ins> <ins>/g, " ")];
}
const canon = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9% ]+/g, " ").replace(/\s+/g, " ").trim();
const clipW = (ws, n) => ws.length > n ? ws.slice(0, n).join(" ") + " …" : ws.join(" ");

// the changed words of each edit, both sides, at most 8 words a side: "solid → strong", "most → almost all participants"
const MAXW = 8;
function hunks(x, y) {          // longest common subsequence on words, grouped into edits {d, i, after}; ratio = similarity
  const L = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--)
    L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const hs = []; let cur = null, i = 0, j = 0;
  const close = (after) => { if (cur) { cur.after = after; hs.push(cur); cur = null; } };
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { close(x[i]); i++; j++; continue; }
    cur = cur || { d: [], i: [], after: null };
    if (j >= y.length || (i < x.length && L[i + 1][j] >= L[i][j + 1])) cur.d.push(x[i++]); else cur.i.push(y[j++]);
  }
  close(null);
  return { hs, ratio: (2 * L[0][0]) / (x.length + y.length || 1) };
}
function editSpans(a0, b0) {   // [[removed words, added words, context word after]], plus edits not shown
  const a = a0.split(/\s+/).filter((w) => w && w !== "…"), b = b0.split(/\s+/).filter((w) => w && w !== "…");
  if (!a.length || !b.length) return { segs: a.length || b.length ? [[a, b, null]] : [], more: 0 };
  let p = 0; while (p < a.length && p < b.length && a[p] === b[p]) p++;
  let q = 0; while (q < a.length - p && q < b.length - p && a[a.length - 1 - q] === b[b.length - 1 - q]) q++;
  const D = a.slice(p, a.length - q), I = b.slice(p, b.length - q);
  if (D.length <= MAXW && I.length <= MAXW) return { segs: [[D, I, null]], more: 0 };   // one small span
  const { hs, ratio } = hunks(a, b);
  if (ratio >= 0.4) return { segs: hs.map((h) => [h.d, h.i, null]), more: 0 };          // a few word edits
  return { segs: [[hs[0].d, hs[0].i, hs[0].after]], more: hs.length - 1 };              // reworded: the first edit
}
function changedWords(pairs) {
  const segs = []; let more = 0;
  for (const [a, b] of pairs) { const r = editSpans(a, b); segs.push(...r.segs); more += r.more; }
  if (!segs.length) return `<span class="nil">no quote found</span>`;
  const show = segs.slice(0, 2).map(([D, I, ctx]) => {
    const d = `<del>${esc(clipW(D, MAXW))}</del>`, n = `<ins>${esc(clipW(I, MAXW))}</ins>`;
    const c = ctx ? ` ${esc(ctx)}` : "";
    if (D.length && I.length) return `${d} → ${n}${c}`;
    return I.length ? `<span class="nil">added</span> ${n}` : `<span class="nil">removed</span> ${d}`;
  });
  more += segs.length - show.length;
  return show.join(`<span class="sep"> · </span>`) + (more > 0 ? `<span class="nil"> +${more} more</span>` : "");
}

// the row's changed words as fedwatch/report.py chose them (same as the PDF): [removed, added, context] items,
// [null, "N"] for edits not shown, ["=", text] for a plain line such as "Cook, Hammack: voted for → dissented"
function segsHtml(segs) {
  let more = 0;
  if (segs.length && segs[segs.length - 1][0] === null) { more = +segs[segs.length - 1][1]; segs = segs.slice(0, -1); }
  const show = segs.slice(0, 2).map(([d, i, ctx]) => {
    if (d === "=") return esc(i);
    if (d && i) return `<del>${esc(d)}</del> → <ins>${esc(i)}</ins>${ctx ? " " + esc(ctx) : ""}`;
    return i ? `<span class="nil">added</span> <ins>${esc(i)}</ins>` : `<span class="nil">removed</span> <del>${esc(d)}</del>`;
  });
  more += segs.length - show.length;
  return show.join(`<span class="sep"> · </span>`) + (more > 0 ? `<span class="nil"> +${more} more</span>` : "") || `<span class="nil">no quote found</span>`;
}

function histBadges(h) {
  if (!h) return "";
  const out = new Set();
  for (const p of String(h).split(/;\s*/)) {
    let m;
    if (/^new wording, not in/.test(p)) continue;                 // the wording history below shows it
    else if ((m = p.match(/returns from the (\d{4}-\d{2}-\d{2})/))) out.add(`<span class="hb ret">Wording last used ${esc(fmtLong(m[1]))}</span>`);
    else if ((m = p.match(/in place for (\d+\+?) releases/))) out.add(`<span class="hb end">Replaces wording used in ${esc(m[1])} releases</span>`);
    else if (p.trim()) out.add(`<span class="hb">${esc(p)}</span>`);
  }
  return [...out].join("");
}

// [before, after, from the model?, code chunk] for a change: the code diff's changed sentences when the change has ids
function pairsOf(c, code) {
  const fromCode = idsOf(c.id).map((i) => code && code[i]).filter(Boolean);
  return fromCode.length ? fromCode.map((x) => [x.view ? x.view.old : x.old, x.view ? x.view.new : x.new, false, x])
    : [[c.prior, c.newest, true, null]];
}

function wordingRows(c, code, flag) {
  let rows = pairsOf(c, code);
  const more = rows.length - 3; rows = rows.slice(0, 3);
  const block = rows.map(([o, n, model, x]) => {
    if (!o && !n) return `<div class="wd"><p class="nil">No quote found</p></div>`;
    let [bh, ah] = inlineDiff(o || "", n || "");
    if (model) { bh = o ? flag(o, bh) : bh; ah = n ? flag(n, ah) : ah; }
    const hidden = x && x.view && x.view.more ? `<div class="more">+${plural(x.view.more, "more changed sentence")} in this passage</div>` : "";
    let full = "";
    if (x && x.view && x.view.trimmed) {
      const [fb, fa] = inlineDiff(x.old || "", x.new || "");
      full = `<details class="full"><summary>Show full passage</summary>
        <div class="wl">Before</div><p>${x.old ? fb : '<span class="nil">(new text)</span>'}</p>
        <div class="wl after">After</div><p>${x.new ? fa : '<span class="nil">(removed)</span>'}</p></details>`;
    }
    return `<div class="wd">
      <div class="wl">Before</div><p>${o ? bh : '<span class="nil">Not in the previous release (new text)</span>'}</p>
      <div class="wl after">After</div><p>${n ? ah : '<span class="nil">Removed in this release</span>'}</p>${hidden}${full}</div>`;
  }).join("");
  return block + (more > 0 ? `<div class="more">+${more} more edits in this group · see Track changes</div>` : "");
}

// each changed sentence over the last releases, oldest first (server: fedwatch/report.py, code only)
function historyHtml(h) {
  if (!h || !h.versions || h.versions.length < 2) return "";
  let prev = null;
  const rows = h.versions.map(([d, s]) => {
    let t;
    if (!s) t = '<span class="nil">no similar sentence</span>';
    else if (prev) t = inlineDiff(prev, s)[1];
    else t = esc(s);
    prev = s || prev;
    return `<div class="hv-d">${esc(fmtShort(d))}${d === doc(S.newId).date ? " <span>this release</span>" : ""}</div><p>${t}</p>`;
  }).join("");
  return `<div class="sub-h">Wording history</div><div class="hv">${rows}</div>`;
}

// What the Committee did next: recomputed by the server from the statements, meetings held before this release only
function nextHtml(p, o, mv) {
  const t = p.outcome_true;
  if (t === undefined) return o.next ? `<div class="next">What the Committee did next: ${mv(o.next)} at the ${esc(fmtLong(o.next_date))} meeting · ${mv(o.total)} over the next ${o.over} meeting${o.over === 1 ? "" : "s"}</div>` : "";
  let body;
  if (t === null) body = '<span class="nil">not available</span>';
  else if (!t.steps) body = '<span class="nil">not yet known at the time of this release</span>';
  else body = t.steps.map((x) => `${esc(fmtLong(x.date))} ${mv(x.move)}`).join(" · ") + (t.over > 1 ? ` <span class="nil">(net ${esc(t.total)} over ${t.over} meetings)</span>` : "");
  const saved = p.outcome_saved_text ? `<div class="saved">Recomputed from the statements; the saved run said: ${esc(p.outcome_saved_text)}</div>` : "";
  return `<div class="next">What the Committee did next: ${body}</div>${saved}`;
}

function fold(title, count, tag, body, cls = "") {
  return `<details class="fold ${cls}" data-k="${esc(title.toLowerCase().replace(/[^a-z]+/g, "-"))}"><summary><div class="fold-h"><i class="chev"></i><span class="ft">${title}</span>${count !== null ? `<span class="fc">${count}</span>` : ""}${tag ? rungTag(tag) : ""}</div></summary><div class="fb">${body}</div></details>`;
}

// run trace, extra counts, prompt, archive passages and web searches: the detail behind the header's check chips
function madeHtml(r, n) {
  let h = "";
  if (n && n.limits) h += `<p class="lim">${esc(n.limits)}</p>`;
  const miss = (r.cover && r.cover.missing) || [];
  if (miss.length) h += `<p class="lim warnt">Not addressed in the brief: ${miss.map(esc).join(", ")}. See Track changes.</p>`;
  h += `<div class="made-grid"><div><div class="sub-h">Run trace</div><ul class="steps">` + (r.steps || []).map((s) =>
    `<li><span class="dot ${s.skipped ? "skip" : ""}">${s.skipped ? "" : '<svg width="9" height="9" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 6.5l2.2 2.2L9.5 3.8"/></svg>'}</span>
      <div><div class="n ${s.skipped ? "skip-n" : ""}">${esc(s.name)}</div><div class="s">${esc(s.status)}</div></div></li>`).join("") + `</ul></div>`;
  const kv = (k, v) => `<div class="kv"><span>${k}</span><b>${v}</b></div>`;
  h += `<div><div class="sub-h">Numbers</div>` + kv("Model", esc(r.mode === "mock" ? "mock" : S.model || "model")) +
    kv("Tokens in → out", `${num(r.tokens_in)} → ${num(r.tokens_out)}${r.estimated ? " (est.)" : ""}`) +
    kv("Cost", `$${costOf(r).toFixed(3)}`) + kv("Time", `${r.seconds}s`) +
    (r.rag ? kv("Archive passages", `${r.rag.passages.length} of ${num(r.rag.indexed)}`) : "") +
    (r.web ? kv("Web sources", `${r.web.sources.length}${r.web.dropped.length ? ` · ${r.web.dropped.length} dropped` : ""}`) : "") +
    `<button class="btn" data-act="prompt">View prompt</button></div></div>`;
  if (r.rag) {
    const g = r.rag;
    h += `<div class="sub-h">Archive retrieval · ${esc(g.method)} · only passages public before ${esc(fmtLong(g.cutoff))}</div>` +
      (g.passages.length ? `<ol class="srcs">${g.passages.map((p) => `<li>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">` : "<span>"}${esc(fmtLong(p.date))} · ${esc(TYPE_TITLE[p.type] || p.type)}${p.speaker ? " · " + esc(p.speaker) : ""}${p.url ? "</a>" : "</span>"}
        <div class="m">score ${p.score}${p.outcome && p.outcome.next ? ` · outcome sent to the model: ${esc(p.outcome.next)}` : ""}</div></li>`).join("")}</ol>`
        : `<p class="nil">No passages above the relevance threshold.</p>`);
  }
  if (r.web) {
    const w = r.web;
    h += `<div class="sub-h">Web searches · ${esc(w.provider)}${w.mode === "asof" ? ` · as of ${esc(w.cutoff)}` : " · live"}</div>
      <ul class="qs">${w.queries.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` +
      (w.sources.length ? `<ol class="srcs">${w.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title || s.domain)}</a>
        <div class="m">${esc(s.domain)}${s.date ? " · " + esc(s.date) : " · date unknown"}${s.official ? ' · <span class="off">official</span>' : ""}</div></li>`).join("")}</ol>`
        : `<p class="nil">No usable sources.</p>`) +
      (w.dropped.length ? `<details class="drop"><summary>${w.dropped.length} dropped</summary><ul>${w.dropped.map((d) =>
        `<li><span>${esc(d.reason)}</span><br><a href="${esc(d.url)}" target="_blank" rel="noopener">${esc(d.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60))}</a></li>`).join("")}</ul></details>` : "") +
      (w.errors.length ? `<p class="nil">${w.errors.map(esc).join("<br>")}</p>` : "");
  }
  return h;
}

function noteHtml(n, bad, run) {
  const badSet = new Set(bad.map(canon));
  const flag = (raw, html) => raw && badSet.has(canon(raw)) ? `<span class="unv">${html}</span><span class="unv-tag">not found verbatim</span>` : html;
  const code = (run && run.code_changes) || null;
  const extra = run.brief || {};
  const lean = n.lean || "Neutral";
  const ch = n.changes || [];
  const key = ch.filter(isMaterial), routine = ch.filter((c) => !isMaterial(c));
  const topicOf = (id) => (ch.find((c) => idsOf(c.id).includes(id)) || {}).topic;
  const tone = (t) => TAG_CLS[String(t || "NEUTRAL").toUpperCase()] || "neut";
  const fl = flagOf(run);

  // 1. header: call · confidence · flag, one sentence, check chips
  let h = `<section class="bl"><div class="verdict"><span class="lean ${LEAN_CLS[lean.toLowerCase()] || "neut"}">${esc(lean)}</span>
      ${n.confidence ? `<span class="conf">${esc(n.confidence)} confidence</span>` : ""}
      ${fl ? flagChip(fl) + rungTag("self-check") : ""}</div>
    <p class="headline">${esc(firstSentence(n.summary))}</p>
    ${S.rung === "v0" && n.limits ? `<p class="caveat">${esc(n.limits)}</p>` : ""}
    <div class="chips">${checkChips(run)}</div></section>`;

  // 2. what changed: one row per policy change, the changed words only; details on click.
  // Minutes and press conferences (extra.vs from fedwatch/report.py): first what is new since this meeting's statement,
  // then what the statement already said (collapsed), then the comparison with the previous release of the same type.
  if (key.length || routine.length) {
    const prev = S.recent[0];
    const since = prev ? ` since the ${fmtShort(prev.released)} ${TYPE_NOUN[prev.type] || prev.type}` : "";
    const hist = extra.history || [];
    const vs = extra.vs;
    const sig = (k) => extra.signals && extra.signals[k] ? `<span class="sig">${esc(extra.signals[k])}</span>` : "";
    const crow = (c, k) => {
      const pairs = pairsOf(c, code);
      const hh = hist.find((x) => x.topic === c.topic);
      return `<details class="crow"><summary><div class="crow-h">
          <span class="chg-tag ${tone(c.tag)}">${esc(String(c.tag || "neutral").toLowerCase())}</span>
          <span class="ct">${esc(c.topic || "")}</span>
          <span class="cw">${extra.words && extra.words[k] ? segsHtml(extra.words[k]) : changedWords(pairs.map(([o, nw]) => [o || "", nw || ""]))}${sig(k)}</span><i class="chev"></i></div></summary>
        <div class="cbody">
          ${c.why ? `<p class="sh-what">${esc(c.why)}</p>` : ""}
          ${histBadges(c.history) ? `<div class="sh-badges">${histBadges(c.history)}</div>` : ""}
          ${wordingRows(c, code, flag)}
          ${historyHtml(hh)}
        </div></details>`;
    };
    if (vs) {
      const fresh = key.map((c, k) => [c, k]).filter(([, k]) => vs.new.includes(k + 1));
      h += `<div class="sec"><h2>${esc(vs.new_title)}</h2><span class="n">${plural(fresh.length, "policy change")}</span></div>
        <div class="rows">${fresh.length ? fresh.map(([c, k]) => crow(c, k)).join("") : '<p class="nil">No policy change beyond the statement.</p>'}</div>`;
      if (vs.known.length) {
        h += `<div class="folds">` + fold(vs.known_title, vs.known.length, "", `<p class="nil">Matched by code to a sentence of the statement.</p>` +
          vs.known.map((x) => { const c = key[x.n - 1] || {};
            return `<div class="said"><div class="said-h"><span class="chg-tag ${tone(c.tag)}">${esc(String(c.tag || "neutral").toLowerCase())}</span> ${esc(c.topic || "")}</div>
              <div class="said-q"><div class="q">“${esc(x.sentence)}”</div></div></div>`; }).join(""), "known") + `</div>`;
      }
    }
    h += `<div class="sec"><h2>${vs ? esc(vs.diff_title) : "What changed" + esc(since)}</h2>${code ? rungTag("v2") : ""}<span class="n">${plural(key.length, "policy change")}</span></div><div class="rows">`;
    key.forEach((c, k) => { h += crow(c, k); });
    h += `</div>`;
    if (routine.length) {
      const k = routine.flatMap((c) => idsOf(c.id)).length || routine.length;
      h += `<p class="routine-n" title="${esc(routine.map((c) => c.topic).join(", "))}">+ ${plural(k, "routine edit")} (${esc(routine.map((c) => c.topic).join(", "))}) · no policy signal</p>`;
    }
  }

  // 3. collapsed sections, each with a count and the rung that adds it
  h += `<div class="folds">`;
  if ((n.implications || []).length) {
    h += fold("What it means", n.implications.length, "", `<p class="nil">Interpretation, not fact.</p><ol class="means">` +
      n.implications.map((i) => `<li><div><div class="t">${esc(i.text || "")}</div>${i.assumption ? `<div class="a">Assumes ${esc(i.assumption.replace(/^\w/, (c) => c.toLowerCase()))}</div>` : ""}</div></li>`).join("") + `</ol>`);
  }
  if ((n.precedents || []).length) {
    h += fold("Precedents", n.precedents.length, "v4", `<p class="nil">Similar wording in the archive and what followed · history, not prediction.</p><ul class="ctx prec">` +
      n.precedents.map((p) => {
        const o = p.outcome || {};
        const mv = (s) => `<span class="mv ${s === "hold" ? "neut" : s && s.startsWith("+") ? "hawk" : "dove"}">${esc(s)}</span>`;
        const when = p.date ? `${esc(fmtLong(p.date))} · ${esc(TYPE_TITLE[p.type] || p.type || "")}${p.speaker ? " · " + esc(p.speaker) : ""}` : `passage ${esc(p.passage ?? "?")} not in the list`;
        const about = idsOf(p.change_id).map(topicOf).filter(Boolean)[0];
        return `<li><div class="ph">${about ? `<span class="ref">${esc(about)}</span>` : ""}
            ${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${when} ↗</a>` : `<span>${when}</span>`}</div>
          <div class="t">${esc(p.note || "")}</div>
          ${p.quote ? `<div class="q ${p.verified ? "" : "unv"}">“${esc(p.quote)}”${p.verified ? "" : '<span class="unv-tag">not found in passage</span>'}</div>` : ""}
          ${nextHtml(p, o, mv)}</li>`;
      }).join("") + `</ul>`);
  }
  if ((n.context || []).length) {
    h += fold("Outside context", n.context.length, "v3", `<p class="nil">From the web · each quote checked against its source.</p><ul class="ctx">` +
      n.context.map((c) => `<li><div class="t">${esc(c.claim || "")}</div>
        ${c.quote ? `<div class="q ${c.verified ? "" : "unv"}">“${esc(c.quote)}”${c.verified ? "" : '<span class="unv-tag">not found in source</span>'}</div>` : ""}
        <div class="src">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.domain || "")}${c.date ? " · " + esc(fmtLong(c.date)) : ""} ↗</a>` : `<span>source ${esc(c.source ?? "?")} not in the list</span>`}
        ${c.official ? '<span class="off">official</span>' : ""}</div></li>`).join("") + `</ul>`);
  }
  const an = extra.anchor;
  const rr = (run && run.rung) || S.rung, sent = rr && rr !== "v0";      // v1 and up: the recent Fed context is sent to the model
  const cited = sent ? (n.recent || []) : [];
  if ((extra.said || []).length || (an && an.items.length) || cited.length) {
    const hits = (extra.said || []).reduce((a, it) => a + it.hits.filter((x) => !x.same_as).length, 0) + (an ? an.items.length : 0);
    const anchorHtml = an ? `<div class="anchor"><div class="anchor-t">${an.url ? `<a href="${esc(an.url)}" target="_blank" rel="noopener">${esc(an.title)} ↗</a>` : esc(an.title)}</div>
        <p class="nil">Found by code; not used for the call.${an.note ? " " + esc(an.note) : ""}</p>` +
      an.items.map((it) => `<div class="anchor-row"><div class="said-h"><span class="chg-tag ${tone(it.tag)}">${esc(it.tag.toLowerCase())}</span> ${esc(it.topic)}</div>
        ${it.sentence ? `<div class="said-q"><div class="q ${it.checked ? "" : "unv"}">“${esc(it.sentence)}”</div><div class="src"><span class="nil">matched on ${esc(it.shared.join(", "))}</span></div></div>`
          : `<div class="said-q"><span class="newinfo">Not in the statement: new information</span></div>`}</div>`).join("") + `</div>` : "";
    const citedHtml = cited.length ? `<div class="anchor-t">Cited by the model</div><ul class="ctx">` + cited.map((c) => {
        const src = c.type ? `${esc(TYPE_TITLE[c.type] || c.type)} · ${esc(fmtShort(c.date))}` : `passage ${esc(c.passage ?? "?")}`;
        return `<li><div class="t">${esc(c.note || "")}</div>${c.quote ? `<div class="q ${c.verified ? "" : "unv"}">“${esc(c.quote)}”${c.verified ? "" : '<span class="unv-tag">not found in passage</span>'}</div>` : ""}
          <div class="src">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener">${src} ↗</a>` : src}</div></li>`;
      }).join("") + `</ul>` : "";
    const lead = sent ? `Sent to the model (${rr === "v1" ? "whole documents" : "top 2 passages per change"}) · matches below found by code · searched`
      : "Retrieved by code, not used for the call · searched";
    h += fold(sent ? "Recent Fed context · sent to the model" : "Other releases said", hits + cited.length, "", citedHtml + anchorHtml + ((extra.said || []).length ? (an || cited.length ? `<div class="anchor-t others">Other releases</div>` : "") +
      `<p class="nil">${lead} ${esc((extra.said_docs || []).join("; "))}.${extra.said_note ? " " + esc(extra.said_note) : ""}</p>` : "") +
      (extra.said || []).map((it) => `<div class="said"><div class="said-h"><span class="chg-tag ${tone(it.tag)}">${esc(it.tag.toLowerCase())}</span> ${esc(it.topic)}</div>` +
        it.hits.map((x) => {
          const src = `${esc(x.type)} · ${esc(fmtShort(x.date))}`;
          const link = x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">${src} ↗</a>` : src;
          if (x.same_as) return `<div class="said-q"><span class="nil">${link} · same passage as above</span></div>`;
          return `<div class="said-q"><div class="q ${x.checked ? "" : "unv"}">“${esc(x.quote)}”${x.checked ? "" : '<span class="unv-tag">not found in the document</span>'}</div>
            <div class="src">${link}<span class="nil">matched on ${esc(x.shared.join(", "))}</span></div></div>`;
        }).join("") + (it.hits.length ? "" : `<div class="said-q"><span class="nil">${esc(extra.no_match || "No close match.")}</span></div>`) + `</div>`).join(""));
  }
  if ((n.unchanged || []).length) {
    h += fold("Unchanged", n.unchanged.length, "", `<ul class="quotes">` + n.unchanged.map((u) => `<li>${flag(u, "“" + esc(u) + "”")}</li>`).join("") + `</ul>`);
  }
  h += fold("How this was made", null, "", madeHtml(run, n), "made");
  return h + `</div>`;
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

// Plain summary of the calls on this release, e.g. "v1–v5 call Dovish; v5-lite calls it Neutral (mixed) and flags it for the analyst."
function callSummary(built) {
  const ids = built.map((r) => r.id), groups = [];
  built.forEach((r) => {
    const x = S.runs[r.id];
    if (!x || !x.lean) return;
    const fl = flagOf(x), key = `${x.lean}|${fl && fl.needed ? 1 : 0}`;
    let g = groups.find((y) => y.key === key);
    if (!g) groups.push((g = { key, lean: x.lean, flagged: !!(fl && fl.needed), ids: [] }));
    g.ids.push(r.id);
  });
  const nm = (id) => (id === "v5lite" ? "v5-lite" : id);
  const span = (list) => {                        // consecutive rungs as a range: v1–v5
    const out = []; let i = 0;
    while (i < list.length) {
      let j = i;
      while (j + 1 < list.length && ids.indexOf(list[j + 1]) === ids.indexOf(list[j]) + 1 && list[j + 1] !== "v5lite") j++;
      out.push(j - i >= 2 ? `${nm(list[i])}–${nm(list[j])}` : list.slice(i, j + 1).map(nm).join(", "));
      i = j + 1;
    }
    return out.join(", ");
  };
  return groups.map((g) => {
    const one = g.ids.length === 1, call = g.lean === "Neutral" ? "Neutral (mixed)" : g.lean;
    return `${span(g.ids)} call${one ? "s" : ""} ${one ? "it " : ""}${call}${g.flagged ? ` and flag${one ? "s" : ""} it for the analyst` : ""}`;
  }).join("; ") + (groups.length ? "." : "");
}
function comparePanel() {
  const built = S.rungs.filter((r) => r.built);
  const rows = built.map((r) => {
    const x = S.runs[r.id];
    const name = `<td class="rname"><b>${r.id}</b><span>${esc(r.name.replace(/^\+\s*/, ""))}</span>${r.sees ? `<div class="sees">${esc(r.sees.replace(/^Sees: /, ""))}</div>` : ""}</td>`;
    if (!x) return `<tr class="${r.id === S.rung ? "cur" : ""}">${name}
      <td colspan="4" class="nil">${S.running ? "Running…" : "Not run"}</td>
      <td><button class="link-btn" data-act="run-one" data-rung="${r.id}" ${S.running || !canRun(r.id) ? "disabled" : ""}>Run</button></td></tr>`;
    const lean = x.lean ? `<span class="lean ${LEAN_CLS[x.lean.toLowerCase()] || "neut"}">${esc(x.lean)}</span>`
      : `<span class="nil">no call</span>`;
    const fl = flagOf(x);
    return `<tr class="${r.id === S.rung ? "cur" : ""}">${name}<td>${lean}</td>
      <td>${fl ? flagChip(fl).replace(" – analyst to confirm", "") : '<span class="nil">–</span>'}</td>
      <td><div class="chips tight">${checkChips(x, false) || '<span class="nil">–</span>'}</div></td>
      <td class="num">$${costOf(x).toFixed(3)} · ${Math.round(x.seconds || 0)}s</td>
      <td><button class="link-btn" data-act="view" data-rung="${r.id}">View</button></td></tr>`;
  }).join("");
  return `<table class="cmp"><colgroup><col style="width:24%"><col style="width:23%"><col style="width:12%"><col><col style="width:15%"><col style="width:6%"></colgroup>
    <thead><tr><th>Rung</th><th>Call</th><th>Flag</th><th>Checks <span class="th-sub">quotes · coverage · sources</span></th><th>Cost · time</th><th></th></tr></thead>
    <tbody>${rows}</tbody></table>
    <p class="cmp-note">Same release, one added capability per rung.${callSummary(built) ? " " + esc(callSummary(built)) : ""}
    Flag = the self-check's escalation for the analyst (v5, v5-lite). Checks, in code: quotes found word for word · changes covered · precedent or web quotes found in their source. Cost at $${PRICE_IN} / $${PRICE_OUT} per million tokens in / out.</p>`;
}

/* ------------------------------------------------------------------ render: rail */
function renderRail() {
  const r = S.runs[S.rung], ro = rungObj(S.rung);
  let h = `<h3>${esc(S.rung)} · ${esc((ro.name || "").replace(/^\+\s*/, ""))}</h3><p class="about">${esc(ro.about || "")}</p>${ro.sees ? `<p class="sees">${esc(ro.sees)}</p>` : ""}`;
  if (S.running && (S.running === S.rung || S.running === "all")) h += `<div class="loading"><div class="line"><div class="spin"></div>Working…</div></div>`;
  else if (!r) h += `<p class="muted">Not run on this release yet.</p>`;
  else {
    const fl = flagOf(r);
    h += `<h3>Checks</h3><div class="chips col">${checkChips(r)}${fl ? flagChip(fl) : ""}</div>
      <p class="muted" style="margin-top:14px">Run trace, prompt and sources: “How this was made” at the end of the brief.</p>`;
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
/* ------------------------------------------------------------------ events */
document.addEventListener("click", (e) => {
  const t = e.target.closest("button"); if (!t) return;
  if (t.dataset.rung && t.closest("#ladder")) return setRung(t.dataset.rung);
  if (t.dataset.tab) return setTab(t.dataset.tab);
  if (t.dataset.web) { S.webMode = t.dataset.web; return renderMain(); }
  const a = t.dataset.act;
  if (a === "run") return run(S.rung);
  if (a === "run-all") return run("all");
  if (a === "run-one") { S.rung = t.dataset.rung; renderTop(); return run(t.dataset.rung); }
  if (a === "view") { S.rung = t.dataset.rung; S.tab = "brief"; return renderAll(); }
  if (a === "download") return download();
  if (a === "prompt") return promptModal();
  if (a === "close") return closeModal();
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
    Object.assign(S, { docs: st.docs, rungs: st.rungs, source: st.source, live: st.live, model: st.model, search: st.search,
      ranDocs: new Set(st.ran || []) });
    const built = S.rungs.filter((r) => r.built);
    S.rung = built.length ? built[built.length - 1].id : "v0";
    S.latest = st.latest; S.newId = st.latest;
    // deep link for review and screenshots: #new=<doc id>&rung=<rung id>&tab=brief|changes|compare[&open=1|<section>]
    const h = new URLSearchParams(location.hash.slice(1));
    if (h.has("new") && S.docs[+h.get("new")]) S.newId = +h.get("new");
    if (h.has("rung") && S.rungs.some((r) => r.id === h.get("rung"))) S.rung = h.get("rung");
    if (["brief", "changes", "compare"].includes(h.get("tab"))) S.tab = h.get("tab");
    S.openAll = (h.get("open") || "").replace(/[^a-z0-9-]/g, "");   // &open=1: every section; &open=other: that section
    if (S.newId !== null) S.webMode = defaultWebMode(S.newId);
    if (S.newId !== null) await loadRuns();
  } catch (e) { toast("Could not reach the server: " + e.message); }
  renderAll();
})();
