#!/usr/bin/env bash
# Synthetic loopback only. Requires an isolated R13 DB after migrations and seed.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
out=${1:?Use a new private evidence directory}
python=${PYTHON:-python}
: "${GRAFANA_HOME:?Grafana distribution directory}"
: "${PROMETHEUS_BIN:?Path to Prometheus}"
[[ ${DB_NAME:-} == ezarch_r13_monitor* && ${DB_HOST:-} == 127.0.0.1 && ${EZ_DEMO:-} == 1 ]]
mkdir "$out"
out=$(realpath "$out")
state=$(mktemp -d)
mkdir -p "$state"/{provisioning/{datasources,dashboards},dashboards,data,logs,plugins}
export PROMETHEUS_URL=http://127.0.0.1:19221 GRAFANA_URL=http://127.0.0.1:13221
# No service discovery. Both scrape destinations are synthetic ESB test fixtures.
cat >"$state/prom.yml" <<YAML
global:
  scrape_interval: 1s
  scrape_timeout: 800ms
scrape_configs:
  - job_name: ezarch-bus
    static_configs:
      - targets: ["127.0.0.1:19222"]
        labels: { instance: r13-esb, environment: PROD }
      - targets: ["127.0.0.1:19223"]
        labels: { instance: r13-esb, environment: TEST }
YAML
sed "s|http://prometheus:9090|$PROMETHEUS_URL|" infra/telemetry/source.yaml >"$state/provisioning/datasources/source.yaml"
sed "s|/etc/ezarch|$state/dashboards|" infra/telemetry/provider.yaml >"$state/provisioning/dashboards/provider.yaml"
sed 's/Стенд Prometheus проверяет собственный endpoint/Сбор метрик тестовой шины/' infra/telemetry/dashboard.json >"$state/dashboards/dashboard.json"
export GF_PATHS_DATA="$state/data" GF_PATHS_LOGS="$state/logs" GF_PATHS_PLUGINS="$state/plugins" GF_PATHS_PROVISIONING="$state/provisioning"
export GF_SERVER_HTTP_ADDR=127.0.0.1 GF_SERVER_HTTP_PORT=13221
export GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION=true GF_AUTH_ANONYMOUS_ENABLED=true GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer GF_AUTH_DISABLE_LOGIN_FORM=true
export GF_ANALYTICS_REPORTING_ENABLED=false GF_ANALYTICS_CHECK_FOR_UPDATES=false GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES=false GF_PLUGINS_PREINSTALL_DISABLED=true GF_PLUGINS_PUBLIC_KEY_RETRIEVAL_DISABLED=true
pids=()
stop() {
  for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
  wait || true
}
trap stop EXIT
printf 'Private runtime files: %s\n' "$state"
"$PROMETHEUS_BIN" --config.file="$state/prom.yml" --storage.tsdb.path="$state/prom" --storage.tsdb.retention.time=1h --web.listen-address=127.0.0.1:19221 > "$state/prom.log" 2>&1 &
pids+=("$!")
"$GRAFANA_HOME/bin/grafana" server --homepath "$GRAFANA_HOME" >"$state/grafana.log" 2>&1 &
pids+=("$!")
"$python" -m uvicorn apps.api.main:app --no-access-log --host 127.0.0.1 --port 56939 >"$state/api.log" 2>&1 &
pids+=("$!")
for host in "$PROMETHEUS_URL/-/ready" "$GRAFANA_URL/api/health" "http://127.0.0.1:56939/api/v1/ready"; do
  curl -fs --retry 60 --retry-delay 1 --max-time 5 --retry-all-errors --noproxy '*' "$host" >/dev/null
done
# This signal goes only to the Prometheus child started by this shell.
node scripts/r13-monitor.mjs "$out"
kill -TERM "${pids[0]}"
wait "${pids[0]}"
pids=("${pids[@]:1}")
node scripts/r13-monitor.mjs "$out" offline
