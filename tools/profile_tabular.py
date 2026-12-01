#!/usr/bin/env python3
"""Profile an .xlsx or .csv catalog: the Phase 0 schema-discovery tool (also the later schema-drift reporter).

Reports header candidates (never assumes row 1), per-column type/number-format histograms, distinct counts,
value-shape histograms (letters->A, digits->9), duplicate IDs, multi-valued cells and character problems.
Writes profile_<label>.json and profile_<label>.md into --out. Reads only; run it on the HPCC.

    profile_tabular.py FILE --label fungi --out DIR [--url URL] [--headers curl_headers.txt]
Needs openpyxl for .xlsx (csv uses the standard library only).
"""
import argparse
import collections
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

MULTI = re.compile(r"[;,/\n]")


def shape(v):
    s = re.sub(r"[A-Za-z]", "A", str(v))
    s = re.sub(r"\d", "9", s)
    return re.sub(r"(.)\1{3,}", r"\1{n}", s)[:40]


def char_issues(v):
    s = str(v)
    out = []
    if any(ord(c) > 127 for c in s):
        out.append("non_ascii")
    if "–" in s or "—" in s:
        out.append("en_em_dash")
    if "\xa0" in s:
        out.append("nbsp")
    if s != s.strip():
        out.append("edge_ws")
    if "�" in s or "?" in s and any(ord(c) > 127 for c in s):
        out.append("mojibake?")
    return out


def guess_header(rows):
    for i, r in enumerate(rows[:30]):
        cells = [c for c in r if c not in (None, "")]
        if r and len(cells) >= max(2, 0.5 * len(r)) and all(isinstance(c, str) for c in cells):
            return i
    return 0


def profile_rows(rows, types=None, fmts=None):
    h = guess_header(rows)
    header = ["" if c is None else c for c in rows[h]]
    body = rows[h + 1:]
    cols = []
    for j, name in enumerate(header):
        vals = [r[j] for r in body if j < len(r) and r[j] not in (None, "")]
        sv = [str(v) for v in vals]
        cnt = collections.Counter(sv)
        shapes = collections.Counter(shape(v) for v in sv).most_common(12)
        issues = collections.Counter(i for v in sv for i in char_issues(v))
        cols.append({
            "index": j, "header_repr": repr(name), "non_null": len(vals), "distinct": len(cnt),
            "max_len": max((len(v) for v in sv), default=0), "samples": [v[:60] for v in list(cnt)[:5]],
            "shapes": shapes,
            "duplicates": [k for k, n in cnt.items() if n > 1][:10] if len(cnt) and len(cnt) > 0.9 * len(sv) else [],
            "multi_valued_cells": sum(1 for v in sv if MULTI.search(v)),
            "char_issues": dict(issues),
            "data_types": dict(types[j]) if types else {}, "number_formats": dict(fmts[j]) if fmts else {},
        })
    return {"header_row_guess": h + 1, "first_rows_raw": [["" if c is None else str(c)[:40] for c in r] for r in rows[:10]],
            "n_rows": len(body), "n_cols": len(header), "columns": cols}


def read_csv(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(text.splitlines(True), dialect))
    return {"encoding": enc, "delimiter": dialect.delimiter, "sheets": {"csv": profile_rows(rows)}}


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True)
    sheets = {}
    meta = {"defined_names": list(wb.defined_names.keys()) if hasattr(wb.defined_names, "keys") else []}
    for ws in wb.worksheets:
        rows = [[c.value for c in r] for r in ws.iter_rows()]
        if not rows:
            sheets[ws.title] = {"empty": True, "state": ws.sheet_state}
            continue
        width = max(len(r) for r in rows)
        types = [collections.Counter() for _ in range(width)]
        fmts = [collections.Counter() for _ in range(width)]
        h = guess_header(rows)
        for i, r in enumerate(ws.iter_rows()):
            if i <= h:   # banner and header rows are not data
                continue
            for j, c in enumerate(r):
                if c.value not in (None, ""):
                    types[j][c.data_type] += 1
                    fmts[j][c.number_format] += 1
        p = profile_rows(rows, types, fmts)
        p.update(state=ws.sheet_state, dimensions=ws.dimensions, merged=[str(m) for m in ws.merged_cells.ranges][:20],
                 has_comments=any(c.comment for r in ws.iter_rows() for c in r))
        sheets[ws.title] = p
    return {"sheets": sheets, **meta}


def to_md(label, info):
    L = [f"# Profile: {label}", "", f"file: `{info['file']}`  sha256: `{info['sha256']}`  bytes: {info['bytes']}"]
    for k in ("url", "etag", "last_modified", "encoding", "delimiter"):
        if info.get(k):
            L.append(f"{k}: {info[k]}")
    for name, s in info["sheets"].items():
        L += ["", f"## Sheet `{name}`"]
        if s.get("empty"):
            L.append("(empty)")
            continue
        L.append(f"rows: {s['n_rows']}  cols: {s['n_cols']}  header row guess: {s['header_row_guess']}  "
                 f"state: {s.get('state', '-')}  merged: {len(s.get('merged', []))}  comments: {s.get('has_comments', '-')}")
        L += ["", "First rows (raw):", "```"] + [" | ".join(r) for r in s["first_rows_raw"]] + ["```", "",
              "| # | header | non-null | distinct | maxlen | multi | issues | top shapes | samples |", "|--|--|--|--|--|--|--|--|--|"]
        for c in s["columns"]:
            sh = "; ".join(f"`{a}`x{n}" for a, n in c["shapes"][:4])
            L.append(f"| {c['index']} | {c['header_repr']} | {c['non_null']} | {c['distinct']} | {c['max_len']} | "
                     f"{c['multi_valued_cells']} | {c['char_issues'] or ''} | {sh} | {', '.join(c['samples'][:3])} |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--url")
    ap.add_argument("--headers", help="curl -D header dump")
    a = ap.parse_args()
    data = Path(a.file).read_bytes()
    info = {"file": Path(a.file).name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            "profiled_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "url": a.url}
    if a.headers and Path(a.headers).exists():
        for line in Path(a.headers).read_text(errors="replace").splitlines():
            k, _, v = line.partition(":")
            if k.lower() == "etag":
                info["etag"] = v.strip()
            elif k.lower() == "last-modified":
                info["last_modified"] = v.strip()
    info.update(read_csv(a.file) if a.file.lower().endswith((".csv", ".tsv", ".txt")) else read_xlsx(a.file))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"\W+", "_", a.label).strip("_").lower()
    (out / f"profile_{safe}.json").write_text(json.dumps(info, indent=1, default=str))
    (out / f"profile_{safe}.md").write_text(to_md(a.label, info))
    print(f"wrote {out}/profile_{safe}.md")


if __name__ == "__main__":
    main()
