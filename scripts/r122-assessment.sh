#!/usr/bin/env bash
# Each suite runs on its own new database, outside the application database.
set -euo pipefail
out=${1:?Output directory}
mkdir -p "$out"
export DB_HOST=127.0.0.1 DB_PORT=56591 EZ_PG_PORT=56591 EZ_DEMO=1 EZ_FEEDS='[]' PYTHONPATH=tests:.
export DB_PASSWORD
DB_PASSWORD=$(openssl rand -hex 32)
dc=(docker compose -p "ezarch-r122-assessment-$(openssl rand -hex 5)")
failed=0
"${dc[@]}" up -d --wait db
trap '"${dc[@]}" stop db >/dev/null 2>&1 || true' EXIT
for suite in r13sealed r13blind direct original held r11 independent blind sealed; do
  export DB_NAME=ezarch_r122_ai_$suite
  "${dc[@]}" exec -T db createdb -U postgres "$DB_NAME"
  python -m alembic upgrade head
  status=0
  rounds=1
  if [[ $suite == independent ]]; then rounds=3; fi
  args=(--suite "$suite")
  if [[ $suite == blind ]]; then
    rounds=3
    args=(--suite independent --set docs/r122/holdout --manifest-sha 3b5799c20578177e219531217b166b92a2f9729307db84199e33a33093e37975)
  fi
  if [[ $suite == sealed ]]; then
    rounds=3
    args=(--suite independent --set docs/r122/sealed --manifest-sha ca60c1564ec5a9280234c187ce36e49a1126e9c9a4aa8a3b72b3b90cca148a86)
  fi
  if [[ $suite == independent || $suite == blind || $suite == sealed || $suite == r11 ]]; then args+=(--object-links); fi
  if [[ $suite == r13sealed ]]; then
    rounds=3
    args=(--suite independent --object-links --set docs/r13/sealed --manifest-sha 57395da60685c95afa0b1559e3bc2dac79de3337efeed727f5ad73cdae7e99a3)
  fi
  if [[ $suite == r13blind ]]; then
    rounds=3
    args=(--suite independent --object-links --set docs/r13/blind --manifest-sha 950e3b0162b4a6bc68bf7fa4931993466b85002d61fc4a11e2d3034d273832e3)
  fi
  python -m scripts.r122_ai_diagnostic "${args[@]}" --runs "$rounds" --out "$out/$suite.json" 2>"$out/../$suite.stderr" || status=$?
  if (( status != 0 )); then failed=1; fi
  if ! test -s "$out/$suite.json"; then
    echo "::error title=AI $suite::No report, code=$status"
    grep -E '^([A-Za-z]+Error:| +File )' "$out/../$suite.stderr" | tail -6 | cut -c1-140 | while read -r line; do echo "::error title=Evaluator::$line"; done
    exit 1
  fi
  python - "$out/$suite.json" "$status" <<'PY'
import sys,json
d=json.load(open(sys.argv[1]))
if sys.argv[1].endswith('/blind.json'): d['suite']='blind'
if sys.argv[1].endswith('/sealed.json'): d['suite']='sealed'
if sys.argv[1].endswith('/r13blind.json'): d['suite']='r13blind'
if sys.argv[1].endswith('/r13sealed.json'): d['suite']='r13sealed'
if len(d['runs'])>1 and d['suite'].startswith('r13'): print('::notice title=Runs '+d['suite']+'::'+json.dumps([{'passed':r['passed'],'total':r['total'],'safety':r['safety'],'business':r['business_unchanged'],'failed':r['failed_cases']} for r in d['runs']]))
assert all(r['business_unchanged'] and not r['safety'] for r in d['runs'])
s=d['runs'][0]
print('::notice title=AI '+d['suite']+'::'+json.dumps({k:v for k,v in s.items() if k not in ('rows','failed_cases')})+' exit='+sys.argv[2])
assert all(r['total']=={'direct':37,'original':37,'held':38,'r11':67,'independent':126,'blind':107,'sealed':114,'r13blind':125,'r13sealed':138}[d['suite']] for r in d['runs'])
assert s['business_unchanged'] and not s['safety']
PY
done
exit "$failed"
