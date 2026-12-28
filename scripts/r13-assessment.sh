#!/usr/bin/env bash
# Run in a fresh test database only. Configure the optional model outside Git.
set -euo pipefail
export EZ_DEMO=1 PYTHONPATH=tests:.
[[ ${DB_NAME:-} =~ ^ezarch_r122_ai_r13[a-z0-9_]+$ ]] || { echo 'Use a new empty ezarch_r122_ai_r13... database.'; exit 2; }
python -m alembic upgrade head
exec python -m scripts.r122_ai_diagnostic --suite independent --set docs/r13/blind --manifest-sha 950e3b0162b4a6bc68bf7fa4931993466b85002d61fc4a11e2d3034d273832e3 --object-links --runs 3 "$@"
