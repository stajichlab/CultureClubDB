"""DBVPG (Dipartimento di Scienze Agrarie, Alimentari e Ambientali, Università di Perugia) yeast catalogue -> collections/dbvpg/dbvpg.csv.

Modes: cards (default); detail; missing (fetch only the IDs the cards do not cover, to add the strains the search misses).

Default mode (cards): the empty-keyword search at https://dbvpg.unipg.it/en/search-results/?pagenumber=N returns the
result cards, 30 a page (about 240 requests). Each card gives the accession number, taxon name and synonyms, and the record
link. The other fields (form of supply, restrictions, Nagoya conditions, risk group, GMO) are only on the detail pages, so
--mode detail reads those too (one request per ID, about 11,000).

The catalogue at https://dbvpg.unipg.it/en/dbvpg-catalogue/ searches yeast strains; each strain has a detail page at
https://dbvpg.unipg.it/en/lievito/?id=N (N is the DBVPG accession number). The search is a plain form with no bot check, and
robots.txt allows all paths. This module reads each detail page for the accession range (default 1000 to 11999; IDs have gaps and
a missing ID returns a "not found" page, which is skipped). Requests are polite (robots.txt checked, 1.5 s between requests,
responses cached under --cache). A block (403, 429, 503, a bot challenge) stops the crawl; nothing is retried around it.

    python -m cultureclubdb.scrape dbvpg --cache CACHEDIR --out collections/dbvpg/dbvpg.csv [--lo 1000 --hi 11999]

Synonyms are shown truncated on the detail page (ending in "…"); they are kept as shown.

About 10,500 requests, roughly 4.5 hours at 1.5 s: run it on the HPCC with a longer time limit
(sbatch -t 06:00:00 jobs/scrape_collection.sh dbvpg).
"""
import argparse
import csv
import html as htmllib
import re
import sys
from pathlib import Path

from .http import Blocked, PoliteFetcher

BASE = "https://dbvpg.unipg.it/en/lievito/?id={}"
DEFAULT_LO, DEFAULT_HI = 1000, 11999

COLUMNS = ["strain_id", "name", "synonyms", "form_of_supply", "restrictions_on_use", "nagoya_conditions", "risk_group", "gmo", "record_url"]
LABELS = {
    "Taxon Name": "name",
    "Accession number": "strain_id",
    "Form of supply": "form_of_supply",
    "Synonymous": "synonyms",
    "Restrictions on use": "restrictions_on_use",
    "Nagoya protocol compliance conditions": "nagoya_conditions",
    "Risk Group": "risk_group",
    "GMO": "gmo",
}
PLACEHOLDERS = {"", "-", "n/a", "na", "none", "unknown", "empty"}


def _tokens(page):
    body = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    parts = [htmllib.unescape(p).strip() for p in re.split(r"<[^>]+>", body)]
    return [re.sub(r"\s+", " ", p) for p in parts if p.strip()]


def parse_record(page, requested_id):
    """Return the record dict for a detail page, or None when the page is a 'not found' page.

    Raises ValueError when the page has a record but not the expected fields (a layout change), or when its accession
    number is not the one requested.
    """
    if "Taxon Name" not in page:
        return None
    toks = _tokens(page)
    start = toks.index("Taxon Name")
    end = toks.index("Jpapers") if "Jpapers" in toks[start:] else len(toks)
    toks = toks[start:start + (end - start)] if end > start else toks[start:]
    found = {}
    i = 0
    while i < len(toks):
        if toks[i] in LABELS and i + 1 < len(toks) and toks[i + 1] not in LABELS:
            found[LABELS[toks[i]]] = toks[i + 1]
            i += 2
        else:
            i += 1
    if "strain_id" not in found:
        raise ValueError(f"DBVPG detail page {requested_id}: no accession number (layout changed?)")
    found.setdefault("name", "")  # a strain can have no taxon name on the site
    if found["strain_id"] != str(requested_id):
        raise ValueError(f"DBVPG detail page {requested_id} shows accession {found['strain_id']}")
    rec = {c: found.get(c, "") for c in COLUMNS if c != "record_url"}
    rec["record_url"] = BASE.format(requested_id)
    for k, v in rec.items():
        if v.lower() in PLACEHOLDERS:
            rec[k] = ""
    return rec


SEARCH_URL = "https://dbvpg.unipg.it/en/search-results/"
COUNT_RE = re.compile(r"([\d.,]+)\s*card found")


