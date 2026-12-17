"""Microbial Culture Collection Ex - Bacteria (https://www.ex-genebank.com/index.php/en/bacteria-2) -> collections/exb/exb.csv.

The catalog at https://www.ex-genebank.com/index.php/en/bacteria-2 embeds an index page of extremophilic bacteria
from the University of Ljubljana, Biotechnical Faculty (EXB): https://catalogue.ex-genebank.com/bt_exb_index.html .
The index lists ~110 taxa, each linking to a detail page under https://catalogue.ex-genebank.com/bt/ with strain
cards showing EXB number, biosafety level, type status, collector/date, isolation source, locality, and sample.

Pages are fetched politely (cached under --cache, 1.5 s delay by default) and parsed into a unified CSV.

    python -m cultureclubdb.scrape exb --cache CACHEDIR --out collections/exb/exb.csv [--delay 1.5] [--refresh]
"""
import argparse
import sys

from .http import Blocked, PoliteFetcher
from .ex_common import (
    BASE,
    crawl_catalogue,
    write_csv as _write_csv,
)

INDEX_URL = BASE + "bt_exb_index.html"

COLUMNS = [
    "strain_id",
    "exb_number",
    "name",
    "genus",
    "species",
    "full_name",
    "biosafety_level",
    "taxonomic_status",
    "collected_by_date",
    "isolation_source",
    "locality",
    "sample",
    "species_page",
    "record_url",
]

BROKEN_LINKS = {
    "bt/Providencia_sp:.html",
}


def crawl(fetcher, index_url=INDEX_URL, log=lambda m: None):
    return crawl_catalogue(
        fetcher,
        index_url=index_url,
        prefix="EXB",
        number_col="exb_number",
        broken_links=BROKEN_LINKS,
        log=log,
    )


def write_csv(rows, path):
    _write_csv(rows, path, COLUMNS)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="cache directory for downloaded HTML pages")
    ap.add_argument("--out", required=True, help="output CSV path")
    ap.add_argument("--delay", type=float, default=1.5, help="polite delay between requests (default: 1.5s)")
    ap.add_argument("--refresh", action="store_true", help="ignore cache and re-download pages")
    a = ap.parse_args(argv)

    f = PoliteFetcher(a.cache, delay=a.delay)
    try:
        rows = crawl(f, log=lambda m: print(m, file=sys.stderr))
    except Blocked as e:
        print(f"crawl blocked: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"crawl failed: {e}", file=sys.stderr)
        return 2

    if not rows:
        print("no strain records found; check index or connectivity", file=sys.stderr)
        return 2

    write_csv(rows, a.out)
    print(f"Wrote {len(rows)} strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
