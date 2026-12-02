#!/usr/bin/env python3
"""Refuse to publish a site.json that contains non-public (2014 internal) records.

usage: check_public_bundle.py data/site.json
Exit 0 only if: the bundle was built with --exclude-nonpublic, every source is public, and no record is in the internal
group. Used by the Pages workflow and by tools/publish_data.sh.
"""
import json
import sys


def check(doc):
    """Return a list of problems (empty = safe to publish)."""
    problems = []
    meta = doc.get("meta", {})
    if not meta.get("exclude_nonpublic"):
        problems.append("meta.exclude_nonpublic is not true (bundle was not built with --exclude-nonpublic)")
    for s in meta.get("sources", []):
        if not s.get("public"):
            problems.append(f"non-public source present: {s.get('id')}")
    internal = sum(1 for r in doc.get("recs", []) if r.get("g") != 0)
    if internal:
        problems.append(f"{internal} records are not in the public group")
    if not doc.get("recs"):
        problems.append("bundle has no records")
    return problems


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        problems = check(json.load(fh))
    for p in problems:
        print("REFUSED:", p, file=sys.stderr)
    if not problems:
        print("ok: public-only bundle")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
