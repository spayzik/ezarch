#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
    printf '%s\n' 'Usage: launch.sh <frozen-full-Git-SHA>' >&2
    exit 2
fi
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
frozen_sha="$1"
checkout="$root/checkout-$frozen_sha"
python_runtime=/workspace/ezarch/.venv/bin/python
git clone --shared --no-checkout /workspace/ezarch-r11 "$checkout"
git -C "$checkout" checkout --detach "$frozen_sha"

set -a
source "$root/eval.env"
set +a
export DB_HOST=127.0.0.1 DB_PORT=55671 DB_NAME=ezarch_eval EZ_DEMO=1 EZ_FEEDS='[]'
export LLM_URL=http://127.0.0.1:18087/v1 LLM_MODEL=ezarch-demo LLM_FORMAT=json LLM_TIMEOUT_SECONDS=45
unset PROMETHEUS_URL GRAFANA_URL
cd "$checkout"
export PYTHONPATH="$checkout/tests:$checkout"
"$python_runtime" -m alembic upgrade head
"$python_runtime" "$root/run.py" --expected-sha "$frozen_sha" --out "$root/result-$frozen_sha"
