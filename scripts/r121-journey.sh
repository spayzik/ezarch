#!/usr/bin/env bash
# One isolated, initially empty organization. UI-only business mutations.
set -euo pipefail
export TEST_BASE="${TEST_BASE:-http://127.0.0.1:8766/}"
out=${1:?evidence directory}
mode=${2:?CORE or LIVE}
[[ $mode == CORE || $mode == LIVE ]] || exit 2
mkdir -p "$out"
export R12_SOURCE_GALLERY="$out/sources" R12_INCIDENT_GALLERY="$out/incident" R12_FINANCE_GALLERY="$out/finance" R12_EVIDENCE="$out/import"
record() {
  local scenario=$1
  shift
  if "$@" > "$out/$scenario.log" 2>&1; then
    printf '%s PASS\n' "$scenario" | tee -a "$out/status.txt"
  else
    printf '%s FAIL\n' "$scenario" | tee -a "$out/status.txt"
    head -18 "$out/$scenario.log" | cut -c1-160 | while read -r line; do echo "::error title=$scenario::$line"; done
    return 1
  fi
}
record inventory env R122_CORE_EVIDENCE="$out" R122_MANUAL=1 node tests/e2e/core.mjs
record processes node scripts/r122-processes.mjs "$TEST_BASE" "$out/processes"
process_ready=$(date +%s)
record sources node tests/e2e/r12-journey-sources.mjs
record duplicate-review node tests/e2e/r12-quality-import.mjs
record scenario node scripts/r122-scenario.mjs "$TEST_BASE" "$out"
record economy node tests/e2e/r12-finance.mjs
# The simulated failure is timestamped 75 seconds before observation.
# Ensure that the revision existed at incident time, without backdating it.
delay=$((process_ready + 78 - $(date +%s)))
if ((delay>0)); then sleep "$delay"; fi
record availability env R122_PROCESS=1 node tests/e2e/r12-incident-period.mjs
failed=0
record "$mode" node scripts/r121-core.mjs "$TEST_BASE" "$mode" "$out/$mode" || failed=1
record restrictions node tests/e2e/access.mjs || failed=1
exit "$failed"
