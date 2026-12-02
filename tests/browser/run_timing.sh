#!/bin/bash
# Timing runs: REPS fresh browsers per profile, against a real site.json (gzip served). Prints one JSON line per run.
#   DATA=site/data/site.json REPS=3 BROWSER_RUNNER=... tests/browser/run_timing.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
RUNNER=${BROWSER_RUNNER:-$HOME/.claude/skills/browser-automation/browser.mjs}
DATA=${DATA:-site/data/site.json}; PORT=${PORT:-8767}; REPS=${REPS:-3}
node tests/browser/serve.mjs --data "$DATA" --port "$PORT" > /dev/null &
SRV=$!; trap 'kill $SRV 2>/dev/null' EXIT; sleep 1
for profile in desktop throttled; do
  for i in $(seq "$REPS"); do
    PROFILE=$profile node "$RUNNER" "http://127.0.0.1:$PORT/index.html" --script tests/browser/timing.mjs 2>&1 \
      | sed -n '/^script/,/^console/p' | sed '1s/^script *//;$d' | tr -d '\n' | sed 's/  */ /g'; echo
  done
done
