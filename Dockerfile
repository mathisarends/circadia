FROM ghcr.io/astral-sh/uv:0.9.2 AS uv
FROM python:3.13-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY backend/pyproject.toml backend/
COPY engine/pyproject.toml engine/
ARG CIRCADIA_EXTRAS="--all-extras"
RUN uv sync --locked --package circadia --no-dev --no-install-workspace $CIRCADIA_EXTRAS
COPY engine/src/circadia engine/src/circadia
RUN uv sync --locked --package circadia --no-dev --no-editable $CIRCADIA_EXTRAS

FROM python:3.13-slim AS engine
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
USER 10001:10001
COPY --from=build /app/.venv /app/.venv
COPY config/circadia.schema.json config/circadia.yml config/ambient.yml config/climate.yml config/
ENTRYPOINT ["/app/.venv/bin/circadia"]
CMD ["run", "--simulate-lights"]
