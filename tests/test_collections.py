import csv
import json
from pathlib import Path

import pytest

from cultureclubdb.collections import describe, load_collections, site_rows
from cultureclubdb.scrape import fgsc
from cultureclubdb.scrape.http import Blocked, PoliteFetcher

FIX = Path(__file__).parent / "fixtures" / "fgsc"
PAGES = {"https://www.fgsc.net/catalog.php": "catalog.html", "https://www.fgsc.net/catalog_list.php?cat=2": "list2.html",
         "https://www.fgsc.net/catalog_details.php?cat=142": "details142.html", "https://www.fgsc.net/catalog_details.php?cat=7": "details7.html"}


def opener(log, challenge=False):
    def f(url):
        log.append(url)
        if challenge:
            return 403, {"cf-mitigated": "challenge"}, b"<html>challenge</html>"
        if url.endswith("/robots.txt"):
            return 200, {}, b"User-agent: *\nDisallow: /private/\n"
        return 200, {}, (FIX / PAGES[url]).read_bytes()
    return f


def test_crawl_follows_only_catalog_pages_and_merges_groups(tmp_path):
    log = []
    rows = fgsc.crawl(PoliteFetcher(tmp_path, delay=0, opener=opener(log)))
    assert [r["strain_id"] for r in rows] == ["2489", "A188", "A205"]
    a188 = rows[1]
    assert a188["record_id"] == "109" and a188["species"] == "nidulans" and a188["reporting_genes"] == "riboA1;wA3" and a188["alt_stock_no"] == "M1085"
    assert a188["group"] == "Schizophyllum; Wild types"            # same strain in two categories keeps both
    assert rows[0]["notes"] == "Origin: Oak Ridge"                   # unknown columns are kept, not dropped
    assert not any("elsewhere" in u or "pricing" in u for u in log)  # offsite and non-catalog links are not followed
    assert sum(u.endswith("catalog_details.php?cat=142") for u in log) == 1


def test_cache_means_no_second_request(tmp_path):
    log = []
    fgsc.crawl(PoliteFetcher(tmp_path, delay=0, opener=opener(log)))
    n = len(log)
    fgsc.crawl(PoliteFetcher(tmp_path, delay=0, opener=opener(log)))
    assert len(log) == n                                             # a fully cached crawl makes no requests at all


def test_blocked_site_stops_without_retry(tmp_path):
    log = []
    f = PoliteFetcher(tmp_path, delay=0, opener=opener(log, challenge=True))
    with pytest.raises(Blocked, match="refuses automated access|robots"):
        fgsc.crawl(f)
    assert len(log) <= 2                                             # robots.txt then one page; no retries or workarounds


def test_robots_disallow_is_honoured(tmp_path):
    f = PoliteFetcher(tmp_path, delay=0, opener=opener([]))
    with pytest.raises(Blocked, match="robots.txt"):
        f.get("https://www.fgsc.net/private/x")


def make_collection(root, rows):
    d = root / "fgsc"
    d.mkdir(parents=True)
    (d / "collection.yaml").write_text((Path(__file__).parent.parent / "collections/fgsc/collection.yaml").read_text())
    fgsc.write_csv(rows, d / "fgsc.csv")
    return root


def test_load_and_site_rows(tmp_path):
    rows = fgsc.crawl(PoliteFetcher(tmp_path / "c", delay=0, opener=opener([])))
    root = make_collection(tmp_path / "coll", rows)
    (root / "czeum").mkdir()
    (root / "czeum" / "collection.yaml").write_text((Path(__file__).parent.parent / "collections/czeum/collection.yaml").read_text())
    got = load_collections(root)
    assert [c["meta"]["id"] for c in got] == ["fgsc"]                # czeum has no csv yet: skipped, not an error
    assert describe(root) == ["czeum: pending (waiting for data. The site sits behind a Cloudflare bot challenge (HTTP 403), so it cannot be scraped. Ask the curators for a strain-ID/species export, or add czeum.csv (columns strain_id,species) from a manual save.)", "fgsc: 3 rows"]
    out = site_rows(got[0], 5)
    assert out[1] == {"a": "FGSC:A188", "n": "nidulans", "g": 0, "s": [5], "gp": "Schizophyllum; Wild types", "ri": "109",
                      "x": [["Reporting genes", "riboA1;wA3"], ["Alt. stock no.", "M1085"]]}


def test_duplicate_ids_rejected(tmp_path):
    root = make_collection(tmp_path, [{**dict.fromkeys(fgsc.COLUMNS, ""), "strain_id": "A1"}] * 2)
    with pytest.raises(ValueError, match="duplicate"):
        load_collections(root)


def test_export_appends_collections(tmp_path):
    from cultureclubdb.export_site import export
    rows = fgsc.crawl(PoliteFetcher(tmp_path / "c", delay=0, opener=opener([])))
    root = make_collection(tmp_path / "coll", rows)
    b = tmp_path / "build"
    b.mkdir()
    (b / "strains.json").write_text(json.dumps([{"accession": "NRRL:1", "prefix": "", "number": 1, "suffix": "", "name": "Absidia anomala", "group": "public", "sources": ["nrrl_fungi"], "aliases": []}]))
    (b / "manifest.json").write_text(json.dumps({"built_utc": "2026-01-01T00:00:00+00:00", "by_group": {"public": 1},
                                                 "sources": {"nrrl_fungi": {"file": "f.xlsx", "sha256": "0" * 64, "rows_used": 1}}}))
    meta = export(b, tmp_path / "out", root)
    d = json.loads((tmp_path / "out" / "site.json").read_text())
    assert meta["records"] == 4 and d["meta"]["by_group"]["public"] == 4
    src = d["meta"]["sources"][-1]
    assert src["collection"] == "fgsc" and src["link"].endswith("id={rid}") and src["public"] is True
    assert {r["a"] for r in d["recs"]} == {"NRRL:1", "FGSC:A188", "FGSC:A205", "FGSC:2489"}
    assert [r for r in d["recs"] if r["a"] == "FGSC:A205"][0]["s"] == [1]
