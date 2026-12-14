import email.message

import pytest

from cultureclubdb.scrape import phaff_mhtml as ph

HEAD = "<tr><th>Strain ID</th><th>Genus</th><th>Species</th><th>CBS Number</th><th>ATCC Number</th><th>NRRL Number</th><th></th></tr>"


def row(sid, genus, sp, cbs="", atcc="", nrrl=""):
    return (f"<tr><td>{sid}</td><td>{genus}</td><td>{sp}</td><td>{cbs}</td><td>{atcc}</td><td>{nrrl}</td>"
            "<td>view | add to cart</td></tr>")


def page(*rows, head=HEAD):
    return f"<html><body><table>{head}{''.join(rows)}<tr><td>NRRL #</td><td>{{{{ singleItem.nrrl_number }}}}</td></tr></table></body></html>"


def write_mhtml(path, html):
    m = email.message.EmailMessage()
    m.set_content(html, subtype="html")
    m.add_related(b"\xff\xd8", "image", "jpeg", cid="x")
    path.write_bytes(m.as_bytes())


def test_rows_placeholders_and_template_rows_are_handled():
    html = page(row("04-830", "Rhodotorula", "babjevae"),
                row("16-6649", "Rhodotorula", "mucilaginosa", cbs="CBS 9999", atcc="ATCC 1", nrrl="Y-1 "),
                row("05-146", "Rhodotorula", "-"),
                row("", "Rhodotorula", "empty id skipped"),
                row("{{ row.id }}", "{{ row.genus }}", "{{ row.species }}"))
    recs, n = ph.parse_tables(html)
    assert n == 3
    assert [r["strain_id"] for r in recs] == ["04-830", "16-6649", "05-146"]
    assert recs[0]["name"] == "Rhodotorula babjevae" and recs[0]["cbs_number"] == ""
    assert recs[1]["cbs_number"] == "CBS 9999" and recs[1]["atcc_number"] == "ATCC 1" and recs[1]["nrrl_number"] == "Y-1"
    assert recs[2]["species"] == ""                                              # "-" is a placeholder
    assert recs[2]["name"] == "Rhodotorula"


def test_duplicates_across_pages_fill_gaps_and_keep_one():
    a = ph.parse_tables(page(row("16-6649", "Rhodotorula", "mucilaginosa")))[0]
    b = ph.parse_tables(page(row("16-6649", "Rhodotorula", "mucilaginosa", cbs="CBS 9999"), row("04-830", "Rhodotorula", "babjevae")))[0]
    merged = ph.merge([a, b])
    assert [r["strain_id"] for r in merged] == ["16-6649", "04-830"]
    assert merged[0]["cbs_number"] == "CBS 9999"


def test_layout_change_is_an_error():
    with pytest.raises(ValueError, match="layout may have changed"):
        ph.parse_tables("<table><tr><td>something else</td></tr></table>")


def test_cli_writes_sorted_csv_and_exit_codes(tmp_path):
    p1, p2 = tmp_path / "1.mhtml", tmp_path / "2.mhtml"
    write_mhtml(p1, page(row("16-6649", "Rhodotorula", "mucilaginosa"), row("04-830", "Rhodotorula", "babjevae")))
    write_mhtml(p2, page(row("16-6649", "Rhodotorula", "mucilaginosa", nrrl="Y-9")))
    out = tmp_path / "phaff_online.csv"
    assert ph.main(["--mhtml", str(p1), str(p2), "--out", str(out)]) == 0
    lines = out.read_text().splitlines()
    assert lines[0] == ",".join(ph.COLUMNS)
    assert [line.split(",")[0] for line in lines[1:]] == ["04-830", "16-6649"]   # numeric ID order
    assert lines[2].endswith(",Y-9")                                              # gap filled from the second page
    empty = tmp_path / "empty.mhtml"
    write_mhtml(empty, "<html><body><p>no results</p></body></html>")
    assert ph.main(["--mhtml", str(empty), "--out", str(tmp_path / "x.csv")]) == 2


def test_exclude_genus_leaves_out_the_spreadsheet_genus(tmp_path):
    p = tmp_path / "mixed.mhtml"
    write_mhtml(p, page(row("16-6649", "Rhodotorula", "mucilaginosa"), row("40-119", "Saccharomyces", "cerevisiae")))
    out = tmp_path / "out.csv"
    assert ph.main(["--mhtml", str(p), "--out", str(out), "--exclude-genus", "Saccharomyces"]) == 0
    ids = [line.split(",")[0] for line in out.read_text().splitlines()[1:]]
    assert ids == ["16-6649"]
