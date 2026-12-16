FROM ghcr.io/astral-sh/uv:0.9.2 AS uv
FROM python:3.13-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY circadia ./circadia
RUN uv sync --locked --no-dev --no-editable

FROM node:24-slim AS frontend
WORKDIR /dashboard
COPY dashboard/package*.json ./
RUN npm ci --no-audit --no-fund
COPY dashboard/index.html dashboard/tsconfig.json ./
COPY dashboard/src/ src/
RUN npm run build

FROM build AS dashboard-build
RUN uv sync --locked --no-dev --no-editable --extra dashboard

FROM build AS api-build
RUN uv sync --locked --no-dev --no-editable --extra api

FROM python:3.13-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001:10001

FROM runtime AS dashboard
COPY --from=dashboard-build /app/.venv /app/.venv
COPY --from=frontend /dashboard/dist dashboard/dist
ENTRYPOINT ["/app/.venv/bin/python", "-m", "circadia.dashboard", "--host", "0.0.0.0"]

FROM runtime AS api
COPY --from=api-build /app/.venv /app/.venv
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
