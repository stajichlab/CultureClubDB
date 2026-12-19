import csv

import pytest

from cultureclubdb.scrape import phaff_combine as pc

SPREAD_HEADER = ["strain_id", "name", "other_numbers", "host_category", "isolated_from", "origin", "date", "citations", "ownership"]
ONLINE_HEADER = [
    "strain_id", "name", "genus", "species", "cbs_number", "atcc_number", "nrrl_number", "other_collection_numbers",
    "synonym", "species_name_change", "geographic_origin", "source_country", "source_habitat_category", "source_habitat",
    "source_name", "date_of_isolation",
]


def write(path, header, rows):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def sources(tmp_path):
    spread = tmp_path / "spread.csv"
    online = tmp_path / "online.csv"
    write(spread, SPREAD_HEADER, [
        {"strain_id": "40-105", "name": "Saccharomyces cerevisiae", "other_numbers": "unknown", "host_category": "Clinical isolate",
         "isolated_from": "", "origin": "Japan", "date": "<1942", "citations": "", "ownership": "Owned by UCD or UC"},
        {"strain_id": "40-119", "name": "Saccharomyces  paradoxus", "other_numbers": "", "host_category": "",
         "isolated_from": "", "origin": "", "date": "", "citations": "", "ownership": ""},
    ])
    write(online, ONLINE_HEADER, [
        {"strain_id": "00-201", "name": "Yamadazyma scolyti", "genus": "Yamadazyma", "species": "scolyti", "cbs_number": "",
         "atcc_number": "", "nrrl_number": "", "other_collection_numbers": "", "synonym": "Pichia scolyti",
         "species_name_change": "", "geographic_origin": "Lassen County, California, USA", "source_country": "USA",
         "source_habitat_category": "Insect frass, plant tree", "source_habitat": "Pine bark", "source_name": "K. Boundy-Mills",
         "date_of_isolation": "2000"},
        {"strain_id": "00-202", "name": "", "genus": "Nakazawaea", "species": "ernobii", "cbs_number": "CBS 1234",
         "atcc_number": "", "nrrl_number": "", "other_collection_numbers": "unknown", "synonym": "", "species_name_change": "",
         "geographic_origin": "", "source_country": "", "source_habitat_category": "", "source_habitat": "",
         "source_name": "", "date_of_isolation": ""},
    ])
    return spread, online


def test_combine_maps_both_sources_and_sorts(sources):
    spread, online = sources
    rows = pc.combine(
        [dict(r) for r in csv.DictReader(open(spread, encoding="utf-8"))],
        [dict(r) for r in csv.DictReader(open(online, encoding="utf-8"))],
    )
    assert [r["strain_id"] for r in rows] == ["00-201", "00-202", "40-105", "40-119"]
    by_id = {r["strain_id"]: r for r in rows}

    sc = by_id["40-105"]
    assert sc["catalogue"] == pc.SPREADSHEET_CATALOGUE
    assert (sc["genus"], sc["species"]) == ("Saccharomyces", "cerevisiae")
    assert sc["host_category"] == "Clinical isolate"
    assert sc["other_numbers"] == ""  # placeholder "unknown" is blank
    assert sc["origin"] == "Japan" and sc["date"] == "<1942"

    online_row = by_id["00-201"]
    assert online_row["catalogue"] == pc.ONLINE_CATALOGUE
    assert online_row["host_category"] == "Insect frass, plant tree"
    assert online_row["isolated_from"] == "Pine bark"
    assert online_row["origin"] == "Lassen County, California, USA"
    assert online_row["date"] == "2000"
    assert online_row["synonym"] == "Pichia scolyti"


def test_name_falls_back_to_genus_and_species(sources):
    _, online = sources
    rows = [r for r in csv.DictReader(open(online, encoding="utf-8")) if r["strain_id"] == "00-202"]
    rec = pc.map_online_row(rows[0])
    assert rec["name"] == "Nakazawaea ernobii"
    assert rec["cbs_number"] == "CBS 1234"
    assert rec["other_numbers"] == ""


def test_duplicate_strain_kept_once_with_blanks_filled():
    spread_row = {"strain_id": "1-1", "name": "Saccharomyces cerevisiae", "other_numbers": "", "host_category": "",
                  "isolated_from": "", "origin": "", "date": "", "citations": "", "ownership": ""}
    online_row = {"strain_id": "1-1", "name": "", "genus": "Saccharomyces", "species": "cerevisiae", "cbs_number": "CBS 9",
                  "atcc_number": "", "nrrl_number": "", "other_collection_numbers": "", "synonym": "", "species_name_change": "",
                  "geographic_origin": "Kenya", "source_country": "", "source_habitat_category": "", "source_habitat": "",
                  "source_name": "", "date_of_isolation": ""}
    rows = pc.combine([spread_row], [online_row])
    assert len(rows) == 1
    assert rows[0]["origin"] == "Kenya" and rows[0]["cbs_number"] == "CBS 9"
    assert rows[0]["catalogue"] == pc.SPREADSHEET_CATALOGUE  # first copy wins for the source label


def test_sort_key_is_numeric():
    ids = ["40-1051", "9-1", "40-105", "10-1"]
    assert sorted(ids, key=lambda s: pc.sort_key({"strain_id": s})) == ["9-1", "10-1", "40-105", "40-1051"]


def test_layout_change_raises(tmp_path):
    bad = tmp_path / "bad.csv"
    write(bad, ["strain_id", "name"], [{"strain_id": "1", "name": "x"}])
    with pytest.raises(ValueError, match="layout changed"):
        pc._read(bad, pc.SPREADSHEET_REQUIRED, "spreadsheet")


def test_cli_writes_combined_csv(sources, tmp_path):
    spread, online = sources
    out = tmp_path / "phaff.csv"
    assert pc.main(["--saccharomyces", str(spread), "--online", str(online), "--out", str(out)]) == 0
    got = list(csv.DictReader(open(out, encoding="utf-8")))
    assert len(got) == 4
    assert list(got[0].keys()) == pc.COLUMNS


def test_cli_exit_2_when_no_rows(tmp_path):
    spread = tmp_path / "s.csv"
    online = tmp_path / "o.csv"
    write(spread, SPREAD_HEADER, [])
    write(online, ONLINE_HEADER, [])
    assert pc.main(["--saccharomyces", str(spread), "--online", str(online), "--out", str(tmp_path / "o2.csv")]) == 2
