"""Phaff Yeast Culture Collection (UC Davis): combine the Saccharomyces spreadsheet and the online catalogue into one
collections/phaff/phaff.csv.

The collection has two sources that do not overlap by strain: the Saccharomyces spreadsheet (phaff_xlsx) and the online
catalogue for the other genera (phaff_fetch). This module maps both onto one COLUMNS list, keeps each strain once
(filling blanks from a second copy, as the other scrapers do), and writes the rows sorted by strain ID. The `catalogue`
column says which source each strain came from.

    python -m cultureclubdb.scrape phaff_combine \
        --saccharomyces collections/phaff/sources/saccharomyces_spreadsheet.csv \
        --online collections/phaff/sources/online_catalogue.csv \
        --out collections/phaff/phaff.csv
"""
import argparse
import csv
import re
import sys
from pathlib import Path

COLUMNS = [
    "strain_id", "name", "genus", "species", "catalogue",
    "host_category", "isolated_from", "origin", "source_country", "date",
    "other_numbers", "citations", "ownership",
    "cbs_number", "atcc_number", "nrrl_number", "synonym", "species_name_change", "source_name",
]

UNKNOWN = {"", "unknown", "n/a", "na", "none", "-"}

SPREADSHEET_CATALOGUE = "spreadsheet (Saccharomyces)"
ONLINE_CATALOGUE = "online catalogue (non-Saccharomyces)"

# Columns each input must have. A missing one means the source layout changed.
SPREADSHEET_REQUIRED = {"strain_id", "name", "host_category", "isolated_from", "origin", "date", "other_numbers",
                        "citations", "ownership"}
ONLINE_REQUIRED = {"strain_id", "genus", "species", "source_habitat_category", "source_habitat", "geographic_origin",
                   "source_country", "date_of_isolation", "other_collection_numbers", "cbs_number", "atcc_number",
                   "nrrl_number", "synonym", "species_name_change", "source_name"}


def _clean(v):
    v = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    return "" if v.lower() in UNKNOWN else v


def _blank_rec():
    return {c: "" for c in COLUMNS}


def map_spreadsheet_row(d):
    """One row of the Saccharomyces spreadsheet CSV -> a combined record."""
    rec = _blank_rec()
    rec["strain_id"] = _clean(d.get("strain_id"))
    name = _clean(d.get("name"))
    rec["name"] = name
    parts = name.split(" ", 1)
    rec["genus"] = parts[0] if parts and parts[0] else ""
    rec["species"] = parts[1] if len(parts) > 1 else ""
    rec["catalogue"] = SPREADSHEET_CATALOGUE
    rec["host_category"] = _clean(d.get("host_category"))
    rec["isolated_from"] = _clean(d.get("isolated_from"))
    rec["origin"] = _clean(d.get("origin"))
    rec["date"] = _clean(d.get("date"))
    rec["other_numbers"] = _clean(d.get("other_numbers"))
    rec["citations"] = _clean(d.get("citations"))
    rec["ownership"] = _clean(d.get("ownership"))
    return rec


def map_online_row(d):
    """One row of the online catalogue CSV -> a combined record."""
    rec = _blank_rec()
    rec["strain_id"] = _clean(d.get("strain_id"))
    genus = _clean(d.get("genus"))
    species = _clean(d.get("species"))
    rec["genus"] = genus
    rec["species"] = species
    rec["name"] = _clean(d.get("name")) or " ".join(x for x in (genus, species) if x)
    rec["catalogue"] = ONLINE_CATALOGUE
    rec["host_category"] = _clean(d.get("source_habitat_category"))
    rec["isolated_from"] = _clean(d.get("source_habitat"))
    rec["origin"] = _clean(d.get("geographic_origin"))
    rec["source_country"] = _clean(d.get("source_country"))
    rec["date"] = _clean(d.get("date_of_isolation"))
    rec["other_numbers"] = _clean(d.get("other_collection_numbers"))
    for c in ("cbs_number", "atcc_number", "nrrl_number", "synonym", "species_name_change", "source_name"):
        rec[c] = _clean(d.get(c))
    return rec


def _read(path, required, label):
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{label} CSV {path} is missing {sorted(missing)} (layout changed?)")
        return list(reader)


def sort_key(rec):
    """Numeric parts sort as numbers, so 40-105 comes before 40-1051 and 9-1 before 10-1."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", rec["strain_id"])]


def combine(spreadsheet_rows, online_rows):
    """Merge both sources into one record per strain ID, sorted. Blanks are filled from a second copy."""
    strains = {}
    for rec in [map_spreadsheet_row(r) for r in spreadsheet_rows] + [map_online_row(r) for r in online_rows]:
        sid = rec["strain_id"]
        if not sid:
            continue
        if sid not in strains:
            strains[sid] = rec
        else:
            old = strains[sid]
            for k, v in rec.items():
                if v and not old.get(k):
                    old[k] = v
    return sorted(strains.values(), key=sort_key)


def write_csv(rows, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--saccharomyces", required=True, help="Saccharomyces spreadsheet CSV (from phaff_xlsx)")
    ap.add_argument("--online", required=True, help="online catalogue CSV (from phaff_fetch or phaff_mhtml)")
    ap.add_argument("--out", required=True, help="path to the combined CSV")
    a = ap.parse_args(argv)

    rows = combine(
        _read(a.saccharomyces, SPREADSHEET_REQUIRED, "spreadsheet"),
        _read(a.online, ONLINE_REQUIRED, "online"),
    )
    if not rows:
        print("No Phaff strains in either input; check the source CSVs", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains -> {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
