import json
from pathlib import Path

import pytest

from cultureclubdb.scrape import phaff_fetch as pf
from cultureclubdb.scrape.http import Blocked, PoliteFetcher


def test_parse_records_happy_path_and_placeholders():
    raw = json.dumps({
        "dataList": [
            {
                "strain_id": "04-830",
                "genus": "Rhodotorula ",
                "species": "babjevae",
                "cbs_number": " - ",
                "atcc_number": "unknown",
                "nrrl_number": "N/A",
                "geographic_origin": "California, USA",
                "source_country": "USA",
                "source_habitat_category": "Plant leaf",
                "date_of_isolation": "2004",
            },
            {
                "strain_id": "16-6649",
                "genus": "Rhodotorula",
                "species": "mucilaginosa",
                "cbs_number": "9999",
                "atcc_number": "1",
                "nrrl_number": "Y-1 ",
                "geographic_origin": "Unknown",
                "source_country": "?",
            },
            {
                "strain_id": "05-146",
                "genus": "Rhodotorula",
                "species": "-",
            },
        ]
    })
    rows, skipped = pf.parse_records(raw)
    assert skipped == 0
    assert len(rows) == 3
    assert [r["strain_id"] for r in rows] == ["04-830", "05-146", "16-6649"]

    r0 = rows[0]
    assert r0["name"] == "Rhodotorula babjevae"
    assert r0["cbs_number"] == ""
    assert r0["atcc_number"] == ""
    assert r0["nrrl_number"] == ""
    assert r0["geographic_origin"] == "California, USA"
    assert r0["date_of_isolation"] == "2004"

    r1 = rows[1]
    assert r1["strain_id"] == "05-146"
    assert r1["species"] == ""
    assert r1["name"] == "Rhodotorula"

    r2 = rows[2]
    assert r2["cbs_number"] == "9999"
    assert r2["atcc_number"] == "1"
    assert r2["nrrl_number"] == "Y-1"
    assert r2["geographic_origin"] == ""
    assert r2["source_country"] == ""


def test_parse_records_excludes_saccharomyces_by_default():
    raw = json.dumps({
        "dataList": [
            {"strain_id": "04-830", "genus": "Rhodotorula", "species": "babjevae"},
            {"strain_id": "40-105", "genus": "Saccharomyces", "species": "cerevisiae"},
            {"strain_id": "50-101", "genus": "saccharomyces", "species": "uvarum"},
        ]
    })
    rows, _ = pf.parse_records(raw)
    assert len(rows) == 1
    assert rows[0]["strain_id"] == "04-830"

    # With no exclusion
    rows_all, _ = pf.parse_records(raw, exclude_genus=[])
    assert len(rows_all) == 3


def test_parse_records_merges_duplicates_and_skips_invalid():
    raw = json.dumps({
        "dataList": [
            {"strain_id": "16-6649", "genus": "Rhodotorula", "species": "mucilaginosa", "cbs_number": "9999"},
            {"strain_id": "16-6649", "genus": "Rhodotorula", "species": "mucilaginosa", "atcc_number": "1"},
            {"strain_id": "NEED ID #!", "genus": "Starmera", "species": "caribaea"},
            {"strain_id": "", "genus": "Candida", "species": "albicans"},
        ]
    })
    rows, skipped = pf.parse_records(raw)
    assert skipped == 2
    assert len(rows) == 1
    assert rows[0]["strain_id"] == "16-6649"
    assert rows[0]["cbs_number"] == "9999"
    assert rows[0]["atcc_number"] == "1"


def test_natural_sort_order():
    raw = json.dumps({
        "dataList": [
            {"strain_id": "10-255D", "genus": "Pichia", "species": "a"},
            {"strain_id": "02-248.1", "genus": "Pichia", "species": "b"},
            {"strain_id": "00-201", "genus": "Pichia", "species": "c"},
            {"strain_id": "09-1462 Small", "genus": "Pichia", "species": "d"},
            {"strain_id": "09-1462 Large", "genus": "Pichia", "species": "e"},
            {"strain_id": "9-1", "genus": "Pichia", "species": "f"},
        ]
    })
    rows, _ = pf.parse_records(raw)
    ids = [r["strain_id"] for r in rows]
    assert ids == ["00-201", "02-248.1", "9-1", "09-1462 Large", "09-1462 Small", "10-255D"]


