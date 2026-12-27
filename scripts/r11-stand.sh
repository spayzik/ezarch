#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

usage() {
  printf 'Usage: %s demo|enterprise up|stop|status|doctor|backup <file>|restore <file> <restore_db>\n' "$0" >&2
  exit 2
}

[[ $# -ge 2 ]] || usage
mode=$1
action=$2
case "$action" in
  up|stop|status|doctor) [[ $# == 2 ]] || usage ;;
  backup) [[ $# == 3 && -n "$3" ]] || usage ;;
  restore) [[ $# == 4 && -f "$3" && "$4" =~ ^restore_[a-z0-9_]{1,48}$ ]] || usage ;;
  *) usage ;;
esac
release="${EZ_STAND_RELEASE:-r11}"
case "$release" in
  r11) demo_port=56611; enterprise_port=56612; pg_port=56521; readiness_tries=20 ;;
  r12) demo_port=56711; enterprise_port=56712; pg_port=56551; readiness_tries=60 ;;
  *) usage ;;
esac
case "$mode" in
  demo) compose=compose.yaml; profile=(--profile demo); export EZ_PORT="${EZ_PORT:-$demo_port}" EZ_PG_PORT="${EZ_PG_PORT:-$pg_port}" ;;
  enterprise) compose=compose.oidc.yaml; profile=(); export EZ_PORT="${EZ_PORT:-$enterprise_port}" ;;
  *) usage ;;
esac
project="${R11_PROJECT:-ezarch-$release-$mode}"
[[ "$project" =~ ^ezarch-${release}-[a-z0-9][a-z0-9_-]*$ ]] || usage
export EZ_IMAGE="$project:local"
files=(-f "$compose")
if [[ -n "${EZ_STAND_ARTIFACT_OVERRIDE:-}" || -n "${EZ_STAND_BASE_IMAGE:-}" ]]; then
  [[ "$release" == r12 && -f "${EZ_STAND_ARTIFACT_OVERRIDE:-}" && -n "${EZ_STAND_BASE_IMAGE:-}" ]] || usage
  files+=(-f "$EZ_STAND_ARTIFACT_OVERRIDE")
  EZ_IMAGE="$EZ_STAND_BASE_IMAGE"
fi
state="$PWD/.cache/$release/$project"
umask 077
mkdir -p "$state"
exec {lock}>"$state/lock"
flock -x "$lock"
if [[ ! -e "$state/secrets.env" ]]; then
  [[ "$action" == up || "$action" == doctor ]] || { printf 'Проект ещё не запущен.\n'; exit 1; }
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
dc=(docker compose -p "$project" "${files[@]}" "${config[@]}" "${profile[@]}")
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
    if [[ -z "${EZ_STAND_ARTIFACT_OVERRIDE:-}" ]]; then
      docker build --secret id=ca,src=/etc/ssl/certs/ca-certificates.crt -t "$EZ_IMAGE" .
    else
      docker image inspect --format 'Используется подготовленный образ {{.Id}}' "$EZ_IMAGE"
    fi
    "${dc[@]}" up --no-build -d --wait --wait-timeout 120
    if [[ "$mode" == enterprise ]]; then
      # Validate the serving certificate and configured name with the operator's CA.
      curl --noproxy '*' --cacert "$R11_TLS_CA" --resolve "$R11_TLS_HOST:$EZ_PORT:127.0.0.1" \
        --fail --silent --show-error --max-time 5 --retry "$readiness_tries" --retry-all-errors --retry-delay 1 \
        "https://$R11_TLS_HOST:$EZ_PORT/api/v1/ready"
      printf '\n'
    else
      curl --noproxy '*' --fail --silent --show-error --max-time 5 --retry "$readiness_tries" --retry-all-errors --retry-delay 1 "http://127.0.0.1:$EZ_PORT/api/v1/ready"
      printf '\n'
    fi
    "${dc[@]}" ps
    ;;
  stop) "${dc[@]}" stop ;;
  status) "${dc[@]}" ps -a ;;
  doctor)
    docker compose version
    docker info --format 'Docker {{.ServerVersion}} · CPUs {{.NCPU}}'
    "${dc[@]}" config --quiet
    df -h "$PWD"
    "${dc[@]}" ps -a
    ;;
  backup)
    path=$3
    [[ ! -e "$path" && ! -L "$path" ]] || { printf 'Файл уже существует.\n' >&2; exit 1; }
    snapshot=$(mktemp -- "${path}.XXXXXX")
    trap 'unlink "$snapshot"' EXIT
    "${dc[@]}" exec -T db pg_dump -U postgres -Fc ezarch > "$snapshot"
    ln -T -- "$snapshot" "$path"
    printf 'Снимок сохранён · %s\n' "$path"
    ;;
  restore)
    "${dc[@]}" exec -T db createdb -U postgres "$4"
    "${dc[@]}" exec -T db pg_restore -U postgres --single-transaction --exit-on-error -d "$4" < "$3"
    printf 'Восстановлена отдельная база · %s\n' "$4"
    ;;
  *) usage ;;
esac
