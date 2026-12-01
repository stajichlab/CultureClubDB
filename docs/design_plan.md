# NRRL strain search: design plan

Responds to `docs/design_brief.md` (2026-12-01). Status: plan only. Nothing here has been built, and no catalog data has been downloaded or processed. Everything marked **[verify]** is an estimate or assumption that the Phase 0 job (section 1) or a benchmark (section 3) has to confirm before we rely on it.

## 0. Decisions at a glance

| Topic | Recommendation | Why |
|---|---|---|
| Phase 0 | Run one HPCC schema-discovery job before writing any ingest code | The workbooks' columns, header rows and ID formats are unknown. Guessing column names is the most likely way to ship a wrong index |
| Ingest language | Python 3.12 (openpyxl, pandas or polars, pyarrow), env pinned with pixi (lockfile) | Spreadsheet parsing is Python's home ground. No Rust is needed: the data is under 200k rows |
| Canonical key (Phase 1) | Normalized NRRL accession, e.g. `NRRL:Y-1234`, `NRRL:B-50123`, `NRRL:1234` | Assigned by the collection and stable. Readable in URLs |
| Strain entity ID (Phase 2) | Opaque, minted once, never reused: `NS0000001` in an append-only registry, merges recorded as redirects | Hash or name-based IDs break when aliases or names change. Phase 1 permalinks keep working because they use the accession, which resolves through the alias table |
| Search tech | Plain JS: an exact-ID `Map` for accessions plus MiniSearch for text, data as gzipped JSON, index built in a Web Worker. **No WASM in Phase 1** | About 3 MB of xlsx (all three catalogs) is roughly 50k to 150k rows [verify]. That is a few MB gzipped, well inside what plain JS handles |
| Pipeline host | HPCC `scrontab` (weekly) does poll, download, validate, build and diff | Rule 1: all processing on the HPCC. GitHub Actions would download and process the catalogs off-HPCC |
| Publication gate | The HPCC job pushes a branch and opens a PR with the changelog. The owner merges. Merging triggers a deploy-only Pages workflow (copies prebuilt files, no processing) | Merging is already the owner's decision (rule 6). A human gate is the final "fail loudly" layer |
| Hosting | Private repo now. GitHub Pages once the owner approves public hosting. Move to Ceph S3 only if Phase 2 outgrows Pages | Pages gives free HTTPS and no DNS work. S3 needs CORS, HTTPS and DNS decisions (owner-only) |
| BioSample alias harvest | Belongs in **PopSeq** (rule 5), as a new module that exports a `strain_aliases` table which NRRL consumes. **Owner to confirm** | One parser of `biosample_set.xml.gz` for all consumers. Keeps NCBI queries in one place |

## 1. Phase 0: schema discovery (concrete HPCC job, run before any ingest code)

I could not see the catalog schemas without downloading the workbooks, so this plan names **no column names**. The landing page (checked 2026-12-01) lists exactly three `.xlsx` links under an H4 "Downloads": "Fungi Catalog" [2.0M], "Prokaryote Catalog" [671K], "Patent Catalog" [286K]. It lists no CSV or PDF alternatives and describes no fields.

The profiler is a real repo tool, not a throwaway: it becomes the schema-drift reporter in the re-poll pipeline (section 4). Commit it first as `tools/profile_xlsx.py`, with a fixture test on a synthetic workbook that the test itself generates with openpyxl, then run the job below.

### 1a. `tools/profile_xlsx.py` (what it must emit, per workbook)
- File: URL, HTTP status, `ETag`, `Last-Modified`, `Content-Length`, sha256, download UTC time.
- Workbook: sheet names, sheet state (visible, hidden or veryHidden), dimensions, merged-cell ranges (non-read-only openpyxl; at 2 MB that is fine), defined names, whether cell comments exist.
- Header detection: the first ten rows printed raw, plus the guessed header row (first row with at least 50% non-empty string cells). **Report header candidates; do not assume row 1.**
- Per column: raw header text (repr, so trailing spaces and non-breaking spaces show), openpyxl cell `data_type` histogram (s, n, d, b), `number_format` histogram (catches IDs stored as numbers and Excel-mangled dates), non-null count, distinct count, max length, five sample values, and a **shape histogram** (letters to `A`, digits to `9`, e.g. `AAAA A-99999`). The shape histogram is what reveals the real NRRL-ID and alt-accession formats.
- For columns whose shape histogram looks like IDs: values that occur more than once (duplicate key check), and cells containing `;`, `,`, `/` or newlines (multi-valued fields).
- Character issues: count of cells with non-ASCII, en/em dashes, `\xa0`, leading or trailing whitespace, `?`/`�` (mojibake).
- Outputs: `profile_<source>.json` (machine-readable) and `profile_<source>.md` (human summary).

