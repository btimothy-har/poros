# The tools run in core/, where their settings are. --locked fails when uv.lock no longer matches
# pyproject.toml.
RUN := uv run --locked --directory core

# uv reads .env when there is one. A variable that is already set wins over it. The path starts in
# core/, and is not a full one, because uv splits this variable at spaces.
ifneq ($(wildcard .env),)
export UV_ENV_FILE := ../.env
endif

# Airflow's DAGs and dbt's script have no settings of their own, so ruff checks them with core's.
CHECKED := --config pyproject.toml . ../airflow ../dbt

.PHONY: check format lint imports types django-check trade test api stores dbt

check: format lint imports types django-check trade test

format:
	$(RUN) ruff format --check $(CHECKED)

lint:
	$(RUN) ruff check $(CHECKED)

imports:
	$(RUN) lint-imports

types:
	$(RUN) mypy

django-check:
	$(RUN) poros check

# The engine's format, lints and tests. It compiles against trade/api.json.
trade:
	cd trade && cargo fmt --check
	cd trade && cargo clippy --quiet --locked --all-targets -- --deny warnings
	cd trade && cargo test --quiet --locked

test:
	$(RUN) pytest

# Writes the API's description again after a change to core/poros/trading/api.py. The engine's types
# are made from it.
api:
	$(RUN) poros describe > trade/api.json.new
	mv trade/api.json.new trade/api.json

# Other working copies may be using the stores, so running ones are left as they are.
# The images are public, so an empty login file spares podman this machine's registry logins,
# which stop it when a helper that they name is missing.
stores:
	@mkdir -p var && echo '{}' > var/no-registry-logins.json
	REGISTRY_AUTH_FILE=var/no-registry-logins.json podman compose --file compose.stores.yml up --detach --no-recreate --wait

# Builds the models and tests them, or gives dbt another command, as DBT="build --full-refresh".
# Without DO_NOT_TRACK dbt reports each run to its makers, and no setting in the project stops it.
# It never gets .env, which holds keys that dbt has no use for. The address comes from the shell, or is
# the local store's.
DBT ?= build
dbt: export DO_NOT_TRACK := 1
dbt: export POROS_CLICKHOUSE_URL ?= http://poros:poros@127.0.0.1:18123/poros
dbt:
	uv run --no-env-file --locked --directory dbt dbt $(DBT)
