"""Fungal Genetics Stock Center (https://www.fgsc.net/catalog.php) -> collections/fgsc/fgsc.csv.

The catalog is static HTML: catalog.php -> catalog_list.php?cat=N (sub-categories) -> catalog_details.php?cat=M (a table of
strains whose cells link to strain_detail.php?id=R). We keep only identifiers and descriptors, plus the record id that makes
the link back to FGSC. Pages are cached, so a re-run costs nothing unless `--refresh` is given.
"""
import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from .http import Blocked, PoliteFetcher

BASE = "https://www.fgsc.net/"
START = BASE + "catalog.php"
COLUMNS = ["strain_id", "record_id", "species", "group", "reporting_genes", "allele", "alt_stock_no", "notes"]
HEADERS = {"fgsc#": "strain_id", "species": "species", "reporting genes": "reporting_genes", "allele": "allele",
           "alt. stock no.": "alt_stock_no", "alt stock no": "alt_stock_no"}
CRAWL = {"catalog_list.php", "catalog_details.php"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.links, self.headers, self.rows = "", [], [], []
        self._in_title = self._in_table = self._in_cell = False
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h3" and "section-title" in (a.get("class") or ""):
            self._in_title = True
        elif tag == "table" and a.get("id") == "strains":
            self._in_table = True
        elif tag == "tr" and self._in_table:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._in_cell, self._cell = True, {"text": "", "href": ""}
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
            if self._in_cell and not self._cell["href"]:
                self._cell["href"] = a["href"]

    def handle_endtag(self, tag):
        if tag == "h3":
            self._in_title = False
        elif tag in ("td", "th") and self._in_cell:
            self._cell["text"] = re.sub(r"\s+", " ", self._cell["text"]).strip()
            self._row.append((tag, self._cell))
            self._in_cell = False
        elif tag == "tr" and self._row is not None:
            if self._row and all(t == "th" for t, _ in self._row):
                self.headers = [c["text"] for _, c in self._row]
            elif self._row:
                self.rows.append([c for _, c in self._row])
            self._row = None
        elif tag == "table":
            self._in_table = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_cell:
            self._cell["text"] += data


def parse_page(html):
    """-> (title, crawlable links, header names, rows of cells {text, href})."""
    p = _Page()
    p.feed(html)
    p.close()
    return re.sub(r"\s+", " ", p.title).strip(), p.links, p.headers, p.rows


def _record_id(href):
    q = parse_qs(urlsplit(href).query)
    return (q.get("id") or [""])[0]


def rows_from_page(html):
    title, _, headers, rows = parse_page(html)
    out = []
    for cells in rows:
        rec = dict.fromkeys(COLUMNS, "")
        rec["group"] = title
        notes = []
        for h, c in zip(headers, cells):
            role = HEADERS.get(h.lower())
            if role:
                rec[role] = c["text"]
            elif c["text"]:
                notes.append(f"{h}: {c['text']}")
        if cells and cells[0]["href"]:
            rec["record_id"] = _record_id(cells[0]["href"])
        rec["strain_id"] = re.sub(r"^FGSC\s*#?\s*", "", rec["strain_id"]).strip()
        rec["notes"] = "; ".join(notes)
        if rec["strain_id"]:
            out.append(rec)
    return out


def crawl(fetcher, start=START, max_pages=400, log=lambda m: None):
    """Breadth-first over category pages; returns merged strain rows (a strain in several categories keeps all its groups)."""
    seen, queue, strains = set(), [start], {}
    while queue and len(seen) < max_pages:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        html = fetcher.get(url)
        _, links, _, _ = parse_page(html)
        for href in links:
            u = urlsplit(urljoin(url, href))
            if u.netloc == urlsplit(BASE).netloc and u.path.rsplit("/", 1)[-1] in CRAWL and "cat" in parse_qs(u.query):
                nxt = f"{BASE}{u.path.rsplit('/', 1)[-1]}?cat={parse_qs(u.query)['cat'][0]}"
                if nxt not in seen:
                    queue.append(nxt)
        for rec in rows_from_page(html):
            old = strains.get(rec["strain_id"])
            if old is None:
                strains[rec["strain_id"]] = rec
            elif rec["group"] and rec["group"] not in old["group"].split("; "):
                old["group"] += "; " + rec["group"]
        log(f"{url}: {len(strains)} strains so far")
    if queue:
        log(f"stopped at max_pages={max_pages}; {len(queue)} pages unvisited")
    return sorted(strains.values(), key=lambda r: (re.sub(r"\d+", "", r["strain_id"]), int((re.search(r"\d+", r["strain_id"]) or [0])[0] or 0), r["strain_id"]))


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="directory for cached pages (e.g. under bench/ or $SCRATCH)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    ap.add_argument("--max-pages", type=int, default=400)
    ap.add_argument("--refresh", action="store_true", help="ignore the cache")
    a = ap.parse_args(argv)
    f = PoliteFetcher(a.cache, delay=a.delay)
    if a.refresh:
        orig = f.get
        f.get = lambda url, refresh=True: orig(url, refresh=True)
    try:
        rows = crawl(f, max_pages=a.max_pages, log=lambda m: print(m, file=sys.stderr))
    except Blocked as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 3
    write_csv(rows, a.out)
    print(f"{len(rows)} strains -> {a.out} ({f.requests} requests)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
