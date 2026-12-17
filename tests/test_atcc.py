import csv
import json
from pathlib import Path
import pytest

from cultureclubdb.scrape import atcc
from cultureclubdb.scrape.http import Blocked, PoliteFetcher


SAMPLE_RESULTS = [
    {
        "title": "Aspergillus fumigatus Fresenius - 1022D-2 | ATCC",
        "raw": {
            "atccz32xnumber": "1022D-2",
            "organismacceptedname": ["<i>Aspergillus fumigatus</i> Fresenius"],
            "strainz32xdesignation": None,
            "typez32xstrain": "No",
            "biosafetyz32xlevel": "BSL 1",
            "productformat": "Freeze-dried",
            "productz32xtype": ["Nucleic acid"],
            "depositors": "ATCC",
            "isolationz32xsource": "unknown",
            "geographicalisolationcountry": "n/a",
            "derivedfrom": [
                '<i>Aspergillus fumigatus</i> NRRL 163 [118, CBS 133.61] <a href="https://www.atcc.org/products/1022">(ATCC 1022)</a>'
            ],
        },
    },
    {
        "title": "Hannaella theobromatis - TSD-426 | ATCC",
        "raw": {
            "atccz32xnumber": "TSD-426",
            "organismacceptedname": ["Hannaella theobromatis"],
            "strainz32xdesignation": "<span>KLG-063</span>",
            "typez32xstrain": "Yes",
            "biosafetyz32xlevel": "BSL 1",
            "productformat": "Frozen",
            "productz32xtype": "Yeast",
            "depositors": "J. Doe",
            "isolationz32xsource": "Cacao leaf",
            "geographicalisolationcountry": "Ecuador",
            "derivedfrom": None,
        },
    },
]


def test_parse_record_happy_path():
    rec = atcc.parse_record(SAMPLE_RESULTS[1])
    assert rec is not None
    assert rec["strain_id"] == "TSD-426"
    assert rec["name"] == "Hannaella theobromatis"
    assert rec["strain_designation"] == "KLG-063"
    assert rec["type_strain"] == "Yes"
    assert rec["biosafety_level"] == "BSL 1"
    assert rec["product_format"] == "Frozen"
    assert rec["product_type"] == "Yeast"
    assert rec["depositor"] == "J. Doe"
    assert rec["isolation_source"] == "Cacao leaf"
    assert rec["country"] == "Ecuador"
    assert rec["derived_from"] == ""
    assert rec["record_url"] == "https://www.atcc.org/products/tsd-426"


def test_placeholder_and_html_cleanup():
    rec = atcc.parse_record(SAMPLE_RESULTS[0])
    assert rec is not None
    assert rec["strain_id"] == "1022D-2"
    assert rec["name"] == "Aspergillus fumigatus Fresenius"
    assert rec["isolation_source"] == ""
    assert rec["country"] == ""
    assert rec["derived_from"] == "Aspergillus fumigatus NRRL 163 [118, CBS 133.61] (ATCC 1022)"


def test_skipped_template_and_empty_id():
    # Template leftovers
    tpl_res = {
        "title": "{{ title }}",
        "raw": {"atccz32xnumber": "{{ atccnumber }}"},
    }
    assert atcc.parse_record(tpl_res) is None

    # Empty strain id
    empty_res = {
        "title": "Nothing",
        "raw": {"atccz32xnumber": ""},
    }
    assert atcc.parse_record(empty_res) is None


def test_sorting():
    rows = [
        {"strain_id": "1023"},
        {"strain_id": "1022D-2"},
        {"strain_id": "1022"},
        {"strain_id": "TSD-9"},
        {"strain_id": "TSD-150"},
    ]
    sorted_rows = atcc.sort_rows(rows)
    assert [r["strain_id"] for r in sorted_rows] == [
        "1022",
        "1022D-2",
        "1023",
        "TSD-9",
        "TSD-150",
    ]


