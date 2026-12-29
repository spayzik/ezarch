#!/usr/bin/env bash
# Synthetic one-run realm. No server secrets, HAR, browser state or token data
# may be placed in the evidence directory.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || {
  echo "Use a disposable GitHub-hosted runner"
  exit 2
}
stage=configuration
trap 'echo "::error title=OIDC::$stage failed at line $LINENO"' ERR
root=$(mktemp -d "$RUNNER_TEMP/real-oidc.XXXXXX")
mkdir "$root/input" "$RUNNER_TEMP/oidc-evidence"
export EZ_DEMO=0 EZ_LOCAL=0 DB_HOST=127.0.0.1 DB_PORT=56594 DB_NAME=ezarch EZ_PG_PORT=56594
export OIDC_ISSUER=https://localhost:56953/realms/ezarch OIDC_CLIENT_ID=ezarch-browser
export EZ_ORIGIN=https://127.0.0.1:56954
export EZ_OIDC_ROLE_GROUPS='{"analyst":["/Architecture"]}'
export DB_PASSWORD OIDC_CLIENT_SECRET SESSION_SECRET HUMAN_SECRET USER_UUID
DB_PASSWORD=$(openssl rand -hex 32)
OIDC_CLIENT_SECRET=$(openssl rand -hex 32)
SESSION_SECRET=$(openssl rand -hex 32)
HUMAN_SECRET=$(openssl rand -hex 24)
USER_UUID=$(python -c 'import uuid; print(uuid.uuid4())')
dc=(docker compose -p "ezarch-oidc-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT" -f compose.yaml)
kc="ezarch-keycloak-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
api=
cleanup() {
  if [[ -n "$api" ]]; then kill -TERM "$api" 2>/dev/null || true; fi
  docker unpause "$kc" >/dev/null 2>&1 || true
  docker stop "$kc" >/dev/null 2>&1 || true
  "${dc[@]}" stop db >/dev/null 2>&1 || true
}
trap cleanup EXIT
stage=TLS
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=Disposable EzArch CI CA' \
  -addext 'basicConstraints=critical,CA:TRUE' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
  -keyout "$root/ca.key" -out "$root/ca.pem" >/dev/null 2>&1
for service in keycloak ezarch; do
  if [[ $service == keycloak ]]; then host=localhost; san=DNS:localhost
  else host=127.0.0.1; san=IP:127.0.0.1; fi
  openssl req -new -newkey rsa:2048 -nodes -subj "/CN=$host" \
    -keyout "$root/$service.key" -out "$root/$service.csr" >/dev/null 2>&1
  printf 'basicConstraints=CA:FALSE\nsubjectAltName=%s\nextendedKeyUsage=serverAuth\n' "$san" > "$root/$service.ext"
  openssl x509 -req -in "$root/$service.csr" -CA "$root/ca.pem" -CAkey "$root/ca.key" -CAcreateserial \
    -days 1 -extfile "$root/$service.ext" -out "$root/$service.pem"
done
cp "$root"/keycloak.{key,pem} "$root/input/"
# Chromium versions before and after the NSS profile path migration.
for nss in "$root/browser/.pki/nssdb" "$root/browser/.local/share/pki/nssdb"; do
  mkdir -p "$nss"
  certutil -N --empty-password -d "sql:$nss"
  certutil -A -n 'Disposable EzArch CI' -t 'C,,' -i "$root/ca.pem" -d "sql:$nss"
done
stage=realm
python - "$root/input/ezarch-realm.json" <<'PY'
import os,json,sys
env=os.environ
data={
    "realm":"ezarch","enabled":True,"sslRequired":"all","registrationAllowed":False,
    "groups":[{"name":"Architecture"}],
    "clients":[{"clientId":env["OIDC_CLIENT_ID"],"enabled":True,"protocol":"openid-connect",
        "publicClient":False,"secret":env["OIDC_CLIENT_SECRET"],"standardFlowEnabled":True,
        "directAccessGrantsEnabled":False,"redirectUris":[env["EZ_ORIGIN"]+"/auth/callback"],
        "protocolMappers":[{"name":"groups","protocol":"openid-connect",
          "protocolMapper":"oidc-group-membership-mapper",
          "config":{"full.path":"true","id.token.claim":"true","claim.name":"groups"}}],
        "attributes":{"pkce.code.challenge.method":"S256"}}],
    "users":[{"id":env["USER_UUID"],"username":"operator","groups":["/Architecture"],"email":"operator@example.invalid",
        "firstName":"CI","lastName":"Operator","emailVerified":True,"enabled":True,
        "credentials":[{"type":"password","value":env["HUMAN_SECRET"],"temporary":False}]}]}
