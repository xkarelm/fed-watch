#!/usr/bin/env python3
"""Download Federal Reserve FOMC documents into a local corpus for the Fed-Watch agent.

Pulls, from federalreserve.gov:
  statement  FOMC policy statements (press releases)
  minutes    FOMC minutes (released about three weeks after each meeting)
  presser    Chair's press-conference transcripts (2011 onward; needs a PDF reader, see below)
  speech     recent Board speeches (--speeches; the public RSS feed holds only the latest ~15)

Output (default ./corpus):
  corpus/raw/<type>/<date>_<type>.txt   plain text of each document
  corpus/corpus.csv                     file,date,type,speaker,source_url,words

Usage:
  python download_fed.py --dry-run                      # list what would be downloaded
  python download_fed.py --start 2012 --end 2026        # statements + minutes + pressers
  python download_fed.py --types statement,minutes      # skip press conferences
  python download_fed.py --speeches                     # also recent speeches

Re-running resumes: files already on disk are skipped. Requests are rate-limited (1 per second).
Optional: `pip install pypdf` (or have `pdftotext` installed) to read press-conference PDFs.
Set FEDWATCH_CONTACT to your email so the User-Agent identifies you.
"""
import argparse
import csv
import email.utils
import io
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests

BASE = "https://www.federalreserve.gov"
CAL_URL = BASE + "/monetarypolicy/fomccalendars.htm"          # covers 2021 onward
HIST_URL = BASE + "/monetarypolicy/fomchistorical{year}.htm"  # 2020 and earlier
SPEECH_FEED = BASE + "/feeds/speeches.xml"
CAL_FIRST_YEAR = 2021

# link patterns, matched on the resolved absolute URL
PATTERNS = {
    "statement": re.compile(r"/newsevents/(?:pressreleases/monetary|press/monetary/)(\d{8})a\.htm$"),
    "minutes": re.compile(r"/monetarypolicy/fomcminutes(\d{8})\.htm$"),
    "presser": re.compile(r"/monetarypolicy/fomcpresconf(\d{8})\.htm$"),
}
PRESSER_PDFS = [BASE + "/mediacenter/files/FOMCpresconf{date}.pdf",      # where the Fed's own pages link
                BASE + "/monetarypolicy/files/FOMCpresconf{date}.pdf"]   # older location, kept as fallback
MIN_PRESSER_WORDS = 500   # a real transcript is thousands of words; anything shorter is page chrome

UA = "FedWatch-class-project (MIT 15.071; contact: {c})".format(c=os.environ.get("FEDWATCH_CONTACT", "unset"))
SESSION = requests.Session()
SESSION.headers["User-Agent"] = UA
DELAY = 1.0


# ---------------------------------------------------------------- fetching
def get(url, binary=False, tries=3):
    for k in range(tries):
        try:
            time.sleep(DELAY)
            r = SESSION.get(url, timeout=40)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            if binary:
                return r.content
            r.encoding = "utf-8"          # the Fed does not declare it, so requests would guess wrong (dashes -> "â")
            return r.text
        except Exception as e:                      # noqa: BLE001
            if k == tries - 1:
                print(f"  ! failed {url}: {e}", file=sys.stderr)
                return None
            time.sleep(2 * (k + 1))


# ---------------------------------------------------------------- text extraction
class _Text(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "form", "noscript", "svg"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "ul", "ol", "table"}

    def __init__(self, root_id=None):
        super().__init__(convert_charrefs=True)
        self.root_id, self.in_root, self.depth, self.skip, self.out = root_id, root_id is None, 0, 0, []

    def handle_starttag(self, tag, attrs):
        if self.root_id and not self.in_root and tag == "div" and dict(attrs).get("id") == self.root_id:
            self.in_root, self.depth = True, 1
            return
        if not self.in_root:
            return
        if self.root_id and tag == "div":
            self.depth += 1
        if tag in self.SKIP:
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if not self.in_root:
            return
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in self.BLOCK:
            self.out.append("\n")
        if self.root_id and tag == "div":
            self.depth -= 1
            if self.depth == 0:
                self.in_root = False

    def handle_data(self, data):
        if self.in_root and not self.skip:
            self.out.append(data)


JUNK = re.compile(r"^(back to top|last update:.*|accessible version|share|print)$", re.I)


def clean(raw: str) -> str:
    lines = [re.sub(r"[ \t ]+", " ", l).strip() for l in raw.splitlines()]
    lines = [l for l in lines if l and not JUNK.match(l)]
    return "\n\n".join(lines).strip()


def html_to_text(html: str) -> str:
    """Prefer the main article container; fall back to the whole page minus nav/footer."""
    for root in ("article", None):
        p = _Text(root)
        p.feed(html)
        text = clean("".join(p.out))
        if len(text.split()) >= 100:
            return text
    return text


def pdf_to_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
        return clean("\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(data)).pages))
    except ImportError:
        pass
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True)
        return clean(r.stdout.decode("utf-8", errors="replace"))
    return ""


def is_bad(text: str, typ: str) -> bool:
    """Files from an earlier run that need re-fetching: garbled characters or a fake press-conference transcript."""
    if any(ch in text for ch in ("â", "Ã", "Â")):
        return True
    return typ == "presser" and len(text.split()) < MIN_PRESSER_WORDS


