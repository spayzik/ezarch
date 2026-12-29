#!/usr/bin/env bash
# Clean build, synthetic load, normal termination, restore in a new DB.
set -Eeuo pipefail
trap 'echo "::error title=Delivery::Failed at script line $LINENO"' ERR
out=${1:?evidence directory}
mkdir -p "$out"
umask 077
# First run these controls before local HTTP clients can take either
# documented port as an ephemeral source port and leave it in TIME_WAIT.
for mode in demo local; do
  export XDG_STATE_HOME="$out/busy-probe" EZARCH_NO_BROWSER=1 EZARCH_OFFLINE=1
  # A busy loopback port must fail before starting services.
  port=56741
  [[ "$mode" != local ]] || port=56742
  python - "$port" "$mode" <<'PY2'
import socket, subprocess, sys
with socket.socket() as sock:
    try:
        sock.bind(("127.0.0.1",int(sys.argv[1])))
    except OSError as e:
        print(f"::error title=Port fixture::{sys.argv[2]} cannot bind port {sys.argv[1]} errno={e.errno}")
        raise
    sock.listen()
    r=subprocess.run(["scripts/r13-stand.sh","start",sys.argv[2]],capture_output=True)
    expected="Порт занят" in (r.stdout+r.stderr).decode()
    print(f"::notice title=Port fixture::{sys.argv[2]} exit={r.returncode} occupied={expected}")
    assert r.returncode and expected
PY2
done
unset EZARCH_OFFLINE XDG_STATE_HOME
export R12_PROJECT=ezarch-r12-acceptance-demo
./scripts/r12-stand.sh demo up
dc=(docker compose --env-file ".cache/r12/$R12_PROJECT/secrets.env" -p "$R12_PROJECT" --profile demo)
"${dc[@]}" exec -T db psql -U postgres -d ezarch -At -c "select version_num,(select count(*) from systems) from alembic_version" > "$out/demo.txt"
test "$(cat "$out/demo.txt")" = '042|30'
test "$("${dc[@]}" exec -T db psql -U postgres -d ezarch -At -c "select count(*) from systems where data->>'criticality'='high'")" = 9
for phase in idle reading; do
  pid=
  if [[ "$phase" == reading ]]; then
    python - <<'PY' > "$out/readers.txt" &
import concurrent.futures, time, http.client
def work(i):
    start=time.monotonic()
    n=0
    # Reuse an HTTP/1.1 connection per reader. Avoid filling the loopback
    # ephemeral port range with one client socket per request.
    client=http.client.HTTPConnection('127.0.0.1',56711,timeout=3)
    try:
        while time.monotonic()-start < 10:
            client.request("GET","/api/v1/catalog/systems",headers={"X-Demo":"analyst"})
            response=client.getresponse()
            assert response.status == 200
            response.read()
            n+=1
    except OSError:
        pass  # The test intentionally stops the API during the read.
    finally:
        client.close()
    return n
with concurrent.futures.ThreadPoolExecutor(8) as pool:
    total=sum(pool.map(work,range(8)))
    print(total)
    assert total>0
PY
    pid=$!
    sleep 2
  fi
  "${dc[@]}" stop api worker
  if [[ -n "$pid" ]]; then wait "$pid"; fi
  for s in api worker; do
    code=$(docker inspect --format '{{.State.ExitCode}}' "$("${dc[@]}" ps -a -q "$s")")
    echo "::notice title=Demo $phase::$s exit $code"
    [[ "$code" == 0 ]]
  done
  ./scripts/r12-stand.sh demo up
