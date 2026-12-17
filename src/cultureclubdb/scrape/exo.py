"""Microbial Culture Collection Ex - Algae (https://www.ex-genebank.com/index.php/en/algae) -> collections/exo/exo.csv.

The catalog at https://www.ex-genebank.com/index.php/en/algae lists the extremophilic algae strains
from the University of Ljubljana, Biotechnical Faculty (EXO): Dunaliella, Klebsormidium, and Prototheca.
Strain cards show EXO number, taxon name with authority, collector/date, isolation source, and locality.

The page is fetched politely (cached under --cache) and parsed into a unified CSV.

    python -m cultureclubdb.scrape exo --cache CACHEDIR --out collections/exo/exo.csv [--delay 1.5] [--refresh]
"""
import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

from .http import Blocked, PoliteFetcher
from .ex_common import clean_val, sort_key

PAGE_URL = "https://www.ex-genebank.com/index.php/en/algae"

COLUMNS = [
    "strain_id",
    "exo_number",
    "name",
    "genus",
    "species",
    "full_name",
    "biosafety_level",
    "taxonomic_status",
    "collected_by_date",
    "isolation_source",
    "locality",
    "sample",
    "species_page",
    "record_url",
]


class AlgaePageParser(HTMLParser):
    """Parses https://www.ex-genebank.com/index.php/en/algae article body."""

    def __init__(self, record_url=PAGE_URL):
        super().__init__(convert_charrefs=True)
        self.record_url = record_url
        self.strains = []
        self._cur_name = ""
        self._cur_full = ""
        self._cur_strain = None
        self._in_p = False
        self._p_text = []
        self._in_td = False
        self._td_is_label = False
        self._cur_label = ""
        self._td_text = []

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self._in_p = True
            self._p_text = []
        elif tag == "td":
            self._in_td = True
            self._td_text = []
        elif tag == "em" and self._in_td:
            self._td_is_label = True

    def handle_endtag(self, tag):
        if tag == "p":
            self._in_p = False
            raw = clean_val("".join(self._p_text))
            m_id = re.search(r"\bEXO-(\d+)\b", raw)
            if m_id:
                sid = m_id.group(1)
                genus, _, sp = self._cur_name.partition(" ")
                self._cur_strain = {
                    "strain_id": sid,
                    "exo_number": f"EXO-{sid}",
                    "name": self._cur_name,
                    "genus": genus.strip(),
                    "species": sp.strip(),
                    "full_name": self._cur_full,
                    "biosafety_level": "1",
                    "taxonomic_status": "",
                    "collected_by_date": "",
                    "isolation_source": "",
                    "locality": "",
                    "sample": "",
                    "species_page": "algae",
                    "record_url": self.record_url,
                }
                self.strains.append(self._cur_strain)
            elif not self._in_td and raw and raw not in ("ALGAE", "Algae"):
                words = raw.split()
                if len(words) >= 2 and words[0][0].isupper() and words[1][0].islower():
                    self._cur_name = f"{words[0]} {words[1]}"
                    self._cur_full = raw

        elif tag == "td":
            self._in_td = False
            val = clean_val("".join(self._td_text))
            if self._td_is_label:
                self._cur_label = val.lower()
                self._td_is_label = False
            else:
                if self._cur_strain and self._cur_label:
                    if "collected" in self._cur_label:
                        self._cur_strain["collected_by_date"] = val
                    elif "isolation" in self._cur_label:
                        self._cur_strain["isolation_source"] = val
                    elif "locality" in self._cur_label:
                        self._cur_strain["locality"] = val
                    elif "sample" in self._cur_label:
                        self._cur_strain["sample"] = val
                    self._cur_label = ""

    def handle_data(self, data):
        if self._in_p:
            self._p_text.append(data)
        if self._in_td:
            self._td_text.append(data)


def parse_algae(html, url=PAGE_URL):
    if "EXO-" not in html:
        raise ValueError("no EXO strain IDs found; algae page layout may have changed")
    p = AlgaePageParser(record_url=url)
    p.feed(html)
    p.close()
    return p.strains


def crawl(fetcher, url=PAGE_URL, log=lambda m: None):
    log(f"Fetching algae page from {url}...")
    html = fetcher.get(url)
    strains = parse_algae(html, url=url)
    log(f"Found {len(strains)} algae strains")
    return strains


def write_csv(rows, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=sort_key))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="cache directory for downloaded HTML pages")
    ap.add_argument("--out", required=True, help="output CSV path")
    ap.add_argument("--delay", type=float, default=1.5, help="polite delay between requests (default: 1.5s)")
    ap.add_argument("--refresh", action="store_true", help="ignore cache and re-download pages")
    a = ap.parse_args(argv)

    f = PoliteFetcher(a.cache, delay=a.delay)
    try:
        rows = crawl(f, log=lambda m: print(m, file=sys.stderr))
    except Blocked as e:
        print(f"crawl blocked: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"crawl failed: {e}", file=sys.stderr)
        return 2

    if not rows:
        print("no strain records found; check page or connectivity", file=sys.stderr)
        return 2

    write_csv(rows, a.out)
    print(f"Wrote {len(rows)} strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
