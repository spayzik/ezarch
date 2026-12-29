#!/usr/bin/env bash
# Fresh synthetic Local installation; no connection to provisioned databases.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dest=${1:?Specify a new evidence directory}
mkdir "$dest"
export R13_TEST_PORT=${R13_TEST_PORT:-56938}
export EZ_ORIGIN=http://127.0.0.1:$R13_TEST_PORT
export PYTHONPATH="$PWD:${PYTHONPATH:-}" DB_HOST=127.0.0.1 DB_NAME=ezarch_test_path EZ_LOCAL=1 EZ_DEMO=0
unset OIDC_ISSUER OIDC_CLIENT_SECRET SESSION_SECRET GRAFANA_URL PROMETHEUS_URL R13_TEST_PASSWORD
export EZ_FEEDS='[]'
if [[ ${R13_MODE:-CORE} == CORE ]]; then
    unset LLM_URL LLM_MODEL
elif [[ ${R13_MODE:-} != LIVE || -z ${LLM_URL:-} || -z ${LLM_MODEL:-} ]]; then
    echo 'LIVE requires a configured model' >&2
    exit 2
fi
python=${PYTHON:-python3}
test -s apps/web/dist/index.html
"$python" -c 'import socket,sys; s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("127.0.0.1",int(sys.argv[1])))' "$R13_TEST_PORT"
DB_PASSWORD=$(openssl rand -hex 32)
EZ_SETUP_TOKEN=$(openssl rand -hex 32)
export DB_PASSWORD EZ_SETUP_TOKEN
# Two PostgreSQL clusters with separate directories and ephemeral loopback ports.
# Data and credentials exist only under this run's private temporary directory.
run=$(mktemp -d)
mkdir -p "$run/apps/web"
cp -R apps/web/dist "$run/apps/web/"
ln -s "$PWD/fixtures" "$run/fixtures"
dbs=()
finish() {
    local failed=0
    for db in "${dbs[@]}"; do
        pg_ctl -D "$db" -m fast -w stop >/dev/null || failed=1
    done
    if ((failed==0)); then
        "$python" -c 'import shutil,sys;shutil.rmtree(sys.argv[1])' "$run"
    fi
}
trap finish EXIT
printf '%s' "$DB_PASSWORD" >"$run/password"
ports=()
for i in 0 1; do
    db="$run/db$i"
    port=$("$python" -c 'import socket; s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
    ports+=("$port")
    initdb -D "$db" --encoding=UTF8 --locale=C --auth=scram-sha-256 --username=postgres --pwfile="$run/password" >/dev/null
    pg_ctl -D "$db" -l "$run/log$i" -o "-h 127.0.0.1 -k $run -p $port" -w start >/dev/null
    dbs+=("$db")
    PGPASSWORD="$DB_PASSWORD" createdb -U postgres -h "$DB_HOST" -p "$port" "$DB_NAME"
done
export DB_PORT="${ports[0]}" R13_RESTORED_PORT="${ports[1]}" PYTHON="$python" R13_PRIVATE="$run"
"$python" -m alembic upgrade head
if [[ ${R13_AUTH_ONLY:-0} == 1 ]]; then
    "$python" -m uvicorn apps.api.main:app --no-access-log --port "$R13_TEST_PORT" &
    pid=$!
    trap 'kill -TERM "$pid" || true; wait "$pid" || true; finish' EXIT
    curl -fsS --noproxy '*' --retry 30 --retry-connrefused --retry-delay 1 "$EZ_ORIGIN/api/v1/ready" >/dev/null
    node scripts/r13-local.mjs "$EZ_ORIGIN" "$dest"
else
    node scripts/r13-core.mjs "$dest"
    node scripts/r14-proof.mjs "$dest" "${R13_MODE:-CORE}" "$(git rev-parse HEAD)"
fi