def test_crawl_happy_path_and_deduplication(tmp_path):
    # Two buckets; bucket 1 has strain 1022 and 1023; bucket 2 has 1022 with additional info
    def fake_post_json(url, payload):
        first = payload["firstResult"]
        aq = payload["aq"]
        if "bucket1" in aq:
            return {
                "totalCount": 2,
                "results": [
                    {
                        "raw": {
                            "atccz32xnumber": "1022",
                            "organismacceptedname": ["Aspergillus fumigatus"],
                            "strainz32xdesignation": "",
                        }
                    },
                    {
                        "raw": {
                            "atccz32xnumber": "1023",
                            "organismacceptedname": ["Aspergillus niger"],
                        }
                    },
                ],
            }
        elif "bucket2" in aq:
            return {
                "totalCount": 1,
                "results": [
                    {
                        "raw": {
                            "atccz32xnumber": "1022",
                            "organismacceptedname": ["Aspergillus fumigatus"],
                            "strainz32xdesignation": "NRRL 163",
                        }
                    }
                ],
            }
        return {"totalCount": 0, "results": []}

    f = PoliteFetcher(tmp_path, delay=0)
    f.post_json = fake_post_json

    rows = atcc.crawl(f, bucket_paths=["bucket1", "bucket2"])
    assert len(rows) == 2
    assert [r["strain_id"] for r in rows] == ["1022", "1023"]
    # Blank strain_designation should be filled in from the second bucket occurrence
    assert rows[0]["strain_designation"] == "NRRL 163"


def test_crawl_raises_on_layout_change(tmp_path):
    f = PoliteFetcher(tmp_path, delay=0)
    f.post_json = lambda url, payload: {"error": "unexpected format"}

    with pytest.raises(ValueError, match="layout changed"):
        atcc.crawl(f, bucket_paths=["bucket1"])


def test_cli_exit_code_on_blocked(tmp_path, monkeypatch):
    def fake_opener(url, form):
        return 403, {}, b"<html>Forbidden</html>"

    orig = PoliteFetcher.__init__

    def init(self, cache_dir, delay=1.5, **kw):
        orig(self, cache_dir, delay=0, post_opener=fake_opener)

    monkeypatch.setattr(PoliteFetcher, "__init__", init)
    out_csv = tmp_path / "out.csv"
    code = atcc.main(["--cache", str(tmp_path / "c"), "--out", str(out_csv)])
    assert code == 2
    assert not out_csv.exists()


def test_cli_exit_code_on_no_rows(tmp_path):
    f_post = lambda url, payload: {"totalCount": 0, "results": []}

    orig = PoliteFetcher.__init__

    def init(self, cache_dir, delay=1.5, **kw):
        orig(self, cache_dir, delay=0)
        self.post_json = f_post

    with pytest.MonkeyPatch().context() as m:
        m.setattr(PoliteFetcher, "__init__", init)
        out_csv = tmp_path / "out.csv"
        code = atcc.main(["--cache", str(tmp_path / "c"), "--out", str(out_csv)])
        assert code == 2
        assert not out_csv.exists()


def test_cli_happy_path(tmp_path):
    def fake_post_json(url, payload):
        return {"totalCount": 1, "results": [SAMPLE_RESULTS[1]]}

    orig = PoliteFetcher.__init__

    def init(self, cache_dir, delay=1.5, **kw):
        orig(self, cache_dir, delay=0)
        self.post_json = fake_post_json

    with pytest.MonkeyPatch().context() as m:
        m.setattr(PoliteFetcher, "__init__", init)
        out_csv = tmp_path / "out.csv"
        code = atcc.main(
            ["--cache", str(tmp_path / "c"), "--out", str(out_csv), "--bucket", "*/products/t/*"]
        )
        assert code == 0
        assert out_csv.exists()
        with open(out_csv, encoding="utf-8") as fh:
            reader = list(csv.DictReader(fh))
            assert len(reader) == 1
            assert reader[0]["strain_id"] == "TSD-426"
            assert reader[0]["strain_designation"] == "KLG-063"
