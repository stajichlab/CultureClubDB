"""Microbial Culture Collection Ex (https://www.ex-genebank.com/index.php/en/fungi-2) -> collections/exf/exf.csv.

The catalog at https://www.ex-genebank.com/index.php/en/fungi-2 embeds an index page of extremophilic fungi
from the University of Ljubljana, Biotechnical Faculty (EXF): https://catalogue.ex-genebank.com/bt_exf_index.html .
The index lists ~700 species, each linking to a detail page under https://catalogue.ex-genebank.com/bt/ with strain
cards showing EXF number, biosafety level, type status, collector/date, isolation source, locality, and sample.

Pages are fetched politely (cached under --cache, 1.5 s delay by default) and parsed into a unified CSV.

    python -m cultureclubdb.scrape exf --cache CACHEDIR --out collections/exf/exf.csv [--delay 1.5] [--refresh]
"""
import argparse
import sys

from .http import Blocked, PoliteFetcher
from .ex_common import (
    BASE,
    PLACEHOLDERS,
    clean_val,
    sort_key,
    parse_index,
    StrainPageParser,
    parse_page,
    crawl_catalogue,
    write_csv as _write_csv,
)

INDEX_URL = BASE + "bt_exf_index.html"

COLUMNS = [
    "strain_id",
    "exf_number",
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

# Two lowercase links in the index correspond to capitalized files on the server:
LINK_ALIASES = {
    "bt/unidentified_.html": "bt/Unidentified_.html",
    "bt/unidentified_sp..html": "bt/Unidentified_sp..html",
}


def crawl(fetcher, index_url=INDEX_URL, log=lambda m: None):
    return crawl_catalogue(
        fetcher,
        index_url=index_url,
        prefix="EXF",
        number_col="exf_number",
        link_aliases=LINK_ALIASES,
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
