"""Canadian Collection of Arbuscular Mycorrhizal Fungi (CCAMF), GINCO in vitro collection catalogue (AAFC) -> collections/ginco/ginco.csv.

One static page lists the strains in a table (DAOMC number, genus, species, country, region, BCCM ID, other ID, MycoBank ID):
https://agriculture.canada.ca/en/science/collections/canadian-collection-arbuscular-mycorrhizal-fungi . The collection asks that
publications cite the DAOMC number, so strains are keyed DAOMC:<number>. The first cell links to a section of the page; we keep that
anchor to link each strain to its own section.
"""
import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from .http import Blocked, PoliteFetcher

URL = "https://agriculture.canada.ca/en/science/collections/canadian-collection-arbuscular-mycorrhizal-fungi"
COLUMNS = ["strain_id", "name", "country", "region", "bccm_id", "other_id", "mycobank_id", "anchor", "notes"]
HEADERS = {"daomc": "strain_id", "country": "country", "region": "region", "bccm id": "bccm_id", "other id": "other_id", "mycobank id": "mycobank_id"}
FOOTNOTE = re.compile(r"\s*Footnote\s*\*?\s*", re.I)


class _Tables(HTMLParser):
    """Collects every table as {headers, rows[[(text, href)...]]}."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self._t, self._row, self._cell, self._in_th = [], None, None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self._t = {"headers": [], "rows": []}
            self.tables.append(self._t)
        elif self._t is None:
            return
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell, self._in_th = {"text": "", "href": ""}, tag == "th"
        elif tag == "a" and self._cell is not None and a.get("href") and not self._cell["href"]:
            self._cell["href"] = a["href"]

    def handle_endtag(self, tag):
        if self._t is None:
            return
        if tag in ("td", "th") and self._cell is not None:
            self._cell["text"] = re.sub(r"\s+", " ", self._cell["text"]).strip()
            self._row.append((self._cell["text"], self._cell["href"], self._in_th))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row and all(th for _, _, th in self._row):
                self._t["headers"] = [t for t, _, _ in self._row]
            elif self._row:
                self._t["rows"].append([(t, h) for t, h, _ in self._row])
            self._row = None
        elif tag == "table":
            self._t = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"] += data


def parse(html):
    """Rows of the strain table: the first table whose first header is DAOMC."""
    p = _Tables()
    p.feed(html)
    p.close()
    table = next((t for t in p.tables if t["headers"] and t["headers"][0].strip().upper() == "DAOMC"), None)
    if table is None:
        raise ValueError("no table headed DAOMC found; the page layout has changed")
    heads = [h.strip().lower() for h in table["headers"]]
    out, seen = [], set()
    for cells in table["rows"]:
        rec = {c: "" for c in COLUMNS}
        notes = []
        for h, (text, href) in zip(heads, cells):
            if h in ("genus", "species"):
                if FOOTNOTE.search(text):
                    notes.append("dikaryotic strain" if "dikaryotic" not in notes else "")
                    text = FOOTNOTE.sub("", text)
                rec["name"] = (rec["name"] + " " + text).strip()
            elif h in HEADERS:
                rec[HEADERS[h]] = text
                if h == "daomc" and "#" in href:
                    rec["anchor"] = href.rsplit("#", 1)[1]
        rec["notes"] = "; ".join(n for n in notes if n)
        if rec["strain_id"].isdigit() and rec["strain_id"] not in seen:     # skips the footnote row at the bottom of the table
            seen.add(rec["strain_id"])
            out.append(rec)
    return out


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    try:
        rows = parse(PoliteFetcher(a.cache).get(URL, refresh=a.refresh))
    except Blocked as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 3
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
