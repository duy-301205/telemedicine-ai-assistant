#!/usr/bin/env bash
set -euo pipefail
umask 077

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
backend="$repo_root/backend"
image='postgres:17.9-bookworm@sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641'
container="auth-review-$(python -c 'import secrets; print(secrets.token_hex(8))')"
network="$container-net"
db_password="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
canary="auth-review-canary-$(python -c 'import secrets; print(secrets.token_hex(8))')"
log_dir="$(mktemp -d)"

cleanup() {
  docker rm -f "$container" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  rm -rf -- "$log_dir"
}
trap cleanup EXIT INT TERM

docker network create "$network" >/dev/null
docker run --detach --rm --name "$container" \
  --network "$network" \
  --publish 127.0.0.1::5432 \
  -e POSTGRES_DB=auth_review -e POSTGRES_USER=auth_review \
  -e "POSTGRES_PASSWORD=$db_password" "$image" >/dev/null

for _ in $(seq 1 60); do
  if docker exec "$container" pg_isready -U auth_review -d auth_review >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
docker exec "$container" pg_isready -U auth_review -d auth_review >/dev/null

docker exec "$container" psql -U auth_review -d auth_review -v ON_ERROR_STOP=1 \
  -c 'CREATE DATABASE auth_migration_verify' >/dev/null

db_port="$(docker port "$container" 5432/tcp | sed 's/.*://')"
db_url="postgresql+psycopg://auth_review:${db_password}@127.0.0.1:${db_port}/auth_review?application_name=${canary}"
migration_url="postgresql+psycopg://auth_review:${db_password}@127.0.0.1:${db_port}/auth_migration_verify?application_name=${canary}"

export DATABASE_URL="$db_url" TEST_DATABASE_URL="$db_url" FOUNDATION_CANARY="$canary"
cd "$backend"
run_logged() {
  local name="$1"; shift
  local status=0
  "$@" >"$log_dir/$name.log" 2>&1 || status=$?
  if grep -Fq -- "$canary" "$log_dir/$name.log" || grep -Fq -- "$db_password" "$log_dir/$name.log"; then
    echo "Sensitive marker detected in $name output; details suppressed." >&2
    return 1
  fi
  cat "$log_dir/$name.log"
  return "$status"
}

if [[ -n "${GITHUB_ACTIONS:-}" ]]; then
  printf '::add-mask::%s\n' "$db_password" "$db_url" "$migration_url" "$canary"
fi

run_logged migration uv run --locked alembic upgrade head
run_logged migration_fresh env DATABASE_URL="$migration_url" uv run --locked alembic upgrade head
run_logged migration_head uv run --locked alembic heads
run_logged full_pytest uv run --locked pytest -p no:cacheprovider -ra --tb=short
run_logged concurrency uv run --locked pytest -p no:cacheprovider -ra --tb=short \
  tests/test_auth_concurrency.py tests/test_authentication.py tests/test_auth_audit.py \
  tests/test_authorization_service.py tests/test_admin_users.py tests/test_bootstrap.py \
  tests/test_password_changes.py tests/test_rate_limit_service.py
run_logged foundation uv run --locked pytest -p no:cacheprovider -ra --tb=short -m foundation
run_logged lint uv run --locked ruff check --no-cache .
run_logged format uv run --locked ruff format --check .
run_logged lock uv lock --check
run_logged contract uv run --locked pytest -p no:cacheprovider -ra --tb=short tests/test_auth_openapi.py
