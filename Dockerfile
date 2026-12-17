FROM ghcr.io/astral-sh/uv:0.9.2 AS uv
FROM python:3.13-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
COPY engine/pyproject.toml engine/
COPY server/pyproject.toml server/
RUN uv sync --locked --package ambient-light-engine --no-dev --no-install-workspace
COPY engine/src/circadia engine/src/circadia
RUN uv sync --locked --package ambient-light-engine --no-dev --no-editable

FROM build AS server-build
COPY server/src/server server/src/server
RUN uv sync --locked --package circadia-server --no-dev --no-editable

# The built files are the same on every architecture, so skip emulation here.
FROM --platform=$BUILDPLATFORM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
COPY frontend/api/package.json api/
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
USER 10001:10001

FROM runtime AS dashboard
COPY --from=server-build /app/.venv /app/.venv
COPY --from=frontend /frontend/dist frontend/dist
COPY config/preview/circadia.yaml config/preview/
ENTRYPOINT ["/app/.venv/bin/circadia-server", "--host", "0.0.0.0"]

FROM runtime AS api
COPY --from=server-build /app/.venv /app/.venv
COPY config/circadia.schema.json config/circadia.yaml config/
EXPOSE 8780
ENTRYPOINT ["/app/.venv/bin/circadia"]
# The configuration stays read-only. Only the floor plan is written, to its own folder.
CMD ["api", "--host", "0.0.0.0", "--floorplan", "/app/data/floorplan.yaml"]

FROM runtime AS engine
COPY --from=build /app/.venv /app/.venv
COPY config/circadia.schema.json config/circadia.yaml config/ambient.yaml config/
ENTRYPOINT ["/app/.venv/bin/circadia"]
CMD ["run", "--simulate-lights"]
