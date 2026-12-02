"""CZEUM (https://czeum.herb.lsa.umich.edu/search-collection/) from a page saved by hand as .mhtml -> collections/czeum/czeum.csv.

The site sits behind a Cloudflare bot challenge, so it is never fetched here. Instead a person opens the search page in a
browser (it lists every record as a card), saves it as MHTML, and this reads that file. Only the HTML part is parsed; the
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
PLACEHOLDERS = {"", "no data", "not evident", "na", "n/a", "unknown", "none"}   # the site writes these for an empty field
LABELS = {"genus": "genus", "species": "species", "order": "order", "substrate/host": "substrate", "collector": "collector", "country": "country"}


def html_from_mhtml(path):
    """The main text/html part of an MHTML file (the first one)."""
    with open(path, "rb") as fh:
        msg = email.message_from_binary_file(fh, policy=email.policy.default)
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
    raise ValueError(f"{path}: no text/html part (is this an MHTML save of the search page?)")


class _Cards(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards, self._cur, self._li = [], None, 0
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
            self._cur["strain_id"] = self._text.strip()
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
    p = _Cards()
    p.feed(html)
    p.close()
    rows, seen = [], {}
    for c in p.cards:
        rec = {k: c.get(k, "") for k in COLUMNS}
        rec["record_id"] = rec["record_id"] or rec["strain_id"]
        rec["name"] = " ".join(x for x in (rec["genus"], rec["species"]) if x)
        if not rec["strain_id"]:
            continue
        if rec["strain_id"] in seen:                       # same card listed twice: keep the first, fill gaps
            first = seen[rec["strain_id"]]
            for k, v in rec.items():
                first[k] = first[k] or v
            continue
        seen[rec["strain_id"]] = rec
        rows.append(rec)
    return rows, len(p.cards)


def write_csv(rows, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (re.sub(r"\d+", "", r["strain_id"]), int((re.search(r"\d+", r["strain_id"]) or ["0"])[0]), r["strain_id"])))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mhtml", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows, n_cards = parse_cards(html_from_mhtml(a.mhtml))
    if not rows:
        print("no strain cards found; was the page saved after the results had loaded?", file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{n_cards} cards, {len(rows)} distinct strains -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
