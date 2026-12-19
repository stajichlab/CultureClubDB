# Data sources

The source of truth is `MANIFEST.yaml` (hand-edited: what each source is, where it comes from, how to refresh it, and what we know about
reuse) plus `MANIFEST.lock.json` (row count and sha256 of every committed collection CSV, written by a program).

```bash
python tools/manifest.py check       # fails (and CI fails) if a collection CSV, the lock and the manifest disagree
python tools/manifest.py update      # after refreshing a collection: recompute the lock, then review the diff
python tools/manifest.py list        # one line per source
python tools/manifest.py stale 180   # sources not retrieved for more than 180 days
```

## Refreshing a source
Every source has `command` and `refresh` in the manifest. In short:

| method | sources | how to refresh |
|---|---|---|
| download | NRRL Fungi, Prokaryote, Patent | `jobs/phase0_schema_discovery.sh` finds the current links by text and archives them under `raw/<date>/` on the HPCC |
| scrape | FGSC | `sbatch jobs/scrape_collection.sh fgsc` (polite, cached) |
| scrape (API) | ATCC | `sbatch jobs/scrape_collection.sh atcc` (polite, cached, 57 path buckets) |
| spreadsheet | Phaff (Saccharomyces) | download the file once, run its `scrape.<name>` command |
| scrape (API) | Phaff (all genera) | `phaff_fetch --cache raw/phaff --out collections/phaff/sources/online_catalogue.csv`, `phaff_xlsx` for the Saccharomyces spreadsheet, then `phaff_combine` writes `collections/phaff/phaff.csv` |
| scrape (API) | CBS | `cbs_fetch` per organism (Filamentous fungi, Yeast), then `cbs_process_downloads`; official route, 10 s delay |
| pdf | ARSEF | download the newest PDFs, run `scrape.arsef_pdf` (needs `pdfplumber`) |
| saved-page | CZEUM | save the page in a browser, run `scrape.czeum_mhtml` |
| external | NCBI Taxonomy, 2014 internal export | produced elsewhere (PopSeq, NRRL); not refreshed here |

After a refresh: `python tools/manifest.py update`, edit the `files:` dates in `MANIFEST.yaml`, rebuild (`jobs/build_merged.sh`), and open the
release pull request (`docs/deploy.md`).

## Sites that block automated access
Some sites sit behind a bot challenge (CZEUM). We do not work around these. The options are a
hand-saved page or download parsed by a tool in `src/cultureclubdb/scrape/`, or asking the curators for an export. (Note: Phaff's
Drupal search page sits behind Cloudflare, but its underlying Vue app queries a public REST endpoint at `web.bftv.ucdavis.edu` which
`phaff_fetch` queries directly in a single polite request). The manifest records which route each source uses.
