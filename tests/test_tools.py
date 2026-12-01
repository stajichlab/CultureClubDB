import csv
import json
import subprocess
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]


def make_xlsx(p):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Synthetic NRRL-like catalog (banner row)"])
    ws.append(["NRRL No.", "Species", "Alt accessions"])
    ws.append([1234, "Aspergillus sp.", "ATCC 10500; CBS 513.88"])  # number-typed ID, multi-valued alias
    ws.append(["Y-1234", "Candida sp.", "CBS\xa01.88"])             # nbsp
    ws.append(["B-99", "Bacillus sp.", None])
    wb.save(p)


def test_profile_xlsx(tmp_path):
    x = tmp_path / "f.xlsx"
    make_xlsx(x)
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/profile_tabular.py"), str(x), "--label", "fixture",
                    "--out", str(tmp_path)], check=True)
    info = json.loads((tmp_path / "profile_fixture.json").read_text())
    s = info["sheets"]["Sheet"]
    assert s["header_row_guess"] == 2
    cols = {c["header_repr"]: c for c in s["columns"]}
    assert cols["'NRRL No.'"]["data_types"] == {"n": 1, "s": 2}
    assert cols["'Alt accessions'"]["multi_valued_cells"] == 1
    assert cols["'Alt accessions'"]["char_issues"]["nbsp"] == 1


def test_profile_csv(tmp_path):
    c = tmp_path / "i.csv"
    with open(c, "w", newline="", encoding="cp1252") as fh:
        w = csv.writer(fh)
        w.writerow(["accno", "name"])
        w.writerow(["NRRL 1", "Müller strain"])
    subprocess.run([sys.executable, "-I", str(ROOT / "tools/profile_tabular.py"), str(c), "--label", "internal",
                    "--out", str(tmp_path)], check=True)
    info = json.loads((tmp_path / "profile_internal.json").read_text())
    assert info["encoding"] == "cp1252" and info["sheets"]["csv"]["n_rows"] == 1


def test_extract_links():
    sys.path.insert(0, str(ROOT / "tools"))
    from extract_catalog_links import extract
    html = ('<h4>Downloads</h4><a href="/a/Fungi_Catalog_X.xlsx">Fungi Catalog [2.0M]</a>'
            '<a href="/b/Porkaryote.xlsx">Prokaryote Catalog</a><a href="/c/p.xlsx">Patent Catalog</a>')
    got = extract(html)
    assert [l for l, _ in got] == ["Fungi Catalog", "Prokaryote Catalog", "Patent Catalog"]
    assert got[0][1] == "https://apps.ars.usda.gov/a/Fungi_Catalog_X.xlsx"
