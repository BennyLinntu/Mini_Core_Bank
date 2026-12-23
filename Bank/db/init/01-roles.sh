#!/bin/sh
# Runs once, when the PostgreSQL container starts with an empty volume.
# Creates two logins: the owner runs migrations, the API can only use what it is granted.
set -e

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --set owner_password="${BANK_OWNER_PASSWORD:?}" --set api_password="${BANK_API_PASSWORD:?}" <<'SQL'
CREATE ROLE bank_app NOLOGIN;
CREATE ROLE bank_readonly NOLOGIN;
CREATE ROLE bank_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE bank_api LOGIN PASSWORD :'api_password' IN ROLE bank_app;
CREATE DATABASE bank OWNER bank_owner;
REVOKE CONNECT ON DATABASE bank FROM PUBLIC;
GRANT CONNECT ON DATABASE bank TO bank_app, bank_readonly;
SQL
