"""Capability ladder. v0 = model alone (kept below). v1 = detailed prompt + newest and prior texts pasted in."""
from dataclasses import dataclass, field

from diff import compute_diff, coverage, format_for_prompt, verify_quotes
from llm import LLMResult, call_llm

V0_SYSTEM = (
    "You are a macro strategist's assistant. When given a central-bank document, "
    "write a short note with two headings: WHAT CHANGED and WHAT IT MEANS "
    "(for rates and risk)."
)


@dataclass
class Doc:
    date: str
    doc_type: str      # statement / minutes / speech / transcript
    speaker: str = ""  # for speeches
    text: str = ""     # full document text (used from v1 on; v0 ignores it on purpose)


@dataclass
class RunResult:
    version: str
    system: str
    user: str
    llm: LLMResult
    steps: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)   # v2+: diff, quote check, coverage


def run_v0(doc: Doc, **llm_kwargs) -> RunResult:
    """v0: model alone. It gets only metadata (date, type, speaker), never the text.
    Expected: generic or hallucinated output. This is the baseline to beat."""
    who = f" by {doc.speaker}" if doc.speaker else ""
    user = (
        f"A new Federal Reserve {doc.doc_type}{who} was published on {doc.date}. "
        "Write the macro note: what changed versus the previous one, and what it means."
    )
    res = call_llm(V0_SYSTEM, user, **llm_kwargs)
    steps = [("Fetch document", "skipped at v0 (model gets metadata only)"),
             ("Diff vs prior", "not available until v2"),
             ("Retrieve context", "not available until v4"),
             ("Draft note", f"done ({res.mode})")]
    return RunResult("v0", V0_SYSTEM, user, res, steps)


def chat_v0(question: str, **llm_kwargs) -> LLMResult:
    return call_llm(V0_SYSTEM, question, **llm_kwargs)


# ---------------------------------------------------------------------------
# v1: detailed prompt + the newest and the prior document pasted in. No code diff yet.
# ---------------------------------------------------------------------------
V1_SYSTEM = """You are a senior macro research assistant writing for a rates strategist who has five minutes.
You will receive two central-bank documents of the same kind: the NEWEST and the PRIOR one.

RULES
1. Use ONLY the two documents provided. Do not use outside knowledge of what the Fed did, said or later did.
2. Every claim about wording must quote the exact words in double quotes and say which document they come from (NEWEST or PRIOR). Never paraphrase inside quotation marks.
3. Compare like with like: sentence by sentence and topic by topic (inflation, labor market, growth, financial conditions, balance sheet, policy rate and guidance, risks, vote and dissent).
4. Classify each real change as HAWKISH (tighter, less patient on inflation), DOVISH (easier, more concerned about growth or jobs) or NEUTRAL (wording change without a policy signal). Ignore pure boilerplate and date edits.
5. If nothing material changed, say so plainly. Do not invent a shift to fill the template.
6. Separate what the documents say (facts) from what you infer (interpretation). Label inferences as such.
7. If something cannot be told from the two documents (for example, market pricing or the size of a move), write "Cannot tell from these documents." Do not guess numbers.

OUTPUT FORMAT (markdown, under 450 words)
## Bottom line
One or two sentences: the overall lean of the NEWEST document versus the PRIOR (Hawkish / Dovish / Neutral / No material change) and your confidence (High / Medium / Low).

## What changed
A bullet per material change, most important first, in this shape:
- **Topic** - HAWKISH/DOVISH/NEUTRAL. PRIOR: "exact words". NEWEST: "exact words". Why it matters in one line.

## What did not change
Two or three bullets on the key language that stayed the same, with quotes.

## What it means (interpretation)
Two to four bullets on implications for the policy path, rates and risk assets. Label each as inference and name the assumption behind it.

## Limits
What these two documents cannot tell us."""

V1_CHAT_SYSTEM = """You answer follow-up questions from a rates strategist about two central-bank documents (NEWEST and PRIOR) given below.
Use only those documents. Quote exact words in double quotes and say which document they come from.
If the answer is not in the two documents, say "Not in these documents." Do not use outside knowledge."""


def _words(t: str) -> int:
    return len(t.split())


def _block(tag: str, d: Doc) -> str:
    who = f", speaker: {d.speaker}" if d.speaker else ""
    return f"<{tag} type=\"{d.doc_type}\" date=\"{d.date}\"{who}>\n{d.text.strip()}\n</{tag}>"


def run_v1(new: Doc, prior: Doc, **llm_kwargs) -> RunResult:
    """v1: same model, but a detailed prompt and BOTH full texts in the context window.
    The model must find the differences itself - no code-computed diff until v2."""
    user = (_block("newest_document", new) + "\n\n" + _block("prior_document", prior) +
            "\n\nWrite the macro note for the NEWEST document, following the rules and format.")
    llm_kwargs.setdefault("max_tokens", 1500)
    res = call_llm(V1_SYSTEM, user, **llm_kwargs)
    steps = [("Fetch documents", f"done ({_words(new.text)} + {_words(prior.text)} words pasted in)"),
             ("Diff vs prior", "model compares by reading (code diff arrives at v2)"),
             ("Retrieve context", "not available until v4"),
             ("Draft note", f"done ({res.mode})")]
    return RunResult("v1", V1_SYSTEM, user, res, steps)


