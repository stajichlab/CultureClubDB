import json
from pathlib import Path

import pytest

from cultureclubdb.scrape import dsmz
from cultureclubdb.scrape.http import Blocked, PoliteFetcher

FIX = json.loads((Path(__file__).parent / "fixtures" / "dsmz_results_page0.json").read_text())["data"]


def fake(pages, status=200):
    """A POST opener that answers from `pages` (offset -> response dict) and logs each call."""
    log = []

    def opener(url, form):
        log.append(form["data[offset]"])
        if status != 200:
            return status, {}, b"<html>blocked</html>"
        return 200, {"Content-Type": "application/json"}, json.dumps({"success": True, "data": pages[form["data[offset]"]]}).encode()
    return opener, log


def test_results_page_parses_products():
    recs, _ = dsmz.parse_results(FIX["results"])
    assert [r["strain_id"] for r in recs] == ["DSM-714", "DSM-715", "DSM-716"]
    r = recs[0]
    assert r["name"] == "Claviceps purpurea" and r["strain_designation"] == "FLRM E2/72"
    assert r["other_numbers"] == "ATCC 15383,CMI 104437,IMI 104437,NRRL 5292"
    assert r["product_group"] == "Fungi & Yeasts" and r["record_url"].endswith("/details/culture/DSM-714")


def test_total_and_pager():
    assert dsmz.parse_total(FIX["header"]) == 2934                       # German thousands separator
    _, offs = dsmz.parse_results(FIX["browser"])
    assert offs == [0, 1, 2]
    with pytest.raises(RuntimeError, match="product count"):
        dsmz.parse_total("no count here")


def test_crawl_collects_every_page_and_checks_the_total(tmp_path, monkeypatch):
    # a tiny catalogue: 3 pages reporting 3 products in total, so the crawl must complete
    small = {"header": "3 products", "browser": FIX["browser"], "results": FIX["results"]}
    pages = {"0": small, "1": {"header": "3 products", "browser": "", "results": ""}, "2": {"header": "3 products", "browser": "", "results": ""}}
    opener, log = fake(pages)
    f = PoliteFetcher(tmp_path, delay=0, post_opener=opener)
    rows = dsmz.crawl(f)
    assert [r["strain_id"] for r in rows] == ["DSM-714", "DSM-715", "DSM-716"]
    assert log == ["0", "1", "2"]                                          # page 0 is requested once (it also gives the pager), then reused


def test_partial_list_is_refused(tmp_path):
    small = {"header": "2.934 products", "browser": FIX["browser"], "results": FIX["results"]}
    opener, _ = fake({"0": small, "1": {"header": "2.934 products", "browser": "", "results": ""}, "2": {"header": "2.934 products", "browser": "", "results": ""}})
    with pytest.raises(RuntimeError, match="not writing a partial list"):
        dsmz.crawl(PoliteFetcher(tmp_path, delay=0, post_opener=opener))


def test_block_stops_the_crawl(tmp_path):
    opener, log = fake({}, status=403)
    with pytest.raises(Blocked, match="refuses automated access"):
        dsmz.crawl(PoliteFetcher(tmp_path, delay=0, post_opener=opener))
    assert len(log) == 1                                                  # no retry or workaround


def test_cache_means_no_second_request(tmp_path):
    pages = {"0": {"header": "3 products", "browser": FIX["browser"], "results": FIX["results"]}, "1": {"header": "3 products", "browser": "", "results": ""},
             "2": {"header": "3 products", "browser": "", "results": ""}}
    opener, log = fake(pages)
    dsmz.crawl(PoliteFetcher(tmp_path, delay=0, post_opener=opener))
    n = len(log)
    dsmz.crawl(PoliteFetcher(tmp_path, delay=0, post_opener=opener))
    assert len(log) == n


def test_cli_exit_code_on_block_and_no_output(tmp_path, monkeypatch):
    opener, _ = fake({}, status=403)
    orig = PoliteFetcher.__init__

    def init(self, cache_dir, delay=1.5, **kw):
        orig(self, cache_dir, delay=0, post_opener=opener)
    monkeypatch.setattr(PoliteFetcher, "__init__", init)
    assert dsmz.main(["--cache", str(tmp_path / "c"), "--out", str(tmp_path / "o.csv")]) == 2
    assert not (tmp_path / "o.csv").exists()


def test_same_dsm_number_under_two_names_is_one_row_with_a_synonym(tmp_path):
    row = FIX["results"].split('<div class="product">')[1]
    second = row.replace("Claviceps purpurea", "Claviceps other").replace("DSM-714", "DSM-714")
    page = {"header": "4 products", "browser": FIX["browser"], "results": FIX["results"] + '<div class="product">' + second}
    fill = {"header": "4 products", "browser": "", "results": ""}
    opener, _ = fake({"0": page, "1": fill, "2": fill})
    rows = dsmz.crawl(PoliteFetcher(tmp_path, delay=0, post_opener=opener))
    assert [r["strain_id"] for r in rows] == ["DSM-714", "DSM-715", "DSM-716"]
    first = rows[0]
    assert first["name"] == "Claviceps purpurea" and first["synonym_names"] == "Claviceps other"
