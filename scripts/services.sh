#!/usr/bin/env bash
# Local development services for InSync (issue #14).
#
#   scripts/services.sh up      start Redis (docker compose) and the Supabase local stack
#   scripts/services.sh down    stop both
#   scripts/services.sh status  show container and Supabase status
#   scripts/services.sh smoke   run real checks against PostgreSQL/pgvector, Redis, Supabase Auth and Storage
#   scripts/services.sh reset   recreate the synthetic-test database and empty Redis test DB 15
#
# Credentials come from `supabase status -o env` into shell variables only. They are never printed.
# The reset command touches only the insync_test database and Redis DB 15, never the development database.
# Reset creates an empty database. The #16 database tests recreate insync_test themselves and
# apply the Alembic revisions; `npm run db:migrate` applies them to the development database.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DB_CONTAINER="supabase_db_InSyncc"
REDIS_CONTAINER="insync-redis"
TEST_DB="insync_test"
TEST_REDIS_DB=15
API_URL="http://127.0.0.1:54321"

supabase_cli() { npx --no-install supabase "$@"; }

load_supabase_env() {
  # Loads ANON_KEY and SERVICE_ROLE_KEY into this shell without echoing them.
  if ! env_output="$(supabase_cli status -o env 2>/dev/null)"; then
    echo "FAIL: Supabase local stack is not running. Run: scripts/services.sh up" >&2
    exit 1
  fi
  eval "$env_output"
}

psql_in_db() { docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -tA "$@"; }
redis_cli() { docker exec "$REDIS_CONTAINER" redis-cli "$@"; }

check() {
  # check "<label>" <command...>; records PASS/FAIL and continues.
  local label="$1"; shift
  if "$@" >/dev/null 2>&1; then
    echo "PASS: $label"
  else
    echo "FAIL: $label"
    failures=$((failures + 1))
  fi
}

cmd_up() {
  docker compose up -d --wait redis
  # Supabase prints its environment (including keys) on start; keep it out of the terminal.
  supabase_cli start >/dev/null
  echo "Redis and the Supabase local stack are running. Run: scripts/services.sh smoke"
}

cmd_down() {
  supabase_cli stop >/dev/null
  docker compose down
}

cmd_status() {
  docker compose ps redis
  docker ps --filter "name=supabase_" --format "table {{.Names}}\t{{.Status}}"
}

# pgvector is shipped with the Supabase Postgres image but is not enabled in the default
# database. The smoke check uses a throwaway database, so the development database is untouched.
check_pgvector() {
  local smoke_db="insync_smoke" result
  docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -q \
    -c "DROP DATABASE IF EXISTS $smoke_db WITH (FORCE)" -c "CREATE DATABASE $smoke_db" || return 1
  result="$(docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -tA -d "$smoke_db" \
    -c "CREATE EXTENSION vector" -c "SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector")" || result=""
  docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -q \
    -c "DROP DATABASE IF EXISTS $smoke_db WITH (FORCE)" >/dev/null
  [ "$(printf '%s\n' "$result" | tail -n 1)" = "1" ]
}

# Reads one top-level JSON field from stdin with the pinned Node runtime (no jq dependency).
json_field() {
  node -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{const v=JSON.parse(s);const r=process.argv[1].split(".").reduce((o,k)=>o==null?undefined:o[k],v);if(r===undefined)process.exit(1);process.stdout.write(String(r))})' "$1"
}

auth_admin() { # auth_admin <method> <path> [json body]
  local method="$1" path="$2" body="${3:-}"
  if [ -n "$body" ]; then
    curl -fsS -X "$method" "$API_URL$path" -H "apikey: $SERVICE_ROLE_KEY" -H "Authorization: Bearer $SERVICE_ROLE_KEY" \
      -H 'Content-Type: application/json' -d "$body"
  else
    curl -fsS -X "$method" "$API_URL$path" -H "apikey: $SERVICE_ROLE_KEY" -H "Authorization: Bearer $SERVICE_ROLE_KEY"
  fi
}

