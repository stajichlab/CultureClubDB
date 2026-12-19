# Handoff: ATCC Mycology Catalog Scraper

## Context & Status
- **Git branch**: `atcc-scraper`
- **Status in manifest**: `pending` (scraper module and collection schema ready; waiting for full scrape run on the HPCC).
- **Validation**:
  - Full test suite passes: `uv run pytest` (174 tests, including 9 in `tests/test_atcc.py`).
  - Manifest validation passes: `uv run python tools/manifest.py check`.

---

## Files Created & Modified
- `src/cultureclubdb/scrape/atcc.py`: Scraper module for ATCC's Coveo for Sitecore REST search endpoint.
- `collections/atcc/collection.yaml`: Collection metadata, field roles, and link template.
- `tests/test_atcc.py`: Unit tests covering record parsing, HTML/placeholder cleanup, template skipping, natural sorting, multi-bucket deduplication and blank-merging, layout change detection, and CLI exit codes.
- `MANIFEST.yaml`: Registered `atcc` entry under sources.
- `docs/data_sources.md`: Documented ATCC under scraping sources.
- `docs/atcc_handoff.md`: This handoff document.

---

## Key Technical Details
- **Endpoint**: ATCC's Coveo REST search endpoint (`https://www.atcc.org/coveo/rest/search/v2`).
- **Pagination Strategy**: Coveo enforces a 5,000-result window ceiling (`firstResult < 5000`). ATCC's fungal catalog has 53,011 products. The crawler partitions queries across 57 Sitecore path prefix buckets under `*/products/*` (each bucket containing < 4,500 records).
- **Politeness & Caching**: Uses `PoliteFetcher` with disk caching and a default 1.5s delay between requests.
- **Fields Extracted**: `strain_id`, `name`, `strain_designation`, `type_strain`, `biosafety_level`, `product_format`, `product_type`, `depositor`, `isolation_source`, `country`, `derived_from`, `record_url`.

---

## Running the Full Crawl on the HPCC
Per repository conventions, the full crawl is executed on the HPCC via SLURM:

```bash
# On HPCC:
cd ~/projects/NRRL/repo
git checkout atcc-scraper
sbatch jobs/scrape_collection.sh atcc
```

- Output writes to `collections/atcc/atcc.csv`.
- Cache writes to `bench/scrape_cache/atcc` (purgeable).

---

## Steps After Crawl Completion
1. Copy `collections/atcc/atcc.csv` back to the laptop repository.
2. In `MANIFEST.yaml`, update `status: pending` to `status: in-use`.
3. Update the lockfile:
   ```bash
   uv run python tools/manifest.py update
   uv run python tools/manifest.py check
   ```
4. Verify the row count and sha256 diff in `MANIFEST.lock.json`.
5. Commit the changes and open a pull request.
