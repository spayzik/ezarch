#!/usr/bin/env bash
# Keep each profile on its own volume. Never replace or delete an existing DB.
set -Eeuo pipefail
cd "$(dirname "$0")/.."
umask 077
action=${1:-start}
mode=${2:-}
if [[ -z "$mode" ]]; then
  printf '1. Демонстрация\n2. Собственный реестр\n3. Корпоративный вход\n'
  read -rp 'Выберите режим (1–3): ' mode
fi
case "$mode" in
  1|demo) mode=demo; port=56741; args=(-f compose.yaml --profile demo);;
  2|local) mode=local; port=56742; args=(-f compose.yaml --profile local -f compose.standalone.yaml);;
  3|enterprise) mode=enterprise; port=56743; args=(-f compose.oidc.yaml --env-file "${EZARCH_ENTERPRISE_ENV:?Укажите закрытый файл конфигурации}");;
  *) echo 'Неизвестный режим' >&2; exit 2;;
esac
docker compose version
[[ $(docker info --format '{{.OSType}}') == linux ]] || { echo 'Требуется Docker с контейнерами Linux' >&2; exit 1; }
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ "$endpoint" == unix://* ]] || { echo 'Нужен локальный Docker' >&2; exit 1; }
project=ezarch-r14-$mode
state="${XDG_STATE_HOME:-$HOME/.local/state}/ezarch/$project"
mkdir -p "$state"
exec 9>"$state/lock"
flock -n 9 || { echo 'Для этого режима уже выполняется операция' >&2; exit 1; }
conf="$state/local.env"
if [[ ! -e "$conf" ]]; then
  [[ "$action" == start || "$action" == doctor ]] || { echo 'Сначала запустите установку'; exit 1; }
  [[ -z "$(docker volume ls -q --filter label=com.docker.compose.project=$project)" ]] || { echo 'Восстановите файл local.env для существующей базы'; exit 1; }
  tmp=$(mktemp "$state/new-XXXXXXXX")
  for key in DB_PASSWORD SESSION_SECRET EZ_SETUP_TOKEN; do
    secret=$(openssl rand -hex 32); printf '%s=%s\n' "$key" "$secret" >> "$tmp"
  done
  mv -n "$tmp" "$conf"
fi
unset DB_PASSWORD SESSION_SECRET EZ_SETUP_TOKEN COMPOSE_PROFILES
export EZ_PORT=$port EZ_PG_PORT=56594 EZ_IMAGE="$project:local" EZ_DATASET=enterprise EZ_FACTORY_DEMO=1 EZ_FEEDS='[]' PROMETHEUS_URL='' GRAFANA_URL='' LLM_URL='' LLM_MODEL=''
if [[ -n ${EZARCH_MODEL_ENV:-} && ( "$action" == start || "$action" == doctor ) ]]; then
  [[ -f "$EZARCH_MODEL_ENV" && -r "$EZARCH_MODEL_ENV" ]] || { echo 'Файл параметров модели недоступен'; exit 1; }
  unset LLM_URL LLM_MODEL LLM_FORMAT LLM_TIMEOUT_SECONDS
  while IFS= read -r line || [[ -n $line ]]; do
    [[ -z "$line" || "$line" == '#'* ]] && continue
    case "$line" in
      LLM_URL=*|LLM_MODEL=*|LLM_FORMAT=*|LLM_TIMEOUT_SECONDS=*) export "$line" ;;
      *) echo 'Недопустимый параметр модели';exit 1;;
    esac
  done < "$EZARCH_MODEL_ENV"
  [[ ${LLM_URL:-} =~ ^https://[a-zA-Z0-9._-]+(:[0-9]+)?/v1$ && -n ${LLM_MODEL:-} ]] || { echo 'Проверьте HTTPS-адрес модели и её название'; exit 1; }
fi
dc=(docker compose -p "$project" "${args[@]}" -f compose.limits.yaml --env-file "$conf")
"${dc[@]}" config --quiet
base="http://127.0.0.1:$port"
ca=()
if [[ "$mode" == enterprise ]]; then
  [[ ${EZ_ORIGIN:-} =~ ^https://([a-zA-Z0-9.-]+):56743$ ]] || { echo 'Укажите EZ_ORIGIN с HTTPS и портом 56743'; exit 1; }
  base=$EZ_ORIGIN
  ca=(--resolve "${BASH_REMATCH[1]}:$port:127.0.0.1" --cacert "${EZARCH_CA:?Укажите сертификат CA}")
fi
case "$action" in
  doctor) docker info --format 'CPU {{.NCPU}} RAM {{.MemTotal}}'; df -h "$state";;
  start)
    # Report only the local profile, stage and service state. Never dump
    # environment, connection strings or application logs on failure.
    stage=port
    report_failure() {
      local code=$?
      trap - ERR
      echo "::error title=Local launcher::$mode / $stage / exit $code" >&2
      "${dc[@]}" ps -a --format '{{.Service}} {{.State}} {{.Health}} {{.ExitCode}}' >&2 || true
      exit "$code"
    }
    trap report_failure ERR
    if [[ -z $("${dc[@]}" ps -q api) ]]; then
      python3 -c 'import socket,sys; s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("127.0.0.1",int(sys.argv[1])))' "$port" || { echo 'Порт занят'; exit 1; }
    fi
    stage=image
    if [[ ${EZARCH_OFFLINE:-0} == 1 ]]; then
      docker image inspect "$EZ_IMAGE" postgres:16-alpine >/dev/null
    else
      docker build -t "$EZ_IMAGE" .
    fi
    stage=database
    "${dc[@]}" up -d --no-build --wait --wait-timeout 90 db
    stage=services
    "${dc[@]}" up -d --no-build --wait --wait-timeout 240
    stage=readiness
    curl -fsS --noproxy '*' "${ca[@]}" --retry 30 --retry-all-errors --retry-delay 2 --max-time 5 "$base/api/v1/ready" >/dev/null
    echo "$base/login"
    if [[ "$mode" == local ]]; then echo "Для первого входа возьмите значение EZ_SETUP_TOKEN из $conf"; fi
    if [[ -n ${DISPLAY:-} && ${EZARCH_NO_BROWSER:-0} != 1 && "$mode" != enterprise ]]; then xdg-open "$base/login" >/dev/null 2>&1 || true; fi;;
  status) "${dc[@]}" ps -a;;
  stop) "${dc[@]}" stop;;
  backup)
    file=$(mktemp "$state/backup-XXXXXXXX.dump")
    "${dc[@]}" exec -T db pg_dump -U postgres -Fc ezarch > "$file"
    "${dc[@]}" exec -T db pg_restore -l < "$file" >/dev/null
    echo "$file";;
  restore)
    [[ -s ${3:-} ]] || { echo 'Укажите резервную копию'; exit 1; }
    db="restore_$(openssl rand -hex 8)"
    "${dc[@]}" exec -T db createdb -U postgres "$db"
    "${dc[@]}" exec -T db pg_restore --single-transaction --exit-on-error -U postgres -d "$db" < "$3"
    "${dc[@]}" exec -T db psql -U postgres -d "$db" -v ON_ERROR_STOP=1 -c 'select quarantine_restore()' >/dev/null
    echo "Сеансы сброшены. Доступ к копии закрыт до сверки."
    echo "Копия восстановлена в $db. Рабочая база не переключена.";;
  *) echo 'Доступно start, doctor, status, stop, backup, restore'; exit 2;;
esac
