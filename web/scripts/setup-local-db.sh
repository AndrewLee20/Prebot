#!/bin/sh
set -eu

WEB_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DATA_DIR="$WEB_DIR/.local-postgres/data"
PGHOST=127.0.0.1
PGPORT=55432
PGUSER=prebot_local
PGDATABASE=prebot_local
DB_URL="postgresql://$PGUSER@$PGHOST:$PGPORT/$PGDATABASE"

for tool in initdb pg_ctl psql createdb; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "필요한 PostgreSQL 도구를 찾을 수 없습니다: $tool" >&2
    echo "macOS라면 Homebrew로 PostgreSQL을 설치한 뒤 다시 실행해 주세요." >&2
    exit 1
  }
done

mkdir -p "$WEB_DIR/.local-postgres"
if [ ! -f "$DATA_DIR/PG_VERSION" ]; then
  initdb -D "$DATA_DIR" -U "$PGUSER" -A trust --no-locale --encoding=UTF8
fi

if ! pg_ctl -D "$DATA_DIR" status >/dev/null 2>&1; then
  pg_ctl -D "$DATA_DIR" -o "-h $PGHOST -p $PGPORT" -l "$WEB_DIR/.local-postgres/server.log" start
fi

if ! psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$PGDATABASE'" | grep -q 1; then
  createdb -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" "$PGDATABASE"
fi

HAS_SCHEMA=$(psql -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" -tAc "SELECT to_regclass('public.prebot_queue_state')")
if [ -z "$HAS_SCHEMA" ]; then
  for migration in "$WEB_DIR"/api/migrations/*.sql; do
    echo "DB 준비 중: $(basename "$migration")"
    psql -v ON_ERROR_STOP=1 -h "$PGHOST" -p "$PGPORT" -U "$PGUSER" -d "$PGDATABASE" -f "$migration" >/dev/null
  done
fi

if ! grep -q '^PREBOT_LOCAL_DATABASE=1$' "$WEB_DIR/.env.local" 2>/dev/null || [ ! -f "$WEB_DIR/.local-admin-password" ]; then
  ADMIN_PASSWORD=$(openssl rand -hex 10)
  ADMIN_HASH=$(printf '%s' "$ADMIN_PASSWORD" | shasum -a 256 | awk '{print $1}')
  ADMIN_SESSION_SECRET=$(openssl rand -hex 32)
  JETSON_DEVICE_TOKEN=$(openssl rand -hex 32)
  cat > "$WEB_DIR/.env.local" <<EOF
VITE_ORDERS_API_URL=/api/v1/orders
PREBOT_LOCAL_DATABASE=1
DATABASE_URL=$DB_URL
ADMIN_PASSWORD_SHA256=$ADMIN_HASH
ADMIN_SESSION_SECRET=$ADMIN_SESSION_SECRET
JETSON_DEVICE_ID=jetson-local
JETSON_DEVICE_TOKEN=$JETSON_DEVICE_TOKEN
EOF
  printf '%s\n' "$ADMIN_PASSWORD" > "$WEB_DIR/.local-admin-password"
  chmod 600 "$WEB_DIR/.env.local" "$WEB_DIR/.local-admin-password"
fi

echo "로컬 PostgreSQL 준비가 끝났습니다. 운영 DB에는 연결하지 않았습니다."
echo "관리자 비밀번호는 web/.local-admin-password 파일에 저장했습니다."
echo "웹 폴더에서 'npx vercel dev --listen 3000'을 실행해 주세요."
