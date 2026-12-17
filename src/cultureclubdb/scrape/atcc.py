"""ATCC (American Type Culture Collection) mycology catalogue -> collections/atcc/atcc.csv.

The catalogue at https://www.atcc.org/microbe-products/mycology searches fungal strains and products via ATCC's Coveo for
Sitecore REST endpoint. The index contains 53,000+ fungal products (cultures, freeze-dried vials, genomic DNA, knockout
collections).

Because Coveo enforces a maximum window of 5,000 results per query (firstResult < 5000), a single flat paginated query
cannot retrieve the full catalog. This module partitions the search space by Sitecore path prefixes (57 buckets, each under
4,500 records), querying each bucket with polite caching and deduplication.

    python -m cultureclubdb.scrape atcc --cache CACHEDIR --out collections/atcc/atcc.csv [--limit N] [--delay 1.5] [--refresh]

Run full crawls on the HPCC (jobs/scrape_collection.sh atcc).
"""
import argparse
import csv
import html as htmllib
import re
import sys
from pathlib import Path

from cultureclubdb.scrape.http import Blocked, PoliteFetcher

BASE_URL = "https://www.atcc.org/microbe-products/mycology"
SEARCH_URL = (
    "https://www.atcc.org/coveo/rest/search/v2"
    "?sitecoreItemUri=sitecore%3A%2F%2Fweb%2F%7BE1C8F762-E947-49FB-89A5-22DD9AB01040%7D%3Flang%3Den%26amp%3Bver%3D4"
    "&siteName=ATCC"
)

BASE_AQ = (
    "(NOT @unavailablecountries=US) (@productz32xcategory=\"Fungi\") "
    "((@dynewcontenttype<>unknown NOT @z95xtemplate==(ADB6CA4F03EF4F47B9AC9CE2BA53FF97,FE5DD82648C6436DB87A7C4210C7413B))) "
    "((@z95xpath=16700BEF98DC4C4999E766AE582CBDFA @z95xid<>16700BEF98DC4C4999E766AE582CBDFA))"
)
BASE_CQ = '(@z95xlanguage==en) (@z95xlatestversion==1) (@source=="Coveo_web_index - ATCC-9.3-PROD")'

COLUMNS = [
    "strain_id",
    "name",
    "strain_designation",
    "type_strain",
    "biosafety_level",
    "product_format",
    "product_type",
    "depositor",
    "isolation_source",
    "country",
    "derived_from",
    "record_url",
]

PLACEHOLDERS = {"", "-", "unknown", "n/a", "na", "none", "no data", "null", "undefined"}

# The 57 path prefix buckets that cover all 53,000+ fungal products without hitting Coveo's 5,000 pagination cap.
BUCKET_PATHS = [
    "*/products/1/*",
    "*/products/2/0/*", "*/products/2/1/*", "*/products/2/2/*", "*/products/2/3/*",
    "*/products/2/4/*", "*/products/2/5/*", "*/products/2/6/*", "*/products/2/7/*", "*/products/2/8/*",
    "*/products/3/*",
    "*/products/4/0/0/0/*", "*/products/4/0/0/1/*", "*/products/4/0/0/2/*", "*/products/4/0/0/3/*",
    "*/products/4/0/0/4/*", "*/products/4/0/0/5/*", "*/products/4/0/0/6/*", "*/products/4/0/0/7/*",
    "*/products/4/0/1/*",
    "*/products/4/0/2/0/*", "*/products/4/0/2/1/*", "*/products/4/0/2/2/*", "*/products/4/0/2/3/*",
    "*/products/4/0/2/4/*", "*/products/4/0/2/5/*", "*/products/4/0/2/6/*", "*/products/4/0/2/7/*",
    "*/products/4/0/3/0/*", "*/products/4/0/3/1/*", "*/products/4/0/3/2/*", "*/products/4/0/3/3/*",
    "*/products/4/0/3/4/*", "*/products/4/0/3/5/*", "*/products/4/0/3/6/*", "*/products/4/0/3/7/*",
    "*/products/4/0/5/*", "*/products/4/0/9/*",
    "*/products/4/1/*", "*/products/4/2/*", "*/products/4/3/*", "*/products/4/4/*",
    "*/products/4/5/*", "*/products/4/6/*", "*/products/4/7/*", "*/products/4/8/*", "*/products/4/9/*",
    "*/products/5/*",
    "*/products/6/*",
    "*/products/7/*",
    "*/products/8/*",
    "*/products/9/*",
    "*/products/c/*",
    "*/products/g/*",
    "*/products/m/*",
    "*/products/p/*",
    "*/products/t/*",
]


def _clean_html(s):
    if not s:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(s))
    text = htmllib.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return "" if text.lower() in PLACEHOLDERS else text


def make_payload(path_pattern, first_result=0, number_of_results=1000):
    """Build the Coveo REST search request form payload."""
    aq = f'{BASE_AQ} (@z95xfullpath="{path_pattern}")' if path_pattern else BASE_AQ
    return {
        "aq": aq,
        "cq": BASE_CQ,
        "searchHub": "Category Pages",
        "tab": "productTab",
        "pipeline": "PCP",
        "firstResult": first_result,
        "numberOfResults": number_of_results,
    }


