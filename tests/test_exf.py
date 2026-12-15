import pytest
from pathlib import Path

from cultureclubdb.scrape import exf
from cultureclubdb.scrape.http import Blocked


SAMPLE_INDEX_HTML = """
<html><head><meta http-equiv="Content-Type" content="text/html"; charset="UTF-8" /></head>
<body>
<center><h1>Fungi</h1></center>
<p><b>Absidia</b></p>
<li><i><a href="bt/Absidia_glauca.html">Absidia glauca</a></i> (1)</li>
<li><i><a href="bt/Absidia_sp..html">Absidia sp.</a></i> (0)</li>
<p><b>Pleurotus</b></p>
<li><i><a href="bt/Pleurotus_eöus.html">Pleurotus eöus</a></i> (1)</li>
<p><b>Unidentified</b></p>
<li><i><a href="bt/unidentified_.html">unidentified </a></i> (1)</li>
</body></html>
"""

SAMPLE_PAGE_HTML = """
<html><head><meta http-equiv="Content-Type" content="text/html"; charset="UTF-8" /></head>
<body>
<center><h3><i>Absidia glauca</i> Hagem 1908</h3></center>
<p><b>EXF-305</b>, Biosafety level: <b>1 </b> Taxonomic status: <b>T</b></p>
<table style="width:600px">
<tr><td width="50px"> </td><td><td width="200px"><i>Collected by, Date</i></td><td> S. Jeram; 1999</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Isolation source</i></td><td> Mengore cave, Tolmin</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Locality</i></td><td> SLO</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Sample</i></td><td> dung of cave cricket</td></tr>
</table>
<center><h3><i>Absidia glauca</i></h3></center>
<p><b>EXF-2406A</b>, Biosafety level: <b>2 </b></p>
<table style="width:600px">
<tr><td width="50px"> </td><td><td width="200px"><i>Collected by, Date</i></td><td> unknown</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Isolation source</i></td><td> -</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Locality</i></td><td> N/A</td></tr>
<tr><td width="50px"> </td><td><td width="200px"><i>Sample</i></td><td> soil</td></tr>
</table>
</body></html>
"""


def test_parse_index_links():
    links = exf.parse_index(SAMPLE_INDEX_HTML)
    assert len(links) == 4
    assert links[0] == ("bt/Absidia_glauca.html", "Absidia glauca", 1)
    assert links[1] == ("bt/Absidia_sp..html", "Absidia sp.", 0)
    assert links[2] == ("bt/Pleurotus_eöus.html", "Pleurotus eöus", 1)
    assert links[3] == ("bt/unidentified_.html", "unidentified", 1)


def test_parse_index_invalid_layout():
    with pytest.raises(ValueError, match="no EXF index layout"):
        exf.parse_index("<html><body><p>Random text</p></body></html>")


def test_parse_strain_page_and_clean_placeholders():
    strains = exf.parse_page(SAMPLE_PAGE_HTML, fallback_name="Absidia glauca", page_name="Absidia_glauca.html", record_url="https://catalogue.ex-genebank.com/bt/Absidia_glauca.html")
    assert len(strains) == 2

    # First strain: EXF-305
    s1 = strains[0]
    assert s1["strain_id"] == "305"
    assert s1["exf_number"] == "EXF-305"
    assert s1["name"] == "Absidia glauca"
    assert s1["genus"] == "Absidia"
    assert s1["species"] == "glauca"
    assert s1["full_name"] == "Absidia glauca Hagem 1908"
    assert s1["biosafety_level"] == "1"
    assert s1["taxonomic_status"] == "T"
    assert s1["collected_by_date"] == "S. Jeram; 1999"
    assert s1["isolation_source"] == "Mengore cave, Tolmin"
    assert s1["locality"] == "SLO"
    assert s1["sample"] == "dung of cave cricket"
    assert s1["species_page"] == "Absidia_glauca.html"
    assert s1["record_url"] == "https://catalogue.ex-genebank.com/bt/Absidia_glauca.html"

    # Second strain: EXF-2406A (letter suffix, placeholder cleaning)
    s2 = strains[1]
    assert s2["strain_id"] == "2406A"
    assert s2["exf_number"] == "EXF-2406A"
    assert s2["name"] == "Absidia glauca"
    assert s2["full_name"] == "Absidia glauca"
    assert s2["biosafety_level"] == "2"
    assert s2["taxonomic_status"] == ""
    assert s2["collected_by_date"] == ""  # 'unknown' cleaned
    assert s2["isolation_source"] == ""    # '-' cleaned
    assert s2["locality"] == ""            # 'N/A' cleaned
    assert s2["sample"] == "soil"


def test_sort_key_natural_order():
    recs = [
        {"strain_id": "11119"},
        {"strain_id": "787"},
        {"strain_id": "2406B"},
        {"strain_id": "4"},
        {"strain_id": "2406A"},
        {"strain_id": "L-352"},
    ]
    sorted_ids = [r["strain_id"] for r in sorted(recs, key=exf.sort_key)]
    assert sorted_ids == ["4", "787", "2406A", "2406B", "11119", "L-352"]


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, refresh=False):
        if url in self.pages:
            return self.pages[url]
        raise ValueError(f"unexpected url: {url}")


def test_crawl_merges_and_aliases(tmp_path):
    index_html = """
    <html><body>
    <p><b>Fungi</b></p>
    <li><i><a href="bt/Absidia_glauca.html">Absidia glauca</a></i> (1)</li>
    <li><i><a href="bt/unidentified_.html">unidentified </a></i> (1)</li>
    </body></html>
    """
    unidentified_html = """
    <html><body>
    <center><h3><i>Unidentified sp.</i></h3></center>
    <p><b>EXF-6173</b>, Biosafety level: <b>1 </b></p>
    <table style="width:600px">
    <tr><td width="50px"> </td><td><td width="200px"><i>Locality</i></td><td> SLO</td></tr>
    </table>
    </body></html>
    """
    pages = {
        exf.INDEX_URL: index_html,
        "https://catalogue.ex-genebank.com/bt/Absidia_glauca.html": SAMPLE_PAGE_HTML,
        "https://catalogue.ex-genebank.com/bt/Unidentified_.html": unidentified_html,
    }
    f = FakeFetcher(pages)
    strains = exf.crawl(f)
    assert len(strains) == 3
    sids = [s["strain_id"] for s in strains]
    assert "305" in sids
    assert "2406A" in sids
    assert "6173" in sids

    out_csv = tmp_path / "exf_test.csv"
    exf.write_csv(strains, out_csv)
    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(exf.COLUMNS)
    assert len(lines) == 4  # header + 3 strains


def test_main_cli_and_exit_codes(tmp_path, monkeypatch):
    # Test exit code 2 when Blocked occurs
    class BlockedFetcher:
        def __init__(self, *args, **kwargs):
            pass
        def get(self, *args, **kwargs):
            raise Blocked("HTTP 403")

    monkeypatch.setattr(exf, "PoliteFetcher", BlockedFetcher)
    res = exf.main(["--cache", str(tmp_path), "--out", str(tmp_path / "out.csv")])
    assert res == 2

    # Test exit code 2 when 0 rows are returned
    class EmptyFetcher:
        def __init__(self, *args, **kwargs):
            pass
        def get(self, *args, **kwargs):
            return "<html><body><p>Fungi</p></body></html>"

    monkeypatch.setattr(exf, "PoliteFetcher", EmptyFetcher)
    res = exf.main(["--cache", str(tmp_path), "--out", str(tmp_path / "out.csv")])
    assert res == 2
