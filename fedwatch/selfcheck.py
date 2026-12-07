"""v5: self-check + escalation, on top of an existing rung.

    v5      = v4 (code diff + archive RAG) + self-check + escalation   (main, cumulative ladder)
    v5lite  = v2 (code diff)               + self-check + escalation   (cheaper variant, deployed)

(Called v6 / v6lite before Dec 6, 2026; the unbuilt knowledge-graph v5 was dropped and the ladder renumbered.)

Two layers, following the course:
  1. SELF-CHECK in the instructions (Lecture 17: reasoning prompt + escalation policy). The model checks its own
     tags against explicit rules before writing, and says when an analyst should review the note.
  2. ESCALATION CHECK in code (Lecture 20: verifiers and hooks; "delegate judgment to the LLM, enforce requirements
     in the harness"). After the note is written, code flags it for analyst review when signals are mixed, a quote is
     not verbatim, a change was not addressed, or the note was cut off; and it caps confidence at Medium when flagged.

pipeline.py is not modified. Importing this module registers v5 and v5lite in pipeline.RUNGS and extends
pipeline.run_rung, so server.py and eval.py import it before they import from pipeline.
"""
import threading

from . import pipeline as P
from .diff import compute_diff, coverage

SELF_CHECK = """SELF-CHECK (do this before writing the JSON; fix what fails instead of noting it)
A. Vote counts: a change in the vote tally alone (for example "12 - 0" to "10 - 2") is NEUTRAL. Direction comes only from the sentence that states what the dissenters preferred. Routine changes in who votes are NEUTRAL and not material.
B. Uncertainty wording alone (uncertainty higher, lower, or attributed to an event) is NEUTRAL unless the same sentence changes the policy outlook.
C. Every tag is judged relative to the PRIOR document: a move toward less tightening is DOVISH, toward more tightening is HAWKISH.
D. Lean: look at the MATERIAL changes only. If some are HAWKISH and some are DOVISH and neither side clearly dominates, set "lean" to "Neutral", say in the summary that the signals are mixed and name the main signal on each side.
E. Confidence: "High" only if every material change points the same way. Otherwise at most "Medium".
F. Add one more key to the JSON: "review": {"needed": true or false, "reasons": ["short reason", ...]}. Set needed to true when the signals are mixed, when a tag depends on information not in these documents (for example market pricing), or when you are unsure about a tag.

"""

_LOCK = threading.Lock()


def decide(note, quotes=None, truncated=False, missing=0):
    """Escalation rule, enforced in code. Returns (needed, reasons).
    Flags only what code can verify: the note is unreadable or cut off, a quote is not verbatim, a code-found change
    was not addressed, or the agent itself concluded the signals are mixed (lean Neutral while material changes
    exist). The model's own review comments are shown to the reader but do not trigger the flag: in the development
    run they fired on almost every note (often "market pricing is not in the documents"), which made the flag useless."""
    if not note:
        return True, ["note could not be read"]
    reasons = []
    if note.get("partial") or truncated:
        reasons.append("note was cut off")
    q = quotes or {}
    if q.get("total") and (q.get("ok") or 0) < q["total"]:
        reasons.append(f"{q['total'] - (q.get('ok') or 0)} quote(s) not found verbatim in the documents")
    if missing:
        reasons.append(f"{missing} code-found change(s) not addressed")
    material = [c for c in note.get("changes", []) if c.get("material") is not False]
    if str(note.get("lean") or "").strip().lower() == "neutral" and material:
        reasons.append("mixed signals: the analyst should make the call")
    return bool(reasons), reasons


def _escalate(note, extra, res):
    cov = extra.get("cover") or {}
    return decide(note, extra.get("quotes"), getattr(res.llm, "truncated", False), len(cov.get("missing") or []))


def run_v5(new, prior, base="v4", corpus=None, recent=None, web_mode=None, search_keys=None, **llm_kwargs):
    name = "V4_SYSTEM" if base == "v4" else "V2_SYSTEM"
    with _LOCK:   # the base rung reads its instructions from pipeline at call time; patch them for this call only
        orig = getattr(P, name)
        setattr(P, name, orig.replace("OUTPUT FORMAT", SELF_CHECK + "OUTPUT FORMAT", 1))
        try:
            r = (P.run_v4(new, prior, corpus=corpus or [], recent=recent, **llm_kwargs) if base == "v4"
                 else P.run_v2(new, prior, recent=recent, **llm_kwargs))
        finally:
            setattr(P, name, orig)
    r.version = "v5" if base == "v4" else "v5lite"
    note = (r.extra or {}).get("note")
    if not compute_diff(new.text, prior.text)["changes"]:   # nothing changed: answered by code, nothing to escalate
        needed, reasons = False, []
    else:
        needed, reasons = _escalate(note, r.extra or {}, r)
    if note is not None:
        note["escalation"] = dict(needed=needed, reasons=reasons)
        rv = note.get("review") if isinstance(note.get("review"), dict) else {}
        model_notes = [x for x in (rv.get("reasons") or []) if isinstance(x, str)][:2]
        if model_notes:
            note["limits"] = ((note.get("limits") or "") + " Model notes: " + "; ".join(model_notes) + ".").strip()
        if needed:
            if note.get("confidence") == "High":
                note["confidence"] = "Medium"          # enforced by code, not left to the model
            flag = "Analyst review recommended: " + "; ".join(reasons) + "."
            note["limits"] = (flag + " " + (note.get("limits") or "")).strip()
    r.extra = dict(r.extra or {}, escalation=dict(needed=needed, reasons=reasons))
    r.steps = list(r.steps) + [("Self-check", "done in the prompt (rules A-F)"),
                               ("Escalation check", "done in code: " + ("FLAGGED: " + "; ".join(reasons)
                                                                         if needed else "no flag"))]
    return r


_orig_run_rung = P.run_rung


def run_rung(rung, new, prior, **kw):
    if rung in ("v5", "v5lite"):
        return run_v5(new, prior, base="v4" if rung == "v5" else "v2", **kw)
    return _orig_run_rung(rung, new, prior, **kw)


P.run_rung = run_rung
if not any(x["id"] == "v5" for x in P.RUNGS):
    P.RUNGS.append(dict(id="v5", name="+ Self-check", needs_text=True))
if not any(x["id"] == "v5lite" for x in P.RUNGS):
    P.RUNGS.append(dict(id="v5lite", name="v2 + Self-check", needs_text=True))

# Rung ids before the Dec 6, 2026 renumbering, for reading old saved runs.
OLD_IDS = {"v6": "v5", "v6lite": "v5lite"}