### 1b. Job script (`jobs/phase0_schema_discovery.sh`)
```bash
#!/bin/bash -l
#SBATCH -J nrrl-schema0
#SBATCH -p short            # adjust to the HPCC's short/epyc partition name
#SBATCH -c 2 --mem=8G -t 00:30:00
#SBATCH -o %x-%j.log
#SBATCH --mail-type=END,FAIL
set -euo pipefail

REPO=~/projects/NRRL/repo                     # git checkout on the HPCC
OUT=~/projects/NRRL/bench/000_schema_discovery
mkdir -p "$OUT"
cd "$SCRATCH"                                 # raw xlsx lives only here
UA="NRRL-catalog-indexer/0.1 (+https://github.com/stajichlab/<repo>; research use)"

# Fetch landing page; extract xlsx links (do not hard-code the dated URLs)
curl -fsSL -A "$UA" https://apps.ars.usda.gov/nrrl/ -o landing.html
curl -fsSL -A "$UA" https://apps.ars.usda.gov/robots.txt -o robots.txt || true
pixi run --manifest-path "$REPO/pixi.toml" python "$REPO/tools/extract_catalog_links.py" \
    landing.html > links.tsv                   # columns: label, url
[ "$(wc -l < links.tsv)" -eq 3 ] || { echo "expected 3 catalog links"; cat links.tsv; exit 1; }

while IFS=$'\t' read -r label url; do
  f=$(basename "$url")
  curl -fsS -A "$UA" -D "${f}.headers" -o "$f" "$url"
  sleep 5                                       # politeness between requests
  sha256sum "$f" >> "$OUT/sha256.txt"
  pixi run --manifest-path "$REPO/pixi.toml" python "$REPO/tools/profile_xlsx.py" \
      --url "$url" --label "$label" --headers "${f}.headers" "$f" --out "$OUT"
done < links.tsv

cp landing.html robots.txt links.tsv "$OUT/"
# Keep the raw workbooks for ingest development, outside git and outside shared folders:
mkdir -p ~/projects/NRRL/raw/$(date +%F) && cp ./*.xlsx ./*.headers ~/projects/NRRL/raw/$(date +%F)/
```
Deliverable: the owner (or I, from the laptop) reads `bench/000_schema_discovery/*.md`, and we then write `schema/<source>.yaml` contracts (section 2c) from the real columns. `bench/000_*` can be deleted once the contracts are committed. `~/projects/NRRL/raw/` is the durable archive of every release we fetch.

## 2. Phase 1 data model

### 2a. Unified table: `strains` (one row per catalog row), in Parquet plus the published JSON
Field *roles* are fixed. Which source column maps to each role is filled in after Phase 0, in the per-source YAML.

| Field | Type | Notes |
|---|---|---|
| `accession` | str | Canonical NRRL accession, the primary key (rules in 2b) |
| `accession_raw` | str | Exactly as in the cell |
| `collection` | enum | `fungi`, `prokaryote`, `patent` |
| `prefix` | str or null | `B`, `Y`, `YB`, `NRS`, `A`, ... (the real set comes from the Phase 0 shape histogram) |
| `number` | int | Numeric part, for sorting and range queries |
| `suffix` | str or null | Any trailing letter or variant, if present [verify] |
| `scientific_name` | str | As given |
| `genus`, `species`, `infraspecific` | str | Parsed. Keep the raw name too |
| `synonyms` | list[str] | If the catalog has them |
| `type_status` | str or null | If present (type, ex-type, neotype) |
| `isolation_source`, `substrate`, `host` | str | Whatever the catalogs provide |
| `country`, `locality` | str | Country normalized to ISO 3166 where unambiguous. Keep the raw value |
| `date_isolated`, `date_deposited` | str (ISO partial date) | Never let Excel serials through as numbers |
| `depositor`, `isolator` | str | Only if present. Consider whether to publish personal names (section 8) |
| `bsl`, `restrictions`, `availability` | str | If present |
| `extra` | map[str,str] | Per-source columns with no unified role. Nothing gets dropped |
| `prov_file`, `prov_url`, `prov_sha256`, `prov_download_utc`, `prov_sheet`, `prov_row` | | Provenance on every row, as the brief asks |