def chat_v1(question: str, new: Doc, prior: Doc, history=None, **llm_kwargs) -> LLMResult:
    convo = ""
    for who, msg in (history or [])[-6:]:
        convo += f"{who.upper()}: {msg}\n"
    user = (_block("newest_document", new) + "\n\n" + _block("prior_document", prior) +
            (f"\n\nConversation so far:\n{convo}" if convo else "") + f"\n\nQuestion: {question}")
    llm_kwargs.setdefault("max_tokens", 800)
    return call_llm(V1_CHAT_SYSTEM, user, **llm_kwargs)


# ---------------------------------------------------------------------------
# v2: code computes the diff and checks the quotes; the model only interprets.
# ---------------------------------------------------------------------------
V2_SYSTEM = """You are a senior macro research assistant writing for a rates strategist who has five minutes.
Code has already compared the NEWEST central-bank document with the PRIOR one and produced a numbered CHANGE LIST. The change list is complete and exact: do not look for other differences, and do not use outside knowledge.

RULES
1. Address EVERY change in the list, in order of importance, and cite its id in square brackets, for example [C3]. Combine trivial wording changes into one bullet but still cite all their ids.
2. Quote only text that appears in the change list or the NEWEST document. Use exact words in double quotes. Never paraphrase inside quotation marks.
3. Tag each change HAWKISH (tighter, less patient on inflation), DOVISH (easier, more concerned about growth or jobs) or NEUTRAL (no policy signal).
4. If the list says "(no differences found)", say there is no material change and stop.
5. Separate what changed (facts) from what you infer (interpretation), and label inferences.
6. If something cannot be told from this material (market pricing, size of a move), write "Cannot tell from these documents." Do not guess numbers.

OUTPUT FORMAT (markdown, under 450 words)
## Bottom line
Overall lean of the NEWEST versus the PRIOR (Hawkish / Dovish / Neutral / No material change), and confidence (High / Medium / Low).

## What changed
- **Topic** [C#] - HAWKISH/DOVISH/NEUTRAL. PRIOR: "exact words". NEWEST: "exact words". Why it matters, one line.

## What did not change
Two or three bullets quoting key language from the NEWEST document that the list does not touch.

## What it means (interpretation)
Two to four labeled inferences for the policy path, rates and risk assets, each with its assumption.

## Limits
What this material cannot tell us."""


def run_v2(new: Doc, prior: Doc, **llm_kwargs) -> RunResult:
    """v2: same model, but the exact work (diff, quote check, coverage check) is done by code."""
    d = compute_diff(new.text, prior.text)
    c = d["counts"]
    diff_step = (f"done in code: {len(d['changes'])} changes ({c['changed']} changed, {c['added']} added, "
                 f"{c['removed']} removed), {d['unchanged']} sentences unchanged")
    if not d["changes"]:
        # Nothing to interpret: no model call, no cost, no chance of invented shifts.
        txt = ("## Bottom line\nNo material change. After normalizing whitespace, the two documents contain "
               "the same sentences.\n\n_Produced by code; the model was not called._")
        res = LLMResult(txt, 0, 0, 0.0, "code", "")
        steps = [("Fetch documents", f"done ({_words(new.text)} + {_words(prior.text)} words)"),
                 ("Diff vs prior", diff_step), ("Retrieve context", "not available until v4"),
                 ("Draft note", "skipped: no differences, answered by code")]
        return RunResult("v2", V2_SYSTEM, "(no model call)", res, steps,
                         dict(diff=d, quotes=dict(total=0, ok=0, bad=[]), cover=coverage(txt, d)))
    user = (_block("newest_document", new) + "\n\n<change_list>\n" + format_for_prompt(d) +
            "\n</change_list>\n\nWrite the macro note for the NEWEST document, following the rules and format.")
    llm_kwargs.setdefault("max_tokens", 1500)
    res = call_llm(V2_SYSTEM, user, **llm_kwargs)
    q = verify_quotes(res.text, new.text, prior.text)
    cov = coverage(res.text, d)
    steps = [("Fetch documents", f"done ({_words(new.text)} + {_words(prior.text)} words)"),
             ("Diff vs prior", diff_step),
             ("Retrieve context", "not available until v4"),
             ("Draft note", f"done ({res.mode})"),
             ("Check quotes", f"done in code: {q['ok']}/{q['total']} verbatim"),
             ("Check coverage", f"done in code: {cov['cited']}/{cov['total']} changes addressed")]
    return RunResult("v2", V2_SYSTEM, user, res, steps, dict(diff=d, quotes=q, cover=cov))
