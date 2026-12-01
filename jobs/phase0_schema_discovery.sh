#!/bin/bash -l
#SBATCH -J ccdb-schema0
#SBATCH -c 2 --mem=8G -t 00:30:00
#SBATCH -o %x-%j.log
#SBATCH --mail-type=END,FAIL
# Phase 0: fetch the three public NRRL catalogs and profile them plus the internal 2014 CSV.
# Raw files go to $SCRATCH while working, then are archived under ~/projects/NRRL/raw/<date>/ (outside git).
# Internal CSV is read from ~/projects/NRRL/internal/ and never leaves the HPCC. Credentials: none.
set -euo pipefail
PROJ=~/projects/NRRL
REPO=${REPO:-$PROJ/repo}
OUT=$PROJ/bench/000_schema_discovery        # purgeable
mkdir -p "$OUT" "$PROJ/raw/$(date +%F)"
cd "$SCRATCH"
UA="CultureClubDB-indexer/0.1 (+https://github.com/stajichlab/CultureClubDB; research use)"
run() { uv run --project "$REPO" python -I "$@"; }

curl -fsSL -A "$UA" https://apps.ars.usda.gov/nrrl/ -o landing.html
curl -fsSL -A "$UA" https://apps.ars.usda.gov/robots.txt -o robots.txt || true
run "$REPO/tools/extract_catalog_links.py" landing.html > links.tsv
[ "$(wc -l < links.tsv)" -eq 3 ] || { echo "expected 3 catalog links"; cat links.tsv; exit 1; }

: > "$OUT/sha256.txt"
while IFS=$'\t' read -r label url; do
  f=$(basename "$url")
  curl -fsS -A "$UA" -D "${f}.headers" -o "$f" "$url"
  sleep 5                                    # politeness
  sha256sum "$f" >> "$OUT/sha256.txt"
  run "$REPO/tools/profile_tabular.py" "$f" --label "$label" --url "$url" --headers "${f}.headers" --out "$OUT"
done < links.tsv

INTERNAL=$PROJ/internal/isolatesDB_nrrl_8-12-14.csv
if [ -f "$INTERNAL" ]; then
  run "$REPO/tools/profile_tabular.py" "$INTERNAL" --label NRRL_2014_internal --out "$OUT/internal_do_not_publish"
fi
cp landing.html robots.txt links.tsv "$OUT/"
cp ./*.xlsx ./*.headers "$PROJ/raw/$(date +%F)/"
echo "profiles in $OUT"
