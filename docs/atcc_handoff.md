# ATCC Mycology Catalogue Scraper: handoff

## Status
- **Done.** Full crawl ran on the HPCC on 2026-12-17 (SLURM job 33218242, partition `stajichlab`). Result: 53,011 strains, matching the catalogue count.
- **Manifest:** `atcc` is `status: in-use`, `public: true`. Its terms line still says "to be reviewed by owner before public hosting". Update it once the owner confirms the wording.
- **Public site:** included in the public data release 2026-12-17b (PR #27, merged 2026-12-19).
- **Code:** merged to `main` in PR #26.

## Files
- `src/cultureclubdb/scrape/atcc.py`: scraper for ATCC's Coveo for Sitecore REST search endpoint.
- `collections/atcc/collection.yaml`, `collections/atcc/atcc.csv`: collection config and data (53,011 rows).
- `tests/test_atcc.py`: parsing, placeholder cleanup, template skipping, sorting, multi-bucket deduplication with blank-merge, layout-change error, CLI exit codes.
- `MANIFEST.yaml` and `MANIFEST.lock.json`: entry and row count / sha256.
- `docs/data_sources.md`: ATCC row in the source table.

## Key details
- **Endpoint:** `https://www.atcc.org/coveo/rest/search/v2`.
- **Pagination:** Coveo caps results at 5,000 per query (`firstResult < 5000`). The crawl splits the fungal catalogue (53,011 products) into 57 Sitecore path-prefix buckets, each under 4,500 records.
- **Politeness:** `PoliteFetcher` with disk caching and a 1.5 s delay between requests.
- **Fields:** `strain_id`, `name`, `strain_designation`, `type_strain`, `biosafety_level`, `product_format`, `product_type`, `depositor`, `isolation_source`, `country`, `derived_from`, `record_url`.

## Rerunning the crawl (on the HPCC)
```bash
sbatch -p stajichlab jobs/scrape_collection.sh atcc            # uses the cache
sbatch -p stajichlab jobs/scrape_collection.sh atcc --refresh  # ignores the cache
```
Output goes to `collections/atcc/atcc.csv`. The cache is `bench/scrape_cache/atcc` (purgeable).

After a rerun: copy the CSV back to the laptop, then run `uv run python tools/manifest.py update` and `uv run python tools/manifest.py check`.
