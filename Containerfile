# The Poros image: the locked dependencies and the code. It holds no settings and no secret, and
# .containerignore lets only the files that are copied here into the build.
FROM docker.io/library/python:3.13-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /build
COPY pyproject.toml uv.lock ./
ENV UV_PROJECT_ENVIRONMENT=/opt/poros
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md LICENSE ./
COPY poros poros
RUN uv sync --frozen --no-dev --no-editable

FROM docker.io/library/python:3.13-slim-trixie
# compose.yml maps this number to the account that owns the archive, so change both together.
RUN useradd --uid 1000 --create-home poros
COPY --from=build /opt/poros /opt/poros
# Unbuffered, so that a task's log shows each line as it is printed.
ENV PATH=/opt/poros/bin:$PATH PYTHONUNBUFFERED=1 POROS_ARCHIVE_DIR=/archive
USER poros
WORKDIR /home/poros
ENTRYPOINT ["poros"]
