"""CZEUM (https://czeum.herb.lsa.umich.edu/search-collection/) from a page saved by hand as .mhtml or .html -> collections/czeum/czeum.csv.

The site sits behind a Cloudflare bot challenge (HTTP 403), so it is not fetched directly. Instead a person opens the search page in a
browser (it lists every record as a card), saves it as MHTML or HTML, and this reads that file. Only the HTML part is parsed; the
embedded images are ignored. Each card gives: id, genus, species, order, substrate/host, collector, country.
"""
import argparse
import csv
import email
import email.policy
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

COLUMNS = ["strain_id", "record_id", "name", "genus", "species", "order", "substrate", "collector", "country"]
PLACEHOLDERS = {"", "no data", "not evident", "na", "n/a", "unknown", "none", "-"}   # the site writes these for an empty field
LABELS = {"genus": "genus", "species": "species", "order": "order", "substrate/host": "substrate", "collector": "collector", "country": "country"}


def html_from_file(path):
    """The main text/html content of an MHTML or HTML file."""
    p = Path(path)
    content = p.read_bytes()
    if b"multipart/" in content[:2000] or b"MIME-Version:" in content[:2000] or p.suffix.lower() == ".mhtml":
        msg = email.message_from_bytes(content, policy=email.policy.default)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        raise ValueError(f"{path}: no text/html part (is this an MHTML save of the search page?)")
    return content.decode("utf-8", "replace")


html_from_mhtml = html_from_file


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards, self._cur = [], None
        self._in_h2 = self._in_p = False
        self._text = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "li" and "card-detail" in (a.get("class") or ""):
            self._cur = {"strain_id": "", "record_id": ""}
            self.cards.append(self._cur)
        elif self._cur is not None:
            if tag == "a" and a.get("href") and "recordid=" in a["href"]:
                self._cur["record_id"] = (parse_qs(urlsplit(a["href"]).query).get("recordid") or [""])[0]
            elif tag == "h2":
                self._in_h2, self._text = True, ""
            elif tag == "p":
                self._in_p, self._text = True, ""

    def handle_endtag(self, tag):
        if self._cur is None:
            return
        if tag == "h2" and self._in_h2:
            self._cur["strain_id"] = re.sub(r"\s+", " ", self._text).strip()
            self._in_h2 = False
        elif tag == "p" and self._in_p:
            k, _, v = self._text.partition(":")
            role = LABELS.get(k.strip().lower())
            if role:
                v = re.sub(r"\s+", " ", v).strip()
                self._cur[role] = "" if v.lower() in PLACEHOLDERS else v
            self._in_p = False

    def handle_data(self, data):
        if self._in_h2 or self._in_p:
            self._text += data


def parse_cards(html):
    if "card-detail" not in html and "gallery_ul" not in html and "display-gallery" not in html and "galleryForm" not in html:
        raise ValueError("no CZEUM card or gallery layout found; page layout may have changed")
    p = _Cards()
    p.feed(html)
    p.close()
    rows, seen = [], {}
    for c in p.cards:
        rec = {k: c.get(k, "") for k in COLUMNS}
        rec["record_id"] = rec["record_id"] or rec["strain_id"]
        rec["name"] = " ".join(x for x in (rec["genus"], rec["species"]) if x)
        if not rec["strain_id"] or "{{" in rec["strain_id"]:
            continue
        if rec["strain_id"] in seen:                       # same card listed twice: keep the first, fill gaps
            first = seen[rec["strain_id"]]
            for k, v in rec.items():
                first[k] = first[k] or v
            continue
        seen[rec["strain_id"]] = rec
        rows.append(rec)
    return rows, len(p.cards)


def sort_key(r):
    return (re.sub(r"\d+", "", r["strain_id"]), int((re.search(r"\d+", r["strain_id"]) or ["0"])[0]), r["strain_id"])


def merge(record_lists):
    """Fold records for the same strain (from different files or cards) into one, first non-empty value wins."""
    by_id = {}
    for recs in record_lists:
        for r in recs:
            sid = r["strain_id"]
            if sid in by_id:
                first = by_id[sid]
                for k in COLUMNS:
                    first[k] = first[k] or r.get(k, "")
            else:
                by_id[sid] = dict(r)
    return list(by_id.values())


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=sort_key))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mhtml", nargs="+", required=True, help="one or more saved .mhtml or .html files")
    ap.add_argument("--out", required=True, help="output CSV path")
    a = ap.parse_args(argv)
    lists, n_cards = [], 0
    for f in a.mhtml:
        try:
            rows, n = parse_cards(html_from_file(f))
        except ValueError as e:
            print(f"{f}: {e}", file=sys.stderr)
            return 2
        lists.append(rows)
        n_cards += n
    merged = merge(lists)
    if not merged:
        print("no strain cards found; was the page saved after the results had loaded?", file=sys.stderr)
        return 2
    write_csv(merged, a.out)
    print(f"{n_cards} cards, {len(merged)} distinct strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
