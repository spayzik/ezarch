#!/usr/bin/env bash
# Build the runnable subset only from the commit. No untracked workspace files.
set -euo pipefail
out=${1:?Output directory}
mkdir -p "$out"
sha=$(git rev-parse HEAD)
common=(.dockerignore .gitignore Dockerfile apps alembic.ini package.json package-lock.json requirements.txt requirements.in packages/contracts/schema.ts migrations fixtures compose.yaml compose.oidc.yaml compose.limits.yaml compose.standalone.yaml scripts examples README-FIRST.md LOGIN.md docs/r13 docs/r14)
for platform in Linux Windows; do
  extra=()
  if [[ "$platform" == Windows ]]; then extra=(START-EZARCH.bat STOP-EZARCH.bat STATUS-EZARCH.bat BACKUP-EZARCH.bat RESTORE-EZARCH.bat); fi
  file="$out/EzArch-R14-$platform.zip"
  git -c core.autocrlf=false archive --format=zip --prefix=EzArch-R14/ -o "$file" "$sha" "${common[@]}" "${extra[@]}"
  python3 - "$file" "$sha" <<'PY'
import sys, zipfile, pathlib
with zipfile.ZipFile(sys.argv[1]) as z:
    assert z.testzip() is None and z.comment.decode() == sys.argv[2]
    assert len(set(z.namelist())) == len(z.namelist())
    for name in z.namelist():
        p = pathlib.PurePosixPath(name)
        assert not p.is_absolute() and ".." not in p.parts
        assert p.suffix not in {".env", ".pem", ".key", ".dump", ".db", ".log", ".pyc"}
        assert ".env" not in p.parts and "node_modules" not in p.parts
PY
  echo "::notice title=Package $platform::$sha $(sha256sum "$file" | cut -d' ' -f1)"
done