Plus a second table, **`aliases`** (this is what keeps Phase 2 additive):

| Field | Notes |
|---|---|
| `accession` | NRRL accession (foreign key) |
| `alias_raw` | e.g. `ATCC 10500`, `CBS 513.88` |
| `coll_code` | Normalized institution code (`ATCC`, `CBS`, `IMI`, `DSM`, `JCM`, `IFO`/`NBRC`, `CBS`, `FGSC`, ...) |
| `coll_id` | Normalized identifier within that collection |
| `alias_norm` | `ATCC:10500` (INSDC `culture_collection` style, institution:id) |
| `source` | `nrrl_catalog` now. Later `biosample`, `refseq_tl`, `unite` |
| `evidence` | Source row or record pointer |

Split alias cells with a tokenizer (on `;`, `,`, `=`, ` / `, newlines), validated against the code registry. **Do not regex-split free text blindly**: `CBS 513.88` contains a dot that is part of the ID. Tokens that fail to parse go into `alias_unparsed` and show in a report. They are never dropped.

The collection-code registry is seeded from NCBI BioCollections (`ftp.ncbi.nlm.nih.gov/pub/taxonomy/biocollections/`, institution codes plus synonyms; fetched on the HPCC) [verify path and format], plus a small hand-curated override file `schema/collection_codes_overrides.tsv` for historic codes (`IFO` to `NBRC`, `NRRL` vs `ARS`, `CBS` vs `CBS-KNAW` vs `WI`).

### 2b. NRRL accession normalization (shared Python and JS, one golden test file)
Rules, in order:
1. Unicode NFKC. Replace en and em dashes and `\xa0` with ASCII. Uppercase. Trim.
2. Strip an optional leading `NRRL` plus any of `[\s:_-]*`.
3. Match `^(?:(?P<prefix>[A-Z]{1,3})\s*-?\s*)?(?P<num>\d+)(?P<suffix>[A-Z]?)$`. The allowed prefix set is closed, taken from Phase 0 (expected to include `B`, `Y`, `YB`, `NRS` and possibly `A`) [verify]. Unknown prefixes are an error at build time and "no match" at query time.
4. Canonical form `NRRL:{prefix}-{num}{suffix}`, or `NRRL:{num}{suffix}` with no prefix. Leading zeros dropped from `num`, and an int sort key kept.
5. URL form: `#/strain/NRRL-Y-1234` (`:` to `-`). The router accepts any input that rule 1 to 4 can parse, so `#/strain/y1234` also resolves.

**Main trap: a bare number is ambiguous.** `1234` can mean NRRL 1234 (a fungus), NRRL B-1234 or NRRL Y-1234, and these are *different strains*. Query `1234` must return **all** of them, the unprefixed one first, never one silently. The brief's tolerant-search list implies collapsing; it should not.

Golden vectors live in `tests/vectors/nrrl_ids.tsv` (input, expected canonical or `ERROR`) and are run by both `pytest` and `node --test`. This is the only defense against the Python builder and the JS query normalizer drifting apart.

### 2c. Per-source contracts: `schema/fungi.yaml`, `schema/prokaryote.yaml`, `schema/patent.yaml`
Each contract states: the expected sheets, the header row locator (a required header string, not a row number), a column map (`role: [accepted header spellings]`), required roles, per-role validators (regex or type), uniqueness of `accession`, and row-count bounds relative to the previous release. Unmapped new columns produce a **warning** and go to `extra`. A missing required column, a new or missing sheet, or a duplicate accession is a **hard failure**.

