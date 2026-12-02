#!/bin/bash -l
#SBATCH -J ccdb-scrape
#SBATCH -c 1 --mem=2G -t 02:00:00
#SBATCH -o %x-%j.log
# Scrape one collection's public catalog politely (1.5 s between requests, cached) into the repo checkout's collections/<id>/.
# usage: sbatch jobs/scrape_collection.sh fgsc        (then copy collections/fgsc/fgsc.csv back and commit it from the laptop)
set -euo pipefail
ID=${1:?collection id, e.g. fgsc}
PROJ=~/projects/NRRL
REPO=${REPO:-$PROJ/repo}
CACHE=$PROJ/bench/scrape_cache/$ID          # purgeable
cd "$REPO"
uv run python -I -m cultureclubdb.scrape $ID --cache "$CACHE" --out collections/$ID/$ID.csv "${@:2}"
wc -l collections/$ID/$ID.csv