# Creates a synthetic confirmed user, signs in with the anon key, rejects a wrong password, then deletes the user.
check_auth_roundtrip() {
  local email password user_json user_id status=1 wrong_status
  email="smoke-$(date +%s)-$RANDOM@example.com"
  password="$(node -e 'process.stdout.write(require("crypto").randomBytes(24).toString("hex"))')"
  user_json="$(auth_admin POST /auth/v1/admin/users "{\"email\":\"$email\",\"password\":\"$password\",\"email_confirm\":true}")" || return 1
  user_id="$(printf '%s' "$user_json" | json_field id)" || return 1
  if curl -fsS -X POST "$API_URL/auth/v1/token?grant_type=password" -H "apikey: $ANON_KEY" \
      -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"$password\"}" \
      | json_field access_token >/dev/null 2>&1; then
    wrong_status="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$API_URL/auth/v1/token?grant_type=password" \
      -H "apikey: $ANON_KEY" -H 'Content-Type: application/json' -d "{\"email\":\"$email\",\"password\":\"wrong-$password\"}")"
    [ "$wrong_status" != "200" ] && status=0
  fi
  auth_admin DELETE "/auth/v1/admin/users/$user_id" >/dev/null 2>&1 || status=1
  return $status
}

# Creates a private synthetic bucket, uploads and downloads an object with the service key, denies anon access,
# then removes the object and bucket. The bucket name is fixed and only ever created by this check.
check_storage_roundtrip() {
  local bucket="insync-smoke" status=1 anon_status body
  auth_admin POST /storage/v1/bucket "{\"id\":\"$bucket\",\"name\":\"$bucket\",\"public\":false}" >/dev/null || return 1
  if printf 'smoke' | curl -fsS -X POST "$API_URL/storage/v1/object/$bucket/smoke.txt" \
      -H "apikey: $SERVICE_ROLE_KEY" -H "Authorization: Bearer $SERVICE_ROLE_KEY" \
      -H 'Content-Type: text/plain' --data-binary @- >/dev/null; then
    body="$(curl -fsS -H "apikey: $SERVICE_ROLE_KEY" -H "Authorization: Bearer $SERVICE_ROLE_KEY" \
      "$API_URL/storage/v1/object/$bucket/smoke.txt")" || body=""
    anon_status="$(curl -s -o /dev/null -w '%{http_code}' -H "apikey: $ANON_KEY" \
      "$API_URL/storage/v1/object/$bucket/smoke.txt")"
    [ "$body" = "smoke" ] && [ "$anon_status" != "200" ] && status=0
  fi
  auth_admin DELETE "/storage/v1/object/$bucket" "{\"prefixes\":[\"smoke.txt\"]}" >/dev/null 2>&1 || status=1
  auth_admin DELETE "/storage/v1/bucket/$bucket" >/dev/null 2>&1 || status=1
  return $status
}