### 2d. Data-quality traps to check in Phase 0 output
- IDs stored as numbers (`1234.0`), or numbers formatted as text in a different column style.
- Excel auto-dates: `CBS 1.88`-like or `3-12` IDs turned into dates. Check the `number_format` histogram on alias columns.
- Header rows not on row 1; title or banner rows; merged header cells; a notes sheet; hidden sheets.
- Multi-valued cells (several alt accessions or synonyms in one cell, with mixed delimiters).
- The same strain in two catalogs (patent vs main). Decide whether that is one row with two `collection` flags or a conflict to report. My recommendation: key on accession, keep both provenance rows, and flag field disagreements.
- Duplicate accessions within one catalog (re-deposits, typos).
- Names with authority strings, `cf.`, `aff.`, `sp.`, quotes, or `var.`/`f. sp.`: parse conservatively and always keep the raw value.
- Mojibake in localities and personal names (accented characters).
- Patent catalog: the landing page says restricted patent strains are not in the downloadable catalogs. Restricted strains will therefore never appear, and a strain *disappearing* may mean it became restricted, not that it is an error. Treat it as a changelog event, not a failure.

## 3. Search tech and benchmark plan

### 3a. Recommendation
- **Records**: `data/strains.v<rel>.json.gz`, an array of compact display records (short keys), plus `aliases` folded in as a string array per record.
- **Exact lookups** (NRRL accession and alt accessions): a JS `Map` from every normalized key to record indices, built at load from the records (no separate file). Constant time, and it handles the bare-number case (one key, many hits).
- **Text search**: MiniSearch over name, synonyms, source/substrate, country/locality and the extra text fields, with prefix and light fuzzy matching on names only. Field boosts: name above synonyms above everything else. Build the index **in a Web Worker** at load. Ship a prebuilt serialized index only if the benchmark shows in-browser build exceeds about 1.5 s on the throttled profile.
- **Facets** (collection, genus, country, type status): computed in plain JS over the filtered result set. Fine at this size.
- **Export**: CSV/TSV of the current filtered set, generated client-side (Blob download), with a header comment line giving the release date, sha256s and an NRRL citation line.
- **Why not the alternatives**: Lunr is effectively unmaintained and has a heavier index. FlexSearch is faster, but its export format and API have changed between major versions, which is a maintenance cost for a one-person project. DuckDB-WASM costs several MB of WASM download before the first query, which is roughly the size of the whole Phase 1 dataset. sqlite-wasm adds the same cost for no benefit at this size.

### 3b. When WASM becomes justified (numbers to confirm)
Size estimate [verify in Phase 0]: about 3 MB of xlsx in total, with xlsx at roughly 20 to 60 bytes compressed per cell, suggests 50k to 150k rows. At about 300 to 600 bytes per JSON record, that is 15 to 90 MB raw and about 3 to 15 MB gzipped. MiniSearch over around 100k short documents typically indexes in about a second and holds tens of MB in memory. That works on a laptop, and is marginal but workable on a phone.

Thresholds I would use:
- Under about 15 MB gzipped, and in-worker index build under 2 s at 4x CPU throttle: plain JS (expected for Phase 1).
- Phase 2 alias table at millions of rows: still **no WASM** for exact alias lookup. Use **hash-sharded JSON** (`aliases/<first 2 hex of sha1(alias_norm)>.json`, about 256 shards, so each lookup fetches one small file).
- Only if Phase 2 needs ad-hoc faceted queries over millions of rows (e.g. "all BioSamples from Brazil with an NRRL alias and an assembly"): DuckDB-WASM over Parquet with HTTP range requests. That also needs a host that supports range requests and CORS (both GitHub Pages and S3 do).