def test_invalid_json_or_missing_datalist_raises():
    with pytest.raises(ValueError, match="invalid JSON"):
        pf.parse_records("not valid json")

    with pytest.raises(ValueError, match="unexpected JSON layout"):
        pf.parse_records(json.dumps({"wrongKey": []}))

    with pytest.raises(ValueError, match="unexpected JSON layout"):
        pf.parse_records(json.dumps({"dataList": "not a list"}))


def test_cli_with_json_file(tmp_path):
    json_path = tmp_path / "data.json"
    json_path.write_text(json.dumps({
        "dataList": [
            {"strain_id": "16-6649", "genus": "Rhodotorula", "species": "mucilaginosa", "cbs_number": "9999"},
            {"strain_id": "04-830", "genus": "Rhodotorula", "species": "babjevae"},
            {"strain_id": "40-105", "genus": "Saccharomyces", "species": "cerevisiae"},
        ]
    }))
    out_csv = tmp_path / "out.csv"

    # Default: excludes Saccharomyces
    rc = pf.main(["--json", str(json_path), "--out", str(out_csv)])
    assert rc == 0
    lines = out_csv.read_text().splitlines()
    assert lines[0] == ",".join(pf.COLUMNS)
    assert len(lines) == 3  # header + 2 non-Saccharomyces strains
    assert lines[1].startswith("04-830,Rhodotorula babjevae")
    assert lines[2].startswith("16-6649,Rhodotorula mucilaginosa")

    # With --no-exclude-genus: includes all 3
    rc = pf.main(["--json", str(json_path), "--out", str(out_csv), "--no-exclude-genus"])
    assert rc == 0
    assert len(out_csv.read_text().splitlines()) == 4

    # File not found
    rc = pf.main(["--json", str(tmp_path / "missing.json"), "--out", str(out_csv)])
    assert rc == 2

    # Empty rows after filter
    only_sacc = tmp_path / "sacc.json"
    only_sacc.write_text(json.dumps({
        "dataList": [{"strain_id": "40-105", "genus": "Saccharomyces", "species": "cerevisiae"}]
    }))
    rc = pf.main(["--json", str(only_sacc), "--out", str(out_csv)])
    assert rc == 2


def test_cli_with_polite_fetcher_caching(tmp_path, monkeypatch):
    data = json.dumps({
        "dataList": [
            {"strain_id": "04-830", "genus": "Rhodotorula", "species": "babjevae"},
        ]
    }).encode("utf-8")

    requests = []

    def mock_urlopen(req, timeout=60):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        requests.append(url)
        if url.endswith("/robots.txt"):
            class Resp:
                status = 404
                headers = {}
                def read(self): return b""
                def __enter__(self): return self
                def __exit__(self, *a): pass
            return Resp()

        class Resp:
            status = 200
            headers = {"Content-Type": "application/json"}
            def read(self): return data
            def __enter__(self): return self
            def __exit__(self, *a): pass
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)

    cache_dir = tmp_path / "cache"
    out_csv = tmp_path / "out.csv"

    # First fetch: makes network request
    rc = pf.main(["--cache", str(cache_dir), "--out", str(out_csv)])
    assert rc == 0
    assert len(requests) > 0
    req_count = len(requests)

    # Second fetch without --refresh: served from cache, no network requests made
    rc = pf.main(["--cache", str(cache_dir), "--out", str(out_csv)])
    assert rc == 0
    assert len(requests) == req_count


def test_cli_handles_blocked(tmp_path, monkeypatch):
    def mock_urlopen(req, timeout=60):
        class Resp:
            status = 403
            headers = {"cf-mitigated": "challenge"}
            def read(self): return b"blocked"
            def __enter__(self): return self
            def __exit__(self, *a): pass
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)
    rc = pf.main(["--cache", str(tmp_path / "c"), "--out", str(tmp_path / "out.csv")])
    assert rc == 3
