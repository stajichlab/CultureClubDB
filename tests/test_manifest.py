import datetime as dt
import json
import shutil
from pathlib import Path

import pytest
import yaml

import manifest

ROOT = Path(__file__).resolve().parent.parent


def test_repo_manifest_is_consistent():
    assert manifest.check(ROOT) == []


def make(tmp_path, **over):
    src = {"id": "x", "label": "X", "status": "in-use", "public": True, "method": "scrape", "landing": "https://x", "command": "c",
           "cadence": "c", "refresh": "r", "terms": "t", "data_file": "collections/x/x.csv", "files": [{"name": "n", "retrieved": "2026-01-01"}]}
    src.update(over)
    (tmp_path / "MANIFEST.yaml").write_text(yaml.safe_dump({"sources": [src]}))
    d = tmp_path / "collections" / "x"
    d.mkdir(parents=True)
    (d / "collection.yaml").write_text("id: x\n")
    (d / "x.csv").write_text("strain_id,name\n1,a\n2,b\n")
    return tmp_path


def test_lock_detects_changed_data_and_update_fixes_it(tmp_path):
    root = make(tmp_path)
    assert any("changed since the lock" in p for p in manifest.check(root))
    manifest.update(root)
    assert manifest.check(root) == []
    assert json.loads(manifest.lock_path(root).read_text())["x"]["rows"] == 2
    (root / "collections/x/x.csv").write_text("strain_id,name\n1,a\n")
    assert any("changed since the lock" in p for p in manifest.check(root))


def test_collection_without_entry_and_missing_fields(tmp_path):
    root = make(tmp_path, terms=None)
    manifest.update(root)
    (root / "collections" / "orphan").mkdir()
    (root / "collections" / "orphan" / "collection.yaml").write_text("id: orphan\n")
    p = manifest.check(root)
    assert any("orphan has no entry" in x for x in p)
    y = yaml.safe_load((root / "MANIFEST.yaml").read_text())
    y["sources"][0].pop("refresh")
    y["sources"][0]["status"] = "nonsense"
    (root / "MANIFEST.yaml").write_text(yaml.safe_dump(y))
    p = manifest.check(root)
    assert any("missing 'refresh'" in x for x in p) and any("status must be" in x for x in p)


def test_stale(tmp_path):
    root = make(tmp_path)
    assert manifest.stale(root, 180, today=dt.date(2026, 12, 2)) == [("x", "2026-01-01", 335)]
    assert manifest.stale(root, 400, today=dt.date(2026, 12, 2)) == []
