#!/usr/bin/env python3
"""Aggregate survey of NRRL accession forms, alias codes and cross-source overlap (Phase 0b). Prints counts only.

    id_survey.py --fungi F.xlsx --prokaryote P.xlsx --patent T.xlsx [--internal I.csv]
Internal CSV is headerless (accession in column 0). Output is aggregate; still keep it out of the public repo.
"""
import argparse
import collections
import csv
import re
import unicodedata

import openpyxl

ID = re.compile(r"^(?:(?P<prefix>[A-Z]{1,3})-)?(?P<num>\d+)(?P<suffix>[A-Z]?)$")


def clean(v):
    s = unicodedata.normalize("NFKC", str(v)).replace("–", "-").replace("—", "-").strip().upper()
    s = re.sub(r"^NRRL[\s:_-]*", "", s)
    return re.sub(r"\s+", "", s)


def read_xlsx(path):
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h or "").strip().lower() for h in rows[0]]
    return hdr, rows[1:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fungi", required=True)
    ap.add_argument("--prokaryote", required=True)
    ap.add_argument("--patent", required=True)
    ap.add_argument("--internal")
    a = ap.parse_args()
    keys, codes = {}, collections.defaultdict(collections.Counter)
    a_alias = {}  # (num,suffix) of legacy A-nnnn tokens inside cross-reference cells -> set of owning accession keys
    for name, path in (("fungi", a.fungi), ("prokaryote", a.prokaryote), ("patent", a.patent)):
        hdr, rows = read_xlsx(path)
        xref = next(i for i, h in enumerate(hdr) if h.startswith("cross reference"))
        pref, bad, cnt = collections.Counter(), [], collections.Counter()
        ks = set()
        for r in rows:
            raw = clean(r[0])
            m = ID.match(raw)
            if not m:
                bad.append(raw)
                continue
            pref[m["prefix"] or "(none)"] += 1
            if m["suffix"]:
                cnt["with_suffix"] += 1
            if raw in ks:
                cnt["duplicate_in_source"] += 1
            ks.add((m["prefix"] or "", int(m["num"]), m["suffix"]))
            for tok in str(r[xref] or "").split("="):
                t = tok.strip()
                am = re.match(r"^(?:NRRL\s*)?A-?(\d+)([A-Z]?)$", t.upper())
                if am:
                    a_alias.setdefault((name, int(am[1]), am[2]), set()).add((m['prefix'] or '', int(m['num']), m['suffix']))
                mm = re.match(r"^([A-Za-z][A-Za-z-]*?)[\s-]?\d", t)
                codes[name][mm.group(1).upper() if mm else ("(blank)" if not t else "(other)")] += 1
        keys[name] = ks
        print(f"== {name}: rows={len(rows)} prefixes={dict(pref)} unparsed={len(bad)} {bad[:8]} {dict(cnt)}")
        print("   xref leading codes:", codes[name].most_common(30))
    if a.internal:
        ks, pref, bad = set(), collections.Counter(), []
        with open(a.internal, encoding="utf-8-sig", newline="") as fh:
            for r in csv.reader(fh):
                m = ID.match(clean(r[0]))
                if not m:
                    bad.append(r[0])
                    continue
                pref[m["prefix"] or "(none)"] += 1
                ks.add((m["prefix"] or "", int(m["num"]), m["suffix"]))
        keys["internal2014"] = ks
        print(f"== internal2014: rows={len(ks)} prefixes={dict(pref)} unparsed={len(bad)} {bad[:8]}")
    if "internal2014" in keys:
        ia = {(n, s_) for p, n, s_ in keys["internal2014"] if p == "A"}
        ib = {(n, s_) for p, n, s_ in keys["internal2014"] if p == ""}
        for src in ("fungi", "prokaryote", "patent"):
            al = {(n, s_) for (nm, n, s_) in a_alias if nm == src}
            print(f"== internal A-keys found as A- alias tokens in {src} cross-reference: {len(ia & al)} of {len(ia)} (alias tokens in {src}: {len(al)})")
        pubbare = {(n, s_) for p, n, s_ in keys["fungi"] if p == ""}
        print(f"== internal bare keys that are bare fungi accessions: {len(ib & pubbare)} of {len(ib)}")
        pubn = {(n, s_) for p, n, s_ in keys["fungi"]}
        print(f"== internal A-keys whose number equals some fungi accession number (any prefix): {len(ia & pubn)} of {len(ia)}")
    names = list(keys)
    print("== overlaps (shared normalized accession keys)")
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            print(f"   {x} & {y}: {len(keys[x] & keys[y])}")
    if "internal2014" in keys:
        pub = keys["fungi"] | keys["prokaryote"] | keys["patent"]
        print(f"   internal2014 not in any public catalog: {len(keys['internal2014'] - pub)}")
        print(f"   public catalog keys not in internal2014: {len(pub - keys['internal2014'])}")
    # same number, different prefix across the public catalogs (the bare-number trap)
    bynum = collections.defaultdict(set)
    for n in ("fungi", "prokaryote", "patent"):
        for p, num, s in keys[n]:
            bynum[(num, s)].add((p, n))
    print("== numbers carried by >1 distinct prefix in public catalogs:", sum(1 for v in bynum.values() if len({p for p, _ in v}) > 1))


if __name__ == "__main__":
    main()
