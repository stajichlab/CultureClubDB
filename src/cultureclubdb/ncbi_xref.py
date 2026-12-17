"""Link strains to NCBI genome assemblies and BioSamples by strain name.

    datasets summary genome taxon 4751 --assembly-source all --limit all --as-json-lines > genomes.jsonl
    python -m cultureclubdb.ncbi_xref genomes.jsonl           # prints the number of strain names indexed

The PopSeq match table (accession, biosamples; tab-separated, biosamples ';'-joined) comes from a read of PopSeq's
BioSample shards by the same name rule. It adds a `pb` list to each strain it matches. The run table (accession, runs)
comes from PopSeq's run-info shards and adds an `sr` list of SRA run accessions.

The export (export_site.py) takes the genome summary and the PopSeq table as optional arguments and adds an `nc` list
to each strain it can match: [{"g": genome accession, "l": assembly level, "o": NCBI organism, "b": BioSample accession}].

Matching is by name only. The collection code and number are joined and normalised (spaces, underscores, colons and
hyphens removed, upper case; dots kept), so "NRRL 1", "NRRL_1" and "NRRL:1" all match, but "CBS 109.27" and "CBS 10927"
do not. A number on its own never
matches: that gave many false hits for FGSC, ARSEF and DBVPG. A match means the NCBI record names that strain; it
does not confirm the sequence is from the same culture.
"""
import json
import re
import sys
from collections import defaultdict


def norm(s):
    """Upper case, with spaces, underscores, colons and hyphens removed. Dots are kept: in CBS numbers 'CBS 109.27' and
    'CBS 10927' are different strains (NCBI has 'CBS 10006' for Pseudozyma thailandica, not for Absidia glauca 100.06)."""
    return re.sub(r"[\s_:\-]", "", str(s).upper())


def load_genomes(lines):
    """-> dict normalised strain name -> list of genome dicts, from `datasets ... --as-json-lines` output."""
    index = defaultdict(list)
    for line in lines:
        if not line.strip():
            continue
        r = json.loads(line)
        org = r.get("organism") or {}
        info = org.get("infraspecific_names") or {}
        genome = {"g": r.get("accession", ""), "l": (r.get("assembly_info") or {}).get("assembly_level", ""),
                  "o": org.get("organism_name", ""), "b": ((r.get("assembly_info") or {}).get("biosample") or {}).get("accession", "")}
        keys = {norm(info[k]) for k in ("strain", "isolate") if info.get(k)}
        for k in keys:
            if genome not in index[k]:
                index[k].append(genome)
    return dict(index)


def ncbi_field(accession, index):
    """The `nc` list for one strain accession (e.g. 'CBS:100.06'), or None when nothing matches."""
    if not index:
        return None
    hits = index.get(norm(accession))
    return list(hits) if hits else None


def load_popseq(lines):
    """-> dict accession -> [BioSample accessions], from the PopSeq match table (accession, biosamples; ';'-joined)."""
    out = {}
    for line in lines:
        parts = line.rstrip("\n").split("\t")
        if len(parts) == 2 and parts[0] != "accession" and parts[1]:
            out[parts[0]] = parts[1].split(";")
    return out


def load_runs(lines):
    """-> dict accession -> [SRA run accessions], from the PopSeq run table (accession, runs; 'RUN|STRATEGY' ';'-joined)."""
    out = {}
    for line in lines:
        parts = line.rstrip("\n").split("\t")
        if len(parts) == 2 and parts[0] != "accession" and parts[1]:
            out[parts[0]] = [item.split("|")[0] for item in parts[1].split(";")]
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m cultureclubdb.ncbi_xref GENOMES.jsonl")
    with open(sys.argv[1], encoding="utf-8") as fh:
        idx = load_genomes(fh)
    print(f"{len(idx)} strain names indexed")
