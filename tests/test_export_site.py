import json

from test_build import fixtures
from cultureclubdb.build import build
from cultureclubdb.export_site import export


def test_export_compact_and_public_only(tmp_path):
    srcs = fixtures(tmp_path)
    b = tmp_path / "b"
    build(srcs, b)
    meta = export(b, tmp_path / "site")
    d = json.loads((tmp_path / "site" / "site.json").read_text())
    r = {x["a"]: x for x in d["recs"]}
    assert r["NRRL:A-1234"]["g"] == 1 and r["NRRL:1234"]["g"] == 0
    assert r["NRRL:1234"]["al"] == ["ATCC:22738", "CBS:125.68", "NRRL:A-9483"] and r["NRRL:1234"]["au"] == ["Blakeslee C369"]
    assert meta["codes"]["IFO"] == "NBRC"
    b2 = tmp_path / "b2"
    build(srcs, b2, exclude_nonpublic=True)
    export(b2, tmp_path / "site2")
    text = (tmp_path / "site2" / "site.json").read_text()
    assert "NRRL_2014_internal" not in text and "A-1234" not in text and '"g":1' not in text
