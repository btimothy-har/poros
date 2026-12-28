#!/bin/sh
# Gives Airflow a database and a user of its own, and shuts that user out of Poros's.
set -eu
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set password="$AIRFLOW_DATABASE_PASSWORD" <<'SQL'
CREATE ROLE airflow LOGIN PASSWORD :'password';
CREATE DATABASE airflow OWNER airflow;
-- Postgres lets every user connect to every database unless told otherwise.
REVOKE ALL ON DATABASE poros FROM PUBLIC;
SQL
