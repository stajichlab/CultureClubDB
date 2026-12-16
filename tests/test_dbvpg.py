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


SEARCH = Path(__file__).parent / "fixtures" / "dbvpg_search_p1.html"


def test_parses_result_cards():
    rows = dbvpg.parse_cards(SEARCH.read_text(encoding="utf-8", errors="replace"))
    assert len(rows) == 30
    assert rows[0]["strain_id"] == "1003"
    assert rows[0]["name"] == "Saccharomyces cerevisiae Meyen ex E.C. Hansen"
    assert rows[0]["synonyms"].startswith("Candida robusta")
    assert rows[0]["record_url"].endswith("?id=1003")


def test_result_count_reads_site_total():
    assert dbvpg.result_count(SEARCH.read_text(encoding="utf-8", errors="replace")) == 7133


class SearchFetcher:
    """Serves the saved first search page for pagenumber=1 and an empty page after it."""
    def __init__(self, first, repeat_first=False):
        self.first, self.repeat_first = first, repeat_first

    def post_text(self, url, form, refresh=False, suffix=".html"):
        if url.endswith("pagenumber=1") or self.repeat_first:
            return self.first
        return "<html>0 card found</html>"


def test_crawl_cards_stops_short_of_the_site_count_and_writes_nothing():
    page = SEARCH.read_text(encoding="utf-8", errors="replace")
    with pytest.raises(RuntimeError):
        dbvpg.crawl_cards(SearchFetcher(page))


def test_crawl_cards_detects_repeated_pages():
    page = SEARCH.read_text(encoding="utf-8", errors="replace")
    with pytest.raises(RuntimeError):
        dbvpg.crawl_cards(SearchFetcher(page, repeat_first=True))


def test_crawl_missing_fetches_only_unknown_ids():
    page = FIX.read_text(encoding="utf-8", errors="replace")
    other = page.replace("1003", "1010")
    fetcher = FakeFetcher({1003: page, 1010: other})
    found, not_found = dbvpg.crawl_missing(fetcher, {"1003"}, 1002, 1012)
    assert [r["strain_id"] for r in found] == ["1010"]
    assert 1003 not in not_found and 1010 not in not_found
    assert len(not_found) == 9  # 11 IDs in range, minus the known 1003 and the found 1010


def test_record_without_taxon_name_is_kept():
    page = ("<html><body>Yeast card Taxon Name <div>Accession number</div> <div>8036</div>"
            "<div>Restrictions on use</div><div>empty</div><div>GMO</div><div>empty</div>"
            "<div>Jpapers</div><div>Nessun jpaper collegato.</div></body></html>")
    rec = dbvpg.parse_record(page, 8036)
    assert rec["strain_id"] == "8036"
    assert rec["name"] == ""
    assert rec["restrictions_on_use"] == "" and rec["gmo"] == ""
