"""ARSEF (USDA-ARS Collection of Entomopathogenic Fungal Cultures) catalogs, published only as PDF -> collections/arsef/arsef.csv.

The "All Catalogs Complete" PDF and the focused subset PDFs (Beauveria, Metarhizium, Isaria, Entomophthorales, host orders) share one
layout, so one parser reads them all:
  * the ARSEF NUMBER INDEX at the back: three columns of "number  current taxon name", numbers right-aligned, long names wrapped;
We read only the index: it gives every strain's number and its current name, and the entry text (collector, host, locality) is too
irregular to parse reliably. Page geometry comes from pdfplumber word boxes, so the layout logic is a pure function over word
lists and is tested without a PDF. Index rows with no name in the PDF stay blank.

    python -m cultureclubdb.scrape arsef_pdf --pdf Complete.pdf [--pdf Subset.pdf ...] --out collections/arsef/arsef.csv
Later PDFs override earlier ones for the same number (the 2020 subsets carry newer names than the 2017 complete catalog).
"""
import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

COLUMNS = ["strain_id", "name", "catalog"]
Word = tuple  # (x0, x1, top, bottom, text)


def _col_edges(words):
    """Right edges of the number columns: digit tokens whose right edge repeats on the page (numbers are right-aligned)."""
    c = Counter(round(w[1] / 4) * 4 for w in words if w[4].isdigit())
    edges = []
    for x in sorted(x for x, n in c.items() if n >= 8):
        if not edges or x - edges[-1] > 20:
            edges.append(x)
    return edges


def index_rows(words, height):
    """[(number, name)] from one index page. Numbers sit at a column's right edge; a name is every following word in that column
    (so wrapped names are rejoined) until the next number. Header, footer and running numbers are outside the body band."""
    body = [w for w in words if w[2] > 70 and w[3] < height - 50]
    edges = _col_edges(body)
    rows = []
    for i, e in enumerate(edges):
        right = edges[i + 1] - 40 if i + 1 < len(edges) else 1e9
        col = sorted((w for w in body if e - 40 <= w[0] < right), key=lambda w: (round(w[2]), w[0]))
        cur = None
        for w in col:
            if w[4].isdigit() and abs(w[1] - e) <= 6:
                cur = [int(w[4]), []]
                rows.append(cur)
            elif cur is not None:
                cur[1].append(w[4])
    out = [(n, re.sub(r"(\w)- ([a-z])", r"\1\2", " ".join(parts))) for n, parts in rows]     # "oligo- spora" -> "oligospora"
    return [(n, name) for n, name in out if not re.fullmatch(r"[\d ]+", name)]      # a bare number after a number is page furniture


def page_words(page):
    return [(w["x0"], w["x1"], w["top"], w["bottom"], w["text"]) for w in page.extract_words(x_tolerance=1.5, y_tolerance=2)]


def _is_index_page(page):
    """Index pages carry the running header "ARSEF Number" in the top margin (left on one page, right on the next)."""
    return "ARSEF Number" in (page.crop((0, 0, page.width, 80)).extract_text() or "")


def parse_pdf(path, log=lambda m: None):
    """-> ({number: name}, stats). The index is the last block of pages, so walk back from the end until two pages in a row are
    not index pages (the entries before it are skipped: slow to read and not needed). Needs pdfplumber."""
    import pdfplumber
    names, stats = {}, {"index_rows": 0, "index_pages": 0}
    with pdfplumber.open(path) as pdf:
        misses = 0
        for i in range(len(pdf.pages) - 1, -1, -1):
            page = pdf.pages[i]
            if not _is_index_page(page):
                misses += 1
                if misses >= 2:
                    break
                continue
            misses = 0
            stats["index_pages"] += 1
            for num, name in index_rows(page_words(page), float(page.height)):
                names[num] = name
                stats["index_rows"] += 1
            log(f"{Path(path).name}: index page {i + 1}")
    return names, stats


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: int(r["strain_id"])))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pdf", action="append", required=True, help="catalog PDF; repeat for subsets (later overrides earlier)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    merged, src = {}, {}
    for p in a.pdf:
        names, st = parse_pdf(p, log=lambda m: print(m, file=sys.stderr))
        print(f"{Path(p).name}: {len(names)} strains {st}", file=sys.stderr)
        for num, name in names.items():
            if name or num not in merged:
                merged[num] = name
                src[num] = Path(p).stem
    rows = [{"strain_id": str(n), "name": name, "catalog": src[n]} for n, name in merged.items()]
    if not rows:
        print("no strains found", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains ({sum(1 for r in rows if not r['name'])} without a name) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