### 3c. Benchmark (rule 4; browser timings are the allowed laptop exception)
`bench/001_search_load/` on the HPCC builds the artifacts. The laptop only loads the built site in a headless browser and records timings.
- Inputs: the real Phase 1 build, plus synthetic 2x, 5x and 20x replicas (built on the HPCC) to find the knee.
- Variants: (a) build the index in a worker at load, (b) load a prebuilt serialized MiniSearch index, (c) records only with linear scan (baseline).
- Metrics: transfer bytes (gz/br), time to first exact-ID result, time to text-search-ready, p50/p95 query latency over a fixed query set (exact IDs, bare numbers, genus prefix, misspelled species, country), and JS heap.
- Profiles: desktop with no throttle, and 4x CPU plus "Fast 4G" network.
- Pass criteria: exact-ID result under 1 s on throttled, text-ready under 3 s throttled, query p95 under 50 ms.
- Results go in `bench/001_search_load/results.tsv` and a short note in `docs/benchmarks.md`. The harness script lives in the repo (`bench/harness/`), so it can be re-run in CI against a fixture-sized build to catch regressions.

## 4. Re-poll pipeline

### 4a. Flow (one script, `nrrl-pipeline poll`, run by scrontab weekly)
1. **Discover**: GET the landing page (conditional on the stored ETag/Last-Modified). Extract `.xlsx` hrefs under the "Downloads" heading, matched by link text ("Fungi Catalog", "Prokaryote Catalog", "Patent Catalog") rather than by filename (the filename has the "Porkaryote" typo and dated folders, and either may change). Fail if the result is not exactly one link per label.
2. **Change check**: for each URL, a HEAD request. A new URL, or a changed ETag, Last-Modified or Content-Length, triggers a download into `$SCRATCH`. Always confirm with sha256: identical bytes under a new URL are a "moved" event, not a release.
3. **Archive**: copy the new raw xlsx to `~/projects/NRRL/raw/<YYYY-MM-DD>/` with a `manifest.json` (url, headers, sha256). Not in git: raw files would bloat git, and their redistribution terms are unconfirmed.
4. **Validate**: run the contract (section 2c) plus `profile_xlsx.py`. On a hard failure: stop, write the profile diff to the log, and exit non-zero (Slurm mails the owner). **Nothing gets published.**
5. **Build**: normalize to Parquet; produce the site data files and the per-release manifest.
6. **Diff** against the last *published* release, keyed on `accession`: added, removed and changed rows, with field-level changes. Sanity thresholds: more than 5% of rows removed, or more than 20% changed, is a hard failure that needs a manual override flag. That catches a column remap that silently shifts every value.
7. **Changelog**: append to `CHANGELOG-data.md` (human-readable) and write `site/data/changes/<rel>.json` (machine-readable, also usable for a "what's new" view).
8. **Propose**: commit the built data to branch `data/<rel>`, push with a repo-scoped deploy key that lives only in `~/.ssh` on the HPCC, and open a PR with the changelog summary as the body (a `gh` token stored only on the HPCC, fine-grained and limited to this repo). The owner reviews and merges. Merging runs a GitHub Actions workflow that **only** copies `site/` to Pages: no downloads, no processing, which is consistent with rule 1.

### 4b. Why HPCC `scrontab`, not GitHub Actions, for the poll
- Rule 1 says data processing runs on the HPCC. A GitHub runner downloading and normalizing the catalogs would break that rule.
- The raw archive and any Phase 2 inputs (BioSample is 4.7 GB gzipped as of 2026-11-30) live on the HPCC anyway.
- Downside: scrontab jobs can be lost during maintenance or a scheduler reset. Mitigation: a watchdog. The pipeline writes `last_success.json` with a timestamp, and the deploy workflow on GitHub (or a monthly check the owner sees) warns when the published data is more than 21 days older than the last poll. [verify] that scrontab is enabled on the UCR HPCC. Fallback: a self-resubmitting `sbatch --begin=now+7days` job.

### 4c. Politeness and alerting
- Cadence: weekly (Monday 03:00 Pacific). The dated folders suggest a few releases per year, so weekly is plenty, and on a no-change week the traffic is one conditional GET plus three HEADs.
- User-Agent: `NRRL-catalog-indexer/<version> (+<repo URL>)`. Check `robots.txt` on each run, and respect a disallow by failing loudly. Send requests one at a time with at least 5 s between them, and use retries with exponential backoff (max 3).
- Alerting: Slurm `--mail-type=FAIL` for crashes. The pipeline also exits non-zero on a validation failure, so it mails too. A successful release produces a PR, which notifies through GitHub.

