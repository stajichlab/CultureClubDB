import pytest
from pathlib import Path

from cultureclubdb.scrape import exa
from cultureclubdb.scrape.http import Blocked


SAMPLE_EXA_INDEX = """
<html><body>
<center><h1>Archaea</h1></center>
<p><b>Haloarcula</b></p>
<li><i><a href="bt/Haloarcula_marismortui.html">Haloarcula marismortui</a></i> (1)</li>
<li><i><a href="bt/Halobacterium_salinarum.html">Halobacterium salinarum</a></i> (0)</li>
</body></html>
"""

SAMPLE_EXA_PAGE = """
<html><body>
<center><h3><i>Haloarcula marismortui</i> (ex Volcani 1940) Oren et al. 1990</h3></center>
<p><b>EXA-47</b>, Biosafety level: <b>1 </b></p>
<table style="width:600px">
<tr><td width="50px"> </td><td><td width="200px"><i>Isolation source</i></td><td> Dead Sea water</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Locality</i></td><td> IL</td></tr>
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


def test_crawl_exa(tmp_path):
    pages = {
        exa.INDEX_URL: SAMPLE_EXA_INDEX,
        "https://catalogue.ex-genebank.com/bt/Haloarcula_marismortui.html": SAMPLE_EXA_PAGE,
    }
    f = FakeFetcher(pages)
    strains = exa.crawl(f)
    assert len(strains) == 1
    s = strains[0]
    assert s["strain_id"] == "47"
    assert s["exa_number"] == "EXA-47"
    assert s["name"] == "Haloarcula marismortui"
    assert s["genus"] == "Haloarcula"
    assert s["species"] == "marismortui"
    assert s["isolation_source"] == "Dead Sea water"
    assert s["locality"] == "IL"

    out_csv = tmp_path / "exa_test.csv"
    exa.write_csv(strains, out_csv)
    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(exa.COLUMNS)
    assert len(lines) == 2


def test_main_cli_exa(tmp_path, monkeypatch):
    class BlockedFetcher:
        def __init__(self, *args, **kwargs):
            pass
        def get(self, *args, **kwargs):
            raise Blocked("HTTP 403")

    monkeypatch.setattr(exa, "PoliteFetcher", BlockedFetcher)
    assert exa.main(["--cache", str(tmp_path), "--out", str(tmp_path / "out.csv")]) == 2
