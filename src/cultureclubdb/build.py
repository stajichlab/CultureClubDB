"""Merge the NRRL catalogs (and optionally the 2014 internal export) into one dataset.

    python -m cultureclubdb.build --fungi F.xlsx --prokaryote P.xlsx --patent T.xlsx [--internal I.csv] --out DIR
                                  [--exclude-nonpublic]

Records are keyed on the normalized accession (accession.py). A record lists every source it appears in; `group` is
"public" when a public catalog has it and "internal" when only a non-public source does. --exclude-nonpublic does not read
the internal file at all. Unknown ID forms and missing required columns are hard failures; unparsed alias tokens are
reported, never dropped.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import openpyxl
import yaml

from .accession import parse
from difflib import SequenceMatcher

from . import taxonomy
from .geo import load_table as load_countries, normalize_country

SCHEMA = Path(__file__).resolve().parents[2] / "schema"
INTERNAL = "NRRL_2014_internal"
PUBLIC_SOURCES = ("nrrl_fungi", "nrrl_prokaryote", "nrrl_patent")
PLACEHOLDERS = {"<NONE>", "NONE GIVEN", "NONE", "N.A.", "NA", "N/A", "UNKNOWN"}
NAME_LIKE = re.compile(r"^[A-Z][a-z]+ [a-z][a-z.\-?]*(?: \S.*)?$")   # "Mucor sp", "Rhizopus arrhizus? var. x"
LONE_GENUS = re.compile(r"^[A-Z][a-z]{3,}\??$")   # "Mucor", "Pilaira": a name only if it is a genus used in the catalogs
NUMERIC = re.compile(r"^\d{1,3}$")                 # bare small numbers in cross-reference cells: kept, not shown as designations
FORMAT_TAGS = re.compile(r"</?(?:i|b|u|em|strong|sub|sup)>", re.I)
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def add_other_name(r, name, source, kind):
    """Keep every distinct name searchable (old and variant names); never drop one."""
    key = " ".join(name.lower().split())
    if key == " ".join(r.get("name", "").lower().split()):
        return
    if all(" ".join(o["name"].lower().split()) != key for o in r.setdefault("other_names", [])):
        r["other_names"].append({"name": name, "source": source, "kind": kind})


def cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return v.strftime("%Y-%m-%d")
    return re.sub(r"[ \t\xa0]+", " ", FORMAT_TAGS.sub("", str(v))).strip()


def hnorm(h):
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())


def load_columns():
    return yaml.safe_load((SCHEMA / "columns.yaml").read_text())


def load_registry():
    rows = [ln.split("\t") for ln in (SCHEMA / "collection_codes.tsv").read_text().splitlines()[1:] if ln]
    return sorted(((c, n) for c, n in rows), key=lambda x: -len(x[0]))


def load_id_overrides():
    path = SCHEMA / "id_overrides.tsv"
    if not path.exists():
        return {}
    return {(s, raw): canon for s, raw, canon, *_ in (ln.split("\t") for ln in path.read_text(encoding="utf-8").splitlines()[1:] if ln)}


def classify_conflicts(conflicts, recs, taxa):
    """Label each name disagreement: spelling, synonym (both names belong to the record's taxon), species_differs, genus_differs."""
    for c in conflicts:
        a, b = taxonomy.name_key(c["a"]), taxonomy.name_key(c["b"])
        t = taxa.get(recs[c["key"]].get("taxid", "")) if c["key"] in recs else None
        known = ({taxonomy.name_key(t["name"])} | {taxonomy.name_key(x["name"]) for x in t["synonyms"]}) if t else set()
        if SequenceMatcher(None, a, b).ratio() >= 0.9:
            c["kind"] = "spelling"
        elif a in known and b in known:
            c["kind"] = "synonym"
        elif a.split()[0] == b.split()[0]:
            c["kind"] = "species_differs"
        else:
            c["kind"] = "genus_differs"


def parse_alias(token, registry):
    """Return (alias_norm, code, id) or None (caller keeps the raw token as unparsed)."""
    t = unicodedata.normalize("NFKC", token).strip().upper()
    if not t or t in PLACEHOLDERS:
        return "skip"
    m = re.match(r"^(?:NRRL[\s:_-]*)?(A)-?(\d+[A-Z]?)$", t)
    if m:
        return (f"NRRL:A-{m[2]}", "NRRL", f"A-{m[2]}")
    for code, norm in registry:
        if t.startswith(code):
            rest = t[len(code):]
            if rest[:1].isdigit() or re.match(r"^[\s:_-]+\S", rest):
                ident = rest.lstrip(" :_-").strip()
                if ident:
                    return (f"{norm}:{ident}", norm, ident)
    return None


def read_rows(path, source, cols):
    """Yield dicts of role -> value plus 'extra', 'row' for one source."""
    if source == INTERNAL:
        spec = cols["headerless"][INTERNAL]
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for i, r in enumerate(csv.reader(fh), 1):
                d = {role: cell(r[idx]) for idx, role in spec.items() if isinstance(idx, int) and idx < len(r)}
                d["name"] = " ".join(x for x in (d.pop("genus", ""), d.pop("species", ""), d.pop("rank", ""),
                                                  d.pop("infraspecific", "")) if x)
                d["extra"] = {name: cell(r[j]) for j, name in {**spec["extra_text"], **spec["flags"]}.items() if j < len(r)}
                for j, name in spec["flags"].items():
                    if j < len(r):
                        d["extra"][name] = cell(r[j]).upper() in ("TRUE", "T", "1", "YES")
                if d["extra"].get("type_strain"):
                    d["type_strain"] = "YES"
                d["row"] = i
                yield d
        return
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0]
    rows = ws.iter_rows(values_only=True)
    header = [hnorm(h) for h in next(rows)]
    roles, ignored = {}, []
    for j, h in enumerate(header):
        hit = next((role for role, names in cols["roles"].items() if h in names), None)
        if hit and hit not in roles:
            roles[hit] = j
        elif hit:
            ignored.append(h)
    missing = [r for r in cols["required"] if r not in roles]
    if missing:
        raise SystemExit(f"{path}: required columns missing {missing}; headers={header}")
    mapped = set(roles.values())
    for i, r in enumerate(rows, 2):
        if not any(c not in (None, "") for c in r):
            continue
        d = {role: cell(r[j]) if j < len(r) else "" for role, j in roles.items()}
        d["extra"] = {header[j] or f"col{j}": cell(r[j]) for j in range(len(r)) if j not in mapped and cell(r[j])}
        d["row"] = i
        yield d


