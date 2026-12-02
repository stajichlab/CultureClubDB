import json

import pytest

from test_build import xlsx
from cultureclubdb.build import INTERNAL, build, parse_alias, load_registry
from cultureclubdb.geo import load_table, normalize_country

TABLE = load_table()


@pytest.mark.parametrize("raw,want", [
    ("USA", "USA"), ("US", "USA"), ("U.S.A.", "USA"), ("United States", "USA"), ("usa", "USA"), ("US()", "USA"),
    ("US(1945)", "USA"), ("USA 2006", "USA"), ("USA, 1990", "USA"), ("USA (3/10/2023)", "USA"), ("USA (15 Sep 2019)", "USA"),
    ("UK", "United Kingdom"), ("England", "United Kingdom"), ("CH", "Switzerland"), ("JP", "Japan"),
    ("Panama(1944)", "Panama"), ("Nepal 1999", "Nepal"), ("Chile (Nov 2014)", "Chile"), ("Japan?", "Japan"), ("Sweden?", "Sweden"),
    ("The Netherlands?", "Netherlands"), ("Columbia", "Colombia"), ("Phillipines", "Philippines"), ("-1976", ""), ("Unknown", ""),
    ("unknown", ""), ("PRC", "China"), ("Peoples Republic of China", "China"), ("Trinidad, Antilles", "Trinidad and Tobago"),
    ("Korea", "Korea"),                 # ambiguous: left as given, not guessed
    ("Republic of China", "Republic of China"),
    ("Vero-Uruguay", "Vero-Uruguay"), ("Poland", "Poland"), ("", ""),
])
def test_country(raw, want):
    assert normalize_country(raw, TABLE) == want


def src(tmp_path, name, header, rows):
    xlsx(tmp_path / name, header, rows)
    return tmp_path / name


def test_override_dates_html_country(tmp_path):
    f = src(tmp_path, "f.xlsx", ["nrrl_text", "current_name", "CROSS REFERENCE", "ACESSION DATE", "COUNTRY"], [
        ["Y-2154X Y-2155 -1", "Nakazawaea holstii", "CBS 4142=Y-2154 X Y-2155", None, None],
        [36497, "<I>Fusarium tricinctum</I>", None, "Fusarium staphyleae", "US(1945)"],
        [36498, "Fusarium x", None, "1929-01-01 00:00:00", "Columbia"],
    ])
    out = tmp_path / "o"
    m, rep = build([("nrrl_fungi", f)], out)
    r = {x["accession"]: x for x in json.loads((out / "strains.json").read_text())}
    assert "NRRL:Y-2154XY-2155-1" in r and rep["unparsed_ids"] == []
    assert rep["id_overrides_used"][0]["raw"] == "Y-2154X Y-2155 -1"
    assert r["NRRL:Y-2154XY-2155-1"]["accession_raw"] == "Y-2154X Y-2155 -1"        # raw text kept, searchable
    assert r["NRRL:36497"]["name"] == "Fusarium tricinctum"                        # formatting tag stripped
    assert "accession_date" not in r["NRRL:36497"] and rep["bad_dates"][0]["raw"] == "Fusarium staphyleae"
    assert r["NRRL:36497"]["country"] == "USA" and r["NRRL:36497"]["country_raw"] == "US(1945)"
    assert r["NRRL:36498"]["country"] == "Colombia" and r["NRRL:36498"]["accession_date"] == "1929-01-01"
    assert m["quality"]["bad_dates"] == 1 and m["quality"]["countries_changed"] == 2


def test_alias_rules(tmp_path):
    reg = load_registry()
    assert parse_alias("FRC R-6354", reg)[0] == "FRC:R-6354"
    assert parse_alias("FRC-R 12", reg)[0] == "FRC-R:12"                              # longest code wins
    assert parse_alias("VKM F-1", reg)[0] == "VKM:F-1"
    f = src(tmp_path, "f.xlsx", ["nrrl_text", "current_name", "CROSS REFERENCE"], [
        [1, "Mucor hiemalis", "FRC R-6354=12=Mucor sp?=Pilaira=Blakeslee=Smith strain 5=0"],
        [2, "Pilaira anomala", None],
    ])
    out = tmp_path / "o"
    m, rep = build([("nrrl_fungi", f)], out)
    r = {x["accession"]: x for x in json.loads((out / "strains.json").read_text())}["NRRL:1"]
    assert [a["norm"] for a in r["aliases"]] == ["FRC:R-6354"]
    assert r["extra"]["nrrl_fungi"]["xref_numeric"] == ["12", "0"] and rep["numeric_xref_tokens"] == 2
    assert [o["name"] for o in r["other_names"]] == ["Mucor sp?", "Pilaira"]           # Pilaira is a genus in the data
    assert sorted(r["alias_unparsed"]) == ["Blakeslee", "Smith strain 5"]                      # Blakeslee is not a genus here: kept as given


def test_conflict_kinds(tmp_path):
    f = src(tmp_path, "f.xlsx", ["nrrl_text", "current_name"], [
        [1, "Anthostona avocetta"], [2, "Streptomyces thioluteus"], [3, "Lichtheimia corymbifera"], [4, "Absidia glauca"]])
    t = src(tmp_path, "t.xlsx", ["NRRL NUMBER", "CURRENT NAME"], [
        [1, "Anthostoma avocetta"], [2, "Mycobacterium smegmatis"], [3, "Absidia corymbifera"], [4, "Absidia zychae"]])
    nd = tmp_path / "names.dmp"
    nd.write_text("13\t|\tLichtheimia corymbifera\t|\t\t|\tscientific name\t|\n13\t|\tAbsidia corymbifera\t|\t\t|\tsynonym\t|\n")
    out = tmp_path / "o"
    m, rep = build([("nrrl_fungi", f), ("nrrl_patent", t)], out, names_dmp=nd)
    kinds = {c["key"]: c["kind"] for c in rep["name_conflicts"]}
    assert kinds == {"NRRL:1": "spelling", "NRRL:2": "genus_differs", "NRRL:3": "synonym", "NRRL:4": "species_differs"}
    assert m["quality"]["name_conflicts"] == {"spelling": 1, "genus_differs": 1, "synonym": 1, "species_differs": 1}
    rows = (out / "conflicts.tsv").read_text().splitlines()
    assert rows[0].startswith("accession\tkind") and len(rows) == 5