# ---------------------------------------------------------------- discovery
def discover(year: int):
    """Return {(type, date_iso): url} found on the index page that lists `year`."""
    url = CAL_URL if year >= CAL_FIRST_YEAR else HIST_URL.format(year=year)
    html = get(url)
    found = {}
    if not html:
        return found
    for href in re.findall(r'href=["\']([^"\']+)["\']', html):
        full = urljoin(url, href.split("#")[0].split("?")[0])
        for typ, pat in PATTERNS.items():
            m = pat.search(full)
            if m:
                d = m.group(1)
                found[(typ, f"{d[:4]}-{d[4:6]}-{d[6:]}")] = full
    return found


def speeches_from_feed(feed_url):
    xml = get(feed_url)
    out = []
    if not xml:
        return out
    for it in ET.fromstring(xml.lstrip("﻿").encode("utf-8")).iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate") or ""
        try:
            date = email.utils.parsedate_to_datetime(pub).date().isoformat()
        except Exception:                                   # noqa: BLE001
            continue
        out.append(dict(date=date, speaker=title.split(",")[0].strip(), url=link))
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", type=int, default=2010)
    ap.add_argument("--end", type=int, default=time.localtime().tm_year)
    ap.add_argument("--types", default="statement,minutes,presser")
    ap.add_argument("--out", default="corpus")
    ap.add_argument("--speeches", action="store_true", help="also fetch speeches from the RSS feed(s)")
    ap.add_argument("--speech-feed", action="append", default=[], help="extra RSS feed URL (repeatable)")
    ap.add_argument("--limit", type=int, default=0, help="stop after N documents (for a quick test)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be downloaded, fetch nothing else")
    a = ap.parse_args()
    types = {t.strip() for t in a.types.split(",") if t.strip()}

    # 1. discover
    todo = []   # dict(type,date,speaker,url)
    for year in range(a.start, a.end + 1):
        found = discover(year)
        n = 0
        for (typ, date), url in sorted(found.items()):
            if typ in types and date.startswith(str(year)):
                todo.append(dict(type=typ, date=date, speaker="", url=url))
                n += 1
        print(f"{year}: {n} documents found")
    if a.speeches or a.speech_feed:
        for feed in [SPEECH_FEED] * a.speeches + a.speech_feed:
            for s in speeches_from_feed(feed):
                if a.start <= int(s["date"][:4]) <= a.end:
                    todo.append(dict(type="speech", date=s["date"], speaker=s["speaker"], url=s["url"]))
    seen, uniq = set(), []
    for t in todo:
        k = (t["type"], t["date"], t["url"])
        if k not in seen:
            seen.add(k)
            uniq.append(t)
    todo = uniq
    by_type = {}
    for t in todo:
        by_type[t["type"]] = by_type.get(t["type"], 0) + 1
    print("TOTAL:", len(todo), by_type)
    if a.dry_run:
        return

    # 2. download
    rows, short, nopdf = [], [], 0
    for i, t in enumerate(todo, 1):
        if a.limit and i > a.limit:
            break
        rel = os.path.join("raw", t["type"], f"{t['date']}_{t['type']}.txt")
        path = os.path.join(a.out, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        url = t["url"]
        text = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
        if text and is_bad(text, t["type"]):
            print(f"[{i}/{len(todo)}] re-fetching {t['type']} {t['date']} (bad earlier extraction)")
            os.remove(path)
            text = ""
        if not text:
            print(f"[{i}/{len(todo)}] {t['type']} {t['date']}")
            text = ""
            if t["type"] == "presser":
                for tmpl in PRESSER_PDFS:
                    pdf_url = tmpl.format(date=t["date"].replace("-", ""))
                    data = get(pdf_url, binary=True)
                    if data:
                        text, url = pdf_to_text(data), pdf_url
                        if not text:
                            nopdf += 1
                        break
                if len(text.split()) < MIN_PRESSER_WORDS:   # no usable PDF: try the page, but reject page chrome
                    html = get(t["url"])
                    alt = html_to_text(html) if html else ""
                    text = alt if len(alt.split()) >= MIN_PRESSER_WORDS else ""
            else:
                html = get(url)
                text = html_to_text(html) if html else ""
            if not text:
                if t["type"] == "presser":
                    print("   no transcript found, skipped")
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        words = len(text.split())
        if words < 150:
            short.append((rel, words))
        rows.append(dict(file=rel.replace(os.sep, "/"), date=t["date"], type=t["type"],
                         speaker=t["speaker"], source_url=url, words=words))

    # 3. manifest
    rows.sort(key=lambda r: (r["date"], r["type"]), reverse=True)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "corpus.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "date", "type", "speaker", "source_url", "words"])
        w.writeheader()
        w.writerows(rows)
    print(f"\nWrote {len(rows)} documents to {os.path.join(a.out, 'corpus.csv')}")
    if nopdf:
        print(f"NOTE: {nopdf} press-conference PDFs could not be read. Install pypdf (pip install pypdf) "
              "or pdftotext and re-run after deleting those files.")
    if short:
        print("CHECK these short extractions (under 150 words), the page layout may differ:")
        for rel, w_ in short[:15]:
            print(f"  {rel}: {w_} words")


if __name__ == "__main__":
    main()
