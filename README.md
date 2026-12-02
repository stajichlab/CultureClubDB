# CultureClubDB

A searchable, static-hostable database of culture-collection strains. Phase 1 is the USDA-ARS NRRL catalog viewer
(fungi, prokaryotes, patent deposits); later phases cross-reference NCBI BioSample alternate accessions, UNITE and RefSeq
targeted-loci ITS/rDNA so one strain identifier finds everything known about it.

Status: **Phase 1** (search page working on the merged NRRL data). Deploy path: `docs/deploy.md`.

- Design brief: `docs/design_brief.md`; design plan: `docs/design_plan.md`.
- Sources are declared in `config/sources.yaml`. A source with `public: false` (the 2014 internal NRRL export,
  `NRRL_2014_internal`) is built into a separate bundle outside git and never into `site/data/public`.
- Data processing runs on the UCR HPCC; this repo holds code, schemas and synthetic fixtures only. No real catalog rows
  are committed.
- Strain acknowledgement: "Microbial strains used in this work were provided by the USDA-ARS Culture Collection (NRRL)".

## Phase 0
`jobs/phase0_schema_discovery.sh` downloads the three public catalogs (links found by link text on
https://apps.ars.usda.gov/nrrl/), archives them, and profiles them with `tools/profile_tabular.py`.

```bash
uv run pytest        # synthetic fixtures only
```

## Build the merged data (HPCC)
```bash
RAW=~/projects/NRRL/raw/2026-12-01 sbatch jobs/build_merged.sh      # NONPUBLIC_EXCLUDE=1 leaves the 2014 internal records out
```
Writes `build/<tag>/{strains.json,strains.tsv,names.tsv,taxa.json,taxa_names.tsv,report.json,manifest.json}` and
`build/<tag>/site_data/site.json` (the one file the page loads; about 11 MB, 1.4 MB gzipped). Old names are columns (`old_names`,
`taxonomy_synonyms`) and lookups (`names.tsv`, `taxa_names.tsv`). Taxonomy comes from a read-only NCBI `names.dmp`.

## Run the search page
Copy `site.json` to `site/data/` (git-ignored) and serve `site/` over http (a worker is used, so not `file://`):
```bash
cd site && python3 -m http.server 8765 --bind 127.0.0.1      # http://127.0.0.1:8765/
```
Search accepts `NRRL Y-1234`, `y1234`, a bare `1234` (all series with that number), other collections (`ATCC 22738`, `IFO 1234`
= `NBRC 1234`), and any current, former or NCBI-synonym name. The "Include NRRL 2014 internal records" toggle appears only when
the data contains them (see `docs/display_flag.md`).

## Tests
```bash
uv run pytest                  # Python: normalizer vectors, merge, taxonomy, export (synthetic fixtures)
node --test "tests/js/*.test.mjs"           # JS normalizer against the same vectors
tests/browser/run.sh           # browser test on the synthetic fixture (41 checks), no real data needed
DATA=site/data/site.json tests/browser/run_timing.sh   # load/query timings on real data; see docs/benchmarks.md for the worker-throttling caveat
```
