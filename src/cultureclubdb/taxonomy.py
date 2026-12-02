"""Link catalog names to NCBI Taxonomy taxids and collect their synonyms, so old names find strains.

Reads names.dmp (two streaming passes, ~5M lines, only the matched taxids are kept in memory). Species-level synonyms are
stored once per taxid (taxa table); strains carry only the `taxid`. A name that maps to more than one taxid is left unlinked and
reported, never guessed.
"""
import re
from collections import defaultdict

SYNONYM_CLASSES = {"synonym", "genbank synonym", "genbank anamorph", "anamorph", "teleomorph"}
STRAIN_CLASSES = {"equivalent name", "includes"}   # strain-level designations ("... NRRL Y-366"), kept apart from old names
UNRANKED = {"sp", "sp.", "spp", "spp.", "cf.", "aff.", "species", "sp.."}


def name_key(n):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.-]", "", n.lower())).strip()


def candidate_keys(name):
    """Full name first, then the binomial (drops subspecies/var./f. sp. and authorities). `Genus sp.` has no binomial."""
    full = name_key(name)
    toks = full.split()
    keys = [full]
    if len(toks) > 2 and toks[1] not in UNRANKED and re.match(r"^[a-z][a-z-]+$", toks[1]):
        keys.append(" ".join(toks[:2]))
    if len(toks) == 2 and toks[1] in UNRANKED:
        return []
    return keys


def strip_authority(name):
    """`Candida parapsilosis (Ashford) Langeron & Talice` -> `Candida parapsilosis`. Cuts at the first token after the
    epithet that starts with `(` or an uppercase letter; `var.`/`f.`/`subsp.` infraspecific words are kept."""
    toks = name.split()
    for i in range(2, len(toks)):
        if toks[i][0] == "(" or toks[i][0].isupper():
            return " ".join(toks[:i])
    return name


def _lines(path):
    with open(path, encoding="utf-8") as fh:
        for ln in fh:
            f = ln.rstrip("\n").rstrip("|").rstrip("\t").split("\t|\t")
            if len(f) >= 4:
                yield f[0].strip(), f[1].strip(), f[3].strip()


def resolve(names_dmp, wanted):
    """wanted: set of name keys. Returns (hits, taxa): hits[key] = ('scientific'|'synonym', taxid) or ('ambiguous', ids);
    taxa[taxid] = {'name': scientific name, 'synonyms': [{'name', 'class'}]} for the linked taxids only."""
    sci, syn, auth = defaultdict(set), defaultdict(set), defaultdict(set)
    for taxid, name, cls in _lines(names_dmp):
        k = name_key(name)
        if k in wanted:
            if cls == "scientific name":
                sci[k].add(taxid)
            elif cls in SYNONYM_CLASSES:
                syn[k].add(taxid)
        if cls in SYNONYM_CLASSES:
            ka = name_key(strip_authority(name))
            if ka != k and ka in wanted:
                auth[ka].add(taxid)          # synonym stored with an authority tail
    hits = {}
    for k in wanted:
        for how, table in (("scientific", sci), ("synonym", syn), ("synonym", auth)):
            ids = table.get(k, set())
            if len(ids) == 1:
                hits[k] = (how, next(iter(ids)))
                break
            if len(ids) > 1:
                hits[k] = ("ambiguous", sorted(ids))
                break
    ids = {h[1] for h in hits.values() if h[0] != "ambiguous"}
    taxa = {}
    for taxid, name, cls in _lines(names_dmp):
        if taxid in ids:
            t = taxa.setdefault(taxid, {"name": "", "synonyms": [], "strain_names": []})
            if cls == "scientific name":
                t["name"] = name
            elif cls in SYNONYM_CLASSES:
                clean = strip_authority(name)
                if all(name_key(x["name"]) != name_key(clean) for x in t["synonyms"]):
                    t["synonyms"].append({"name": clean, "class": cls, **({"raw": name} if clean != name else {})})
            elif cls in STRAIN_CLASSES:
                t["strain_names"].append(name)
    return hits, taxa


def link(recs, names_dmp):
    """Set rec['taxid'] where the current name resolves uniquely. Returns (taxa, stats)."""
    wanted = {k for r in recs for k in candidate_keys(r.get("name", ""))}
    hits, taxa = resolve(names_dmp, wanted)
    stats = {"linked": 0, "no_match": 0, "ambiguous": 0, "no_binomial": 0, "linked_via_synonym": 0}
    for r in recs:
        keys = candidate_keys(r.get("name", ""))
        if not keys:
            stats["no_binomial"] += 1
            continue
        got = next((hits[k] for k in keys if k in hits and hits[k][0] != "ambiguous"), None)
        if got:
            r["taxid"] = got[1]
            stats["linked"] += 1
            stats["linked_via_synonym"] += got[0] == "synonym"
        elif any(k in hits for k in keys):
            stats["ambiguous"] += 1
        else:
            stats["no_match"] += 1
    return taxa, stats
