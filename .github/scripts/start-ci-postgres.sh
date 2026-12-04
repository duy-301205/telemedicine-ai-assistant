#!/usr/bin/env bash
set -euo pipefail

database="${1:?Pass the CI database name}"
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
canary="foundation-canary-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
printf '::add-mask::%s\n' "$POSTGRES_PASSWORD" "$canary"
docker run --detach --rm --name telemedicine-ci \
  --publish 127.0.0.1::5432 \
  --env POSTGRES_USER=telemedicine_ci --env POSTGRES_DB="$database" \
  --env POSTGRES_PASSWORD \
  postgres:17.9-bookworm@sha256:47f917f7409eacd22fc5dfb1dee634e1b55cf0c01d1a7eb701be2227a03e0641
port="$(docker port telemedicine-ci 5432/tcp)"
port="${port##*:}"
timeout 60 bash -c 'until docker exec telemedicine-ci pg_isready -h 127.0.0.1 -U telemedicine_ci -d "$1" >/dev/null; do sleep 1; done' bash "$database"
database_url="postgresql+psycopg://telemedicine_ci:$POSTGRES_PASSWORD@127.0.0.1:$port/$database?application_name=$canary"
printf '::add-mask::%s\n' "$database_url"
printf 'FOUNDATION_CANARY=%s\nCI_DB_PASSWORD=%s\nDATABASE_URL=%s\n' \
  "$canary" "$POSTGRES_PASSWORD" "$database_url" >> "$GITHUB_ENV"
