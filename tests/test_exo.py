import pytest
from pathlib import Path

from cultureclubdb.scrape import exo
from cultureclubdb.scrape.http import Blocked


SAMPLE_ALGAE_HTML = """
<html><body>
<div itemprop="articleBody">
<p align="center">ALGAE</p>
<p align="center"><strong><em>Dunaliella</em></strong></p>
<p><strong><em>Dunaliella salina </em></strong><strong>(Dunal) Teodoresco 1905</strong></p>
<p><strong>EXO-4</strong></p>
<table>
<tr><td><em>Collected by, Date</em></td><td>Student course, Sep 2015</td></tr>
<tr><td><em>Isolation source</em></td><td>Sečovlje Salterns, hypersaline water</td></tr>
<tr><td><em>Locality</em></td><td>SLO, Sečovlje</td></tr>
</table>
<p align="center"><strong><em>Klebsormidium </em></strong></p>
<p><strong><em>Klebsormidium flaccidum </em></strong><strong>(Kützing) Silva 1972</strong></p>
<p><strong>EXO-1</strong></p>
<table>
<tr><td><em>Collected by, Date</em></td><td>M. Turk, Nov 2013</td></tr>
<tr><td><em>Isolation source</em></td><td>Stone wall</td></tr>
<tr><td><em>Locality</em></td><td>SLO; Ljubljana</td></tr>
</table>
<p><strong>EXO-2</strong></p>
<table>
<tr><td><em>Collected by, Date</em></td><td>M. Turk, Nov 2013</td></tr>
<tr><td><em>Isolation source</em></td><td>Stone wall</td></tr>
<tr><td><em>Locality</em></td><td>SLO; Ljubljana</td></tr>
</table>
<p align="center"><strong><em>Prototheca</em></strong></p>
<p><strong><em>Prototheca zopfii </em></strong><strong>W.Krüger</strong></p>
<p><strong>EXO-3</strong></p>
<table>
<tr><td><em>Collected by, Date</em></td><td>M. Novak Babič, 2014</td></tr>
<tr><td><em>Isolation source</em></td><td>Tap water</td></tr>
<tr><td><em>Locality</em></td><td>SLO; Litija</td></tr>
</table>
</div></body></html>
"""


def test_parse_algae():
    strains = exo.parse_algae(SAMPLE_ALGAE_HTML)
    assert len(strains) == 4

    by_id = {s["strain_id"]: s for s in strains}
    assert "1" in by_id and "2" in by_id and "3" in by_id and "4" in by_id

    # Dunaliella salina
    s4 = by_id["4"]
    assert s4["exo_number"] == "EXO-4"
    assert s4["name"] == "Dunaliella salina"
    assert s4["genus"] == "Dunaliella"
    assert s4["species"] == "salina"
    assert s4["isolation_source"] == "Sečovlje Salterns, hypersaline water"
    assert s4["locality"] == "SLO, Sečovlje"

    # Both Klebsormidium strains inherit the species name
    s1 = by_id["1"]
    assert s1["exo_number"] == "EXO-1"
    assert s1["name"] == "Klebsormidium flaccidum"
    assert s1["genus"] == "Klebsormidium"
    assert s1["species"] == "flaccidum"

    s2 = by_id["2"]
    assert s2["exo_number"] == "EXO-2"
    assert s2["name"] == "Klebsormidium flaccidum"
    assert s2["genus"] == "Klebsormidium"
    assert s2["species"] == "flaccidum"

    # Prototheca zopfii
    s3 = by_id["3"]
    assert s3["exo_number"] == "EXO-3"
    assert s3["name"] == "Prototheca zopfii"
    assert s3["genus"] == "Prototheca"
    assert s3["species"] == "zopfii"
    assert s3["isolation_source"] == "Tap water"


def test_parse_algae_layout_error():
    with pytest.raises(ValueError, match="no EXO strain IDs found"):
        exo.parse_algae("<html><body><p>No strains here</p></body></html>")


def test_main_cli_exo(tmp_path, monkeypatch):
    class BlockedFetcher:
        def __init__(self, *args, **kwargs):
            pass
        def get(self, *args, **kwargs):
            raise Blocked("HTTP 403")

    monkeypatch.setattr(exo, "PoliteFetcher", BlockedFetcher)
    assert exo.main(["--cache", str(tmp_path), "--out", str(tmp_path / "out.csv")]) == 2