def parse_cards(page):
    """Return the result cards of one search page: strain_id, name, synonyms and record_url for each card.

    Each card is the tokens before a "CARD" marker: accession number, taxon name, and optionally "Synonymous:" with the
    synonyms. A page with no cards returns []. Raises ValueError if a card has no accession number (a layout change).
    """
    toks = _tokens(page)
    rows, start = [], 0
    for j, t in enumerate(toks):
        if t != "CARD":
            continue
        chunk = toks[start:j]
        start = j + 1
        nums = [i for i, x in enumerate(chunk) if re.fullmatch(r"\d+", x)]
        if not nums:
            raise ValueError("DBVPG search card without an accession number (layout changed?)")
        i = nums[0]
        sid = chunk[i]
        name = chunk[i + 1] if i + 1 < len(chunk) and chunk[i + 1] != "Synonymous:" else ""
        syn = ""
        if "Synonymous:" in chunk:
            syn = " ".join(chunk[chunk.index("Synonymous:") + 1:])
        rec = {c: "" for c in COLUMNS}
        rec.update({"strain_id": sid, "name": name, "synonyms": syn, "record_url": BASE.format(sid)})
        rows.append(rec)
    return rows


def result_count(page):
    m = COUNT_RE.search(page)
    return int(re.sub(r"[.,]", "", m.group(1))) if m else None


def crawl_cards(fetcher, search_url=SEARCH_URL):
    """Page through the empty-keyword search (30 cards a page) and return one row per strain.

    Stops at the page count the site reports. Raises RuntimeError, and writes nothing, if the cards do not add up to the
    site's count or a page repeats the previous page (pagination not working).
    """
    rows, seen, prev_ids, n = [], set(), None, 1
    total = None
    while True:
        url = f"{search_url}?pagenumber={n}"
        page = fetcher.post_text(url, {"textField": ""})
        if total is None:
            total = result_count(page)
            if total is None:
                raise RuntimeError("DBVPG search page has no result count (layout changed?)")
        cards = parse_cards(page)
        if not cards:
            break
        ids = [c["strain_id"] for c in cards]
        if prev_ids is not None and ids == prev_ids:
            raise RuntimeError(f"DBVPG search page {n} repeats the previous page; pagination is not working")
        prev_ids = ids
        for c in cards:
            if c["strain_id"] not in seen:
                seen.add(c["strain_id"])
                rows.append(c)
        if len(rows) >= total:
            break
        n += 1
    if len(rows) != total:
        raise RuntimeError(f"DBVPG cards collected ({len(rows)}) do not match the site count ({total}); not writing a partial list")
    return rows


def crawl(fetcher, lo=DEFAULT_LO, hi=DEFAULT_HI):
    rows = []
    for n in range(lo, hi + 1):
        rec = parse_record(fetcher.get(BASE.format(n)), n)
        if rec:
            rows.append(rec)
    if not rows:
        raise RuntimeError(f"no DBVPG records found in {lo}-{hi}; check the page layout")
    return rows


def crawl_missing(fetcher, known_ids, lo=DEFAULT_LO, hi=DEFAULT_HI):
    """Fetch the detail page of every ID in lo..hi that is not already known (from the cards). Returns (found, not_found).

    found: full records (every detail field) for IDs that are strains; not_found: the IDs whose page is a "not found" page.
    """
    found, not_found = [], []
    for n in range(lo, hi + 1):
        if str(n) in known_ids:
            continue
        rec = parse_record(fetcher.get(BASE.format(n)), n)
        if rec:
            found.append(rec)
        else:
            not_found.append(n)
    return found, not_found


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: int(r["strain_id"])))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="directory for cached responses (purgeable)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lo", type=int, default=DEFAULT_LO)
    ap.add_argument("--hi", type=int, default=DEFAULT_HI)
    ap.add_argument("--mode", choices=["cards", "detail", "missing"], default="cards",
                    help="cards: the search results (about 240 pages, default); detail: every detail page by ID (about 11,000); "
                         "missing: detail pages only for IDs in lo..hi that are not in the existing --out file (the card set)")
    ap.add_argument("--refresh", action="store_true", help="ignore cached pages and request them again")
    ap.add_argument("--delay", type=float, default=1.5)
    a = ap.parse_args(argv)
    f = PoliteFetcher(a.cache, delay=a.delay)
    if a.refresh:
        for old in Path(a.cache).glob("*.html"):
            old.unlink()
    try:
        if a.mode == "missing":
            existing = list(csv.DictReader(open(a.out, encoding="utf-8")))
            known = {r["strain_id"] for r in existing}
            found, not_found = crawl_missing(f, known, a.lo, a.hi)
            print(f"{len(found)} records not in the cards; {len(not_found)} IDs are not-found pages", file=sys.stderr)
            rows = [{c: r.get(c, "") for c in COLUMNS} for r in existing] + found
        else:
            rows = crawl_cards(f) if a.mode == "cards" else crawl(f, a.lo, a.hi)
    except (Blocked, RuntimeError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains ({f.requests} requests) -> {a.out}")
    return 0