cmd_smoke() {
  failures=0
  load_supabase_env

  check "PostgreSQL answers" psql_in_db -c "select 1"
  check "pgvector enables and returns the expected distance (throwaway database)" check_pgvector
  check "Redis answers PING" bash -c "[ \"\$(docker exec $REDIS_CONTAINER redis-cli ping)\" = 'PONG' ]"
  check "Redis SET/GET with TTL on DB $TEST_REDIS_DB" bash -c "
    docker exec $REDIS_CONTAINER redis-cli -n $TEST_REDIS_DB SET insync:smoke ok EX 30 >/dev/null &&
    [ \"\$(docker exec $REDIS_CONTAINER redis-cli -n $TEST_REDIS_DB GET insync:smoke)\" = 'ok' ]"
  check "Supabase Auth health (anon key)" bash -c "
    curl -fsS -H \"apikey: $ANON_KEY\" '$API_URL/auth/v1/health' | grep -q '\"version\"'"
  check "Supabase Storage bucket listing (service key)" bash -c "
    curl -fsS -H \"apikey: $SERVICE_ROLE_KEY\" -H \"Authorization: Bearer $SERVICE_ROLE_KEY\" '$API_URL/storage/v1/bucket' >/dev/null"
  check "Supabase Auth sign-up and password sign-in (synthetic user, removed afterwards)" check_auth_roundtrip
  check "Supabase Storage upload/download, anon denied (synthetic private bucket, removed afterwards)" check_storage_roundtrip

  if [ "$failures" -ne 0 ]; then
    echo "$failures check(s) failed."
    exit 1
  fi
  echo "All service checks passed."
}

# Reads one value from backend/.env without echoing it or sourcing the file. Strips Windows CR endings.
read_env_value() {
  local key="$1" line
  [ -f "$ROOT/backend/.env" ] || return 1
  line="$(grep -m1 "^${key}=" "$ROOT/backend/.env" || true)"
  [ -n "$line" ] || return 1
  printf '%s' "${line#*=}" | tr -d '\r'
}

skip() { # skip "<label>" <missing name>
  echo "SKIP: $1 (set $2 in backend/.env)"
  skipped=$((skipped + 1))
}

hosted_db_select() { psql "$DATABASE_URL" -q -v ON_ERROR_STOP=1 -tA -c "select 1" | tail -n 1 | grep -qx 1; }

# pgvector inside a transaction that is rolled back, so nothing is left on the hosted project.
hosted_pgvector() {
  psql "$DATABASE_URL" -q -v ON_ERROR_STOP=1 -tA -c \
    "begin; create extension if not exists vector; select '[1,2,3]'::vector <-> '[1,2,4]'::vector; rollback;" \
    | tail -n 1 | grep -qx 1
}

# Hosted checks: same behaviour as the local smoke, against the project in backend/.env.
# Secrets are read into shell variables only; nothing is printed.
cmd_hosted_smoke() {
  failures=0
  skipped=0
  API_URL="$(read_env_value INSYNC_SUPABASE_URL || true)"
  ANON_KEY="$(read_env_value INSYNC_SUPABASE_ANON_KEY || true)"
  SERVICE_ROLE_KEY="$(read_env_value INSYNC_SUPABASE_SERVICE_ROLE_KEY || true)"
  DATABASE_URL="$(read_env_value INSYNC_DATABASE_URL || true)"

  if [ -n "$API_URL" ] && [ -n "$ANON_KEY" ]; then
    check "Hosted Supabase Auth health (anon key)" bash -c "
      curl -fsS -H \"apikey: $ANON_KEY\" '$API_URL/auth/v1/health' | grep -q '\"version\"'"
  else
    skip "Hosted Supabase Auth health" "INSYNC_SUPABASE_URL and INSYNC_SUPABASE_ANON_KEY"
  fi

  if [ -n "$API_URL" ] && [ -n "$SERVICE_ROLE_KEY" ]; then
    check "Hosted Supabase Storage bucket listing (service key)" bash -c "
      curl -fsS -H \"apikey: $SERVICE_ROLE_KEY\" -H \"Authorization: Bearer $SERVICE_ROLE_KEY\" '$API_URL/storage/v1/bucket' >/dev/null"
    check "Hosted Supabase Auth sign-up and password sign-in (synthetic user, removed afterwards)" check_auth_roundtrip
    check "Hosted Supabase Storage upload/download, anon denied (synthetic private bucket, removed afterwards)" check_storage_roundtrip
  else
    skip "Hosted Supabase Storage and Auth round trips" "INSYNC_SUPABASE_URL and INSYNC_SUPABASE_SERVICE_ROLE_KEY"
  fi

  if [ -n "$DATABASE_URL" ] && command -v psql >/dev/null 2>&1; then
    check "Hosted PostgreSQL answers" hosted_db_select
    check "Hosted pgvector enables and returns the expected distance (rolled back)" hosted_pgvector
  elif [ -z "$DATABASE_URL" ]; then
    skip "Hosted PostgreSQL and pgvector" "INSYNC_DATABASE_URL"
  else
    echo "FAIL: psql is not on PATH; hosted PostgreSQL checks cannot run"
    failures=$((failures + 1))
  fi

  if [ "$failures" -ne 0 ]; then
    echo "$failures check(s) failed, $skipped skipped."
    exit 1
  fi
  echo "Hosted checks passed; $skipped skipped (missing values)."
}

cmd_reset() {
  docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -q \
    -c "DROP DATABASE IF EXISTS $TEST_DB WITH (FORCE)" \
    -c "CREATE DATABASE $TEST_DB"
  docker exec "$DB_CONTAINER" psql -U postgres -v ON_ERROR_STOP=1 -q -d "$TEST_DB" \
    -c "CREATE EXTENSION IF NOT EXISTS vector"
  docker exec "$REDIS_CONTAINER" redis-cli -n "$TEST_REDIS_DB" FLUSHDB >/dev/null
  echo "Reset '$TEST_DB' (empty, pgvector enabled) and Redis DB $TEST_REDIS_DB."
}

case "${1:-}" in
  up) cmd_up ;;
  down) cmd_down ;;
  status) cmd_status ;;
  smoke) cmd_smoke ;;
  hosted-smoke) cmd_hosted_smoke ;;
  reset) cmd_reset ;;
  *)
    echo "Usage: scripts/services.sh {up|down|status|smoke|hosted-smoke|reset}" >&2
    exit 2
    ;;
esac
