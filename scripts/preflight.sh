#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -c 'import sys; assert sys.version_info >= (3,12)'
python3 check_fixtures.py
docker compose version
db=$(docker run --rm -d --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine)
trap 'docker stop "$db" >/dev/null' EXIT
for attempt in {1..60}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U postgres >/dev/null; then break; fi
  sleep 1
done
docker exec -i "$db" psql -h 127.0.0.1 -U postgres -v ON_ERROR_STOP=1 <<'SQL'
SELECT version();
BEGIN;
CREATE TEMP TABLE systems (id text PRIMARY KEY, label text);
INSERT INTO systems VALUES ('CPQ', 'Расчёт');
DO $$ BEGIN
  IF (SELECT label FROM systems WHERE id = 'CPQ') IS DISTINCT FROM 'Расчёт' THEN
    RAISE EXCEPTION 'UTF-8 round trip failed';
  END IF;
END $$;
ROLLBACK;
SQL
node scripts/browser.mjs
