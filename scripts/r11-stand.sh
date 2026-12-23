#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  printf 'Usage: %s demo|enterprise up|stop|status\n' "$0" >&2
  exit 2
}

[[ $# == 2 ]] || usage
mode=$1
action=$2
case "$mode" in
  demo) compose=compose.yaml; profile=(--profile demo); export EZ_PORT="${EZ_PORT:-56611}" EZ_PG_PORT="${EZ_PG_PORT:-56521}" ;;
  enterprise) compose=compose.oidc.yaml; profile=(); export EZ_PORT="${EZ_PORT:-56612}" ;;
  *) usage ;;
esac
project="${R11_PROJECT:-ezarch-r11-$mode}"
[[ "$project" =~ ^ezarch-r11-[a-z0-9][a-z0-9_-]*$ ]] || usage
export EZ_IMAGE="$project:local"
state="$PWD/.cache/r11/$project"
umask 077
mkdir -p "$state"
exec {lock}>"$state/lock"
flock -x "$lock"
if [[ ! -e "$state/secrets.env" ]]; then
  [[ "$action" == up ]] || { printf 'Проект ещё не запущен.\n'; exit 1; }
  staged=$(mktemp "$state/secrets.XXXXXX")
  python3 -c 'import secrets; print("DB_PASSWORD=" + secrets.token_hex(32)); print("SESSION_SECRET=" + secrets.token_hex(32))' > "$staged"
  mv -T -- "$staged" "$state/secrets.env"
fi

unset DB_PASSWORD SESSION_SECRET EZ_FEEDS PROMETHEUS_URL GRAFANA_URL LLM_URL LLM_MODEL
export EZ_FEEDS='[]' PROMETHEUS_URL='' GRAFANA_URL='' LLM_URL='' LLM_MODEL=''
config=(--env-file "$state/secrets.env")
if [[ "$mode" == enterprise ]]; then
  : "${R11_ENTERPRISE_ENV:?Укажите путь к файлу OIDC и TLS}"
  [[ -f "$R11_ENTERPRISE_ENV" ]] || usage
  config=(--env-file "$R11_ENTERPRISE_ENV" "${config[@]}")
fi
dc=(docker compose -p "$project" -f "$compose" "${config[@]}" "${profile[@]}")
if [[ "$mode" == enterprise && "$action" == up ]]; then
  : "${R11_TLS_CA:?Укажите CA для Enterprise readiness}"
  : "${R11_TLS_HOST:?Укажите DNS-имя сертификата}"
  [[ -f "$R11_TLS_CA" ]] || usage
fi
case "$action" in
  up)
    docker compose version
    docker info --format 'Docker {{.ServerVersion}}'
    "${dc[@]}" config --quiet
    docker build --secret id=ca,src=/etc/ssl/certs/ca-certificates.crt -t "$EZ_IMAGE" .
    "${dc[@]}" up --no-build -d --wait --wait-timeout 120
    if [[ "$mode" == enterprise ]]; then
      # Validate the serving certificate and configured name with the operator's CA.
      curl --noproxy '*' --cacert "$R11_TLS_CA" --resolve "$R11_TLS_HOST:$EZ_PORT:127.0.0.1" \
        --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 1 \
        "https://$R11_TLS_HOST:$EZ_PORT/api/v1/ready"
      printf '\n'
    else
      curl --noproxy '*' --fail --silent --show-error "http://127.0.0.1:$EZ_PORT/api/v1/ready"
      printf '\n'
    fi
    "${dc[@]}" ps
    ;;
  stop) "${dc[@]}" stop ;;
  status) "${dc[@]}" ps -a ;;
  *) usage ;;
esac
