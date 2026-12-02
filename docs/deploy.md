# Deploying (GitHub Pages)

Pages is set to build from Actions. The workflow `.github/workflows/pages.yml` publishes `site/` plus `data/site.json` and
nothing else. Page code and data move separately:

- **Code** (`site/**`): change on a branch, merge to `main`, the workflow redeploys.
- **Data** (`data/site.json`): built on the HPCC, then proposed as a pull request on a `data/<release>` branch. The owner merges it; the merge deploys.

## Release a data update
1. On the HPCC, build **without** the 2014 internal records:
   `NONPUBLIC_EXCLUDE=1 RAW=~/projects/NRRL/raw/<date> sbatch jobs/build_merged.sh` (writes `build/<date>.public/site_data/site.json`).
2. From the laptop: `tools/publish_data.sh <date>`. It runs the guard on the HPCC, commits `data/site.json` on branch `data/<date>`, and opens the PR.
3. Review the PR and merge. The workflow runs the guard again and deploys. If the guard fails, nothing is published.

## What keeps internal data out
- `tools/check_public_bundle.py` refuses any bundle that was not built with `--exclude-nonpublic`, that lists a non-public source, or that has a record outside the public group. It runs in `publish_data.sh` and in the deploy workflow.
- `.gitignore` blocks `raw/`, `internal/`, `build/`, `site/data/`, `*.xlsx` and the 2014 CSV.
- To publish the internal records later is a deliberate code change to the guard plus the owner's go-ahead.

## Notes
- Every release adds about 1.4 MB (gzipped) of data to git history. At a 6-month cadence this is fine.
- The served URL is `http://lab.stajich.org/CultureClubDB/` while HTTPS enforcement is off (owner's decision).
- Test the built page locally first: copy `data/site.json` to `site/data/site.json` and serve `site/` (see README).
