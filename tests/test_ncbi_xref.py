"""NCBI genome and PopSeq BioSample links: name matching, the loaders, and the export fields nc and pb."""
import json

from cultureclubdb.ncbi_xref import load_genomes, load_popseq, ncbi_field, norm

GENOMES = [
    {"accession": "GCA_000001.1", "organism": {"organism_name": "Fusarium graminearum", "infraspecific_names": {"strain": "NRRL 1"}},
     "assembly_info": {"assembly_level": "Chromosome", "biosample": {"accession": "SAMN00000001"}}},
    {"accession": "GCA_000002.1", "organism": {"organism_name": "Candida albicans", "infraspecific_names": {"isolate": "CBS_100.06"}},
     "assembly_info": {"assembly_level": "Scaffold", "biosample": {"accession": "SAMN00000002"}}},
    {"accession": "GCA_000003.1", "organism": {"organism_name": "Rhodotorula sp."},
     "assembly_info": {"assembly_level": "Contig"}},
]
LINES = [json.dumps(g) + "\n" for g in GENOMES]


def test_name_variants_match_the_same_strain():
    assert norm("NRRL 1") == norm("NRRL_1") == norm("NRRL:1") == "NRRL1"
    index = load_genomes(LINES)
    for acc in ("NRRL:1", "NRRL 1", "NRRL_1"):
        hits = ncbi_field(acc, index)
        assert hits and hits[0]["g"] == "GCA_000001.1" and hits[0]["b"] == "SAMN00000001"


def test_isolate_names_are_indexed_and_a_number_alone_does_not_match():
    index = load_genomes(LINES)
    assert ncbi_field("CBS:100.06", index)[0]["o"] == "Candida albicans"
    assert ncbi_field("NRRL:100", index) is None
    assert ncbi_field("1", index) is None


def test_genome_without_a_strain_name_is_not_indexed():
    index = load_genomes(LINES)
    assert not any(g["o"] == "Rhodotorula sp." for hits in index.values() for g in hits)
    assert ncbi_field("NRRL:1", None) is None


def test_popseq_table_loads_and_skips_the_header():
    table = ["accession\tbiosamples\n", "CBS:10790\tSAMN55901278\n", "NRRL:7\tSAMN1;SAMN2\n", "NRRL:8\t\n"]
    got = load_popseq(table)
    assert got == {"CBS:10790": ["SAMN55901278"], "NRRL:7": ["SAMN1", "SAMN2"]}


def test_export_adds_nc_and_pb_to_matched_strains(tmp_path):
    from cultureclubdb.export_site import export
    b = tmp_path / "build"
    b.mkdir()
    (b / "strains.json").write_text(json.dumps([
        {"accession": "NRRL:1", "prefix": "", "number": 1, "suffix": "", "name": "Fusarium graminearum", "group": "public", "sources": ["nrrl_fungi"], "aliases": []},
        {"accession": "NRRL:2", "prefix": "", "number": 2, "suffix": "", "name": "Fusarium oxysporum", "group": "public", "sources": ["nrrl_fungi"], "aliases": []}]))
    (b / "manifest.json").write_text(json.dumps({"built_utc": "2026-01-01T00:00:00+00:00", "by_group": {"public": 2},
                                                 "sources": {"nrrl_fungi": {"file": "f.xlsx", "sha256": "0" * 64, "rows_used": 2}}}))
    g = tmp_path / "genomes.jsonl"
    g.write_text(LINES[0])
    p = tmp_path / "popseq.tsv"
    p.write_text("accession\tbiosamples\nNRRL:1\tSAMN9\n")
    export(b, tmp_path / "out", None, g, p)
    recs = {r["a"]: r for r in json.loads((tmp_path / "out" / "site.json").read_text())["recs"]}
    assert recs["NRRL:1"]["nc"][0]["g"] == "GCA_000001.1"
    assert recs["NRRL:1"]["pb"] == ["SAMN9"]
    assert "nc" not in recs["NRRL:2"] and "pb" not in recs["NRRL:2"]


