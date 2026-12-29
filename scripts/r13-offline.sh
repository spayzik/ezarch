#!/usr/bin/env bash
# Build the release once on a trusted host for transfer to an isolated machine.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=${1:?Укажите новый каталог для образов}
umask 077
mkdir "$dest"
docker compose version
endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ "$endpoint" == unix://* ]] || { echo 'Нужен локальный Docker' >&2; exit 1; }
docker pull postgres:16-alpine
docker build -t ezarch-r14-demo:local .
for tag in ezarch-r14-local:local ezarch-r14-enterprise:local ezarch-r14-demo-local ezarch-r14-empty-local ezarch-r14-enterprise-local;do
 docker image tag ezarch-r14-demo:local "$tag"
done
docker image save postgres:16-alpine ezarch-r14-demo:local ezarch-r14-local:local ezarch-r14-enterprise:local ezarch-r14-demo-local ezarch-r14-empty-local ezarch-r14-enterprise-local > "$dest/ezarch-images.tar"
(cd "$dest" && sha256sum ezarch-images.tar > SHA256SUMS && sha256sum -c SHA256SUMS)
