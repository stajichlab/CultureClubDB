"""DBVPG (Dipartimento di Scienze Agrarie, Alimentari e Ambientali, Università di Perugia) yeast catalogue -> collections/dbvpg/dbvpg.csv.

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
PLACEHOLDERS = {"", "-", "n/a", "na", "none", "unknown"}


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
    if "strain_id" not in found or "name" not in found:
        raise ValueError(f"DBVPG detail page {requested_id}: expected fields missing (layout changed?)")
    if found["strain_id"] != str(requested_id):
        raise ValueError(f"DBVPG detail page {requested_id} shows accession {found['strain_id']}")
    rec = {c: found.get(c, "") for c in COLUMNS if c != "record_url"}
    rec["record_url"] = BASE.format(requested_id)
    for k, v in rec.items():
        if v.lower() in PLACEHOLDERS:
            rec[k] = ""
    return rec


def crawl(fetcher, lo=DEFAULT_LO, hi=DEFAULT_HI):
    rows = []
    for n in range(lo, hi + 1):
        rec = parse_record(fetcher.get(BASE.format(n)), n)
        if rec:
            rows.append(rec)
    if not rows:
        raise RuntimeError(f"no DBVPG records found in {lo}-{hi}; check the page layout")
    return rows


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
    ap.add_argument("--refresh", action="store_true", help="ignore cached pages and request them again")
    ap.add_argument("--delay", type=float, default=1.5)
    a = ap.parse_args(argv)
    f = PoliteFetcher(a.cache, delay=a.delay)
    if a.refresh:
        for old in Path(a.cache).glob("*.html"):
            old.unlink()
    try:
        rows = crawl(f, a.lo, a.hi)
    except (Blocked, RuntimeError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains ({f.requests} requests) -> {a.out}")
    return 0
