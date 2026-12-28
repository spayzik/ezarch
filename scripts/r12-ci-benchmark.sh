#!/usr/bin/env bash
# Synthetic measurements on one isolated CI runner. Hosted runners vary.
set -euo pipefail
out=${1:?Output directory}
baseline=${2:?Checked-out R11 directory}
mkdir -p "$out"
export EZ_DEMO=1 DB_HOST=127.0.0.1 DB_PORT=56561 EZ_PG_PORT=56561
export DB_PASSWORD
DB_PASSWORD=$(openssl rand -hex 24)
project=ezarch-r12-perf
compose=(docker compose -p "$project" -f compose.yaml)
api_base= api_new= api_load= worker=
finish() {
  for pid in "$api_base" "$api_new" "$api_load" "$worker"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  "${compose[@]}" stop db >/dev/null 2>&1 || true
}
wait_ready() {
  local port=$1 pid=$2 logfile=$3
  for attempt in {1..60}; do
    if curl -fsS --noproxy '*' --connect-timeout 2 --max-time 3 "http://127.0.0.1:$port/api/v1/ready" > /dev/null 2>&1; then
      return 0
    fi
    if ! kill -0 "$pid" 2>/dev/null; then break; fi
    sleep 1
  done
  printf '::error title=API readiness::Port %s never returned ready. See %s in measurements.\n' "$port" "$(basename "$logfile")"
  awk '/Error|ERROR|Exception|Traceback/ {print substr($0,1,160)}' "$logfile" | tail -8
  return 1
}
trap finish EXIT
"${compose[@]}" up -d --wait db
"${compose[@]}" exec -T db createdb -U postgres ezarch_bench
DB_NAME=ezarch_bench python -m alembic upgrade head
DB_NAME=ezarch_bench python -m scripts.benchmark > "$out/prepare.json"
"${compose[@]}" exec -T db psql -U postgres -d ezarch_bench -v ON_ERROR_STOP=1 <<'SQL'
insert into systems(id,data)
select 'EX'||i,jsonb_build_object('external_id','EX'||i,'name','Дополнительная ИС '||i,
'domain','Домен 1','purpose','Стенд','owner_group','demo') from generate_series(1,25)i;
SQL
(
  cd "$baseline"
  npm ci --no-audit --no-fund
  npm run build
) > "$out/build-base.log" 2>&1
npm run build > "$out/build-candidate.log" 2>&1
pushd "$baseline" >/dev/null
DB_NAME=ezarch_bench python -m uvicorn apps.api.main:app --no-access-log --port 56624 > "$out/base.log" 2>&1 &
api_base=$!
popd >/dev/null
DB_NAME=ezarch_bench python -m uvicorn apps.api.main:app --no-access-log --port 56625 > "$out/candidate.log" 2>&1 &
api_new=$!
wait_ready 56624 "$api_base" "$out/base.log"
wait_ready 56625 "$api_new" "$out/candidate.log"
node scripts/r11-benchmark.mjs "$out/paired.json" 56624 56625
node scripts/r11-visible-graph.mjs http://127.0.0.1:56625 "$out/visible.json"
kill "$api_base" "$api_new"
wait "$api_base" || true
wait "$api_new" || true
api_base= api_new=
export DB_NAME=ezarch EZ_DATASET=north
python -m alembic upgrade head
python -m apps.api.seed
python -m uvicorn apps.api.main:app --no-access-log --port 56626 > "$out/load-api.log" 2>&1 &
api_load=$!
python -m apps.api.worker > "$out/worker.log" 2>&1 &
worker=$!
wait_ready 56626 "$api_load" "$out/load-api.log"
load_exit=0
python scripts/r11-load.py --url http://127.0.0.1:56626 --out "$out/load.json" | tee "$out/load-summary.txt" || load_exit=$?
kill "$api_load" "$worker"
wait "$api_load" || true
wait "$worker" || true
api_load= worker=
"${compose[@]}" exec -T db createdb -U postgres ezarch_r12_inventory
export DB_NAME=ezarch_r12_inventory
python -m alembic upgrade head
python -m uvicorn apps.api.main:app --no-access-log --port 56627 > "$out/inventory-api.log" 2>&1 &
api_load=$!
python -m apps.api.worker > "$out/inventory-worker.log" 2>&1 &
worker=$!
wait_ready 56627 "$api_load" "$out/inventory-api.log"
folder=$(dirname "$out")/r12-synthetic-landscape
python scripts/r11-landscape.py "$folder" > "$out/landscape-fixture.json"
python scripts/r11-import-landscape.py "$folder/inputs" --url http://127.0.0.1:56627 --stop-after 8 > "$out/import-first.jsonl"
kill -TERM "$worker"
wait "$worker"
python -m apps.api.worker >> "$out/inventory-worker.log" 2>&1 &
worker=$!
python scripts/r11-import-landscape.py "$folder/inputs" --url http://127.0.0.1:56627 > "$out/import-resumed.jsonl"
python scripts/r11-import-landscape.py "$folder/inputs" --url http://127.0.0.1:56627 > "$out/import-repeated.jsonl"
"${compose[@]}" exec -T db createdb -U postgres ezarch_r122_withdraw
"${compose[@]}" exec -T db pg_dump -U postgres -Fc "$DB_NAME" | "${compose[@]}" exec -T db pg_restore -U postgres --single-transaction --exit-on-error -d ezarch_r122_withdraw
python scripts/r11-evaluate-landscape.py "$folder/inputs" "$folder/truth.json" --url http://127.0.0.1:56627 --out "$out/inventory.json"
python - "$out" <<'PY'
import json
import sys
from pathlib import Path
out = Path(sys.argv[1])
last = json.loads((out / 'import-repeated.jsonl').read_text().splitlines()[-1])
expected = {'systems':150, 'flows':1500, 'fields':15000}
assert last['catalog_totals'] == expected and last['published'] == 0
score = json.loads((out / 'inventory.json').read_text())
assert score['eligible']['precision'] >= .95 and score['eligible']['recall'] >= .90
assert not score['catalog_revision_changed']
(out / 'inventory-repeat.json').write_text(json.dumps(last))
PY
node tests/e2e/r121-conflicts.mjs http://127.0.0.1:56627 "$out/owner-decisions.json"
python scripts/r13-enrich.py "$folder/inputs" "$folder/truth.json" --url http://127.0.0.1:56627 --out "$out/enrichment.json"

PYTHONPATH=. DB_NAME=ezarch_r122_withdraw python scripts/r122-withdraw.py "$out/withdrawal.json"
exit "$load_exit"
