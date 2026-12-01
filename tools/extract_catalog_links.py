#!/usr/bin/env python3
"""Print `label<TAB>url` for the .xlsx catalog links on the NRRL landing page.

Links are matched by link text, not filename (dated folders and a filename typo change between releases).
Usage: extract_catalog_links.py landing.html [--base URL]
"""
import argparse
import re
import sys
from html.parser import HTMLParser
from urllib.parse import urljoin

LABELS = ("Fungi Catalog", "Prokaryote Catalog", "Patent Catalog")


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None
        self.text = []
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.text = []

    def handle_data(self, data):
        if self.href is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.found.append((" ".join("".join(self.text).split()), self.href))
            self.href = None


def extract(html, base="https://apps.ars.usda.gov/nrrl/"):
    p = _Links()
    p.feed(html)
    out = []
    for label in LABELS:
        hits = [urljoin(base, h) for t, h in p.found
                if re.search(re.escape(label), t, re.I) and h.lower().split("?")[0].endswith(".xlsx")]
        if len(set(hits)) != 1:
            raise SystemExit(f"expected exactly one .xlsx link for {label!r}, found {sorted(set(hits))}")
        out.append((label, hits[0]))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--base", default="https://apps.ars.usda.gov/nrrl/")
    a = ap.parse_args()
    with open(a.html, encoding="utf-8", errors="replace") as fh:
        for label, url in extract(fh.read(), a.base):
            print(f"{label}\t{url}")
