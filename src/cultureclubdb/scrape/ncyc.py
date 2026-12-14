"""NCYC (National Collection of Yeast Cultures, Norwich, UK) strain catalogue -> collections/ncyc/ncyc.csv.

The catalogue at https://www.ncyc.co.uk/strains is an ASP.NET page: 50 strains per page, paged by "postback" links. Each page
is fetched the way the site's own pager does it: a GET starts a session (cookies kept), then each next page is a POST that
carries the current page's hidden state and the pager link's event target. Requests are polite (robots.txt checked, 1.5 s
between requests, responses cached under --cache). A block (403, 429, 503, a bot challenge) stops the crawl; nothing is
retried around it.

    python -m cultureclubdb.scrape ncyc --cache CACHEDIR --out collections/ncyc/ncyc.csv [--refresh]

About 82 pages. Run it on the HPCC (jobs/scrape_collection.sh ncyc). The site's own count ("4065 item(s) were found") is checked:
if the pages do not add up to it, nothing is written.
"""
import argparse
import csv
import http.cookiejar
import math
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from cultureclubdb.scrape.http import USER_AGENT, Blocked, PoliteFetcher

URL = "https://www.ncyc.co.uk/strains"
PAGE_SIZE = 50
COLUMNS = ["strain_id", "name", "habitat", "depositor", "deposit_date", "record_url"]
LABELS = {"habitat": "habitat", "depositor": "depositor", "deposit date": "deposit_date"}
PLACEHOLDERS = {"", "unknown", "n/a", "na", "-"}


def _text(s):
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"&nbsp;|&#160;", " ", s).replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
    return re.sub(r"\s+", " ", s).strip()


def _clean(v):
    return "" if v.lower() in PLACEHOLDERS else v


def parse_items(html):
    """The strain records on one results page. Each item is a <div class="listItem"> with an <h2> (NCYC number, name) and labelled <p>s."""
    recs = []
    for part in re.split(r'<div class="listItem', html)[1:]:
        m = re.search(r'<h2><span><a href="([^"]+)">\s*NCYC\s*(\d+)\s*</a></span>(.*?)</h2>', part, flags=re.S)
        if not m:
            continue
        rec = {"strain_id": f"NCYC-{m.group(2)}", "name": _clean(_text(m.group(3))), "habitat": "", "depositor": "", "deposit_date": "",
               "record_url": "https://www.ncyc.co.uk" + m.group(1)}
        for label, value in re.findall(r"<p><span>([^<]+?):</span>(.*?)</p>", part, flags=re.S):
            role = LABELS.get(_text(label).rstrip(":").lower())
            if role:
                rec[role] = _clean(_text(value))
        recs.append(rec)
    return recs


def parse_total(html):
    """The total from the paging line ("Items 1 to 50 of 4065") or the summary ("4065 item(s) were found")."""
    m = (re.search(r"Items\s*<strong>\s*\d+\s*to\s*\d+\s*</strong>\s*of\s*<strong>\s*([\d,]+)", html)
         or re.search(r"<strong>\s*([\d,]+)\s*item\(s\)\s*</strong>\s*were found", html))
    if not m:
        raise RuntimeError("no item count on the results page; the page layout may have changed")
    return int(m.group(1).replace(",", ""))


def pager_links(html):
    """(postback target, link text) for every pager link on the page."""
    return [(t, _text(x)) for t, x in re.findall(r"__doPostBack\(&#39;([^&]+?)&#39;,&#39;&#39;\)[^>]*>(.*?)</a>", html, flags=re.S)
            if "repPages" in t]


def hidden_state(html):
    """Every named input of the form except buttons and unchecked boxes; this is what the page posts back."""
    state = {}
    for m in re.finditer(r"<input([^>]*)>", html):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        name = attrs.get("name")
        if not name or attrs.get("type", "text") in ("submit", "button", "image", "file"):
            continue
        if attrs.get("type") in ("checkbox", "radio") and "checked" not in m.group(1):
            continue
        state[name] = attrs.get("value", "")
    return state


def _opener_pair():
    """A cookie-aware GET and POST for the ASP.NET session, sending the project's identifying User-Agent."""
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def send(req):
        try:
            with op.open(req, timeout=60) as r:
                return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read() or b""

    def get(url):
        return send(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))

    def post(url, form):
        body = urllib.parse.urlencode(form).encode()
        return send(urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT,
                                                                    "Content-Type": "application/x-www-form-urlencoded"}))
    return get, post


def crawl(fetcher):
    """All strains. The first page is a GET; each later page is a postback from the page before it."""
    html = fetcher.get(URL, refresh=True)                    # fresh GET: starts the session the postbacks need
    total = parse_total(html)
    pages = math.ceil(total / PAGE_SIZE)
    by_id, seen = {}, 0
    current = html
    for n in range(1, pages + 1):
        if n > 1:
            targets = [t for t, text in pager_links(current) if text == str(n)]
            if not targets:
                raise RuntimeError(f"page {n} is not in the pager of page {n - 1}; the pager may have changed. Not writing a partial list.")
            form = hidden_state(current)
            form["__EVENTTARGET"], form["__EVENTARGUMENT"] = targets[0], ""
            current = fetcher.post_text(URL, form)
        recs = parse_items(current)
        if not recs:
            raise RuntimeError(f"page {n} had no strain records; the page layout may have changed")
        seen += 1
        for r in recs:
            by_id.setdefault(r["strain_id"], r)
    if len(by_id) != total:
        raise RuntimeError(f"collected {len(by_id)} strains from {seen} pages but the site reports {total}; not writing a partial list")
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
    ap.add_argument("--refresh", action="store_true", help="ignore cached postback responses and request them again")
    ap.add_argument("--delay", type=float, default=1.5)
    a = ap.parse_args(argv)
    get, post = _opener_pair()
    f = PoliteFetcher(a.cache, delay=a.delay, opener=lambda url: get(url), post_opener=lambda url, form: post(url, form))
    if a.refresh:
        for old in Path(a.cache).glob("*.html"):
            old.unlink()
    try:
        rows = crawl(f)
    except Blocked as e:
        print(str(e), file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 2
    write_csv(rows, a.out)
    print(f"{len(rows)} strains ({f.requests} requests) -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
