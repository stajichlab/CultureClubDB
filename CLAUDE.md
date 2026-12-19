# CLAUDE.md: CultureClubDB (NRRL and other culture collections)

Project conventions for working in this repo. The user's global rules (`~/.claude/CLAUDE.md`) also apply: heavy compute goes to the HPCC, one-off work goes in a named folder, temp files go to `$SCRATCH`, and metadata for public sequencing data lives in PopSeq.

## What the repo holds
- `collections/<id>/`: one directory per culture collection, with `collection.yaml` (id, label, links, column roles, `extra` labels, a `source` line) and the collection CSV. Current: `arsef`, `czeum`, `fgsc`, `ginco`, `phaff` (all genera: Saccharomyces spreadsheet + online catalogue, merged by `phaff_combine`), `cbs` (filamentous fungi), `cbs_yeast`, `dbvpg`, `dsmz`, `ginco`, `ncyc`, `atcc`, `exa`, `exb`, `exo`.
- `MANIFEST.yaml`: hand-edited record of every source (method, owner, landing page, files and retrieval dates, refresh steps, terms, contact, notes). `MANIFEST.lock.json`: row count and sha256 of each collection CSV, written by a program.
- `src/cultureclubdb/scrape/`: one module per source. `python -m cultureclubdb.scrape <module> ...` dispatches to them.
- `tests/`: pytest. Fixtures are small and in `tests/fixtures/`; tests never depend on files on the laptop Desktop or the HPCC.
- `tools/manifest.py`: `check`, `update`, `list`, `stale`.

## How a source is added
1. **Pick the method the site allows.** Download (one file), `scrape` (polite, robots.txt honoured, cached), `spreadsheet`, `pdf`, or `saved-page` (a person saves the page or results as MHTML and we parse the file).
2. **Do not work around access controls.** If a site answers with a bot challenge or HTTP 403 (CZEUM, the Phaff ordering search, CBS's app), we do not retry with a spoofed user agent, a different client, or a headless browser to get past it. Use a saved page or ask the curators for an export. `docs/data_sources.md` records this.
3. **Write the parser** in `src/cultureclubdb/scrape/<name>.py`. The module docstring says what the source is, the URL, why it is or is not fetched, and the exact command to rerun it. Follow `phaff_mhtml.py` and `czeum_mhtml.py` for saved pages, and `fgsc.py` / `ginco.py` for fetched pages.
4. **Parser conventions.**
   - Output columns are fixed by a `COLUMNS` list; the first is the stable ID (`strain_id`) and there is a `name` column (genus + species).
   - Placeholder text ("no data", "unknown", "n/a", "-") becomes an empty string.
   - Whitespace is collapsed. A strain listed twice (across pages or cards) is kept once, filling blanks from the other copy.
   - Template leftovers (`{{ ... }}`) are skipped.
   - If the expected table or card layout is missing, raise `ValueError` naming the layout change. If the parse finds no rows, return exit code 2 with a message saying what to check.
   - CSV is written with `lineterminator="\n"`, UTF-8, sorted by ID (numeric parts sorted numerically, e.g. `YY-NNNN`).
5. **Config and manifest.** Add `collections/<id>/collection.yaml` and the CSV, add a `MANIFEST.yaml` entry (every required field: id, label, status, public, method, landing, data_file, files, command, cadence, refresh, terms, contact, notes), then run `uv run python tools/manifest.py update` and `uv run python tools/manifest.py check`.
6. **Tests.** A small inline or fixture HTML/MHTML test that covers: the happy path, placeholder cleanup, duplicates across files, a skipped template row, the layout-change error, and the CLI exit codes. Performance claims need a benchmark too (not needed for these parsers).

## Style
- Python 3, standard library first (`csv`, `email`, `html.parser`, `argparse`). Add dependencies only when needed, through `pyproject.toml` / `uv`.
- Run with `uv run`. Tests: `uv run pytest`. Manifest: `uv run python tools/manifest.py check` (CI runs this too).
- Module docstring first line is a one-line summary; `argparse` description uses it.
- Errors go to stderr. Scripts return 0 on success, 2 for "no data / bad input", and raise for layout changes.
- Keep names plain: `strain_id`, `name`, `genus`, `species`, `*_number`. Keep the collection's own identifiers as given (e.g. `04-830`, `DAOMC:300090`).
- Do not write scratch files into the repo. One-offs go in a named folder (e.g. `bench/<name>/`, `scratch_notes/`) or the session scratchpad. Remove scratch you created.

## Git and PRs
- Work on `main` only through a branch; do not commit or push unless asked.
- Commit message: a short imperative subject naming the collection or script, then a body with what changed and why. End with the `Co-Authored-By` line from the session instructions.
- PR descriptions end with the Claude Code attribution line from the session instructions.
- Merging, DNS/HTTPS settings and deletions in shared folders are the owner's decisions.

## Data handling
- Credentials: `~/.s3cfg` is never copied into the repo, job scripts or CI.
- Records from partner collections: keep the source's own identifiers and terms; record the terms and contact in the manifest; do not publish a source the owner has not cleared (`public: true` in the manifest is a decision, not a default).
- Metadata for public sequencing datasets belongs to PopSeq. If a field is wrong, open an issue there rather than writing a new query here.