with open(sys.argv[1],"x") as stream:
    json.dump(data,stream)
PY
# Only the container's non-root group can read the restricted test fixtures.
chmod 750 "$root/input"
chmod 640 "$root/input/"*
sudo chown -R 1000:1000 "$root/input"
stage=keycloak
bootstrap=$(openssl rand -hex 32)
KC_BOOTSTRAP_ADMIN_PASSWORD="$bootstrap" docker run -e KC_BOOTSTRAP_ADMIN_PASSWORD -e KC_BOOTSTRAP_ADMIN_USERNAME=r14-runner -d --name "$kc" -p 127.0.0.1:56953:8443 \
  -v "$root/input:/opt/keycloak/data/import:ro" \
  quay.io/keycloak/keycloak:26.3.3 start-dev --import-realm \
  --hostname=https://localhost:56953 --http-enabled=false \
  --https-certificate-file=/opt/keycloak/data/import/keycloak.pem \
  --https-certificate-key-file=/opt/keycloak/data/import/keycloak.key >/dev/null
stage=database
"${dc[@]}" up -d --wait db
python -m alembic upgrade head
printf '%s\n' "$USER_UUID" | python -m apps.api.provision analyst
stage=discovery
curl --noproxy '*' -fsS --cacert "$root/ca.pem" --retry 60 --retry-delay 2 --max-time 5 --retry-all-errors \
  "$OIDC_ISSUER/.well-known/openid-configuration" > "$root/discovery.json"
# First open the actual UI when discovery is unavailable, then resume.
docker pause "$kc" >/dev/null
stage=api
SSL_CERT_FILE="$root/ca.pem" python -m uvicorn apps.api.main:app --no-proxy-headers --no-access-log \
  --host 127.0.0.1 --port 56954 --ssl-certfile "$root/ezarch.pem" --ssl-keyfile "$root/ezarch.key" \
  >"$root/api.log" 2>&1 &
api=$!
curl --noproxy '*' -fsS --cacert "$root/ca.pem" --retry 25 --retry-delay 2 --max-time 5 --retry-all-errors \
  "$EZ_ORIGIN/api/v1/ready" >/dev/null
stage=chromium
browser_dir=$(node -p 'require("playwright").chromium.executablePath()')
# No database or OIDC client credentials are inherited by the browser process.
env -u DB_PASSWORD -u OIDC_CLIENT_SECRET -u SESSION_SECRET -u USER_UUID HOME="$root/browser" \
  CHROMIUM_PATH="$browser_dir" NODE_EXTRA_CA_CERTS="$root/ca.pem" node scripts/r13-oidc.mjs "$RUNNER_TEMP/oidc-evidence" "$root" &
browser=$!
wait_for_browser() {
for _ in {1..120}; do
  if [[ -f "$root/$1" ]]; then return; fi
  if ! kill -0 "$browser" 2>/dev/null; then wait "$browser"; exit 1; fi
  sleep 1
done
return 1
}
wait_for_browser outage
docker unpause "$kc" >/dev/null
touch "$root/resumed"
for action in remove restore; do
    stage=group-"$action"
    wait_for_browser "$action"
    KC_BOOTSTRAP_ADMIN_PASSWORD="$bootstrap" python scripts/r14-idp-group.py "$root" "$action"
done
unset bootstrap
wait_for_browser signed-in
stage=revocation
printf '%s\n' "$USER_UUID" | python -m apps.api.provision disable
touch "$root/revoked"
wait "$browser"