def parse_record(result):
    """Parse one Coveo search result dictionary into an ATCC catalog row dictionary."""
    raw = result.get("raw") or {}
    strain_id = (raw.get("atccz32xnumber") or raw.get("z95xname") or "").strip()
    if not strain_id or ("{{" in strain_id and "}}" in strain_id):
        return None

    # Name: prioritize accepted name, then organism name / custom name, then title fallback
    name = ""
    for cand in [raw.get("organismacceptedname"), raw.get("organismname"), raw.get("organismcustomname")]:
        if isinstance(cand, list):
            cand = cand[0] if cand else ""
        if cand:
            c = _clean_html(cand)
            if c:
                name = c
                break
    if not name:
        title = result.get("title") or ""
        title = re.sub(r"\s*-\s*[^-|]+\|\s*ATCC.*$", "", title)
        name = _clean_html(title)

    strain_desig = _clean_html(raw.get("strainz32xdesignation") or "")
    type_strain = _clean_html(raw.get("typez32xstrain") or "")
    bsl = _clean_html(raw.get("biosafetyz32xlevel") or "")
    fmt = _clean_html(raw.get("productformat") or "")

    ptype = raw.get("productz32xtype")
    if isinstance(ptype, list):
        product_type = "; ".join(_clean_html(x) for x in ptype if _clean_html(x))
    else:
        product_type = _clean_html(ptype or "")

    depositor = _clean_html(raw.get("depositors") or "")
    isolation = _clean_html(raw.get("isolationz32xsource") or "")
    country = _clean_html(raw.get("geographicalisolationcountry") or "")

    derived = raw.get("derivedfrom")
    if isinstance(derived, list):
        derived_from = "; ".join(_clean_html(x) for x in derived if _clean_html(x))
    else:
        derived_from = _clean_html(derived or "")

    record_url = f"https://www.atcc.org/products/{strain_id.lower()}"

    return {
        "strain_id": strain_id,
        "name": name,
        "strain_designation": strain_desig,
        "type_strain": type_strain,
        "biosafety_level": bsl,
        "product_format": fmt,
        "product_type": product_type,
        "depositor": depositor,
        "isolation_source": isolation,
        "country": country,
        "derived_from": derived_from,
        "record_url": record_url,
    }


def sort_key(rec):
    """Sort key that sorts numeric parts numerically (e.g. 1022 before 1022D-2 before 1023)."""
    parts = re.split(r"(\d+)", rec["strain_id"])
    return [int(p) if p.isdigit() else p.lower() for p in parts]


def sort_rows(rows):
    return sorted(rows, key=sort_key)


def crawl(fetcher, bucket_paths=None, limit=None, page_size=1000, log=lambda m: None):
    """Crawl ATCC mycology products across the prefix buckets, returning deduplicated, sorted records."""
    strains = {}
    paths = bucket_paths or BUCKET_PATHS

    for path in paths:
        offset = 0
        while True:
            payload = make_payload(path, first_result=offset, number_of_results=page_size)
            data = fetcher.post_json(SEARCH_URL, payload)
            if "results" not in data or "totalCount" not in data:
                raise ValueError(f"ATCC search response missing 'results' or 'totalCount' (layout changed?)")

            total = data["totalCount"]
            results = data["results"]
            if not results:
                break

            for r in results:
                rec = parse_record(r)
                if not rec or not rec["strain_id"]:
                    continue
                sid = rec["strain_id"]
                if sid not in strains:
                    strains[sid] = rec
                else:
                    # Keep once, filling blanks from later copies
                    old = strains[sid]
                    for k, v in rec.items():
                        if v and not old.get(k):
                            old[k] = v
                if limit and len(strains) >= limit:
                    break

            offset += len(results)
            log(f"{path}: {offset}/{total} (total collected: {len(strains)})")
            if offset >= total or (limit and len(strains) >= limit):
                break

        if limit and len(strains) >= limit:
            break

    return sort_rows(strains.values())


def write_csv(rows, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", required=True, help="directory for cached responses")
    ap.add_argument("--out", required=True, help="path to output CSV")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests")
    ap.add_argument("--limit", type=int, default=None, help="maximum number of records to retrieve")
    ap.add_argument("--bucket", default=None, help="single bucket path to query (e.g. '*/products/c/*')")
    ap.add_argument("--refresh", action="store_true", help="ignore cached responses")
    a = ap.parse_args(argv)

    f = PoliteFetcher(a.cache, delay=a.delay)
    if a.refresh:
        orig_post = f.post_json
        f.post_json = lambda url, form, refresh=True: orig_post(url, form, refresh=True)

    bucket_paths = [a.bucket] if a.bucket else None
    try:
        rows = crawl(f, bucket_paths=bucket_paths, limit=a.limit, log=lambda m: print(m, file=sys.stderr))
    except Blocked as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

    if not rows:
        print("No ATCC products found; check search parameters or API endpoints", file=sys.stderr)
        return 2

    write_csv(rows, a.out)
    print(f"{len(rows)} strains -> {a.out} ({f.requests} requests)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
