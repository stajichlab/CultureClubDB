import json

from test_build import xlsx
from cultureclubdb.build import build

NAMES = "\n".join([
    "11\t|\tAbsidia anomala\t|\t\t|\tscientific name\t|",
    "11\t|\tMucor anomalus\t|\t\t|\tsynonym\t|",
    "13\t|\tLichtheimia corymbifera\t|\t\t|\tscientific name\t|",
    "13\t|\tAbsidia corymbifera\t|\t\t|\tsynonym\t|",
    "13\t|\tMycocladus corymbifer\t|\t\t|\tsynonym\t|",
    "13\t|\tAbsidia corymbifera (Cohn) Saccardo & Trotter\t|\t\t|\tauthority\t|",   # authority is not a synonym
    "21\t|\tFoo bar\t|\t\t|\tscientific name\t|",
    "22\t|\tFoo bar\t|\t\t|\tscientific name\t|",                                         # homonym: ambiguous, never guessed
]) + "\n"


def test_links_synonyms_and_flags_unresolved(tmp_path):
    xlsx(tmp_path / "f.xlsx", ["nrrl_text", "current_name"],
         [["1", "Absidia anomala"], ["2", "Absidia corymbifera"], ["3", "Foo bar"], ["4", "Mucor sp."],
          ["5", "Absidia anomala var. x (Auth.) Y"], ["6", "Unknownia nova"]])
    nd = tmp_path / "names.dmp"
    nd.write_text(NAMES)
    out = tmp_path / "out"
    m, _ = build([("nrrl_fungi", tmp_path / "f.xlsx")], out, names_dmp=nd)
    r = {x["accession"]: x for x in json.loads((out / "strains.json").read_text())}
    taxa = json.loads((out / "taxa.json").read_text())
    assert r["NRRL:1"]["taxid"] == "11" and r["NRRL:5"]["taxid"] == "11"          # binomial fallback for infraspecific names
    assert r["NRRL:2"]["taxid"] == "13"                                            # current name was itself a synonym
    assert taxa["13"]["name"] == "Lichtheimia corymbifera"
    assert sorted(x["name"] for x in taxa["13"]["synonyms"]) == ["Absidia corymbifera", "Mycocladus corymbifer"]
    assert all("taxid" not in r[k] for k in ("NRRL:3", "NRRL:4", "NRRL:6"))        # ambiguous, no binomial, unknown
    assert m["taxonomy"]["linked"] == 3 and m["taxonomy"]["ambiguous"] == 1
    assert m["taxonomy"]["no_binomial"] == 1 and m["taxonomy"]["no_match"] == 1 and m["taxonomy"]["linked_via_synonym"] == 1
    rows = [ln.split("\t") for ln in (out / "strains.tsv").read_text().splitlines()]
    h = rows[0]
    two = next(x for x in rows[1:] if x[0] == "NRRL:2")
    assert two[h.index("taxonomy_synonyms")] == "Mycocladus corymbifer"           # current name itself is not repeated
    lookup = {(x.split("\t")[0]): x.split("\t")[3] for x in (out / "taxa_names.tsv").read_text().splitlines()[1:]}
    assert lookup["mycocladus corymbifer"] == "13" and lookup["lichtheimia corymbifera"] == "13"
