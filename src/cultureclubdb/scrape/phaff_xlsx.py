"""Phaff Yeast Culture Collection (UC Davis, UCDFST) from its published spreadsheet -> collections/phaff/sources/saccharomyces_spreadsheet.csv.

The collection publishes "Saccharomyces in UCDFST <month year>.xlsx" on https://phaffcollection.ucdavis.edu/ . Download it by hand or
with curl (one file), then:  python -m cultureclubdb.scrape phaff_xlsx --xlsx FILE --out collections/phaff/sources/saccharomyces_spreadsheet.csv
"""
import argparse
import csv
import re
import sys
from pathlib import Path

COLUMNS = ["strain_id", "name", "other_numbers", "host_category", "isolated_from", "origin", "date", "citations", "ownership"]
HEADERS = {"strain id number": "strain_id", "wdcm gcm other collection numbers": "other_numbers",
           "source host material category": "host_category", "wdcm gcm isolated from": "isolated_from",
           "wdcm gcm geographic origin": "origin", "wdcm gcm date of isolation": "date",
           "genome sequencing citations": "citations", "ownership of strain": "ownership"}
UNKNOWN = {"", "unknown", "n/a", "na", "none"}


def _clean(v):
    v = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    return "" if v.lower() in UNKNOWN else v


def parse_rows(rows):
    """rows: list of lists, the first being the header. Returns (records, skipped_count)."""
    head = [str(h or "").strip().lower() for h in rows[0]]
    need = {"strain id number", "genus", "species"}
    if not need <= set(head):
        raise ValueError(f"expected columns {sorted(need)}; found {head[:6]}")
    out, seen, skipped = [], set(), 0
    for r in rows[1:]:
        d = dict(zip(head, r))
        sid = _clean(d.get("strain id number"))
        if not sid:
            skipped += 1
            continue
        if sid in seen:
            continue
        seen.add(sid)
        rec = {c: "" for c in COLUMNS}
        rec["strain_id"] = sid
        rec["name"] = " ".join(x for x in (_clean(d.get("genus")), _clean(d.get("species"))) if x)
        for h, role in HEADERS.items():
            if role != "strain_id":
                rec[role] = _clean(d.get(h))
        out.append(rec)
    return out, skipped


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    import openpyxl
    ws = openpyxl.load_workbook(a.xlsx, read_only=True, data_only=True).worksheets[0]
    try:
        recs, skipped = parse_rows([list(r) for r in ws.iter_rows(values_only=True)])
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    write_csv(recs, a.out)
    print(f"{len(recs)} strains ({skipped} rows without an ID) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
