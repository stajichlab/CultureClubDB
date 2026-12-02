#!/bin/bash
# Open a pull request that adds a public-only data bundle (data/site.json) built on the HPCC.
# The owner merges it; merging triggers the Pages deploy. usage: tools/publish_data.sh 2026-12-01 [build-tag]
set -euo pipefail
TAG=${1:?release tag, e.g. 2026-12-01}
HOST=${HPCC:-hpcc2}
BUILD=${2:-$TAG}                                              # build directory tag, if different from the release tag
SRC=projects/NRRL/build/$BUILD.public/site_data/site.json     # NONPUBLIC_EXCLUDE=1 build output, relative to $HOME
cd "$(dirname "$0")/.."
# guard on the HPCC first (a full-size JSON load stays off the laptop)
ssh "$HOST" "bash -lc 'cd ~/projects/NRRL/repo && python3 tools/check_public_bundle.py ~/$SRC'"
git switch -c "data/$TAG"
scp "$HOST:$SRC" data/site.json
git add data/site.json
git commit -m "Data release $TAG (public catalogs only)

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
git push -u origin "data/$TAG"
gh pr create --base main --title "Data release $TAG" --body "Public-only bundle built on the HPCC (NRRL public catalogs plus any collections/ data). Merging deploys the site. The 2014 internal records are excluded and the workflow guard refuses a bundle that contains them.

🤖 Generated with [Claude Code](https://claude.com/claude-code)"