FLAT_COLS = ["accession", "group", "sources", "current_name", "genus", "species", "old_names", "taxid", "taxonomy_synonyms",
             "aliases", "alias_unparsed",
             "type_strain", "risk_group", "source", "accession_date", "substrate", "location_detail", "country", "country_raw",
             "optimum_temp", "media", "media_id", "products"]


def name_key(n):
    """Lookup key for a name: lowercase, single-spaced, punctuation-light (`Absidia  corymbifera` == `absidia corymbifera`)."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.-]", "", n.lower())).strip()


def write_flat(recs, out, taxa=None):
    """strains.tsv: one row per strain, old names and aliases as `;`-joined columns.
    names.tsv: one row per (name, strain) so any current, former, variant or cross-reference name finds its strain."""
    if taxa:
        with open(out / "taxa_names.tsv", "w", encoding="utf-8", newline="") as th:
            tw = csv.writer(th, delimiter="\t")
            tw.writerow(["name_key", "name", "class", "taxid", "scientific_name"])
            for taxid, t in taxa.items():
                tw.writerow([name_key(t["name"]), t["name"], "scientific name", taxid, t["name"]])
                for x in t["synonyms"]:
                    tw.writerow([name_key(x["name"]), x["name"], x["class"], taxid, t["name"]])
    with open(out / "strains.tsv", "w", encoding="utf-8", newline="") as fh, \
            open(out / "names.tsv", "w", encoding="utf-8", newline="") as nh:
        w, nw = csv.writer(fh, delimiter="\t"), csv.writer(nh, delimiter="\t")
        w.writerow(FLAT_COLS)
        nw.writerow(["name_key", "name", "kind", "accession", "group", "source"])
        for r in recs:
            cur = r.get("name", "")
            parts = cur.split()
            t = (taxa or {}).get(r.get("taxid", ""), {})
            row = {"taxid": r.get("taxid", ""),
                   "taxonomy_synonyms": ";".join(x["name"] for x in t.get("synonyms", []) if name_key(x["name"]) != name_key(cur)),
                   "accession": r["accession"], "group": r["group"], "sources": ";".join(r["sources"]),
                   "current_name": cur, "genus": parts[0] if parts else "", "species": parts[1] if len(parts) > 1 else "",
                   "old_names": ";".join(o["name"] for o in r.get("other_names", [])),
                   "aliases": ";".join(a["norm"] for a in r["aliases"]),
                   "alias_unparsed": ";".join(r.get("alias_unparsed", []))}
            row.update({k: r.get(k, "") for k in FLAT_COLS if k not in row})
            w.writerow([row[c] for c in FLAT_COLS])
            if cur:
                nw.writerow([name_key(cur), cur, "current", r["accession"], r["group"], ";".join(r["sources"])])
            for o in r.get("other_names", []):
                nw.writerow([name_key(o["name"]), o["name"], "old" if o["kind"] == "source_name" else "xref_name",
                             r["accession"], r["group"], o["source"]])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(sources, out, exclude_nonpublic=False, names_dmp=None):
    cols, registry = load_columns(), load_registry()
    countries, overrides = load_countries(), load_id_overrides()
    recs, report = {}, {"unparsed_ids": [], "unparsed_alias_tokens": Counter(), "name_conflicts": [], "duplicates": [],
                        "bad_dates": [], "id_overrides_used": [], "numeric_xref_tokens": 0}
    manifest = {"built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "sources": {}}
    for source, path in sources:
        if source == INTERNAL and exclude_nonpublic:
            continue
        public = source != INTERNAL
        n = 0
        seen = set()
        for d in read_rows(path, source, cols):
            acc = parse(d.get("accession", ""))
            if acc is None and (source, d.get("accession", "")) in overrides:
                acc = parse(overrides[(source, d["accession"])])
                report["id_overrides_used"].append({"source": source, "row": d["row"], "raw": d["accession"], "canonical": acc.canonical})
                d["accession_raw"] = d["accession"]
            if acc is None:
                report["unparsed_ids"].append({"source": source, "row": d["row"], "raw": d.get("accession", "")})
                continue
            key = acc.canonical
            if key in seen:
                report["duplicates"].append({"source": source, "key": key, "row": d["row"]})
                continue
            seen.add(key)
            n += 1
            if d.get("accession_date"):
                if ISO_DATE.match(d["accession_date"]):
                    d["accession_date"] = d["accession_date"][:10]       # "1929-01-01 00:00:00" -> "1929-01-01"
                else:
                    report["bad_dates"].append({"source": source, "key": key, "row": d["row"], "raw": d["accession_date"][:80]})
                    d["accession_date"] = ""
            raw_country = d.get("country", "")
            d["country"] = normalize_country(raw_country, countries) if raw_country else ""
            d["country_raw"] = raw_country if raw_country and raw_country != d["country"] else ""
            r = recs.setdefault(key, {"accession": key, "prefix": acc.prefix, "number": acc.number, "suffix": acc.suffix,
                                      "sources": [], "prov": [], "aliases": [], "extra": {}})
            if d.get("accession_raw"):
                r["accession_raw"] = d["accession_raw"]          # as written in the catalog; kept searchable
            r["sources"].append(source)
            r["prov"].append({"source": source, "row": d["row"]})
            if "name" in r and d.get("name") and r["name"].lower().split()[:2] != d["name"].lower().split()[:2]:
                report["name_conflicts"].append({"key": key, "a": r["name"], "a_sources": list(r["sources"][:-1]), "b": d["name"], "b_source": source})
            if r.get("name") and d.get("name"):
                add_other_name(r, d["name"], source, "source_name")
            for role in ("name", "risk_group", "source", "accession_date", "substrate", "location_detail", "country",
                         "type_strain", "optimum_temp", "media", "media_id", "products"):
                if d.get(role) and not r.get(role):
                    r[role] = d[role]
                    if role == "country" and d.get("country_raw"):
                        r["country_raw"] = d["country_raw"]
            if d.get("extra"):
                r["extra"].setdefault(source, d["extra"])
            have = {a["norm"] for a in r["aliases"]}
            for tok in (d.get("cross_reference") or "").split("="):
                p = parse_alias(tok, registry)
                if p == "skip":
                    continue
                if p is None and NAME_LIKE.match(tok.strip()):
                    r.setdefault("_xref_names", []).append((tok.strip(), source))
                    continue
                if p is None and NUMERIC.match(tok.strip()):
                    r["extra"].setdefault(source, {}).setdefault("xref_numeric", []).append(tok.strip())
                    report["numeric_xref_tokens"] += 1
                    continue
                if p is None and LONE_GENUS.match(tok.strip()):
                    r.setdefault("_xref_genus", []).append((tok.strip(), source))
                    continue
                if p is None:
                    report["unparsed_alias_tokens"][(source, tok.strip())] += 1
                    r.setdefault("alias_unparsed", [])
                    if tok.strip() not in r["alias_unparsed"]:
                        r["alias_unparsed"].append(tok.strip())
                elif p[0] not in have:
                    have.add(p[0])
                    r["aliases"].append({"norm": p[0], "code": p[1], "id": p[2], "raw": tok.strip(), "source": source})
        manifest["sources"][source] = {"file": Path(path).name, "sha256": sha(path), "rows_used": n, "public": public}
    genera = {r["name"].split()[0] for r in recs.values() if r.get("name")}
    for r in recs.values():
        for tok, src in r.pop("_xref_names", []) + r.pop("_xref_genus", []):
            if tok.split()[0].rstrip("?") in genera:          # a name only if its genus is one the catalogs use
                if r.get("name"):
                    add_other_name(r, tok, src, "xref_name")
                else:
                    r["name"] = tok
            else:
                report["unparsed_alias_tokens"][(src, tok)] += 1
                r.setdefault("alias_unparsed", [])
                if tok not in r["alias_unparsed"]:
                    r["alias_unparsed"].append(tok)
        r["group"] = "public" if any(s != INTERNAL for s in r["sources"]) else "internal"
    ordered = sorted(recs.values(), key=lambda r: (r["prefix"], r["number"], r["suffix"]))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    taxa = {}
    if names_dmp:
        taxa, manifest["taxonomy"] = taxonomy.link(ordered, names_dmp)
        manifest["taxonomy"]["names_dmp"] = {"file": str(names_dmp), "bytes": Path(names_dmp).stat().st_size,
                                              "mtime_utc": dt.datetime.fromtimestamp(Path(names_dmp).stat().st_mtime, dt.timezone.utc).date().isoformat()}
        (out / "taxa.json").write_text(json.dumps(taxa, ensure_ascii=False, separators=(",", ":")))
    classify_conflicts(report["name_conflicts"], recs, taxa)
    with open(out / "conflicts.tsv", "w", encoding="utf-8", newline="") as fh:
        cw = csv.writer(fh, delimiter="\t")
        cw.writerow(["accession", "kind", "name_a", "sources_a", "name_b", "source_b"])
        for c in sorted(report["name_conflicts"], key=lambda c: (c["kind"], c["key"])):
            cw.writerow([c["key"], c["kind"], c["a"], ";".join(c["a_sources"]), c["b"], c["b_source"]])
    (out / "strains.json").write_text(json.dumps(ordered, ensure_ascii=False, separators=(",", ":")))
    write_flat(ordered, out, taxa)
    manifest["records"] = len(ordered)
    manifest["by_group"] = dict(Counter(r["group"] for r in ordered))
    manifest["exclude_nonpublic"] = exclude_nonpublic
    manifest["quality"] = {"unparsed_ids": len(report["unparsed_ids"]), "id_overrides_used": len(report["id_overrides_used"]),
                           "bad_dates": len(report["bad_dates"]), "numeric_xref_tokens": report["numeric_xref_tokens"],
                           "name_conflicts": dict(Counter(c["kind"] for c in report["name_conflicts"])),
                           "countries_distinct": len({r.get("country") for r in ordered if r.get("country")}),
                           "countries_changed": sum(1 for r in ordered if r.get("country_raw"))}
    report["unparsed_alias_tokens"] = [[s_, t_, n_] for (s_, t_), n_ in report["unparsed_alias_tokens"].most_common(300)]
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    return manifest, report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fungi", required=True)
    ap.add_argument("--prokaryote", required=True)
    ap.add_argument("--patent", required=True)
    ap.add_argument("--internal")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude-nonpublic", action="store_true")
    ap.add_argument("--names-dmp", help="NCBI taxdump names.dmp (read only) to link taxids and synonyms")
    a = ap.parse_args(argv)
    srcs = [("nrrl_fungi", a.fungi), ("nrrl_prokaryote", a.prokaryote), ("nrrl_patent", a.patent)]
    if a.internal:
        srcs.append((INTERNAL, a.internal))
    m, r = build(srcs, a.out, a.exclude_nonpublic, a.names_dmp)
    print(json.dumps({k: m[k] for k in ("records", "by_group", "taxonomy") if k in m}),
          f"unparsed_ids={len(r['unparsed_ids'])} dups={len(r['duplicates'])} name_conflicts={len(r['name_conflicts'])} "
          f"alias_tokens_unparsed={sum(n for _, _, n in r['unparsed_alias_tokens'])}")


if __name__ == "__main__":
    main()
