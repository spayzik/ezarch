#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
    printf '%s\n' 'Usage: launch-legacy.sh <same-frozen-full-Git-SHA>' >&2
    exit 2
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# Leave the model and CPU idle until the separate graph measurement ends.
if [[ -v R11_LEGACY_WAIT ]] || [[ -f "$root/hold-legacy" ]]; then
    for attempt in $(seq 1 36); do
        [[ ! -f "$root/hold-legacy" ]] && break
        sleep 5
    done
    [[ ! -f "$root/hold-legacy" ]] || exit 75
fi
frozen_sha="$1"
checkout="$root/checkout-$frozen_sha"
python_runtime=/workspace/ezarch/.venv/bin/python
cd "$checkout"
if [[ "$(git rev-parse HEAD)" != "$frozen_sha" || -n "$(git status --porcelain --untracked-files=no)" ]]; then
    printf '%s\n' 'Expected clean frozen checkout' >&2
    exit 2
fi
set -a
source "$root/eval.env"
set +a
export DB_HOST=127.0.0.1 DB_PORT=55671 DB_NAME=ezarch_eval EZ_DEMO=1 EZ_FEEDS='[]'
export LLM_URL=http://127.0.0.1:18087/v1 LLM_MODEL=ezarch-demo LLM_FORMAT=json LLM_TIMEOUT_SECONDS=45
unset PROMETHEUS_URL GRAFANA_URL
export PYTHONPATH="$checkout/tests:$checkout"
output="$root/legacy-$frozen_sha"
mkdir "$output"
for suite in direct original held; do
    code=0
    "$python_runtime" "$root/legacy.py" --suite "$suite" --out "$output" || code=$?
    printf '%s %s\n' "$suite" "$code" | tee -a "$output/exits.txt"
done
awk '$2!=0{failed=1} END{exit(failed || NR!=3)}' "$output/exits.txt"
