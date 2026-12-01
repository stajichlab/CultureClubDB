# NRRL strain search: design brief (for planning)

Owner: Jason Stajich. Date: 2026-12-01. Status: scoping. Only Phase 1 gets built now; everything else is planned so Phase 1 does not paint us into a corner.

## Goal
A fast, static-hostable, searchable web database of the USDA ARS NRRL culture collection catalogs, later grown into a master strain-identifier search that cross-references NCBI BioSample (alternate collection accessions), UNITE, and NCBI RefSeq Targeted Loci (ITS/rDNA).

## Phase 1 (build now): NRRL catalog viewer
Sources (landing page https://apps.ars.usda.gov/nrrl/):
1. Fungi: https://apps.ars.usda.gov/sites/default/files/assets/tenants/nrrl/documents/2026-04/Fungi_Catalog_April2026.xlsx
2. Prokaryote ("Porkaryote" in the URL): https://apps.ars.usda.gov/sites/default/files/assets/tenants/nrrl/documents/2026-11/Porkaryote_Catalog_2026.xlsx
3. Patent deposit catalog: https://apps.ars.usda.gov/sites/default/files/assets/tenants/nrrl/documents/2025-12/patent_in_catalog_Aug2025.xlsx

Requirements:
- Normalize the three workbooks into one unified table (plus per-source extra columns), keeping provenance (source file, URL, download date, sha256, sheet, row).
- Search by NRRL number (tolerant: `NRRL 1234`, `NRRL1234`, `1234`, `B-1234`, `Y-1234`, `NRRL Y-1234`), alternative accessions (ATCC, CBS, IMI, etc. as listed in the catalog), species/genus name, synonyms, substrate/source, geography, free text.
- Static website, no server. Probably no WASM; plain JS with a prebuilt index (e.g. MiniSearch/FlexSearch/Lunr, or sharded JSON/Parquet queried client-side). Say if WASM (DuckDB-WASM, sqlite-wasm) is justified at the sizes involved, with numbers.
- Per-strain permalink (e.g. `#/strain/NRRL-1234`) and downloadable filtered results (CSV/TSV).
- Stable internal strain ID scheme that can later absorb BioSample/UNITE/RefSeq cross-references.

## Update strategy (re-poll)
- Catalog filenames/folders embed dates (`2026-04`, `2026-11`, `2025-12`) so URLs change on each release; no stable URL. Plan: scrape the landing page for xlsx links, compare against last-seen (ETag/Last-Modified/sha256), diff rows (added/removed/changed strains), regenerate the index, keep a changelog.
- Schedule: scheduled job on the HPCC (SLURM + cron/`scrontab`) or GitHub Actions; decide and justify. Poll cadence, failure alerting, and politeness to the USDA server (UA string, rate limits).
- Handle layout drift (column renames, new sheets) with schema validation that fails loudly rather than silently publishing a bad index.

## Phase 2+ (plan only, do not build)
Master strain-name search across collections:
- **NCBI BioSample**: query via E-utilities / NCBI Datasets / bulk `biosample_set.xml.gz` FTP dump (compare). BioSamples carry `strain`, `culture_collection`, `isolate`, and alt-collection IDs (ATCC, CBS, NRRL, DSM, JCM, ...). Build a strain-alias graph: one canonical strain entity, many collection-number aliases, with normalization of collection codes (`NRRL`, `NRRL Y-`, `ATCC`, `CBS`, ...). Link to BioProject, SRA runs, Assembly accessions.
- **UNITE** (https://unite.ut.ee/repository.php): download the ITS reference releases (species hypotheses, SH, general FASTA release, and INSD-linked sequences), linkable to strains by INSD accession and by taxon name. Check license/citation terms and DOI per release.
- **NCBI RefSeq Targeted Loci** (https://www.ncbi.nlm.nih.gov/refseq/targetedloci/): fungal ITS, 18S/28S rRNA, and bacterial/archaeal 16S sets (BioProjects PRJNA177353 etc.); map by strain/taxid/accession.
- Taxonomy backbone: NCBI Taxonomy (taxid, synonyms), possibly MycoBank/Index Fungorum/LPSN/GTDB for name reconciliation; type-strain flags.
- Candidate facets for a "strain page": identifiers and aliases across collections, current + historical names, type/neotype/ex-type status, isolation source/geography/date, deposit/depositor/patent info, literature (PubMed, Paperpile-style refs), BioSample/SRA/Assembly links, genome assembly stats, ITS/rDNA sequences (UNITE SH, RefSeq), taxonomy lineage, MAT locus/mating-type info (MATPredict), PopSeq panels/labels (from PopSeq project), availability/ordering and licensing/BSL/Nagoya notes.

## Hard constraints (from the owner's global rules)
1. HPCC does all data processing; the laptop only orchestrates (edit code, git, submit/watch jobs, read results). Browser-timing measurements are the only local exception. Do not download or process catalog data on the laptop.
2. One-offs live in a named purgeable folder under `~/projects/NRRL/` on the HPCC (e.g. `bench/<id>_<what>/`, `scratch_notes/`). Do not write to `/bigdata/stajichlab/shared/...` unless asked; never delete there.
3. Large temp files go to `$SCRATCH` (only set inside a job).
4. Code lives in the repo, documented and tested; each piece gets a small fixture test, and a benchmark for any performance claim.
5. Metadata for public sequencing datasets (SRA runs, accessions, genome sizes, labels, panels) comes from PopSeq (`/bigdata/stajichlab/shared/projects/Fungi/PopSeq`, repo `stajichlab/PopSeq`); propose fixes via PopSeq issues instead of writing new SRA/NCBI/ENA queries in consuming projects. NOTE: BioSample alias harvesting for strain cross-referencing is a new query type; the plan should say whether it belongs in PopSeq (preferred per rule 5) or a new repo, and flag the question for the owner.
6. No public hosting of data or pages without owner go-ahead; credentials (`~/.s3cfg`, NRP Ceph `s3://stajichlab`) never go in repos/jobs/CI. Merging PRs, DNS/HTTPS, shared-folder deletions are owner decisions.
7. Check redistribution terms for each source (USDA catalog, NCBI, UNITE) before any public hosting.

## Asks of the planner
1. Inspect the three catalogs' real schemas (on the HPCC, in a purgeable folder; no local processing) and propose the unified schema, ID normalization rules, and known data-quality traps.
2. Recommend the search tech (index format/library, sizes, load time, whether WASM is needed) with a benchmark plan.
3. Recommend repo layout, hosting options (GitHub Pages vs Ceph S3 static site vs other; owner decides), build/test/CI layout.
4. Re-poll design (above).
5. Phase 2+ architecture: entity model for strain/alias/taxon/sequence, data flow, where each ingest lives, and a phased roadmap with effort and risks.
6. Concise list of open questions for the owner, and anything in this brief you would change.
