"""v3: web search done by code. The model only proposes queries and interprets what comes back.

Providers, in order of preference:
  Tavily      set TAVILY_API_KEY   (free tier; most reliable)
  Brave       set BRAVE_API_KEY
  DuckDuckGo  no key needed; best effort (HTML results page, can rate-limit)

Look-ahead control:
  mode="live"   keep every result (what a strategist wants on the day)
  mode="asof"   keep only pages whose publication date is known and on or before the cutoff
                (use this for evaluation, so the model cannot see what happened later)
"""
import concurrent.futures as cf
import html
import os
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse

import requests

UA = "Mozilla/5.0 (FedWatch class project; MIT 15.071)"
TIMEOUT = 12

OFFICIAL = ("federalreserve.gov", "newyorkfed.org", "stlouisfed.org", "chicagofed.org", "bostonfed.org",
            "clevelandfed.org", "philadelphiafed.org", "richmondfed.org", "atlantafed.org", "kansascityfed.org",
            "dallasfed.org", "frbsf.org", "minneapolisfed.org", "bls.gov", "bea.gov", "treasury.gov")
NEWS = ("reuters.com", "apnews.com", "bloomberg.com", "wsj.com", "ft.com", "cnbc.com", "nytimes.com",
        "marketwatch.com", "economist.com", "axios.com", "barrons.com", "washingtonpost.com")


def domain(url: str) -> str:
    d = urlparse(url).netloc.lower()
    return d[4:] if d.startswith("www.") else d


def tier(url: str) -> int:
    d = domain(url)
    if any(d == o or d.endswith("." + o) for o in OFFICIAL):
        return 0
    if any(d == n or d.endswith("." + n) for n in NEWS):
        return 1
    return 2


# ------------------------------------------------------------------ providers
def _tavily(q, n, key):
    r = requests.post("https://api.tavily.com/search", timeout=TIMEOUT, json=dict(
        api_key=key, query=q, max_results=n, search_depth="basic", include_raw_content=True))
    r.raise_for_status()
    return [dict(title=x.get("title", ""), url=x.get("url", ""), snippet=x.get("content", ""),
                 date=(x.get("published_date") or "")[:10], text=x.get("raw_content") or "")
            for x in r.json().get("results", [])]


def _brave(q, n, key):
    r = requests.get("https://api.search.brave.com/res/v1/web/search", timeout=TIMEOUT,
                     params=dict(q=q, count=n), headers={"X-Subscription-Token": key, "Accept": "application/json"})
    r.raise_for_status()
    return [dict(title=x.get("title", ""), url=x.get("url", ""), snippet=_strip_tags(x.get("description", "")),
                 date=(x.get("page_age") or "")[:10], text="")
            for x in r.json().get("web", {}).get("results", [])]


def _ddg(q, n, _key=None):
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": q}, headers={"User-Agent": UA}, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    links = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S)
    snips = re.findall(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)
    for i, (href, title) in enumerate(links[:n]):
        href = html.unescape(href)
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        if href.startswith("//"):
            href = "https:" + href
        out.append(dict(title=_strip_tags(title), url=href, snippet=_strip_tags(snips[i]) if i < len(snips) else "",
                        date="", text=""))
    return out


def provider(keys: dict):
    if keys.get("tavily"):
        return "tavily", lambda q, n: _tavily(q, n, keys["tavily"])
    if keys.get("brave"):
        return "brave", lambda q, n: _brave(q, n, keys["brave"])
    return "duckduckgo", lambda q, n: _ddg(q, n)


# ------------------------------------------------------------------ page text + date
def _strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


