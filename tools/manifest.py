#!/usr/bin/env python3
"""Check or update the data-source manifest.

    python tools/manifest.py check            # exit 1 if MANIFEST.yaml, collections/ and MANIFEST.lock.json disagree
    python tools/manifest.py update           # recompute rows + sha256 of every data_file into MANIFEST.lock.json
    python tools/manifest.py list             # one line per source
    python tools/manifest.py stale [DAYS]     # sources whose newest `retrieved` date is older than DAYS (default 180)

MANIFEST.yaml is hand-edited (what, where, how to refresh, terms). The lock file holds what only a program should write: the
row count and sha256 of each committed CSV, so a collection cannot change without the manifest noticing.
"""
import csv
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import yaml

STATUS = {"in-use", "pending", "private", "planned"}
METHODS = {"download", "scrape", "pdf", "spreadsheet", "saved-page", "external"}
REQUIRED = ("id", "label", "status", "public", "method", "landing", "command", "cadence", "refresh", "terms")


def load(root):
    return yaml.safe_load((Path(root) / "MANIFEST.yaml").read_text())


def data_state(root, rel):
    p = Path(root) / rel
    if not p.is_file():
        return None
    with open(p, encoding="utf-8", newline="") as fh:
        rows = sum(1 for _ in csv.reader(fh)) - 1
    return {"rows": rows, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}


def lock_path(root):
    return Path(root) / "MANIFEST.lock.json"


def check(root):
    """Return a list of problems (empty = consistent)."""
    root = Path(root)
    m = load(root)
    problems, ids = [], set()
    lock = json.loads(lock_path(root).read_text()) if lock_path(root).exists() else {}
    for s in m.get("sources", []):
        sid = s.get("id", "?")
        if sid in ids:
            problems.append(f"{sid}: duplicate id")
        ids.add(sid)
        for k in REQUIRED:
            if k not in s:
                problems.append(f"{sid}: missing '{k}'")
        if s.get("status") not in STATUS:
            problems.append(f"{sid}: status must be one of {sorted(STATUS)}")
        if s.get("method") not in METHODS:
            problems.append(f"{sid}: method must be one of {sorted(METHODS)}")
        if s.get("public") and not s.get("terms"):
            problems.append(f"{sid}: public source needs a terms note")
        if s.get("status") == "in-use" and s.get("method") != "external":
            for f in s.get("files") or []:
                if not f.get("retrieved"):
                    problems.append(f"{sid}: file {f.get('name')} has no retrieved date")
        df = s.get("data_file")
        if df:
            st = data_state(root, df)
            if st is None:
                if s.get("status") == "in-use":
                    problems.append(f"{sid}: data_file {df} is missing")
            elif lock.get(sid) != st:
                problems.append(f"{sid}: {df} changed since the lock (now {st['rows']} rows); run `python tools/manifest.py update` and review")
    coll = root / "collections"
    for d in sorted(coll.glob("*/collection.yaml")) if coll.exists() else []:
        cid = d.parent.name
        if cid not in ids:
            problems.append(f"collections/{cid} has no entry in MANIFEST.yaml")
    for sid in lock:
        if sid not in ids:
            problems.append(f"lock has '{sid}', which is not in MANIFEST.yaml")
    return problems


def update(root):
    root = Path(root)
    lock = {}
    for s in load(root).get("sources", []):
        if s.get("data_file"):
            st = data_state(root, s["data_file"])
            if st:
                lock[s["id"]] = st
    lock_path(root).write_text(json.dumps(lock, indent=1, sort_keys=True) + "\n")
    return lock


def newest_retrieved(s):
    ds = [f.get("retrieved") for f in s.get("files") or [] if f.get("retrieved")]
    return max(ds) if ds else None


def stale(root, days=180, today=None):
    today = today or dt.date.today()
    out = []
    for s in load(root).get("sources", []):
        if s.get("status") != "in-use":
            continue
        r = newest_retrieved(s)
        if not r:
            continue
        d = dt.date.fromisoformat(r if len(r) == 10 else r + "-01")
        if (today - d).days > days:
            out.append((s["id"], r, (today - d).days))
    return out


def main(argv):
    root = Path(__file__).resolve().parent.parent
    cmd = argv[1] if len(argv) > 1 else "check"
    if cmd == "check":
        problems = check(root)
        for p in problems:
            print("MANIFEST:", p, file=sys.stderr)
        print("manifest ok" if not problems else f"{len(problems)} problem(s)")
        return 1 if problems else 0
    if cmd == "update":
        lock = update(root)
        print(f"lock written for {len(lock)} data files")
        return 0
    if cmd == "list":
        for s in load(root)["sources"]:
            print(f"{s['id']:18} {s['status']:8} {s['method']:11} newest retrieved: {newest_retrieved(s) or '-'}")
        return 0
    if cmd == "stale":
        for sid, r, n in stale(root, int(argv[2]) if len(argv) > 2 else 180):
            print(f"{sid}: last retrieved {r} ({n} days ago)")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
