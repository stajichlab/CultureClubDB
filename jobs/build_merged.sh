#!/bin/bash -l
#SBATCH -J ccdb-build
#SBATCH -c 2 --mem=8G -t 00:20:00
#SBATCH -o %x-%j.log
#SBATCH --mail-type=END,FAIL
# Merge the archived catalogs (+ the 2014 internal CSV unless NONPUBLIC_EXCLUDE=1) into build/<tag>/.
# COLLECTIONS=1 also adds the other collections in collections/ (FGSC, ...) to the site bundle.
# XREF=<dir> (default $PROJ/xref/latest) holds fungi_genomes.jsonl, popseq_matches.tsv, popseq_runs.tsv when present.
# usage: RAW=~/projects/NRRL/raw/2026-12-01 sbatch jobs/build_merged.sh
set -euo pipefail
PROJ=~/projects/NRRL
REPO=${REPO:-$PROJ/repo}
RAW=${RAW:?set RAW to a raw/<date> directory}
NAMES_DMP=${NAMES_DMP:-/bigdata/stajichlab/shared/projects/Fungi/PopSeq/cache/taxdump/names.dmp}   # read only
TAG=${TAG:-$(basename "$RAW")}
INTERNAL=$PROJ/internal/isolatesDB_nrrl_8-12-14.csv
OUT=$PROJ/build/$TAG
EXTRA=()
if [ "${NONPUBLIC_EXCLUDE:-0}" = 1 ]; then EXTRA+=(--exclude-nonpublic); OUT=$OUT.public; elif [ -f "$INTERNAL" ]; then EXTRA+=(--internal "$INTERNAL"); fi
cd "$REPO"
uv run python -I -m cultureclubdb.build --fungi "$RAW"/Fungi_Catalog*.xlsx --prokaryote "$RAW"/Porkaryote_Catalog*.xlsx \
    --patent "$RAW"/patent_in_catalog*.xlsx "${EXTRA[@]}" --names-dmp "$NAMES_DMP" --out "$OUT"
# NCBI cross-reference inputs (optional): genome summary, PopSeq BioSample matches, PopSeq SRA runs.
XREF=${XREF:-$PROJ/xref/latest}
XARGS=()
for f in fungi_genomes.jsonl popseq_matches.tsv popseq_runs.tsv; do [ -f "$XREF/$f" ] && XARGS+=("$XREF/$f"); done
uv run python -I -m cultureclubdb.export_site "$OUT" "$OUT/site_data" $([ "${COLLECTIONS:-0}" = 1 ] && echo "$REPO/collections") "${XARGS[@]}"
ls -la "$OUT" "$OUT/site_data"
gzip -c "$OUT/site_data/site.json" | wc -c | awk '{printf "site.json gzip bytes: %d\n", $1}'
