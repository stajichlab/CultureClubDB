from pathlib import Path

import pytest

from cultureclubdb.scrape import dbvpg

FIX = Path(__file__).parent / "fixtures" / "dbvpg_1003.html"


def test_parses_a_record_page():
    rec = dbvpg.parse_record(FIX.read_text(encoding="utf-8", errors="replace"), 1003)
    assert rec["strain_id"] == "1003"
    assert rec["name"] == "Saccharomyces cerevisiae Meyen ex E.C. Hansen"
    assert rec["form_of_supply"] == "Agar"
    assert rec["restrictions_on_use"].startswith("For commercial development")
    assert rec["nagoya_conditions"] == "Not under the scope of the CBD and the Nagoya protocol"
    assert rec["risk_group"] == "1" and rec["gmo"] == "No"
    assert rec["record_url"].endswith("?id=1003")
    assert rec["synonyms"].startswith("Candida robusta")


def test_not_found_page_is_skipped():
    assert dbvpg.parse_record("<html><body>Page not found</body></html>", 1005) is None


def test_accession_mismatch_is_an_error():
    with pytest.raises(ValueError):
        dbvpg.parse_record(FIX.read_text(encoding="utf-8", errors="replace"), 1004)


def test_layout_change_is_an_error():
    page = "<html><body>Taxon Name</body></html>"
    with pytest.raises(ValueError):
        dbvpg.parse_record(page, 1003)


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, refresh=False):
        n = int(url.split("id=")[1])
        return self.pages.get(n, "<html>Page not found</html>")


def test_crawl_collects_only_record_pages_and_writes_sorted(tmp_path):
    page = FIX.read_text(encoding="utf-8", errors="replace")
    page2 = page.replace("1003", "1002")
    rows = dbvpg.crawl(FakeFetcher({1003: page, 1002: page2}), 1000, 1005)
    assert [r["strain_id"] for r in rows] == ["1002", "1003"]
    out = tmp_path / "dbvpg.csv"
    dbvpg.write_csv(rows, out)
    text = out.read_text()
    assert text.splitlines()[0] == ",".join(dbvpg.COLUMNS)
    assert "\r" not in text


def test_crawl_with_no_records_is_an_error():
    with pytest.raises(RuntimeError):
        dbvpg.crawl(FakeFetcher({}), 1000, 1005)