## 5. Repo layout, build, test, CI

```
<repo>/                       # name TBD by owner, e.g. stajichlab/nrrl-strains
  pixi.toml, pixi.lock        # python env, pinned; same on HPCC and CI
  src/nrrl/
    fetch.py                  # landing-page scrape, conditional GET, archive
    contracts.py              # YAML schema contracts, validation
    ingest/{fungi,prokaryote,patent}.py   # thin per-source mappers
    normalize/{accession,alias,names,geo,dates}.py
    build.py                  # Parquet + site JSON + manifest
    diff.py                   # release diff + changelog
    cli.py                    # `nrrl-pipeline poll|build|diff|validate`
  schema/*.yaml, schema/collection_codes_overrides.tsv
  tools/profile_xlsx.py, tools/extract_catalog_links.py
  jobs/                       # sbatch/scrontab scripts (no credentials)
  site/                       # static app: index.html, app.js (ES modules, no bundler),
                              #   worker.js, vendor/minisearch.<ver>.min.js, normalize_id.js
    data/                     # built artifacts (committed on data/* branches only)
  tests/
    fixtures/                 # synthetic xlsx generated by tests/make_fixtures.py
    vectors/nrrl_ids.tsv, vectors/aliases.tsv   # shared Python/JS golden vectors
    test_*.py, js/*.test.mjs
  bench/harness/              # browser timing harness (Playwright)
  docs/design_brief.md, design_plan.md, benchmarks.md, data_sources.md (licenses, citations)
```
- **No front-end framework or bundler.** Vanilla ES modules plus one vendored, version-pinned library. A one-person project should have nothing to upgrade except MiniSearch.
- **Fixtures are synthetic.** They are generated by code that mimics the real quirks Phase 0 finds (banner rows, number-typed IDs, multi-valued alias cells), so no real catalog rows enter git before redistribution is cleared.
- **CI (GitHub Actions)**: pytest, `node --test`, and a Playwright smoke test of the site against fixture data. All on synthetic data, so it does not violate rule 1.
- **Pre-commit**: ruff, plus a guard that refuses `*.xlsx` outside `tests/fixtures/`.

## 6. Hosting (owner decides; here is my recommendation)
1. **Now**: a private repo, no public site. The owner previews the site by serving `site/` locally (a static file server for viewing is not data processing), or through a private Pages site if the org plan allows Pages on private repos [verify for the stajichlab org].
2. **After the redistribution check**: GitHub Pages from the public repo. It has free HTTPS, no DNS work, and supports range requests. Limits: about 1 GB per site, 100 MB per file, and a soft 100 GB/month bandwidth. Phase 1 is far below all of these.
3. **Phase 2, if data exceeds about 500 MB** (BioSample-derived shards): Ceph S3 static hosting for `data/`, with the app still on Pages. That needs bucket CORS and a public-read policy on one prefix, and probably a custom domain with HTTPS. Those are owner decisions. Upload credentials (`~/.s3cfg`) stay on the HPCC and are used by the publish step only after the PR merge (a manual `make publish-s3`, not CI).

## 7. Redistribution and licensing (rule 7)
- **USDA NRRL catalogs**: the landing page states no license or redistribution terms. Works of US federal employees are generally not subject to copyright (17 USC 105), but that is an inference, not a statement from NRRL. **Recommend the owner email the NRRL Collection Manager** (contact block on the landing page) before public hosting. Ask for permission to mirror and index the catalogs, whether there is a preferred citation for the catalog itself, and whether there is a release notification list (which would make polling a backup). The page asks strain users to acknowledge "Microbial strains used in this work were provided by the USDA-ARS Culture Collection (NRRL)". Put that in the site footer and in the export header.
- **UNITE**: the repository footer states "UNITE is licensed under CC BY 4.0". Each release has its own DOI (current v10.2, 2026-11-20, DOIs `10.15156/BIO/3671841` to `3671856`) and a per-release citation. Redistributing derived links is fine with attribution. Record the release DOI on every UNITE-derived row.
- **NCBI** (BioSample, RefSeq, Taxonomy): NCBI places no restrictions on use or distribution of its data, but notes that some submitters may claim rights. Cite NCBI, and record release dates.
- Keep all of this in `docs/data_sources.md`, with a per-source citation shown on the site's About page.

