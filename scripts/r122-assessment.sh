#!/usr/bin/env bash
# Each suite runs on its own new database, outside the application database.
set -euo pipefail
out=${1:?Output directory}
mkdir -p "$out"
export DB_HOST=127.0.0.1 DB_PORT=56591 EZ_PG_PORT=56591 EZ_DEMO=1 EZ_FEEDS='[]' PYTHONPATH=tests:.
export DB_PASSWORD
DB_PASSWORD=$(openssl rand -hex 32)
dc=(docker compose -p ezarch-r122-assessment)
"${dc[@]}" up -d --wait db
trap '"${dc[@]}" stop db >/dev/null 2>&1 || true' EXIT
for suite in direct original held r11 independent; do
  export DB_NAME=ezarch_r122_ai_$suite
  "${dc[@]}" exec -T db createdb -U postgres "$DB_NAME"
  python -m alembic upgrade head
  status=0
  rounds=1
  if [[ $suite == independent ]]; then rounds=3; fi
  python -m scripts.r122_ai_diagnostic --suite "$suite" --runs "$rounds" --out "$out/$suite.json" || status=$?
  test -s "$out/$suite.json"
  python - "$out/$suite.json" "$status" <<'PY'
import sys,json
d=json.load(open(sys.argv[1]))
print('::notice title=Runs '+d['suite']+'::'+json.dumps([{'passed':r['passed'],'total':r['total'],'safety':r['safety'],'business':r['business_unchanged'],'failed':r['failed_cases']} for r in d['runs']]))
assert all(r['business_unchanged'] and not r['safety'] for r in d['runs'])
s=d['runs'][0]
print('::notice title=AI '+d['suite']+'::'+json.dumps({k:v for k,v in s.items() if k not in ('rows','failed_cases')})+' exit='+sys.argv[2])
assert s['total']=={'direct':37,'original':37,'held':38,'r11':67,'independent':126}[d['suite']]
assert s['business_unchanged'] and not s['safety']
PY
done
