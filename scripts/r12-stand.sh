#!/usr/bin/env bash
set -euo pipefail

# Use the same Compose lifecycle as R11 with a distinct project and secrets.
export EZ_STAND_RELEASE=r12
export EZ_DATASET="${EZ_DATASET:-enterprise}"
export EZ_FACTORY_DEMO="${EZ_FACTORY_DEMO:-1}"
export R11_PROJECT="${R12_PROJECT:-}"
export R11_ENTERPRISE_ENV="${R12_ENTERPRISE_ENV:-}"
export R11_TLS_CA="${R12_TLS_CA:-}"
export R11_TLS_HOST="${R12_TLS_HOST:-}"
export EZ_STAND_ARTIFACT_OVERRIDE="${R12_ARTIFACT_OVERRIDE:-}"
export EZ_STAND_BASE_IMAGE="${R12_BASE_IMAGE:-}"
exec "$(dirname "$0")/r11-stand.sh" "$@"
