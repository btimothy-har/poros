# --locked fails when uv.lock no longer matches pyproject.toml.
RUN := uv run --locked

# uv reads .env when there is one. A variable that is already set wins over it.
ifneq ($(wildcard .env),)
export UV_ENV_FILE := .env
endif

.PHONY: check format lint imports types django-check test stores

check: format lint imports types django-check test

format:
	$(RUN) ruff format --check

lint:
	$(RUN) ruff check

imports:
	$(RUN) lint-imports

types:
	$(RUN) mypy

django-check:
	$(RUN) poros check

test:
	$(RUN) pytest

# Other working copies may be using the stores, so running ones are left as they are.
# The images are public, so an empty login file spares podman this machine's registry logins,
# which stop it when a helper that they name is missing.
stores:
	@mkdir -p var && echo '{}' > var/no-registry-logins.json
	REGISTRY_AUTH_FILE=var/no-registry-logins.json podman compose --file compose.stores.yml up --detach --no-recreate --wait
