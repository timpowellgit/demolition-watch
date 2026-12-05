#!/bin/bash
# Create the least-privilege runtime role.
#
# The application writes data but cannot change the schema. Migrations run as
# the database owner (DATABASE_URL); ingestion and the web app run as
# demolition_watch_app (APP_DATABASE_URL). The role has no DDL rights and owns
# nothing.
#
# Runs on first container start (docker-entrypoint-initdb.d), and is rerun by
# CI. Idempotent.
set -euo pipefail

app_password="${DW_APP_PASSWORD:-demolition_watch_app_dev}"

if [[ "$app_password" == *"'"* ]]; then
  echo "DW_APP_PASSWORD must not contain a single quote" >&2
  exit 1
fi

psql -v ON_ERROR_STOP=1 \
  --username "${POSTGRES_USER:-postgres}" \
  --dbname "${POSTGRES_DB:-postgres}" <<SQL
do \$\$
begin
  if not exists (select 1 from pg_roles where rolname = 'demolition_watch_app') then
    create role demolition_watch_app login password '${app_password}';
  end if;
end
\$\$;

-- The runtime role may use the schema but never create objects in it.
revoke create on schema public from public;
grant usage on schema public to demolition_watch_app;

-- Tables and sequences created later by the owner are usable at runtime.
alter default privileges in schema public
  grant select, insert, update, delete on tables to demolition_watch_app;
alter default privileges in schema public
  grant usage, select on sequences to demolition_watch_app;
SQL
