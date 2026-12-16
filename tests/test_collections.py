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
    d = describe(root)
    assert d[0].startswith("czeum: pending") and d[1] == "fgsc: 3 rows"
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
    (tmp_path / "MANIFEST.yaml").write_text("sources:\n  - id: fgsc\n    public: true\n")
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


def test_fgsc_hash_in_id_is_dropped():
    html = '<h3 class="section-title">T</h3><table id="strains"><thead><tr><th>FGSC#</th><th>Species</th></tr></thead><tbody><tr><td><a href="strain_detail.php?id=874">FGSC #2</a></td><td>crassa</td></tr></tbody></table>'
    assert fgsc.rows_from_page(html)[0]["strain_id"] == "2"


def make_mhtml(path):
    import email.message
    card = ('<li class="card-detail"><a href="https://czeum.herb.lsa.umich.edu/?page_id=254&amp;recordid={0}"><h2>{0}</h2></a>'
            '<div class="detail-list"><p>Genus: {1}</p><p>Species: {2}</p><p>Order: Chytridiales</p><p>Substrate/Host: no data</p>'
            '<p>Collector: not evident</p><p>Country: Peru</p></div></li>')
    html = "<html><body><ul>" + card.format("JEL0005", "Geranomyces", "variabilis") + card.format("AF03", "", "") + card.format("JEL0005", "", "") + "</ul></body></html>"
    root = email.message.EmailMessage()
    root.set_content(html, subtype="html")
    root.add_related(b"\xff\xd8", "image", "jpeg", cid="x")
    path.write_bytes(root.as_bytes())


def test_czeum_mhtml(tmp_path):
    from cultureclubdb.scrape import czeum_mhtml as cz
    p = tmp_path / "s.mhtml"
    make_mhtml(p)
    rows, n = cz.parse_cards(cz.html_from_mhtml(p))
    assert n == 3 and [r["strain_id"] for r in rows] == ["JEL0005", "AF03"]      # the duplicate card is folded in
    r = rows[0]
    assert r["name"] == "Geranomyces variabilis" and r["order"] == "Chytridiales" and r["country"] == "Peru"
    assert r["substrate"] == "" and r["collector"] == ""                         # "no data" / "not evident" become empty
    assert cz.main(["--mhtml", str(p), "--out", str(tmp_path / "czeum.csv")]) == 0
    assert (tmp_path / "czeum.csv").read_text().splitlines()[0] == ",".join(cz.COLUMNS)


def test_czeum_mhtml_without_cards_fails(tmp_path):
    from cultureclubdb.scrape import czeum_mhtml as cz
    import email.message
    m = email.message.EmailMessage()
    m.set_content("<html><body>challenge</body></html>", subtype="html")
    (tmp_path / "x.mhtml").write_bytes(m.as_bytes())
    assert cz.main(["--mhtml", str(tmp_path / "x.mhtml"), "--out", str(tmp_path / "o.csv")]) == 2