## 8. Phase 2+ architecture (plan only)

### 8a. Entity model
```
Strain(strain_id NS…, status: active|merged→strain_id, created_rel)
Alias(alias_norm "COLL:ID", coll_code, coll_id, alias_raw, strain_id, source, evidence, first_seen, last_seen)
Collection(coll_code, name, country, biocollections_id, synonyms[])
Taxon(taxid, name, rank, lineage, synonyms[], source: ncbi|mycobank|lpsn|gtdb)
StrainTaxon(strain_id, taxid, name_as_given, source, is_current)
Sample(biosample_acc, strain_id?, attrs…)  -> BioProject/SRA/Assembly via PopSeq tables
Sequence(acc, locus: ITS|LSU|SSU|16S|23S, source: refseq_tl|unite|insd, sh_code?, taxid, strain_id?, type_material?)
Edge(alias_a, alias_b, source, evidence, confidence)  # "same strain" assertions
```
- **Clustering**: connected components over `Edge`, from asserted equivalences only: an NRRL catalog row listing ATCC/CBS numbers, a BioSample whose `culture_collection` or `strain` lists several collections, a RefSeq record's `/culture_collection` qualifiers. **Guardrail**: refuse to merge (and flag for review) any component whose members disagree at the genus level after synonym resolution, or that exceeds N aliases (say more than 15). One bad BioSample can otherwise chain hundreds of unrelated strains.
- **ID stability**: a new component takes the lowest existing `strain_id` among its members. Absorbed IDs become `merged` redirects. The registry is append-only, so permalinks never break.

### 8b. Where each ingest lives
| Source | Lives in | Why |
|---|---|---|
| NRRL catalogs | this repo | It is the core of this project |
| BioSample `culture_collection`/`strain` aliases | **PopSeq** (new `biosample_aliases` module); NRRL consumes its exported table | Rule 5: NCBI and SRA metadata has one source of truth. The same parse serves GmG and MATPredict. **Owner must confirm**, because PopSeq is fungus-focused and NRRL also needs prokaryotes. If PopSeq's scope must stay fungal, a shared `stajichlab/ncbi-meta` repo is the fallback. Do not put the query in this repo |
| BioProject/SRA/Assembly links, genome stats, PopSeq panels | PopSeq (already there) | Rule 5 |
| RefSeq Targeted Loci | this repo, `ingest/refseq_tl` (or PopSeq; flag) | It is a static reference set, not a sequencing-run query. Parse the GenBank flatfiles from `ftp.ncbi.nlm.nih.gov/refseq/TargetedLoci/{Fungi,Bacteria,Archaea}/` on the HPCC for `/strain`, `/culture_collection`, `/type_material` and taxid. These records are mostly type material and carry voucher IDs, so they link straight to NRRL accessions. Projects: Fungi ITS PRJNA177353, 28S PRJNA51803, 18S PRJNA39195; 16S BioProjects 33175 and 33317 |
| UNITE | this repo, `ingest/unite` | Use the general FASTA release (SH, rep/ref flag, INSD accession, taxonomy string). Linking to strains goes by INSD accession, but **UNITE headers carry no strain voucher**, so accession-to-voucher needs GenBank record metadata. That *is* an NCBI query, so request it from PopSeq rather than writing it here |
| MATPredict mating type | MATPredict exports; join by assembly or BioSample | Consumer join only |
| Taxonomy | NCBI taxdump on the HPCC, in this repo; MycoBank/LPSN later | Name reconciliation is local to this project |

### 8c. BioSample: bulk dump, not E-utilities
`biosample_set.xml.gz` is 4.7 GB (2026-11-30). One streaming `iterparse` pass on the HPCC (estimated 1 to 2 h, 1 core [verify]) extracts every sample with `culture_collection`, or a `strain` that matches a collection-code pattern. E-utilities (`NRRL[culture_collection]`-style searches) is fine for spot checks, but cannot build an alias graph across *all* collections without millions of calls. The Datasets CLI has no bulk BioSample export. Refresh monthly, from inside PopSeq's schedule.

