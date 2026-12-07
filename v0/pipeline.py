"""Capability ladder. Each version adds one thing; v0 is the model alone."""
from dataclasses import dataclass, field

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
    text: str = ""     # unused at v0 on purpose


@dataclass
class RunResult:
    version: str
    system: str
    user: str
    llm: LLMResult
    steps: list = field(default_factory=list)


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
