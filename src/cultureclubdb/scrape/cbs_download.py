"""CBS (Westerdijk Fungal Biodiversity Institute, https://wi.knaw.nl/fungal_table) from a table downloaded by hand -> collections/cbs/cbs.csv.

The CBS search page is a single-page app on a third-party service, so it is not scraped. Run the search in a browser
(Type of organism = Filamentous fungi), use its export, and point this at the file(s) (.tsv, .csv or .xlsx); several page files
can be given at once.

Every column of the export is kept. The fixed columns come first: strain_id (the CBS number without "CBS"), cbs_number, record_id
(the site's internal ID, which later deep-links may need) and name. Each other export column follows as a snake_case column (for example
"Locality" -> locality, "Access and Benefit Sharing (CBD, Nagoya protocol)" -> access_and_benefit_sharing_cbd_nagoya_protocol).

Name rule: "Taxon name" if it has a real value, else "new.Taxon name", else the merged "Taxon name new.Taxon name" column.
"-", "n/a" and empty cells count as empty. A strain listed on more than one page is kept once, with blanks filled from the other copy.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

FIXED = ["strain_id", "cbs_number", "record_id", "name"]
PLACEHOLDERS = {"", "-", "n/a", "na", "none"}
# export headers that feed the fixed columns, or are the taxon name in its three spellings
SKIP = {"id", "cbs number", "taxon name", "new.taxon name", "taxon name new.taxon name"}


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


def _snake(header):
    return re.sub(r"[^a-z0-9]+", "_", header.lower()).strip("_")


def parse_rows(rows):
    """-> (records, skipped). Each record has FIXED plus one key per other export column (snake_case, first-seen order)."""
    out, by_id, skipped, extra = [], {}, 0, []
    for r in rows:
        for h in r:
            if h and h.lower() not in SKIP and _snake(h) not in extra:
                extra.append(_snake(h))
    for r in rows:
        num = _clean(r.get("CBS number"))
        sid = re.sub(r"^CBS[\s:_-]*", "", num, flags=re.I).strip()
        if not sid:
            skipped += 1
            continue
        # the export sometimes merges the two name columns into one header
        name = _clean(r.get("Taxon name")) or _clean(r.get("new.Taxon name")) or _clean(r.get("Taxon name new.Taxon name"))
        rec = {"strain_id": sid, "cbs_number": num, "record_id": _clean(r.get("ID")), "name": name}
        for h, v in r.items():
            if h and h.lower() not in SKIP:
                rec[_snake(h)] = _clean(v)
        if sid in by_id:                                  # same strain on another page: keep the first, fill blanks
            first = by_id[sid]
            for k, v in rec.items():
                first[k] = first.get(k) or v
            continue
        by_id[sid] = rec
        out.append(rec)
    return out, skipped


def columns_for(rows):
    cols = list(FIXED)
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    return cols


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    key = lambda r: (int(m[1]) if (m := re.match(r"(\d+)", r["strain_id"])) else 10**9, r["strain_id"])
    cols = columns_for(rows)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, restval="", lineterminator="\n")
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