### 8d. Existing work to check first
Before building the alias graph, evaluate **DSMZ StrainInfo** (straininfo.dsmz.de), which already reconciles culture-collection numbers across collections, and the WDCM/CCINFO catalogs, for coverage of NRRL, API access and license. If StrainInfo covers NRRL well under compatible terms, consuming it as one more `Edge` source could save most of the Phase 2b effort. [verify; I did not check their terms]

### 8e. Roadmap (part-time single maintainer; effort is focused days)
| Phase | Scope | Effort | Main risk |
|---|---|---|---|
| 0 | Profiler, link extractor, discovery job, contracts written from the output | 1 to 2 d | Messy workbook layout costs more than expected |
| 1a | Ingest, normalize, aliases table, validation, Parquet, tests | 4 to 5 d | Alias-cell parsing; ID edge cases |
| 1b | Static site: exact plus text search, permalinks, facets, export | 3 to 4 d | Mobile performance (benchmark gates it) |
| 1c | Re-poll pipeline, diff, changelog, PR automation, Pages deploy | 2 to 3 d | scrontab availability; token handling on the HPCC |
| 1d | Benchmarks plus docs | 1 d | none |
| 2a | Collection-code registry; RefSeq TL ingest; NCBI taxonomy join | 3 to 4 d | Collection-code synonymy |
| 2b | BioSample alias harvest (in PopSeq) plus the alias graph with guardrails | 5 to 8 d | Over-merging; PopSeq scope decision |
| 2c | UNITE SH links; strain pages with PopSeq/MATPredict joins | 3 to 5 d | Accession-to-voucher mapping depends on PopSeq |
| 2d | Sharded alias lookup or DuckDB-WASM, S3 hosting if needed | 2 to 4 d | Hosting and DNS decisions |

## 9. Changes I would make to the brief
1. **Bare-number search must return every prefix match.** "Tolerant" must not mean collapsing `1234`, `B-1234` and `Y-1234` into one strain.
2. **Add the `aliases` table to Phase 1** (structured alt accessions with provenance), rather than leaving alt accessions as free text. That one change makes Phase 2 additive.
3. **Use the accession as the Phase 1 key and permalink.** Introduce the opaque `strain_id` only in Phase 2, with a redirect registry. Do not mint entity IDs now.
4. **Use a PR as the publication gate.** The scheduled job should never publish directly.
5. **Remove GitHub Actions as a candidate for the poll.** It conflicts with rule 1. Actions is used only for tests on synthetic data and for deploy-only copying.
6. **Add Phase 0 (schema discovery) and an email to the NRRL curator** before Phase 1.
7. **Trim the strain-page facet list for Phase 2**: drop "literature (Paperpile-style refs)" and "availability/ordering" (link to the NRRL order form instead) until there is a data source for them. Everything else has a concrete source in 8b.
8. **Check StrainInfo before building the alias graph** (8d).

## 10. Open questions for the owner
1. **Rule 5 scope**: should BioSample alias harvesting (all taxa, prokaryotes included) live in PopSeq, or in a separate shared NCBI-metadata repo? And should UNITE accession-to-voucher lookups be requested from the same place?
2. **Public hosting**: OK to contact the NRRL Collection Manager about mirroring and indexing the catalogs? Until they answer, the site stays private.
3. **Repo**: name and org (`stajichlab/nrrl-strains`?), public or private, and whether the org plan allows Pages on private repos for previews.
4. **Credentials on the HPCC**: OK to keep a repo-scoped deploy key and a fine-grained `gh` token in your HPCC account so the pipeline can push data branches and open PRs?
5. **scrontab**: is it enabled for your account on the HPCC? If not, is the self-resubmitting sbatch fallback acceptable?
6. **Personal names**: should depositor and isolator names (if the catalogs have them) be searchable and displayed, or only kept in exports?
7. **Patent catalog**: is it in scope for public display, or only for internal cross-referencing?
8. **Phase 2 hosting**: if alias shards exceed Pages limits, do you want Ceph S3 static hosting with a custom domain (a DNS and HTTPS decision)?
