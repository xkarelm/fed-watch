# Fed corpus downloader

The local app reads the bundled `data/corpus/corpus.csv` at startup. It contains 336 Federal Reserve source records with file, date, type, speaker, source URL, and word count. Restart the app after refreshing the corpus.

```
cd data
pip install requests pypdf          # pypdf is only needed for press-conference PDFs
export FEDWATCH_CONTACT=you@mit.edu # identifies you in the User-Agent
python download_fed.py --dry-run                 # step 1: see what it finds (fetches only index pages)
python download_fed.py --start 2012 --end 2026   # step 2: download (about 1 request/second)
python download_fed.py --speeches                # optional: latest ~15 Board speeches from the RSS feed
```

- Resumable: re-running skips files already on disk.
- It finds documents by reading the Fed's own meeting-calendar pages (2021 onward) and yearly historical pages (2020 and earlier), so URLs are not guessed.
- Check the "short extractions" warning at the end and open one statement and one minutes file to confirm the text is clean.
- Statements and minutes have meeting-end dates; minutes are published about three weeks later, so for the date filter in RAG (v4) use release date, not meeting date, for minutes.
- The manifest classifies the August 22, 2025 framework review as a statement. The evaluator excludes it, and the app never uses it as the previous statement (the September 2025 statement is read against July 2025).
- Meeting transcripts (5-year lag) and historical speeches are not included.
