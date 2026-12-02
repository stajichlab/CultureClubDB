"""Other culture collections that are shown beside NRRL: an identifier, a name and a link back to the collection.

Each lives in `collections/<id>/` with a `collection.yaml` (code, label, link template, which CSV columns mean what) and
the CSV itself. A collection without a CSV yet is skipped (status shown by `describe`). Records are keyed `CODE:ID`,
e.g. `FGSC:A188`, and never merge with NRRL records; NRRL's own `aliases` already cover cross-references.

collection.yaml:
  id: fgsc                      # short, lower case; also the filter name on the page
  code: FGSC                    # prefix of the record key and of what people type
  label: Fungal Genetics Stock Center
  home: https://www.fgsc.net/
  link: https://www.fgsc.net/strain_detail.php?id={rid}     # {id} = strain id, {rid} = the record_id column
  csv: fgsc.csv
  id_col: strain_id
  name_col: species
  record_id_col: record_id      # optional
  group_col: group              # optional, searchable category text
  extra: {reporting_genes: Reporting genes}   # optional columns shown on the strain page
"""
import csv
import hashlib
from pathlib import Path

import yaml

REQUIRED = ("id", "code", "label", "link", "csv", "id_col", "name_col")


def load_collections(root):
    """-> list of dict(meta=..., rows=[...], sha256=...) for every collections/<id>/ that has its CSV."""
    out = []
    for yml in sorted(Path(root).glob("*/collection.yaml")):
        meta = yaml.safe_load(yml.read_text())
        missing = [k for k in REQUIRED if k not in meta]
        if missing:
            raise ValueError(f"{yml}: missing {missing}")
        path = yml.parent / meta["csv"]
        if not path.exists():
            continue
        with open(path, encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        ids = [r[meta["id_col"]].strip() for r in rows]
        if any(not i for i in ids):
            raise ValueError(f"{path}: empty {meta['id_col']}")
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            raise ValueError(f"{path}: duplicate ids {sorted(dup)[:5]}")
        out.append({"meta": meta, "rows": rows, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    return out


def describe(root):
    """One line per declared collection: rows loaded, or why it is pending."""
    lines = []
    for yml in sorted(Path(root).glob("*/collection.yaml")):
        meta = yaml.safe_load(yml.read_text())
        path = yml.parent / meta.get("csv", "")
        n = sum(1 for _ in open(path, encoding="utf-8")) - 1 if path.is_file() else None
        lines.append(f"{meta['id']}: " + (f"{n} rows" if n is not None else f"pending ({meta.get('status', 'no csv yet')})"))
    return lines


def site_rows(coll, source_index):
    """Compact site.json rows for one collection (keys documented in export_site)."""
    m = coll["meta"]
    extra = m.get("extra") or {}
    out = []
    for r in coll["rows"]:
        row = {"a": f"{m['code']}:{r[m['id_col']].strip()}", "n": (r.get(m["name_col"]) or "").strip(), "g": 0, "s": [source_index]}
        if m.get("group_col") and r.get(m["group_col"]):
            row["gp"] = r[m["group_col"]]
        if m.get("record_id_col") and r.get(m["record_id_col"]):
            row["ri"] = r[m["record_id_col"]]
        x = [[label, r[col]] for col, label in extra.items() if r.get(col)]
        if x:
            row["x"] = x
        out.append(row)
    return out
