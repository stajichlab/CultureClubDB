#!/usr/bin/env python3
"""Generate tests/fixtures/site_fixture.json: a tiny synthetic site.json for the browser tests (no real catalog rows).

    python tests/make_site_fixture.py            # runs the real build + export on synthetic workbooks
Covers: series sharing a number, alias codes (IFO -> NBRC), a legacy A- alias, old names, taxonomy synonyms (one stored with an
authority tail), an internal-only record, an internal row merged into a public record, and a name containing HTML.
"""
import csv
import sys
import tempfile
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cultureclubdb.build import INTERNAL, build  # noqa: E402
from cultureclubdb.export_site import export  # noqa: E402


def xlsx(path, header, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    wb.save(path)


FUNGI_H = ["nrrl_text", "current_name", "RISK GROUP", "CROSS REFERENCE", "SOURCE", "ACESSION DATE", "SUBSTRATE", "LOCATION DETAIL", "COUNTRY", "TYPE STRAIN", "OPTIMUM TEMP"]
NAMES = "\n".join([
    "11\t|\tAbsidia anomala\t|\t\t|\tscientific name\t|", "11\t|\tMucor anomalus\t|\t\t|\tsynonym\t|",
    "13\t|\tLichtheimia corymbifera\t|\t\t|\tscientific name\t|", "13\t|\tAbsidia corymbifera\t|\t\t|\tsynonym\t|",
    "13\t|\tMycocladus corymbifer\t|\t\t|\tsynonym\t|",
    "31\t|\tLodderomyces parapsilosis\t|\t\t|\tscientific name\t|", "31\t|\tMonilia parapsilosis\t|\t\t|\tsynonym\t|",
    "31\t|\tCandida parapsilosis (Ashford) Langeron & Talice\t|\t\t|\tsynonym\t|",
]) + "\n"


def main(out):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        xlsx(d / "f.xlsx", FUNGI_H, [
            ["1234", "Absidia anomala", 1, "ATCC 22738=CBS 125.68=NRRL A-9483=Blakeslee C369=IFO 77", "Test Collection", None, "Soil", "Plot 5", "USA", "YES", 24],
            ["1235", "Absidia glauca", 1, "N.A.", "Test Collection", None, "Dung", "", "Poland", "NO", 0],
            ["1300", "Lichtheimia corymbifera", 1, "CBS 429.75", "Test Collection", None, "Seed", "", "Ghana", "NO", 26],
            ["Y-182", "Candida parapsilosis", 1, "ATCC 2521=NRRL Y-543", "Test Collection", None, "Urinary bladder", "Copenhagen", "Denmark", "NO", 25],
            ["Y-543", "Candida parapsilosis", 1, "NRRL Y-182", "Test Collection", None, "Bladder", "", "Denmark", "NO", 25],
            ["Y-1234", "Zygosaccharomyces rouxii", 1, None, "Test Collection", None, "Maple butter", "", "Canada", "NO", 25],
            ["YB-1234", "Candida pseudorhagii", 1, "CBS 9997", "Test Collection", None, "Bark beetle", "", "Canada", "YES", 25],
            ["1400", "Fusarium test <img src=x> & co", 1, None, "Test Collection", None, "Wheat", "", "Germany", "NO", 25],
            ["1403", "Aspergillus testus", 1, None, "Test Collection", None, "Soil", "", "US(1945)", "NO", 25],   # country normalized to USA, raw kept
            ["1402", "Penicillium decoy", 1, "NRRL Y-1825=ATCC 5", "Test Collection", None, "Wheat", "", "Germany", "NO", 25],   # distractor: fuzzy text matches for `NRRL Y-182`
            ["1401", "Fusarium graminearum", 1, None, "Test Collection", None, "Wheat", "", "Germany", "YES", 25],
        ])
        xlsx(d / "p.xlsx", ["NRRL Number", "Current Name", "Cross Reference", "source", "Country", "type_strain"], [
            ["B-1234", "Bacillus subtilis", "DSM 10", "Test Collection", "USA", "YES"],
            ["NRS-1234", "Bacillus licheniformis", None, "Test Collection", "USA", "NO"],
            ["B-99", "Bacillus sp.", None, "Test Collection", "USA", "NO"],
        ])
        xlsx(d / "t.xlsx", ["NRRL NUMBER", "CURRENT NAME", "CROSS REFERENCE", "SOURCE", "COUNTRY"], [["2209", "Streptomyces aureofaciens  ", "N.A.", "Test Lab", "US"]])
        with open(d / "i.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["1235", "NRRL", "Mortierella", "glauca", "", "", "FALSE", "1963-12-04", "x", "", "Soil", "", "Poland", "F", "F", "T"])
            w.writerow(["A-1234", "NRRL", "Mucor", "hiemalis", "", "", "FALSE", "1963-12-04", "x", "", "Forest soil", "", "Poland", "F", "F", "T"])
            w.writerow(["A-9483", "NRRL", "Rhizopus", "oryzae", "", "", "FALSE", "1963-12-04", "x", "", "", "", "Peru", "F", "F", "T"])
            w.writerow(["1301", "NRRL", "Absidia", "corymbifera", "", "", "FALSE", "1963-12-04", "x", "", "", "", "Peru", "F", "F", "T"])
        (d / "names.dmp").write_text(NAMES)
        srcs = [("nrrl_fungi", d / "f.xlsx"), ("nrrl_prokaryote", d / "p.xlsx"), ("nrrl_patent", d / "t.xlsx"), (INTERNAL, d / "i.csv")]
        build(srcs, d / "b", names_dmp=d / "names.dmp")
        coll = d / "coll" / "fgsc"
        coll.mkdir(parents=True)
        (coll / "collection.yaml").write_text((ROOT / "collections/fgsc/collection.yaml").read_text())
        from cultureclubdb.scrape.fgsc import COLUMNS, write_csv
        mk = lambda **kw: {**dict.fromkeys(COLUMNS, ""), **kw}
        write_csv([mk(strain_id="A1234", record_id="101", species="nidulans", group="Aspergillus test group", reporting_genes="riboA1;wA3", alt_stock_no="M1085"),
                   mk(strain_id="2489", record_id="7", species="crassa", group="Neurospora wild types"),
                   mk(strain_id="A999", record_id="8", species="<img src=x>", group="Escaping test")], coll / "fgsc.csv")
        export(d / "b", d / "s", d / "coll")
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes((d / "s" / "site.json").read_bytes())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "tests/fixtures/site_fixture.json"))
    print("wrote fixture")
