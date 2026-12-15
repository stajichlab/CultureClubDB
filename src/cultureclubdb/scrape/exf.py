"""Microbial Culture Collection Ex (https://www.ex-genebank.com/index.php/en/fungi-2) -> collections/exf/exf.csv.

The catalog at https://www.ex-genebank.com/index.php/en/fungi-2 embeds an index page of extremophilic fungi
from the University of Ljubljana, Biotechnical Faculty (EXF): https://catalogue.ex-genebank.com/bt_exf_index.html .
The index lists ~700 species, each linking to a detail page under https://catalogue.ex-genebank.com/bt/ with strain
cards showing EXF number, biosafety level, type status, collector/date, isolation source, locality, and sample.

Pages are fetched politely (cached under --cache, 1.5 s delay by default) and parsed into a unified CSV.

    python -m cultureclubdb.scrape exf --cache CACHEDIR --out collections/exf/exf.csv [--delay 1.5] [--refresh]
"""
import argparse
import csv
import re
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

from .http import Blocked, PoliteFetcher

BASE = "https://catalogue.ex-genebank.com/"
INDEX_URL = BASE + "bt_exf_index.html"

COLUMNS = [
    "strain_id",
    "exf_number",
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

PLACEHOLDERS = {"", "-", "none", "unknown", "n/a", "na", "no data", "not evident"}

# Two lowercase links in the index correspond to capitalized files on the server:
LINK_ALIASES = {
    "bt/unidentified_.html": "bt/Unidentified_.html",
    "bt/unidentified_sp..html": "bt/Unidentified_sp..html",
}


def clean_val(val):
    if not val:
        return ""
    v = re.sub(r"\s+", " ", str(val)).strip()
    return "" if v.lower() in PLACEHOLDERS else v


def sort_key(rec):
    sid = rec.get("strain_id", "")
    parts = re.split(r"(\d+)", sid)
    return [int(p) if p.isdigit() else p for p in parts]


def parse_index(html):
    """Parse species links from bt_exf_index.html -> list of (rel_url, species_name, count)."""
    if "bt_exf_index" not in html and "Fungi" not in html and "href=\"bt/" not in html and "href='bt/" not in html:
        raise ValueError("no EXF index layout found; page layout may have changed")
    matches = re.findall(r"href=[\"\x27]([^\"]+)[\"\x27]>([^<]+)</a></i>\s*\((\d+)\)", html)
    out = []
    for rel, name, cnt in matches:
        clean_name = re.sub(r"\s+", " ", name).strip()
        out.append((rel.strip(), clean_name, int(cnt)))
    return out


class StrainPageParser(HTMLParser):
    """Parses a species detail page containing one or more taxonomic sections and strain cards."""

    def __init__(self, fallback_name=""):
        super().__init__(convert_charrefs=True)
        self.strains = []
        self._cur_taxon = {"name": fallback_name, "full_name": fallback_name}
        self._cur_strain = None
        self._in_h3 = False
        self._in_i_in_h3 = False
        self._h3_text = []
        self._h3_i_text = []
        self._in_p = False
        self._p_text = []
        self._in_td = False
        self._td_is_label = False
        self._cur_label = ""
        self._td_text = []

    def handle_starttag(self, tag, attrs):
        if tag == "h3":
            self._in_h3 = True
            self._h3_text = []
            self._h3_i_text = []
        elif tag == "i" and self._in_h3:
            self._in_i_in_h3 = True
        elif tag == "p":
            self._in_p = True
            self._p_text = []
        elif tag == "td":
            self._in_td = True
            self._td_text = []
        elif tag == "i" and self._in_td:
            self._td_is_label = True

    def handle_endtag(self, tag):
        if tag == "h3":
            self._in_h3 = False
            raw_h3 = clean_val("".join(self._h3_text))
            italic = clean_val("".join(self._h3_i_text))
            self._cur_taxon = {"name": italic or raw_h3, "full_name": raw_h3}
        elif tag == "i" and self._in_h3:
            self._in_i_in_h3 = False
        elif tag == "p":
            self._in_p = False
            p_str = clean_val("".join(self._p_text))
            m_id = re.search(r"\b((?:EXF|EXB)-[A-Za-z0-9\-]+)\b", p_str)
            if m_id:
                raw_sid = m_id.group(1)
                bsl = ""
                m_bsl = re.search(r"Biosafety\s*[lL]evel:\s*(\d+)", p_str)
                if m_bsl:
                    bsl = m_bsl.group(1)
                status = ""
                m_stat = re.search(r"Taxonomic\s*status:\s*([A-Za-z]+)", p_str)
                if m_stat:
                    status = m_stat.group(1)

                sid = re.sub(r"^(EXF|EXB)-", "", raw_sid)
                name = self._cur_taxon.get("name", "")
                genus, _, species = name.partition(" ")

                self._cur_strain = {
                    "strain_id": sid,
                    "exf_number": raw_sid,
                    "name": name,
                    "genus": genus.strip(),
                    "species": species.strip(),
                    "full_name": self._cur_taxon.get("full_name", ""),
                    "biosafety_level": bsl,
                    "taxonomic_status": status,
                    "collected_by_date": "",
                    "isolation_source": "",
                    "locality": "",
                    "sample": "",
                    "species_page": "",
                    "record_url": "",
                }
                self.strains.append(self._cur_strain)
        elif tag == "td":
            self._in_td = False
            td_val = clean_val("".join(self._td_text))
            if self._td_is_label:
                self._cur_label = td_val
                self._td_is_label = False
            else:
                if self._cur_strain and self._cur_label:
                    lbl = self._cur_label.lower()
                    if "collected" in lbl:
                        self._cur_strain["collected_by_date"] = td_val
                    elif "isolation" in lbl:
                        self._cur_strain["isolation_source"] = td_val
                    elif "locality" in lbl:
                        self._cur_strain["locality"] = td_val
                    elif "sample" in lbl:
                        self._cur_strain["sample"] = td_val
                    self._cur_label = ""

    def handle_data(self, data):
        if self._in_h3:
            self._h3_text.append(data)
            if self._in_i_in_h3:
                self._h3_i_text.append(data)
        if self._in_p:
            self._p_text.append(data)
        if self._in_td:
            self._td_text.append(data)


def parse_page(html, fallback_name="", page_name="", record_url=""):
    """Parse a single species HTML page -> list of strain dicts."""
    p = StrainPageParser(fallback_name=fallback_name)
    p.feed(html)
    p.close()
    for rec in p.strains:
        rec["species_page"] = page_name
        rec["record_url"] = record_url
    return p.strains


def crawl(fetcher, index_url=INDEX_URL, log=lambda m: None):
    """Crawl the EXF catalog: fetch index, fetch each species page, merge strain rows."""
    log(f"Fetching EXF index from {index_url}...")
    index_html = fetcher.get(index_url)
    species_links = parse_index(index_html)
    log(f"Found {len(species_links)} species links in index")

    strains_by_id = {}
    visited_targets = set()

    for idx, (rel, sp_name, count) in enumerate(species_links):
        if count == 0:
            continue
        target = LINK_ALIASES.get(rel, rel)
        quoted_target = urllib.parse.quote(target)
        url = urllib.parse.urljoin(BASE, quoted_target)
        page_name = target.replace("bt/", "")

        # If multiple index entries point to the same file (e.g. casing alias), don't duplicate parse
        if target in visited_targets:
            continue
        visited_targets.add(target)

        html = fetcher.get(url)
        strains = parse_page(html, fallback_name=sp_name, page_name=page_name, record_url=url)
        for s in strains:
            sid = s["strain_id"]
            if sid not in strains_by_id:
                strains_by_id[sid] = s
            else:
                # Merge missing fields
                first = strains_by_id[sid]
                for k, v in s.items():
                    if not first.get(k) and v:
                        first[k] = v

        if (idx + 1) % 100 == 0 or (idx + 1) == len(species_links):
            log(f"Processed {idx + 1}/{len(species_links)} species pages ({len(strains_by_id)} strains so far)")

    return list(strains_by_id.values())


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
        print("no strain records found; check index or connectivity", file=sys.stderr)
        return 2

    write_csv(rows, a.out)
    print(f"Wrote {len(rows)} strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
