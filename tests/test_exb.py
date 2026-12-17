import pytest
from pathlib import Path

from cultureclubdb.scrape import exb
from cultureclubdb.scrape.http import Blocked


SAMPLE_EXB_INDEX = """
<html><body>
<center><h1>Bacteria</h1></center>
<p><b>Acinetobacter</b></p>
<li><i><a href="bt/Acinetobacter_calcoaceticus.html">Acinetobacter calcoaceticus</a></i> (1)</li>
<li><i><a href="bt/Acinetobacter_sp..html">Acinetobacter sp.</a></i> (0)</li>
<p><b>Providencia</b></p>
<li><i><a href="bt/Providencia_sp:.html">Providencia sp:</a></i> (1)</li>
</body></html>
"""

SAMPLE_EXB_PAGE = """
<html><body>
<center><h3><i>Acinetobacter calcoaceticus</i> (Beijerinck 1911) Baumann et al. 1968</h3></center>
<p><b>EXB-L-527</b>, Biosafety level: <b>1 </b></p>
<table style="width:600px">
<tr><td width="50px"> </td><td><td width="200px"><i>Isolation source</i></td><td> Dishwasher rubber</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Locality</i></td><td> SLO; Ravne</td></tr>
</table>
</body></html>
"""


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, refresh=False):
        if url in self.pages:
            return self.pages[url]
        raise ValueError(f"unexpected url: {url}")


def test_crawl_exb_skips_broken_link(tmp_path):
    pages = {
        exb.INDEX_URL: SAMPLE_EXB_INDEX,
        "https://catalogue.ex-genebank.com/bt/Acinetobacter_calcoaceticus.html": SAMPLE_EXB_PAGE,
    }
    f = FakeFetcher(pages)
    strains = exb.crawl(f)
    assert len(strains) == 1
    s = strains[0]
    assert s["strain_id"] == "L-527"
    assert s["exb_number"] == "EXB-L-527"
    assert s["name"] == "Acinetobacter calcoaceticus"
    assert s["genus"] == "Acinetobacter"
    assert s["species"] == "calcoaceticus"
    assert s["biosafety_level"] == "1"
    assert s["isolation_source"] == "Dishwasher rubber"
    assert s["locality"] == "SLO; Ravne"

    out_csv = tmp_path / "exb_test.csv"
    exb.write_csv(strains, out_csv)
    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(exb.COLUMNS)
    assert len(lines) == 2


def test_main_cli_exb(tmp_path, monkeypatch):
    class BlockedFetcher:
        def __init__(self, *args, **kwargs):
            pass
        def get(self, *args, **kwargs):
            raise Blocked("HTTP 403")

    monkeypatch.setattr(exb, "PoliteFetcher", BlockedFetcher)
    assert exb.main(["--cache", str(tmp_path), "--out", str(tmp_path / "out.csv")]) == 2
