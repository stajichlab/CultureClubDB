from pathlib import Path
from unittest.mock import patch, MagicMock

from cultureclubdb.scrape import cbs_fetch


def test_build_search_payload():
    payload = cbs_fetch.build_search_payload(organism="Filamentous fungi", start=200, length=50)
    assert payload["TableKey"] == cbs_fetch.DEFAULT_TABLE_KEY
    assert payload["iDisplayStart"] == 200
    assert payload["iDisplayLength"] == 50
    assert payload["ListOfConditionEntity"][0]["Value"] == "Filamentous fungi"


def test_build_export_payload():
    record_ids = [101, 102, 103]
    payload = cbs_fetch.build_export_payload(record_ids)
    assert payload["TemplateId"] == cbs_fetch.DEFAULT_TEMPLATE_ID
    assert payload["TableKey"] == cbs_fetch.DEFAULT_TABLE_KEY
    assert payload["MaxRecordCount"] == 3
    assert payload["RecordIdList"] == [101, 102, 103]


def test_checkpoint_skips_existing_file(tmp_path):
    existing = tmp_path / "CBS_filamentous_fungi_report_00000_00010.xlsx"
    existing.write_bytes(b"x" * 2000)

    with patch("cultureclubdb.scrape.cbs_fetch.post_json") as mock_post, \
         patch("cultureclubdb.scrape.cbs_fetch.download_file") as mock_dl:

        mock_post.return_value = {"Success": True, "Data": {"TotalCount": 10}}

        downloaded = cbs_fetch.fetch_batches(
            out_dir=tmp_path,
            batch_size=10,
            delay=0,
            log=lambda *a: None,
        )

        assert downloaded == 0
        # Only the initial probe POST should have happened, no search or export POSTs
        assert mock_post.call_count == 1
        assert mock_dl.call_count == 0


def test_fetch_batches_success(tmp_path):
    with patch("cultureclubdb.scrape.cbs_fetch.post_json") as mock_post, \
         patch("cultureclubdb.scrape.cbs_fetch.download_file") as mock_dl:

        # 1st call: probe -> 25 total
        # 2nd call: search chunk 0-10 -> 10 records
        # 3rd call: export chunk 0-10
        # 4th call: search chunk 10-20 -> 10 records
        # 5th call: export chunk 10-20
        # 6th call: search chunk 20-25 -> 5 records
        # 7th call: export chunk 20-25
        def fake_post(url, payload, headers, timeout=60):
            if "SearchForSummaryGrid" in url:
                if payload["iDisplayLength"] == 1:
                    return {"Success": True, "Data": {"TotalCount": 25}}
                start = payload["iDisplayStart"]
                length = payload["iDisplayLength"]
                recs = [{"Id": i} for i in range(start, start + length)]
                return {"Success": True, "Data": {"RecordEntityList": recs}}
            elif "ExportForSummaryGrid" in url:
                return {"Success": True, "Data": {"FileUrl": "https://wi.knaw.nl/TempFiles/fake.xlsx"}}
            return {}

        mock_post.side_effect = fake_post

        downloaded = cbs_fetch.fetch_batches(
            out_dir=tmp_path,
            batch_size=10,
            delay=0,
            log=lambda *a: None,
        )

        assert downloaded == 3
        assert mock_dl.call_count == 3


def test_main_cli_error_returns_2(tmp_path):
    with patch("cultureclubdb.scrape.cbs_fetch.post_json", side_effect=RuntimeError("connection refused")):
        exit_code = cbs_fetch.main(["--out-dir", str(tmp_path)])
        assert exit_code == 2
