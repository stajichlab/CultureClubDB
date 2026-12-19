"""Shared scraping and parsing utilities for Microbial Culture Collection Ex (University of Ljubljana)."""
import csv
import re
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://catalogue.ex-genebank.com/"

PLACEHOLDERS = {"", "-", "none", "unknown", "n/a", "na", "no data", "not evident"}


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
    """Parse species links from an index page (bt_ex*.html) -> list of (rel_url, species_name, count)."""
    if "href=\"bt/" not in html and "href='bt/" not in html and "bt_ex" not in html and "Catalogue" not in html:
        raise ValueError("no EXF index layout found; page layout may have changed")
    matches = re.findall(r"href=[\"\x27]([^\"]+)[\"\x27]>([^<]+)</a></i>\s*\((\d+)\)", html)
    out = []
    for rel, name, cnt in matches:
        clean_name = re.sub(r"\s+", " ", name).strip()
        out.append((rel.strip(), clean_name, int(cnt)))
    return out


class StrainPageParser(HTMLParser):
    """Parses a species detail page containing one or more taxonomic sections and strain cards."""

    def __init__(self, fallback_name="", prefix="EXF", number_col="exf_number"):
        super().__init__(convert_charrefs=True)
        self.prefix = prefix
        self.number_col = number_col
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
            m_id = re.search(r"\b((?:EXF|EXB|EXA|EXO)-[A-Za-z0-9\-]+)\b", p_str)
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

                sid = re.sub(r"^(?:EX[A-Z])-", "", raw_sid)
                name = self._cur_taxon.get("name", "")
                genus, _, species = name.partition(" ")

                self._cur_strain = {
                    "strain_id": sid,
                    self.number_col: raw_sid,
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


def parse_page(html, fallback_name="", page_name="", record_url="", prefix="EXF", number_col="exf_number"):
    """Parse a single species HTML page -> list of strain dicts."""
    p = StrainPageParser(fallback_name=fallback_name, prefix=prefix, number_col=number_col)
    p.feed(html)
    p.close()
    for rec in p.strains:
        rec["species_page"] = page_name
        rec["record_url"] = record_url
    return p.strains


def crawl_catalogue(fetcher, index_url, prefix="EXF", number_col="exf_number",
                    link_aliases=None, broken_links=None, log=lambda m: None):
    """Crawl a catalogue section (e.g. bt_exf_index.html, bt_exb_index.html, bt_exa_index.html)."""
    link_aliases = link_aliases or {}
    broken_links = broken_links or set()

    log(f"Fetching index from {index_url}...")
    index_html = fetcher.get(index_url)
    species_links = parse_index(index_html)
    log(f"Found {len(species_links)} species links in index")

    strains_by_id = {}
    visited_targets = set()

    for idx, (rel, sp_name, count) in enumerate(species_links):
        if count == 0:
            continue
        if rel in broken_links:
            log(f"Skipping known broken link: {rel}")
            continue

        target = link_aliases.get(rel, rel)
        quoted_target = urllib.parse.quote(target)
        url = urllib.parse.urljoin(BASE, quoted_target)
        page_name = target.replace("bt/", "")

        if target in visited_targets:
            continue
        visited_targets.add(target)

        try:
            html = fetcher.get(url)
        except Exception as e:
            log(f"Warning: failed to fetch {url}: {e}")
            continue

        strains = parse_page(html, fallback_name=sp_name, page_name=page_name,
                             record_url=url, prefix=prefix, number_col=number_col)
        for s in strains:
            sid = s["strain_id"]
            if sid not in strains_by_id:
                strains_by_id[sid] = s
            else:
                first = strains_by_id[sid]
                for k, v in s.items():
                    if not first.get(k) and v:
                        first[k] = v

        if (idx + 1) % 100 == 0 or (idx + 1) == len(species_links):
            log(f"Processed {idx + 1}/{len(species_links)} species pages ({len(strains_by_id)} strains so far)")

    return list(strains_by_id.values())


def write_csv(rows, path, columns):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=sort_key))
