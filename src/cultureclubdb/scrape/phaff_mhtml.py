"""Phaff Yeast Culture Collection online-ordering search (UC Davis) from result pages saved by hand as .mhtml -> collections/phaff/sources/online_catalogue.csv.

The site answers automated requests with a bot block (HTTP 403), so it is never fetched here. A person opens
https://phaffcollection.ucdavis.edu/search-online-ordering, runs the search, saves each result page as MHTML, and this reads those
files. Only the HTML part is parsed. Each results table gives: Strain ID, Genus, Species, CBS, ATCC and NRRL numbers (the "view | add
to cart" column is ignored). The per-strain detail sections are not in the table and are not read.

Several files can be given (the results are paged); a strain listed on more than one page is kept once, with the first non-empty
value for each column.

    python -m cultureclubdb.scrape phaff_mhtml --mhtml PAGE1.mhtml PAGE2.mhtml ... --out collections/phaff/sources/online_catalogue.csv
"""
import argparse
import csv
import email
import email.policy
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

COLUMNS = ["strain_id", "name", "genus", "species", "cbs_number", "atcc_number", "nrrl_number"]
# header text (lower-cased) -> output column
HEADERS = {"strain id": "strain_id", "genus": "genus", "species": "species", "cbs number": "cbs_number",
           "atcc number": "atcc_number", "nrrl number": "nrrl_number"}
PLACEHOLDERS = {"", "unknown", "n/a", "na", "none", "-"}


def html_from_mhtml(path):
    """The main text/html part of an MHTML file (the first one)."""
    with open(path, "rb") as fh:
        msg = email.message_from_binary_file(fh, policy=email.policy.default)
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
    raise ValueError(f"{path}: no text/html part (is this an MHTML save of the search page?)")


class _Tables(HTMLParser):
    """Collects every table row as a list of cell texts, with the header row (if any) kept first in each table."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []            # list of lists of cell strings, in page order
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _clean(v):
    v = re.sub(r"\s+", " ", v or "").strip()
    return "" if v.lower() in PLACEHOLDERS else v


def parse_tables(html):
    """-> (records, n_data_rows). Each record has COLUMNS; rows with a template placeholder ({{ ... }}) are skipped."""
    p = _Tables()
    p.feed(html)
    p.close()
    colmap = None
    records, n_data = [], 0
    for cells in p.rows:
        lowered = [c.lower() for c in cells]
        if "strain id" in lowered and "genus" in lowered and "species" in lowered:
            colmap = {i: HEADERS[c] for i, c in enumerate(lowered) if c in HEADERS}
            continue
        if colmap is None or any("{{" in c for c in cells):
            continue
        rec = {k: "" for k in COLUMNS}
        for i, role in colmap.items():
            if i < len(cells):
                rec[role] = _clean(cells[i])
        if not rec["strain_id"]:
            continue
        n_data += 1
        rec["name"] = " ".join(x for x in (rec["genus"], rec["species"]) if x)
        records.append(rec)
    if colmap is None:
        raise ValueError("no results table with Strain ID / Genus / Species columns; the page layout may have changed")
    return records, n_data


def merge(record_lists):
    """Fold records for the same strain (from different result pages) into one, first non-empty value wins."""
    by_id = {}
    for recs in record_lists:
        for r in recs:
            if r["strain_id"] in by_id:
                first = by_id[r["strain_id"]]
                for k in COLUMNS:
                    first[k] = first[k] or r[k]
            else:
                by_id[r["strain_id"]] = dict(r)
    return list(by_id.values())


def sort_key(r):
    m = re.match(r"(\d+)-(\d+)$", r["strain_id"])
    return (0, int(m.group(1)), int(m.group(2))) if m else (1, 0, r["strain_id"])


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=sort_key))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mhtml", nargs="+", required=True, help="one or more saved result pages")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude-genus", action="append", default=[],
                    help="leave out a genus (repeatable), e.g. Saccharomyces, which the spreadsheet collection already has")
    a = ap.parse_args(argv)
    lists, n_data = [], 0
    for f in a.mhtml:
        try:
            recs, n = parse_tables(html_from_mhtml(f))
        except ValueError as e:
            print(f"{f}: {e}", file=sys.stderr)
            return 2
        lists.append(recs)
        n_data += n
    rows = merge(lists)
    excluded = {g.lower() for g in a.exclude_genus}
    rows = [r for r in rows if r["genus"].lower() not in excluded]
    if not rows:
        print("no strain rows found; was each page saved after the results had loaded?", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{n_data} table rows from {len(a.mhtml)} page(s), {len(rows)} distinct strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
