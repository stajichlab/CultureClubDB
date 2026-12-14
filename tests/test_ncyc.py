from pathlib import Path

import pytest

from cultureclubdb.scrape import ncyc
from cultureclubdb.scrape.http import Blocked

FIX = (Path(__file__).parent / "fixtures" / "ncyc_page1.html").read_text()


def test_items_parse_number_name_and_labelled_fields():
    recs = ncyc.parse_items(FIX)
    assert [r["strain_id"] for r in recs] == ["NCYC-1", "NCYC-2", "NCYC-4"]
    r = recs[0]
    assert r["name"] == "Debaryomyces hansenii"
    assert r["depositor"] == "A. Guilliermond, University of Lyons." and r["deposit_date"] == "1925"
    assert r["record_url"] == "https://www.ncyc.co.uk/catalogue/debaryomyces-hansenii-1"
    assert recs[2]["depositor"] == "CBS" and recs[2]["habitat"] == ""                  # the page has no habitat line for this strain


def test_total_from_paging_line():
    assert ncyc.parse_total(FIX) == 6
    with pytest.raises(RuntimeError, match="no item count"):
        ncyc.parse_total("<html>no count</html>")


def test_pager_targets_are_postback_events():
    links = ncyc.pager_links(FIX)
    assert [x for _, x in links] == ["1", "2"]
    assert all("repPages" in t for t, _ in links)


def test_hidden_state_keeps_inputs_and_skips_buttons():
    html = ('<input type="hidden" name="__VIEWSTATE" value="abc"/><input type="submit" name="go" value="Go"/>'
            '<input type="checkbox" name="c1" value="1"/><input type="checkbox" name="c2" value="2" checked="checked"/>')
    assert ncyc.hidden_state(html) == {"__VIEWSTATE": "abc", "c2": "2"}


class FakeFetcher:
    """Serves the fixture page for the first request and a second page for each postback."""

    def __init__(self, pages):
        self.pages, self.posts, self.requests = pages, [], 0

    def get(self, url, refresh=False):
        self.requests += 1
        return self.pages[0]

    def post_text(self, url, form):
        self.requests += 1
        self.posts.append(form["__EVENTTARGET"])
        return self.pages[1]


def test_crawl_follows_the_pager_and_checks_the_total(monkeypatch):
    monkeypatch.setattr(ncyc, "PAGE_SIZE", 3)                                # two pages of three to match the fixture total of 6
    page2 = FIX.replace("NCYC 1</a>", "NCYC 5</a>").replace("NCYC 2</a>", "NCYC 6</a>").replace("NCYC 4</a>", "NCYC 7</a>")
    f = FakeFetcher([FIX, page2])
    rows = ncyc.crawl(f)
    assert [r["strain_id"] for r in rows] == ["NCYC-1", "NCYC-2", "NCYC-4", "NCYC-5", "NCYC-6", "NCYC-7"]
    assert f.posts == [ncyc.pager_links(FIX)[1][0]]                          # page 2 is reached by its pager target
    assert f.requests == 2


def test_partial_list_is_refused(monkeypatch):
    monkeypatch.setattr(ncyc, "PAGE_SIZE", 3)
    f = FakeFetcher([FIX, FIX])                                              # two postback-less pages give 3 distinct strains; the site reports 6
    with pytest.raises(RuntimeError, match="not writing a partial list"):
        ncyc.crawl(f)


def test_block_is_reported_by_the_cli(tmp_path, monkeypatch):
    def blocked(self, url, refresh=False):
        raise Blocked("https://www.ncyc.co.uk/strains -> HTTP 403. The site refuses automated access")
    monkeypatch.setattr(ncyc.PoliteFetcher, "get", blocked)
    assert ncyc.main(["--cache", str(tmp_path / "c"), "--out", str(tmp_path / "o.csv"), "--delay", "0"]) == 2
    assert not (tmp_path / "o.csv").exists()
