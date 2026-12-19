# Other collections

One folder per collection: `collection.yaml` (see `src/cultureclubdb/collections.py` for the fields) plus its CSV.
Records are shown beside NRRL with a link back to the collection; they are keyed `CODE:ID` and never merge with NRRL records.
Plain CSV is used on purpose: these files are small (tens to a few hundred KB), diff cleanly in git, and the site bundle is
gzipped on the wire anyway. Compress only if a collection reaches hundreds of thousands of rows.

| collection | status |
|---|---|
| `fgsc` | scraper in `src/cultureclubdb/scrape/fgsc.py`; run `jobs/scrape_collection.sh fgsc` on the HPCC |
| `czeum` | blocked by Cloudflare; waiting for an export from the curators |
| `exf` | scraper in `src/cultureclubdb/scrape/exf.py`; 6949 extremophilic fungal strains from University of Ljubljana |
| `exb` | scraper in `src/cultureclubdb/scrape/exb.py`; 401 extremophilic bacterial strains from University of Ljubljana |
| `exa` | scraper in `src/cultureclubdb/scrape/exa.py`; 2 extremophilic archaeal strains from University of Ljubljana |
| `exo` | scraper in `src/cultureclubdb/scrape/exo.py`; 4 extremophilic algal strains from University of Ljubljana |

Build with them: `python -m cultureclubdb.export_site BUILD_DIR OUT_DIR collections/` (the build job does this when `COLLECTIONS=1`).
Redistribution: these are other organisations' catalogs. Check each site's terms before a public deploy; the owner decides.