class _Text(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "form", "noscript", "svg", "aside", "button"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "article", "section", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip, self.out = 0, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def page_text(raw_html: str) -> str:
    p = _Text()
    try:
        p.feed(raw_html)
    except Exception:                                        # noqa: BLE001
        pass
    lines = [re.sub(r"\s+", " ", l).strip() for l in "".join(p.out).splitlines()]
    return "\n".join(l for l in lines if len(l.split()) >= 6)   # drop menus and one-word lines


_META_DATE = re.compile(
    r'(?:article:published_time|datePublished|pubdate|publish-date|date"|DC\.date)[^>]{0,80}?'
    r'(?:content|:)\s*=?\s*"?(\d{4}-\d{2}-\d{2})', re.I)
_URL_DATE = re.compile(r"(?:^|[/_-])(20\d{2})[/_-]?(0[1-9]|1[0-2])[/_-]?(0[1-9]|[12]\d|3[01])(?:[/._-]|$)")


def find_date(url: str, raw_html: str = "") -> str:
    m = _META_DATE.search(raw_html[:200000]) if raw_html else None
    if m:
        return m.group(1)
    m = _URL_DATE.search(urlparse(url).path)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


def _fetch(r):
    """Fill r['text'] and r['date'] by downloading the page (unless the provider already did)."""
    if r.get("text") and r.get("date"):
        return r
    try:
        resp = requests.get(r["url"], headers={"User-Agent": UA}, timeout=TIMEOUT)
        if resp.ok and "html" in resp.headers.get("Content-Type", "html"):
            resp.encoding = resp.encoding or "utf-8"
            raw = resp.text
            r["text"] = r.get("text") or page_text(raw)
            r["date"] = r.get("date") or find_date(r["url"], raw)
    except Exception as e:                                   # noqa: BLE001
        r["fetch_error"] = type(e).__name__
    r["date"] = r.get("date") or find_date(r["url"])
    return r


def excerpt(text: str, terms, limit: int = 1800) -> str:
    """Keep the paragraphs that mention the query terms, in page order, up to `limit` characters."""
    paras = [p for p in text.split("\n") if p.strip()]
    terms = {t.lower() for t in terms if len(t) > 3}
    scored = sorted(range(len(paras)), key=lambda i: -sum(t in paras[i].lower() for t in terms))
    keep, size = set(), 0
    for i in scored:
        if size > limit:
            break
        keep.add(i)
        size += len(paras[i])
    out = "\n".join(paras[i] for i in sorted(keep))
    return out[:limit]


# ------------------------------------------------------------------ the search step
def search(queries, cutoff: str = "", mode: str = "live", keys=None, per_query: int = 6, keep: int = 4):
    """Run queries, fetch pages, apply the date rule, rank official sources first.
    Returns dict(provider, results=[kept], dropped=[{url, reason}], errors=[...])."""
    name, fn = provider(keys or {})
    seen, pool, errors = set(), [], []
    for q in queries:
        try:
            for r in fn(q, per_query):
                u = r["url"].split("#")[0]
                if u and u not in seen and u.startswith("http"):
                    seen.add(u)
                    r["query"] = q
                    pool.append(r)
        except Exception as e:                               # noqa: BLE001
            errors.append(f"{name}: {type(e).__name__} on '{q}'")
    pool.sort(key=lambda r: tier(r["url"]))
    pool = pool[:10]
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        pool = list(ex.map(_fetch, pool))

    kept, dropped = [], []
    for r in pool:
        if len((r.get("text") or r.get("snippet") or "").split()) < 40:
            dropped.append(dict(url=r["url"], reason="no readable text (paywall or blocked)"))
            continue
        if mode == "asof":
            if not r.get("date"):
                dropped.append(dict(url=r["url"], reason="publication date unknown"))
                continue
            if cutoff and r["date"] > cutoff:
                dropped.append(dict(url=r["url"], reason=f"published {r['date']}, after the cutoff"))
                continue
        kept.append(r)
        if len(kept) >= keep:
            break
    terms = set(" ".join(queries).replace('"', " ").split())
    for i, r in enumerate(kept, 1):
        r["n"] = i
        r["domain"] = domain(r["url"])
        r["official"] = tier(r["url"]) == 0
        r["excerpt"] = excerpt(r.get("text") or r.get("snippet", ""), terms)
        r.pop("text", None)
    return dict(provider=name, results=kept, dropped=dropped, errors=errors, mode=mode, cutoff=cutoff)


def today() -> str:
    return date.today().isoformat()
