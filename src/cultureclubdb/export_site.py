"""Compact a build directory into the single file the search page loads (site/data/site.json).

    python -m cultureclubdb.export_site BUILD_DIR OUT_DIR [COLLECTIONS_DIR [NCBI_GENOMES.jsonl [POPSEQ_MATCHES.tsv [POPSEQ_RUNS.tsv]]]]

Short keys keep the download small. Taxonomy synonyms are flattened per strain (`sy`) so one text index finds old names;
the full per-taxon tables stay in taxa.json. Other collections (collections/<id>/) are appended as extra
records keyed CODE:ID with `gp` (category), `ri` (record id for the link template) and `x` ([label, value] pairs). The collection code map is embedded so the browser and the build agree on aliases.
"""
import json
import sys
from pathlib import Path

from .build import load_registry
from .collections import load_collections, site_rows
from .ncbi_xref import load_genomes, load_popseq, load_runs, ncbi_field, norm

ACK = "Microbial strains used in this work were provided by the USDA-ARS Culture Collection (NRRL)."
COLLECTION = {"nrrl_fungi": "fungi", "nrrl_prokaryote": "prokaryote", "nrrl_patent": "patent"}


def public_collections(collections_dir):
    """The collections whose MANIFEST.yaml entry says public: true. A collection with no entry, or public: false, is left out."""
    import yaml
    manifest = Path(collections_dir).parent / "MANIFEST.yaml"
    flags = {}
    if manifest.exists():
        for src in (yaml.safe_load(manifest.read_text()) or {}).get("sources", []):
            if "id" in src:
                flags[src["id"]] = bool(src.get("public"))
    kept = []
    for coll in load_collections(collections_dir):
        cid = coll["meta"]["id"]
        if flags.get(cid):
            kept.append(coll)
        else:
            print(f"not exported (manifest public is not true): {cid}", file=sys.stderr)
    return kept


def export(build_dir, out_dir, collections_dir=None, ncbi_genomes=None, popseq_matches=None, popseq_runs=None):
    b, out = Path(build_dir), Path(out_dir)
    genome_index = load_genomes(open(ncbi_genomes, encoding="utf-8")) if ncbi_genomes else None
    popseq = load_popseq(open(popseq_matches, encoding="utf-8")) if popseq_matches else {}
    runs = load_runs(open(popseq_runs, encoding="utf-8")) if popseq_runs else {}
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
    extra_sources = []
    for coll in public_collections(collections_dir) if collections_dir else []:
        m = coll["meta"]
        idx = len(srcs) + len(extra_sources)
        rows.extend(site_rows(coll, idx))
        extra_sources.append({"id": m["id"], "collection": m["id"], "label": m["label"], "code": m["code"], "public": True,
                              "home": m.get("home", ""), "link": m["link"], "file": m["csv"], "sha256": coll["sha256"],
                              "rows_used": len(coll["rows"])})
    meta = {"built_utc": manifest["built_utc"], "records": len(rows), "by_group": {**manifest["by_group"], "public": manifest["by_group"].get("public", 0) + sum(s["rows_used"] for s in extra_sources)},
            "sources": [{"id": s, "collection": COLLECTION.get(s, "internal"), "public": s in COLLECTION,
                         **{k: manifest["sources"][s][k] for k in ("file", "sha256", "rows_used")}} for s in srcs] + extra_sources,
            "taxonomy": manifest.get("taxonomy", {}).get("names_dmp", {}), "acknowledgement": ACK,
            "exclude_nonpublic": manifest.get("exclude_nonpublic", False),
            "codes": {c: n for c, n in load_registry()}}
    dropped = renamed = 0
    for row in rows:
        nc = ncbi_field(row["a"], genome_index, row.get("t"), row.get("n", ""))
        raw = (genome_index or {}).get(norm(row["a"])) or []
        if raw and not nc:
            dropped += 1
        if nc:
            renamed += sum(1 for g in nc if g.get("tc") == "renamed")
            row["nc"] = nc
        if row["a"] in popseq:
            row["pb"] = popseq[row["a"]]
        if runs.get(row["a"]):
            row["sr"] = runs[row["a"]]
    if genome_index is not None:
        print(f"genome matches: {dropped} strain(s) had only different-genus genomes and were not linked; "
              f"{renamed} genome link(s) have a renamed species (tc=renamed) for review", file=sys.stderr)
    out.mkdir(parents=True, exist_ok=True)
    (out / "site.json").write_text(json.dumps({"meta": meta, "taxa": taxa, "recs": rows}, ensure_ascii=False, separators=(",", ":")))
    return meta


if __name__ == "__main__":
    m = export(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None,
               sys.argv[4] if len(sys.argv) > 4 else None, sys.argv[5] if len(sys.argv) > 5 else None,
               sys.argv[6] if len(sys.argv) > 6 else None)
    print(f"site.json: {m['records']} records, {m['by_group']}")
