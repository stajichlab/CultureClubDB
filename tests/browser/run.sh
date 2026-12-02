#!/bin/bash
# Run the fixture browser test. Needs node and the browser-automation runner.
#   BROWSER_RUNNER=/path/to/browser.mjs tests/browser/run.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
RUNNER=${BROWSER_RUNNER:-$HOME/.claude/skills/browser-automation/browser.mjs}
PORT=${PORT:-8766}
node tests/browser/serve.mjs --data tests/fixtures/site_fixture.json --port "$PORT" > /dev/null &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
sleep 1
out=$(node "$RUNNER" "http://127.0.0.1:$PORT/index.html" --script tests/browser/fixture_test.mjs 2>&1) || true
echo "$out" | sed -n '/^script/,$p'
echo "$out" | grep -q '"failed": 0' && ! echo "$out" | grep -q 'console errors/warnings ([1-9]' && echo "PASS" || { echo "FAIL"; exit 1; }
