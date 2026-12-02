#!/usr/bin/env python3
"""What might the four unlabelled TRUE/FALSE columns of the 2014 export mean? Cross-tab each against facts we can check.

    internal_bool_crosstab.py INTERNAL.csv BUILD_DIR/strains.json
Counts only. Facts: record also in a public catalog; type strain (from a public catalog); name unchanged vs the public name;
has depositor/source text; has cross reference. A column that lines up with one of these is a hypothesis to confirm with NRRL.
"""
import csv
import json
import sys
from collections import Counter

sys.path.insert(0, __file__.rsplit("/tools/", 1)[0] + "/src")
from cultureclubdb.accession import parse  # noqa: E402

recs = {r["accession"]: r for r in json.load(open(sys.argv[2]))}
cols = {6: "type_strain", 13: "nrrl_catalog", 14: "nrrl_dead", 15: "nrrl_lyo"}
tab = {c: Counter() for c in cols}
n = 0
with open(sys.argv[1], encoding="utf-8-sig", newline="") as fh:
    for row in csv.reader(fh):
        a = parse(row[0])
        if a is None or a.canonical not in recs:
            continue
        r = recs[a.canonical]
        n += 1
        facts = {
            "in_public_catalog": r["group"] == "public",
            "public_type_strain": r.get("type_strain") == "YES",
            "has_source_text": bool(row[8].strip()),
            "has_crossref": bool(row[9].strip()),
            "has_isolation_substrate": bool(row[10].strip()),
        }
        for c in cols:
            for k, v in facts.items():
                tab[c][(row[c].strip().upper(), k, v)] += 1
print("internal rows matched to merged records:", n)
for c, name in cols.items():
    vals = Counter({v for v, *_ in tab[c]})
    totals = {v: sum(x for (vv, _, _), x in tab[c].items() if vv == v) // 5 for v in {v for v, *_ in tab[c]}}
    print(f"\n{name}: value counts {totals}")
    for k in ["in_public_catalog", "public_type_strain", "has_source_text", "has_crossref", "has_isolation_substrate"]:
        parts = []
        for v in sorted(totals):
            t = tab[c][(v, k, True)]
            parts.append(f"{v}: {t}/{totals[v]} ({100*t/max(1,totals[v]):.0f}%) {k}")
        print("  " + " | ".join(parts))
