"""Phaff Yeast Culture Collection (UC Davis) online catalogue via its public API -> collections/phaff/sources/online_catalogue.csv.

The search page at https://phaffcollection.ucdavis.edu/search-online-ordering uses a client-side Vue app that loads the full
collection via a single public GET request to https://web.bftv.ucdavis.edu/phaff/get-records.php. This fetcher retrieves the
JSON dataset politely (one single request, cached, with an identifying User-Agent), filters out Saccharomyces strains
(which are tracked separately in collections/phaff from the collection's spreadsheet), cleans whitespace and placeholders,
merges duplicate strain entries, and outputs sorted CSV.

    python -m cultureclubdb.scrape phaff_fetch --cache raw/phaff --out collections/phaff/sources/online_catalogue.csv
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

from .http import Blocked, PoliteFetcher

URL = "https://web.bftv.ucdavis.edu/phaff/get-records.php"

COLUMNS = [
    "strain_id",
    "name",
    "genus",
    "species",
    "cbs_number",
    "atcc_number",
    "nrrl_number",
    "other_collection_numbers",
    "synonym",
    "species_name_change",
    "geographic_origin",
    "source_country",
    "source_habitat_category",
    "source_habitat",
    "source_name",
    "date_of_isolation",
]

PLACEHOLDERS = {"", "unknown", "n/a", "na", "none", "-", "?"}


def _clean(v):
    v = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    return "" if v.lower() in PLACEHOLDERS else v


def sort_key(r):
    """Natural sort key for strain IDs (e.g. '04-830' or '09-1462 Large'): numeric parts sorted numerically."""
    sid = r.get("strain_id", "")
    return [(0, int(c)) if c.isdigit() else (1, c.lower()) for c in re.split(r"(\d+)", sid) if c]


def parse_records(raw_json, exclude_genus=("Saccharomyces",)):
    """Parse JSON data from the Phaff records endpoint into clean, sorted records.

    -> (records, skipped_count). Each record has COLUMNS.
    Raises ValueError if JSON format or layout differs from the expected {"dataList": [...]}.
    """
    try:
        data = json.loads(raw_json) if isinstance(raw_json, (str, bytes)) else raw_json
    except Exception as e:
        raise ValueError(f"invalid JSON from Phaff database ({e}); the data format may have changed") from e

    if not isinstance(data, dict) or "dataList" not in data or not isinstance(data["dataList"], list):
        raise ValueError("unexpected JSON layout: expected a dict with a 'dataList' list; the API layout may have changed")

    exclude_set = {g.strip().lower() for g in exclude_genus if g and g.strip()}
    by_id = {}
    skipped = 0

    for item in data["dataList"]:
        if not isinstance(item, dict):
            continue
        sid = _clean(item.get("strain_id"))
        if not sid or "!" in sid:
            skipped += 1
            continue

        genus = _clean(item.get("genus"))
        if genus.lower() in exclude_set:
            continue

        species = _clean(item.get("species"))
        rec = {c: _clean(item.get(c, "")) for c in COLUMNS}
        rec["strain_id"] = sid
        rec["genus"] = genus
        rec["species"] = species
        rec["name"] = " ".join(x for x in (genus, species) if x)

        if sid in by_id:
            first = by_id[sid]
            for c in COLUMNS:
                if not first[c] and rec[c]:
                    first[c] = rec[c]
        else:
            by_id[sid] = rec

    return sorted(by_id.values(), key=sort_key), skipped


def write_csv(rows, path):
    """Write cleaned records to CSV with UTF-8, LF line endings, and sorted by strain ID."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="output CSV path")
    ap.add_argument("--cache", default="raw/phaff", help="cache directory for fetched data (default: raw/phaff)")
    ap.add_argument("--refresh", action="store_true", help="force re-fetching from the network instead of using cache")
    ap.add_argument("--exclude-genus", action="append", default=None,
                    help="genus to omit (repeatable, defaults to Saccharomyces); use --no-exclude-genus to keep all")
    ap.add_argument("--no-exclude-genus", action="store_true", help="do not exclude any genus (include Saccharomyces)")
    ap.add_argument("--json", type=Path, help="parse a pre-downloaded JSON file instead of fetching from the web")
    ap.add_argument("--url", default=URL, help=f"Phaff records API URL (default: {URL})")
    a = ap.parse_args(argv)

    if a.no_exclude_genus:
        exclude_genus = []
    elif a.exclude_genus is not None:
        exclude_genus = a.exclude_genus
    else:
        exclude_genus = ["Saccharomyces"]

    if a.json:
        if not a.json.is_file():
            print(f"{a.json}: file not found", file=sys.stderr)
            return 2
        raw = a.json.read_text(encoding="utf-8")
    else:
        fetcher = PoliteFetcher(a.cache)
        try:
            raw = fetcher.get(a.url, refresh=a.refresh)
        except Blocked as e:
            print(f"BLOCKED: {e}", file=sys.stderr)
            return 3
        except Exception as e:
            print(f"network error fetching {a.url}: {e}", file=sys.stderr)
            return 2

    try:
        rows, skipped = parse_records(raw, exclude_genus=exclude_genus)
    except ValueError as e:
        print(f"error parsing Phaff records: {e}", file=sys.stderr)
        return 2

    if not rows:
        print("no strain records found after filtering; check API response or --exclude-genus", file=sys.stderr)
        return 2

    write_csv(rows, a.out)
    print(f"{len(rows)} strains ({skipped} skipped/invalid) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