def test_run_table_loads_run_accessions_without_strategy():
    from cultureclubdb.ncbi_xref import load_runs
    table = ["accession\truns\n", "NRRL:1\tSRR1|WGS;ERR2|WGS\n", "NRRL:2\t\n"]
    assert load_runs(table) == {"NRRL:1": ["SRR1", "ERR2"]}


def test_export_adds_sr_for_strains_with_runs(tmp_path):
    from cultureclubdb.export_site import export
    b = tmp_path / "build"
    b.mkdir()
    (b / "strains.json").write_text(json.dumps([
        {"accession": "NRRL:1", "prefix": "", "number": 1, "suffix": "", "name": "Fusarium graminearum", "group": "public", "sources": ["nrrl_fungi"], "aliases": []}]))
    (b / "manifest.json").write_text(json.dumps({"built_utc": "2026-01-01T00:00:00+00:00", "by_group": {"public": 1},
                                                 "sources": {"nrrl_fungi": {"file": "f.xlsx", "sha256": "0" * 64, "rows_used": 1}}}))
    runs = tmp_path / "runs.tsv"
    runs.write_text("accession\truns\nNRRL:1\tSRR1|WGS\n")
    export(b, tmp_path / "out", None, None, None, runs)
    rec = json.loads((tmp_path / "out" / "site.json").read_text())["recs"][0]
    assert rec["sr"] == ["SRR1"]


def test_dot_in_cbs_number_is_part_of_the_name():
    assert norm("CBS 109.27") != norm("CBS 10927")
    index = load_genomes([json.dumps({"accession": "GCA_9.1", "organism": {"organism_name": "Pseudozyma thailandica",
                                                                     "infraspecific_names": {"strain": "CBS 10006"}},
                                       "assembly_info": {"assembly_level": "Scaffold"}}) + "\n"])
    assert ncbi_field("CBS:100.06", index) is None
    assert ncbi_field("CBS:10006", index) is not None
    assert norm("NRRL Y-1234") == norm("NRRL_Y1234") == norm("NRRL:Y-1234")


def test_taxon_check_outcomes():
    from cultureclubdb.ncbi_xref import taxon_check
    assert taxon_check("4932", "4932", "Saccharomyces cerevisiae") == "ok"
    assert taxon_check("", "4932", "Saccharomyces cerevisiae", "Saccharomyces cerevisiae") == "unknown"
    # same genus, different taxid: a renamed or merged species, flagged for review
    assert taxon_check("111", "222", "Candida albicans", "Candida albicans old") == "renamed"
    # different genus: the name match is wrong
    assert taxon_check("111", "222", "Aspergillus niger", "Penicillium chrysogenum") == "mismatch"


def test_mismatched_genus_is_not_linked_and_renamed_is_flagged():
    index = load_genomes([json.dumps({"accession": "GCA_7.1", "organism": {"organism_name": "Pseudozyma thailandica", "tax_id": 555,
                                                                     "infraspecific_names": {"strain": "CBS 10006"}},
                                       "assembly_info": {"assembly_level": "Scaffold"}}) + "\n",
                          json.dumps({"accession": "GCA_8.1", "organism": {"organism_name": "Candida albicans", "tax_id": 900,
                                                                     "infraspecific_names": {"strain": "NRRL 5"}},
                                       "assembly_info": {"assembly_level": "Scaffold"}}) + "\n"])
    # a record named Pseudozyma with a different taxid: its genome is a different genus, so not linked
    assert ncbi_field("CBS:10006", index, "111", "Absidia glauca") is None
    hits = ncbi_field("NRRL:5", index, "123", "Candida parapsilosis")
    assert hits and hits[0]["tc"] == "renamed"
    assert ncbi_field("NRRL:5", index, "900", "Candida albicans")[0]["tc"] == "ok"
