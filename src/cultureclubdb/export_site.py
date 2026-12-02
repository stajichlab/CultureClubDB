"""Compact a build directory into the single file the search page loads (site/data/site.json).

    python -m cultureclubdb.export_site BUILD_DIR OUT_DIR

Short keys keep the download small. Taxonomy synonyms are flattened per strain (`sy`) so one text index finds old names;
the full per-taxon tables stay in taxa.json. The collection code map is embedded so the browser and the build agree on aliases.
"""
import json
import sys
from pathlib import Path

from .build import load_registry

ACK = "Microbial strains used in this work were provided by the USDA-ARS Culture Collection (NRRL)."
COLLECTION = {"nrrl_fungi": "fungi", "nrrl_prokaryote": "prokaryote", "nrrl_patent": "patent"}


def export(build_dir, out_dir):
    b, out = Path(build_dir), Path(out_dir)
    recs = json.loads((b / "strains.json").read_text())
    manifest = json.loads((b / "manifest.json").read_text())
    taxa_full = json.loads((b / "taxa.json").read_text()) if (b / "taxa.json").exists() else {}
    srcs = sorted({s for r in recs for s in r["sources"]})
    sidx = {s: i for i, s in enumerate(srcs)}
    taxa = {t: [v["name"], [x["name"] for x in v["synonyms"]]] for t, v in taxa_full.items()}
    rows = []
    for r in recs:
        t = taxa.get(r.get("taxid", ""), ["", []])
        row = {"a": r["accession"], "n": r.get("name", ""), "g": 0 if r["group"] == "public" else 1,
               "s": [sidx[s] for s in r["sources"]]}
        if r.get("other_names"):
            row["o"] = [o["name"] for o in r["other_names"]]
        if r.get("taxid"):
            row["t"] = r["taxid"]
        if r["aliases"]:
            row["al"] = [a["norm"] for a in r["aliases"]]
        if r.get("alias_unparsed"):
            row["au"] = r["alias_unparsed"]
        for k, f in (("ty", "type_strain"), ("rg", "risk_group"), ("so", "source"), ("d", "accession_date"),
                     ("su", "substrate"), ("lo", "location_detail"), ("c", "country"), ("cr", "country_raw"), ("tp", "optimum_temp"),
                     ("me", "media"), ("mi", "media_id"), ("pr", "products"), ("ar", "accession_raw")):
            if r.get(f):
                row[k] = r[f]
        flags = (r.get("extra") or {}).get("NRRL_2014_internal", {})
        st = [lab for k, lab in (("nrrl_dead", "dead"), ("nrrl_lyo", "lyophilized")) if flags.get(k)]
        if st:
            row["st"] = st
        rows.append(row)
    meta = {"built_utc": manifest["built_utc"], "records": len(rows), "by_group": manifest["by_group"],
            "sources": [{"id": s, "collection": COLLECTION.get(s, "internal"), "public": s in COLLECTION,
                         **{k: manifest["sources"][s][k] for k in ("file", "sha256", "rows_used")}} for s in srcs],
            "taxonomy": manifest.get("taxonomy", {}).get("names_dmp", {}), "acknowledgement": ACK,
            "exclude_nonpublic": manifest.get("exclude_nonpublic", False),
            "codes": {c: n for c, n in load_registry()}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "site.json").write_text(json.dumps({"meta": meta, "taxa": taxa, "recs": rows}, ensure_ascii=False, separators=(",", ":")))
    return meta


if __name__ == "__main__":
    m = export(sys.argv[1], sys.argv[2])
    print(f"site.json: {m['records']} records, {m['by_group']}")