def test_cbs_process_downloads(tmp_path):
    from cultureclubdb.scrape import cbs_process_downloads as cbs
    head = ["ID", "CBS number", "Date of accession", "Other collections", "Status of the strain", "Type of organism", "Taxon name", "new.Taxon name"]
    rows = [["106638", "CBS 155606", "2026/07/09", "BRIP 76303 a", "ex type of Neocosmospora easleyae", "Filamentous fungi", "Neocosmospora easleyae", ""],
            ["106933", "CBS 155811", "2026/08/14", "FMR 21119", "ex-type of Acidiella metalloradicicola", "Filamentous fungi", "-", "Acidiella metalloradicicola"],
            ["1", "", "", "", "", "", "ignored: no CBS number", ""],
            ["106638", "CBS 155606", "", "", "", "", "duplicate row", ""]]
    p = tmp_path / "d.tsv"
    p.write_text("\n".join("\t".join(r) for r in [head] + rows) + "\n")
    out, skipped = cbs.parse_rows(cbs.read_table(p))
    assert skipped == 1
    assert [(r["strain_id"], r["cbs_number"], r["record_id"], r["name"]) for r in out] == [
        ("155606", "CBS 155606", "106638", "Neocosmospora easleyae"), ("155811", "CBS 155811", "106933", "Acidiella metalloradicicola")]
    assert out[0]["other_collections"] == "BRIP 76303 a" and out[0]["status_of_the_strain"] == "ex type of Neocosmospora easleyae"
    assert out[1]["name"] == "Acidiella metalloradicicola" and "taxon_name" not in out[1]           # the "-" name is filled from new.Taxon name
    assert cbs.main(["--table", str(p), "--out", str(tmp_path / "cbs.csv")]) == 0
    import csv
    got = list(csv.DictReader(open(tmp_path / "cbs.csv")))
    assert list(got[0])[:4] == ["strain_id", "cbs_number", "record_id", "name"] and got[0]["other_collections"] == "BRIP 76303 a"
    assert got[0]["name"] == "Neocosmospora easleyae" and len(got) == 2
    (tmp_path / "bad.tsv").write_text("a\tb\tc\n1\t2\t3\n")
    assert cbs.main(["--table", str(tmp_path / "bad.tsv"), "--out", str(tmp_path / "x.csv")]) == 2


def test_phaff_rows():
    from cultureclubdb.scrape import phaff_xlsx as ph
    head = ["Strain ID number", "Genus", "species", "WDCM GCM Other Collection Numbers", "Source host material category", "WDCM GCM Isolated From",
            "WDCM GCM Geographic Origin", "WDCM GCM Date of Isolation", "Genome sequencing citations", "Ownership of strain"]
    rows = [head,
            ["40-119", "Saccharomyces", "cerevisiae", "UCDVEN 1119; CBS 586", "Food fruit", "Grapes", "California, USA", "1939", None, "Owned by UCD or UC"],
            ["40-105", "Saccharomyces", "cerevisiae", None, "Unknown", "Unknown", "unknown", "<1942", None, "Not owned by UCD or UC"],
            [None, "Saccharomyces", "x", None, None, None, None, None, None, None],
            ["40-119", "Saccharomyces", "dup", None, None, None, None, None, None, None]]
    out, skipped = ph.parse_rows(rows)
    assert skipped == 1 and [r["strain_id"] for r in out] == ["40-119", "40-105"]
    assert out[0]["name"] == "Saccharomyces cerevisiae" and out[0]["other_numbers"] == "UCDVEN 1119; CBS 586"
    assert out[1]["host_category"] == "" and out[1]["origin"] == "" and out[1]["date"] == "<1942"      # "Unknown" becomes empty
    import pytest
    with pytest.raises(ValueError, match="expected columns"):
        ph.parse_rows([["a", "b"], ["1", "2"]])


def test_ginco_table():
    from cultureclubdb.scrape import ginco
    rows = ginco.parse((FIX.parent / "ginco_table.html").read_text())
    by = {r["strain_id"]: r for r in rows}
    assert set(by) == {"300090", "227022", "300007"}
    assert by["300090"]["name"] == "Entrophospora lamellosa" and by["300090"]["other_id"] == "4350BYD" and by["300090"]["anchor"] == "a2"
    assert by["227022"]["bccm_id"] == "MUCL 43208" and by["227022"]["mycobank_id"] == "824693"
    assert by["300007"]["name"] == "Rhizophagus irregularis" and by["300007"]["notes"] == "dikaryotic strain"   # the "Footnote *" marker is not part of the name
    import pytest
    with pytest.raises(ValueError, match="layout has changed"):
        ginco.parse("<table><thead><tr><th>x</th></tr></thead></table>")


def test_every_collection_config_parses():
    import yaml
    root = Path(__file__).parent.parent / "collections"
    for f in sorted(root.glob("*/collection.yaml")):
        meta = yaml.safe_load(f.read_text())
        assert isinstance(meta, dict) and meta.get("id") == f.parent.name, f"{f}: id must match its folder"
