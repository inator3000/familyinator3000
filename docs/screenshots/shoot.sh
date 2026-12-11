#!/usr/bin/env bash
# Re-shoot every screenshot of the docs, in both example families, from this checkout.
#
#   docs/screenshots/shoot.sh [desktop-tree,phone-person,...]
#
# Needs: backend/.venv (uv sync --extra dev), frontend/node_modules (npm ci), and here
# `npm ci && npx playwright install chromium`. The script builds the frontend, loads the
# demo seed (backend/scripts/demo/seed.json) into a throwaway SQLite database, serves it on
# 127.0.0.1:$PORT and writes WebP files to docs/public/screenshots/:
#   roosevelt/  the Roosevelt family, English (the docs' default set)
#   kosach/     the Kosaches and the Drahomanovs, Ukrainian relation names and patronymics
#   desktop-signin-demo.webp  the demo's sign-in page (the same for both)
# Portraits come from FAMILY_DEMO_PHOTOS_DIR (default docs/screenshots/.photos, filled once
# from Wikimedia Commons by scripts.demo_photos; FETCH_PHOTOS=0 skips the fetch).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
port=${PORT:-18450}
base="http://127.0.0.1:$port"
only=${1:-}
work=$(mktemp -d)
server=""
# shellcheck disable=SC2329 # run by the EXIT trap
cleanup() {
  [ -n "$server" ] && kill "$server" 2>/dev/null && wait "$server" 2>/dev/null
  rm -rf "$work"
}
trap cleanup EXIT

py="$repo/backend/.venv/bin/python"
export PYTHONPATH="$repo/backend"
export DATABASE_URL="sqlite+aiosqlite:///$work/demo.db"
JWT_SECRET=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
export JWT_SECRET
export BROWSER_SESSION_PUBLIC_ORIGIN="$base"
export BROWSER_SESSION_ALLOW_INSECURE=1
export STATIC_DIR="$repo/frontend/dist"
export FAMILY_FILES_DIR="$work/files"
export FAMILY_DEMO_PHOTOS_DIR=${FAMILY_DEMO_PHOTOS_DIR:-$here/.photos}
export DATA_ENCRYPTION_KEYRING_FILE="$work/keyring.json"
export WEB_PUSH_VAPID_KEY_FILE="$work/vapid.key"
export DISK_RESERVE_BYTES=0
mkdir -p "$FAMILY_FILES_DIR" "$FAMILY_DEMO_PHOTOS_DIR" "$work/png"

echo "building the frontend"
(cd "$repo/frontend" && npm run build >/dev/null)

echo "loading the demo seed"
cd "$repo/backend"
"$py" - <<'PY'
# The schema straight from the models (the migrations need PostgreSQL) and a keyring.
import asyncio, os
from pathlib import Path
from inator_backend_kit.secret_storage import initialize_keyring_file
from app.secret_storage import STORAGE_FORMAT
from db.base import Base
import db.models  # noqa: F401
from db.session import get_engine

async def main():
    initialize_keyring_file(Path(os.environ["DATA_ENCRYPTION_KEYRING_FILE"]), STORAGE_FORMAT)
    async with get_engine().begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await get_engine().dispose()

asyncio.run(main())
PY
if [ "${FETCH_PHOTOS:-1}" != 0 ]; then FAMILY_DEMO=1 "$py" -m scripts.demo_photos; fi
FAMILY_DEMO=1 "$py" -m scripts.demo_reset
# Instance admin for the local copy only, so the Users and Registration pages can be shot.
"$py" - "$work/demo.db" <<'PY'
import sqlite3, sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("update users set is_admin = 1 where username = 'demo'")
PY

serve() {
  FAMILY_DEMO=$1 "$py" -m uvicorn app.main:app --host 127.0.0.1 --port "$port" \
    --log-level warning &
  server=$!
  for _ in $(seq 1 60); do
    curl -fs -o /dev/null "$base/api/ready" && return 0
    sleep 0.5
  done
  echo "the local server did not start" >&2
  exit 1
}
stop() {
  kill "$server"
  wait "$server" 2>/dev/null || true
  server=""
}

status=0
serve 0
for set in roosevelt kosach; do
  mkdir -p "$work/png/$set"
  node "$here/shoot.mjs" "$base" "$work/png/$set" "$set" "$only" || status=1
done
stop
serve 1
node "$here/shoot.mjs" "$base" "$work/png" signin "$only" || status=1
stop

"$py" - "$work/png" "$repo/docs/public/screenshots" <<'PY'
# PNG to WebP, each beside its set; the image's own size is kept.
import sys
from pathlib import Path
from PIL import Image

source, target = Path(sys.argv[1]), Path(sys.argv[2])
for png in sorted(source.rglob("*.png")):
    out = target / png.relative_to(source).with_suffix(".webp")
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.open(png).save(out, "WEBP", quality=82, method=6)
    print(out.relative_to(target))
PY
exit $status
