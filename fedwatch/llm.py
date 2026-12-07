"""LLM layer: Parley gateway (OpenAI-compatible chat API assumed) with an offline mock.

Configure with environment variables (or the sidebar in the app):
  PARLEY_API_KEY   your key (empty -> mock mode)
  PARLEY_BASE_URL  gateway base URL, e.g. https://<parley-host>/v1   (CHECK the course docs)
  PARLEY_MODEL     model name the gateway expects, e.g. a Claude model id
"""
import os
import time
from dataclasses import dataclass

import requests


def _load_dotenv(path: str = ".env") -> None:
    """Tiny .env loader (no extra dependency). Real environment variables win."""
    # .env lives at the project root, one level above this package
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)
    if not os.path.exists(p):
        return
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


@dataclass
class LLMResult:
    text: str
    input_tokens: int
    output_tokens: int
    seconds: float
    mode: str  # "live" or "mock"
    error: str = ""
    truncated: bool = False   # model stopped because it hit max_tokens
    estimated: bool = False   # input tokens estimated (gateway reported an implausible count)


def _mock(system: str, user: str) -> LLMResult:
    t0 = time.time()
    text = (
        "[MOCK RESPONSE - no API key set]\n\n"
        "I cannot see the actual text of the document, so I can only speak generally. "
        "Recent FOMC communications typically adjust language on inflation progress, "
        "labor-market balance and the pace of policy changes, but I cannot tell you "
        "which specific phrases changed or quote them.\n\n"
        "WHAT CHANGED: unknown (no document provided)\n"
        "WHAT IT MEANS: cannot be assessed without the text"
    )
    return LLMResult(text, len((system + user).split()), len(text.split()),
                     time.time() - t0, "mock")


def call_llm(system: str, user: str, api_key: str = "", base_url: str = "",
             model: str = "", max_tokens: int = 800, temperature: float = 0.0) -> LLMResult:
    api_key = api_key or os.getenv("PARLEY_API_KEY", "")
    base_url = (base_url or os.getenv("PARLEY_BASE_URL", "")).rstrip("/")
    model = model or os.getenv("PARLEY_MODEL", "")
    if not api_key or not base_url or not model:
        return _mock(system, user)

    t0 = time.time()
    try:
        r = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=90,
        )
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage", {})
        choice = data["choices"][0]
        tin, tout = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        est = (len(system) + len(user)) // 4
        estimated = tin < est * 0.25      # some gateways report only uncached tokens; fall back to a char estimate
        if estimated:
            tin = est
        return LLMResult(
            choice["message"]["content"], tin, tout, time.time() - t0, "live",
            truncated=choice.get("finish_reason") in ("length", "max_tokens"), estimated=estimated,
        )
    except Exception as e:  # surface the problem in the UI instead of crashing
        res = _mock(system, user)
        res.error = f"Live call failed ({type(e).__name__}: {e}). Showing mock output."
        return res
