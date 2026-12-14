from cultureclubdb.scrape import cbs_process_downloads as cbs


def test_merged_taxon_name_header_is_read():
    rows = [{"ID": "105909", "CBS number": "CBS 155042", "Taxon name new.Taxon name": "Cladosporium sphaerospermum"},
            {"ID": "1", "CBS number": "CBS 155043", "Taxon name new.Taxon name": "-"},
            {"ID": "2", "CBS number": "CBS 155044", "Taxon name": "", "new.Taxon name": "Acidiella x"}]
    out, skipped = cbs.parse_rows(rows)
    assert skipped == 0
    assert [r["name"] for r in out] == ["Cladosporium sphaerospermum", "", "Acidiella x"]


def test_several_page_files_are_merged_and_deduplicated(tmp_path):
    head = "ID\tCBS number\tTaxon name new.Taxon name\n"
    (tmp_path / "CBS_report1.tsv").write_text(head + "1\tCBS 100\tAspergillus a\n2\tCBS 101\tAspergillus b\n")
    (tmp_path / "CBS_report2.tsv").write_text(head + "2\tCBS 101\tAspergillus b\n3\tCBS 102\t-\n")
    out = tmp_path / "cbs.csv"
    assert cbs.main(["--table", str(tmp_path / "CBS_report1.tsv"), str(tmp_path / "CBS_report2.tsv"), "--out", str(out)]) == 0
    lines = out.read_text().splitlines()
    assert lines[0].split(",")[:4] == ["strain_id", "cbs_number", "record_id", "name"]
    assert [line.split(",")[0] for line in lines[1:]] == ["100", "101", "102"]
    assert lines[3].split(",")[:4] == ["102", "CBS 102", "3", ""]                   # "-" name is left empty
