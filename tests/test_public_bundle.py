from check_public_bundle import check

GOOD = {"meta": {"exclude_nonpublic": True, "sources": [{"id": "nrrl_fungi", "public": True}]}, "recs": [{"a": "NRRL:1", "g": 0}]}


def test_public_bundle_passes():
    assert check(GOOD) == []


def test_refuses_internal_record():
    doc = {**GOOD, "recs": GOOD["recs"] + [{"a": "NRRL:A-1", "g": 1}]}
    assert any("not in the public group" in p for p in check(doc))


def test_refuses_internal_source_and_missing_flag():
    doc = {"meta": {"sources": [{"id": "x", "public": False}]}, "recs": [{"a": "NRRL:1", "g": 0}]}
    assert len(check(doc)) == 2


def test_refuses_empty():
    assert check({"meta": GOOD["meta"], "recs": []}) == ["bundle has no records"]