done
# Keep the source of the comparison quiescent between snapshot and verification.
"${dc[@]}" stop worker
./scripts/r12-stand.sh demo backup "$out/demo.dump"
./scripts/r12-stand.sh demo restore "$out/demo.dump" restore_r121
"${dc[@]}" exec -T api python - ezarch restore_r121 < scripts/r11-compare-db.py > "$out/compare.json"
./scripts/r12-stand.sh demo stop
export R12_PROJECT=ezarch-r12-acceptance-enterprise
export R12_TLS_HOST=localhost R12_TLS_CA="$out/tls/cert.pem" R12_ENTERPRISE_ENV="$out/oidc.env"
mkdir "$out/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost -addext subjectAltName=DNS:localhost -keyout "$out/tls/key.pem" -out "$R12_TLS_CA" >/dev/null 2>&1
chmod 755 "$out/tls"
chmod 644 "$R12_TLS_CA"
sudo chgrp 65534 "$out/tls/key.pem"
chmod 440 "$out/tls/key.pem"
{
  echo 'EZ_ORIGIN=https://localhost:56712'
  echo 'OIDC_ISSUER=https://127.0.0.1:56999'
  echo 'OIDC_CLIENT_ID=ezarch-r121-test'
  echo "TLS_DIR=$out/tls"
  openssl rand -hex 32 | sed 's/^/OIDC_CLIENT_SECRET=/'
} > "$R12_ENTERPRISE_ENV"
# Verify the exact Docker image from Demo under fresh Enterprise settings.
# No source mounts and no repeated registry fetch in the secure profile.
echo 'services: {}' > "$out/reuse.yaml"
R12_ARTIFACT_OVERRIDE="$out/reuse.yaml" R12_BASE_IMAGE=ezarch-r12-acceptance-demo:local ./scripts/r12-stand.sh enterprise up
dc=(docker compose --env-file "$R12_ENTERPRISE_ENV" --env-file ".cache/r12/$R12_PROJECT/secrets.env" -p "$R12_PROJECT" -f compose.oidc.yaml)
test "$("${dc[@]}" exec -T db psql -U postgres -d ezarch -At -c 'select count(*) from org')" = 0
test "$(curl --noproxy '*' --cacert "$R12_TLS_CA" -s -o /dev/null -w '%{http_code}' https://localhost:56712/api/v1/state)" = 401
test "$(curl --noproxy '*' --cacert "$R12_TLS_CA" -s -o /dev/null -w '%{http_code}' -H 'X-Demo: analyst' https://localhost:56712/api/v1/state)" = 403
./scripts/r12-stand.sh enterprise stop
for s in api worker; do
  code=$(docker inspect --format '{{.State.ExitCode}}' "$("${dc[@]}" ps -a -q "$s")")
  echo "::notice title=Enterprise::$s exit $code"
  [[ "$code" == 0 ]]
done

# Exercise the packaged Linux launcher with no dependency fetch.
export EZARCH_OFFLINE=1 EZARCH_NO_BROWSER=1 XDG_STATE_HOME="$out/installer"
for mode in demo local; do
  docker image tag ezarch-r12-acceptance-demo:local "ezarch-r14-$mode:local"
  scripts/r13-stand.sh doctor "$mode"
  scripts/r13-stand.sh start "$mode"
  if [[ "$mode" == local ]]; then
    test "$(curl -fsS --noproxy '*' http://127.0.0.1:56742/auth/methods | python -c 'import json,sys;r=json.load(sys.stdin);print(r["mode"],r["bootstrap"])')" = 'local True'
    test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' -H 'X-Demo: analyst' http://127.0.0.1:56742/api/v1/state)" = 403
  else
    curl -fsS --noproxy '*' http://127.0.0.1:56741/auth/session | python -c 'import json,sys;assert json.load(sys.stdin)=={"demo":True}'
  fi
  scripts/r13-stand.sh status "$mode"
  scripts/r13-stand.sh backup "$mode"
  backup=$(find "$XDG_STATE_HOME/ezarch/ezarch-r14-$mode" -name 'backup-*.dump' -print -quit)
  scripts/r13-stand.sh restore "$mode" "$backup"
  scripts/r13-stand.sh stop "$mode"
  scripts/r13-stand.sh start "$mode"
  scripts/r13-stand.sh stop "$mode"
  echo "::notice title=Linux installation::$mode boot, backup, isolated restore and restart passed"
done
# The offline transfer contains images only, never runtime secrets or volumes.
docker image inspect postgres:16-alpine ezarch-r14-demo:local --format '{{.Id}} {{.Architecture}}' > "$out/images.txt"
docker image save postgres:16-alpine ezarch-r14-demo:local >"$out/images.tar"
sha256sum "$out/images.tar" >"$out/images.sha256"
sha256sum -c "$out/images.sha256"
docker image load -i "$out/images.tar"
scripts/r13-stand.sh start demo
curl --noproxy '*' -fsS http://127.0.0.1:56741/api/v1/ready >/dev/null
scripts/r13-stand.sh stop demo
echo "::notice title=Offline images::$(cut -d' ' -f1 "$out/images.sha256") $(tr '\n' ',' <"$out/images.txt")"
