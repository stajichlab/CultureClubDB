import csv
import json

import openpyxl

from cultureclubdb.build import INTERNAL, build, parse_alias, load_registry


def xlsx(path, header, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    wb.save(path)


def fixtures(tmp_path):
    xlsx(tmp_path / "f.xlsx", ["nrrl_text", "current_name", "CROSS REFERENCE", "ACESSION DATE", "COUNTRY"],
         [["1234", "Absidia anomala", "ATCC 22738=CBS 125.68=NRRL A-9483=Blakeslee C369", None, "USA"],
          [1235.0, "Absidia glauca", "N.A.", None, None],
          ["Y-6762-3", "Candida sp.", None, None, None]])
    xlsx(tmp_path / "p.xlsx", ["NRRL Number", "Current Name", "Cross Reference"], [["B-1234", "Bacillus sp.", "DSM 2325"]])
    xlsx(tmp_path / "t.xlsx", ["NRRL NUMBER", "CURRENT NAME", "ACCESSION DATE", "date_accessioned"],
         [["1234", "Absidia anomala  ", None, None]])
    with open(tmp_path / "i.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["1234", "NRRL", "Absidia", "anomala", "", "", "FALSE", "1963-12-04", "x", "", "Soil", "", "Poland", "F", "F", "T"])
        w.writerow(["1235", "NRRL", "Mortierella", "glauca", "", "", "FALSE", "1963-12-04", "x", "Mucor sp=<None>=Am4-15", "", "", "", "F", "F", "T"])
        w.writerow(["A-1234", "NRRL", "Mucor", "hiemalis", "", "", "FALSE", "1963-12-04", "x", "", "", "", "", "F", "F", "T"])
    return [("nrrl_fungi", tmp_path / "f.xlsx"), ("nrrl_prokaryote", tmp_path / "p.xlsx"),
            ("nrrl_patent", tmp_path / "t.xlsx"), (INTERNAL, tmp_path / "i.csv")]


def test_merge_and_flags(tmp_path):
    out = tmp_path / "out"
    m, rep = build(fixtures(tmp_path), out)
    recs = {r["accession"]: r for r in json.loads((out / "strains.json").read_text())}
    # bare 1234 merges across fungi, patent and internal; B-1234 and A-1234 stay separate strains
    assert recs["NRRL:1234"]["sources"] == ["nrrl_fungi", "nrrl_patent", INTERNAL]
    assert recs["NRRL:1234"]["group"] == "public"
    assert "NRRL:B-1234" in recs and recs["NRRL:B-1234"]["group"] == "public"
    assert recs["NRRL:A-1234"]["group"] == "internal"
    assert recs["NRRL:1235"]["name"] == "Absidia glauca"          # float-typed ID cell
    assert recs["NRRL:Y-6762-3"]["suffix"] == "-3"
    assert m["by_group"] == {"public": 4, "internal": 1}   # 1235 merges into the public record
    assert rep["unparsed_ids"] == []
    assert [c["key"] for c in rep["name_conflicts"]] == ["NRRL:1235"]   # surfaced in the report, and kept as another name
    assert recs["NRRL:1235"]["other_names"] == [
        {"name": "Mortierella glauca", "source": INTERNAL, "kind": "source_name"},
        {"name": "Mucor sp", "source": INTERNAL, "kind": "xref_name"}]
    assert recs["NRRL:1235"]["alias_unparsed"] == ["Am4-15"]          # <None> skipped, Mucor sp is a name, not an alias


def test_aliases_keep_everything(tmp_path):
    out = tmp_path / "out"
    build(fixtures(tmp_path), out)
    r = {x["accession"]: x for x in json.loads((out / "strains.json").read_text())}["NRRL:1234"]
    assert [a["norm"] for a in r["aliases"]] == ["ATCC:22738", "CBS:125.68", "NRRL:A-9483"]
    assert r["alias_unparsed"] == ["Blakeslee C369"]               # never dropped
    assert r["name"] == "Absidia anomala"                           # trailing whitespace stripped


def test_exclude_nonpublic_never_reads_internal(tmp_path):
    out = tmp_path / "out"
    m, _ = build(fixtures(tmp_path), out, exclude_nonpublic=True)
    text = (out / "strains.json").read_text() + (out / "manifest.json").read_text()
    assert INTERNAL not in text and "A-1234" not in text and "Poland" not in text
    assert m["by_group"] == {"public": 4}


def test_parse_alias():
    reg = load_registry()
    assert parse_alias("UCD-FST 76-12", reg)[0] == "UCD-FST:76-12"
    assert parse_alias("IFO 6666", reg)[0] == "NBRC:6666"          # historic code mapped
    assert parse_alias("A-9483", reg)[0] == "NRRL:A-9483"
    assert parse_alias("N.A.", reg) == "skip"
    assert parse_alias("Blakeslee C369", reg) is None


def test_old_names_are_columns_and_lookups(tmp_path):
    out = tmp_path / "out"
    build(fixtures(tmp_path), out)
    rows = [ln.split("\t") for ln in (out / "strains.tsv").read_text().splitlines()]
    h = rows[0]
    r = next(x for x in rows[1:] if x[0] == "NRRL:1235")
    assert r[h.index("current_name")] == "Absidia glauca" and r[h.index("genus")] == "Absidia"
    assert r[h.index("old_names")] == "Mortierella glauca;Mucor sp"
    names = [ln.split("\t") for ln in (out / "names.tsv").read_text().splitlines()[1:]]
    hits = {(n[0], n[2], n[3]) for n in names}
    assert ("mortierella glauca", "old", "NRRL:1235") in hits           # old name finds the strain
    assert ("mucor sp", "xref_name", "NRRL:1235") in hits
    assert ("absidia glauca", "current", "NRRL:1235") in hits


def test_internal_flags_named(tmp_path):
    import csv
    p = tmp_path / "i.csv"
    with open(p, "w", newline="") as fh:
        csv.writer(fh).writerow(["777", "NRRL", "Absidia", "anomala", "", "", "TRUE", "1963-12-04", "x", "", "", "", "", "FALSE", "TRUE", "TRUE"])
    from cultureclubdb.build import read_rows, INTERNAL
    import yaml
    cols = yaml.safe_load(open("schema/columns.yaml"))
    d = next(read_rows(p, INTERNAL, cols))
    assert d["extra"] == {"collection": "NRRL", "type_strain": True, "nrrl_catalog": False, "nrrl_dead": True, "nrrl_lyo": True}
    assert d["type_strain"] == "YES"
