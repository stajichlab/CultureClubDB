#!/usr/bin/env python3
"""Does internal 'A-n' denote the same strain as public bare accession 'n'? Compare genus on coinciding numbers.

    id_pair_check.py --fungi F.xlsx --internal I.csv      (headerless internal CSV: col0 accession, col2 genus, col3 species)
Prints agreement counts only, plus a rate for a random-pairing baseline.
"""
import argparse
import collections
import csv
import random
import re

import openpyxl

NUM = re.compile(r"^(?:(?P<p>[A-Z]{1,3})-)?(?P<n>\d+)(?P<s>[A-Z]?)$")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fungi", required=True)
    ap.add_argument("--internal", required=True)
    a = ap.parse_args()
    ws = openpyxl.load_workbook(a.fungi, read_only=True, data_only=True).worksheets[0]
    pub = {}
    for r in list(ws.iter_rows(values_only=True))[1:]:
        m = NUM.match(str(r[0]).strip().upper())
        if m and not m["p"] and not m["s"] and r[1]:
            pub[int(m["n"])] = str(r[1]).split()[0].lower()
    pairs = collections.defaultdict(list)
    with open(a.internal, encoding="utf-8-sig", newline="") as fh:
        for r in csv.reader(fh):
            m = NUM.match(r[0].strip().upper())
            if m and not m["s"] and int(m["n"]) in pub:
                pairs[m["p"] or "(none)"].append((int(m["n"]), r[2].strip().lower()))
    rng = random.Random(1)
    allpub = list(pub.values())
    for k, v in pairs.items():
        agree = sum(1 for n, g in v if pub[n] == g)
        base = sum(1 for n, g in v if rng.choice(allpub) == g)
        print(f"internal prefix {k}: coinciding numbers={len(v)} genus agrees={agree} ({agree/len(v):.1%}) random-baseline={base/len(v):.1%}")


if __name__ == "__main__":
    main()
