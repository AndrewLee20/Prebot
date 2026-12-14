#!/bin/sh
set -eu
WEB_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DATA_DIR="$WEB_DIR/.local-postgres/data"
if [ -f "$DATA_DIR/PG_VERSION" ] && pg_ctl -D "$DATA_DIR" status >/dev/null 2>&1; then
  pg_ctl -D "$DATA_DIR" stop
  echo "로컬 PostgreSQL을 종료했습니다."
else
  echo "로컬 PostgreSQL은 실행 중이 아닙니다."
fi
