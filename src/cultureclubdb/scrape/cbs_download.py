"""CBS (Westerdijk Fungal Biodiversity Institute, https://wi.knaw.nl/fungal_table) from a table downloaded by hand -> collections/cbs/cbs.csv.

The CBS search page is a single-page app on a third-party service, so it is not scraped. Run the search in a browser
(Type of organism = Filamentous fungi), use its download, and point this at the file(s) (.tsv, .csv or .xlsx); several page files can be given at once. We keep only the
CBS number and the taxon name (plus the site's internal ID, which later deep-links may need).

Name rule: "Taxon name" if it has a real value, else "new.Taxon name". "-" and empty cells count as empty.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

COLUMNS = ["strain_id", "record_id", "name"]
PLACEHOLDERS = {"", "-", "n/a", "na", "none"}


def _clean(v):
    v = re.sub(r"\s+", " ", str(v if v is not None else "")).strip()
    return "" if v.lower() in PLACEHOLDERS else v


def read_table(path):
    """Rows as dicts keyed by header, from .xlsx or delimited text."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        import openpyxl
        rows = list(openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True))
        head = [str(h or "").strip() for h in rows[0]]
        return [dict(zip(head, r)) for r in rows[1:]]
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    delim = "\t" if text.split("\n", 1)[0].count("\t") >= 2 else ","
    return [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(text.splitlines(), delimiter=delim)]


def parse_rows(rows):
    out, seen, skipped = [], set(), 0
    for r in rows:
        num = _clean(r.get("CBS number"))
        sid = re.sub(r"^CBS[\s:_-]*", "", num, flags=re.I).strip()
        if not sid:
            skipped += 1
            continue
        if sid in seen:
            continue
        seen.add(sid)
        # the site's export sometimes merges the two columns into one header, "Taxon name new.Taxon name"
        name = _clean(r.get("Taxon name")) or _clean(r.get("new.Taxon name")) or _clean(r.get("Taxon name new.Taxon name"))
        out.append({"strain_id": sid, "record_id": _clean(r.get("ID")), "name": name})
    return out, skipped


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    key = lambda r: (int(m[1]) if (m := re.match(r"(\d+)", r["strain_id"])) else 10**9, r["strain_id"])
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=key))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", required=True, nargs="+", help="one or more downloaded .tsv/.csv/.xlsx files (pages of the same search)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = []
    for path in a.table:
        part = read_table(path)
        if part and "CBS number" not in part[0]:
            print(f"{path}: no 'CBS number' column; found {list(part[0])[:8]}", file=sys.stderr)
            return 2
        rows.extend(part)
    out, skipped = parse_rows(rows)
    if not out:
        print("no strains found", file=sys.stderr)
        return 2
    write_csv(out, a.out)
    print(f"{len(out)} strains ({skipped} rows without a CBS number, {sum(1 for r in out if not r['name'])} without a name) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
