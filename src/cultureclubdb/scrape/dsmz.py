"""DSMZ (Leibniz Institute DSMZ, Braunschweig) fungi and yeast catalogue -> collections/dsmz/dsmz.csv.

The catalogue page (https://www.dsmz.de/collection/catalogue/microorganisms/catalogue/fungi) loads its product list with a POST
to the site's own search endpoint, one page of 10 products at a time (the "offset" is the page index). This module makes the same
requests, politely: robots.txt is checked, 1.5 s between requests, every response is cached under --cache, and a block (403, 429,
503, a bot challenge or a non-JSON answer) stops the crawl. Nothing is retried around a block.

    python -m cultureclubdb.scrape dsmz --cache CACHEDIR --out collections/dsmz/dsmz.csv [--refresh]

The crawl is about 300 requests; run it on the HPCC (jobs/scrape_collection.sh dsmz), not on the laptop.
The site's product-group code for "Fungi & Yeasts" is 6 and is sent as the filter; the endpoint's `type` value is the
one the catalogue page carries (ajaxUri). If either changes, the crawl fails loudly rather than returning a partial list.
"""
import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from cultureclubdb.scrape.http import Blocked, PoliteFetcher

BASE = "https://www.dsmz.de"
ENDPOINT = BASE + "/collection/catalogue/microorganisms/catalogue?type=2601231117"
PRODUCT_GROUP_FUNGI = "6"                         # "Fungi & Yeasts" in the catalogue's filter
JS_LIB = "jsLib_1333"                              # the catalogue widget instance on the page (its name is part of the request)
COLUMNS = ["strain_id", "name", "synonym_names", "strain_designation", "other_numbers", "product_group", "record_url"]
FIELD_ROLES = {"strain designation": "strain_designation", "other collection no": "other_numbers"}


class _Products(HTMLParser):
    """One record per <div class="product">: name and link from .name, DSM number, product group, labelled properties."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.products = []
        self._cur = None          # the record being built
        self._depth = 0           # div nesting inside the current product
        self._capture = None      # which text we are collecting
        self._label = None
        self._text = []
        self._field = None        # property role for the value that follows

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "div" and "product" in cls and "product-details" not in cls:
            self._cur = {"strain_id": "", "name": "", "strain_designation": "", "other_numbers": "", "product_group": "", "record_url": ""}
            self._depth = 1
            self.products.append(self._cur)
            return
        if self._cur is None:
            return
        if tag == "div":
            self._depth += 1
            if "name" in cls:
                self._capture = "name"
            elif "product-group" in cls:
                self._capture = "product_group"
            elif "dsm-no" in cls:
                self._capture = "dsm_no"
            elif "label" in cls:
                self._capture = "label"
            elif "value" in cls:
                self._capture = "value"
            if self._capture:
                self._text = []
        elif tag == "a" and self._capture == "name" and a.get("href"):
            self._cur["record_url"] = a["href"] if a["href"].startswith("http") else BASE + a["href"]

    def handle_endtag(self, tag):
        if self._cur is None:
            return
        if tag == "div":
            if self._capture:
                text = re.sub(r"\s+", " ", "".join(self._text)).strip()
                if self._capture == "name":
                    self._cur["name"] = text
                elif self._capture == "product_group":
                    self._cur["product_group"] = text
                elif self._capture == "dsm_no":
                    self._cur["strain_id"] = re.sub(r"\s+", "-", text)          # "DSM 714" -> "DSM-714"
                elif self._capture == "label":
                    self._field = FIELD_ROLES.get(text.lower())
                elif self._capture == "value":
                    if self._field:
                        self._cur[self._field] = "" if text.lower() in ("", "unknown", "n/a", "-") else text
                    self._field = None
                self._capture = None
            self._depth -= 1
            if self._depth == 0:
                self._cur = None

    def handle_data(self, data):
        if self._capture:
            self._text.append(data)


def parse_results(fragment):
    """-> (records, pages_seen): the product cards of one result page, and the page offsets the pager lists."""
    p = _Products()
    p.feed(fragment)
    p.close()
    recs = [r for r in p.products if r["strain_id"]]
    offsets = [int(x) for x in re.findall(r"setOffset\((\d+)", fragment)]
    return recs, offsets


def parse_total(header):
    """The header reads like '2.934 products' (German thousands separator)."""
    m = re.search(r"([\d.,]+)\s*products", header or "")
    if not m:
        raise RuntimeError(f"no product count in header {header!r}; the page layout may have changed")
    return int(re.sub(r"\D", "", m.group(1)))


def crawl(fetcher):
    """Every product in the fungi group, one row per DSM number. Raises if the product count and the site's total disagree."""
    def page(offset):
        form = {"controller": "user_dsmz_catalogue_products", "action": "getResults",
                "data[filter][product_group]": PRODUCT_GROUP_FUNGI, "data[filter][search_term]": "",
                "data[offset]": str(offset), "data[jsLib]": JS_LIB}
        data = fetcher.post_json(ENDPOINT, form)
        if not data.get("success"):
            raise RuntimeError(f"endpoint answered success=false at offset {offset}; the search form may have changed")
        return data["data"]

    first = page(0)
    total = parse_total(first["header"])
    _, offsets = parse_results(first["browser"] + first["results"])
    last = max(offsets) if offsets else 0
    by_id, seen_pages, products = {}, 0, 0
    for off in range(0, last + 1):
        data = first if off == 0 else page(off)
        recs, _ = parse_results(data["results"])
        seen_pages += 1
        for r in recs:
            products += 1
            if r["strain_id"] not in by_id:
                by_id[r["strain_id"]] = {**r, "synonym_names": ""}
            elif r["name"] and r["name"] != by_id[r["strain_id"]]["name"]:
                # the same DSM number can be listed under a second taxonomic name: keep it as a synonym, one row per strain
                syn = by_id[r["strain_id"]]["synonym_names"].split("; ") if by_id[r["strain_id"]]["synonym_names"] else []
                if r["name"] not in syn:
                    by_id[r["strain_id"]]["synonym_names"] = "; ".join(syn + [r["name"]])
    if products != total:
        raise RuntimeError(f"collected {products} products from {seen_pages} pages but the site reports {total}; "
                           "not writing a partial list")
    return sorted(by_id.values(), key=lambda r: int(re.sub(r"\D", "", r["strain_id"]) or 0))


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="directory for cached responses (purgeable)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--refresh", action="store_true", help="ignore the cache and request every page again")
    ap.add_argument("--delay", type=float, default=1.5)
    a = ap.parse_args(argv)
    f = PoliteFetcher(a.cache, delay=a.delay)
    if a.refresh:
        for old in Path(a.cache).glob("*.json"):
            old.unlink()
    try:
        rows = crawl(f)
    except Blocked as e:
        print(str(e), file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    if not rows:
        print("no products found", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} products ({f.requests} requests) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
