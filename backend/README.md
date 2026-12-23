# Backend

The HTTP API that keeps the home a Circadia frontend shows: rooms, doors, lamps, sensors and the
light at each time of day. It does not talk to the engine or to real lamps yet. The structure
follows feature slices on [fastapi-canon](https://github.com/mathisarends/fastapi-canon).

## Run it

Run every command from the repository root. The first one creates or updates the SQLite file.

```sh
uv run --locked fastapi-canon db --config backend/pyproject.toml upgrade head
uv run --locked uvicorn backend.main:app
```

| Route | Purpose |
| --- | --- |
| `GET /api/v1/home` | The saved home, or `404 home_not_found` before the first save |
| `PUT /api/v1/home` | Replaces the whole home |
| `GET /health`, `GET /readiness` | Whether the process runs and reaches its database |

The API has no login. Keep it on `127.0.0.1` or in a network you trust.

| Variable | Default |
| --- | --- |
| `BACKEND_DB_URI` | `sqlite+aiosqlite:///backend.db`, relative to the current folder |
| `BACKEND_FRONTEND_BASE_URL` | `http://127.0.0.1:5173`, the only origin a browser may call from |
| `BACKEND_LOG_LEVEL` | `INFO` |

## Where things live

| Path in `src/backend` | Purpose |
| --- | --- |
| `app.py` | Assembles the features into one FastAPI app |
| `features/<name>/domain` | Types, rules and repository interfaces |
| `features/<name>/application` | Use cases |
| `features/<name>/infrastructure` | Tables, repositories and dependency injection |
| `features/<name>/presentation` | Routes, wire models, error mappings |
| `platform` | Technology that features share, such as the database |
| `presentation` | The base class of all wire models, with camelCase names |

A home is saved as one JSON document, because the frontend always sends all of it.
[smelt.yml](smelt.yml) checks the layers and keeps features from importing each other.
Tests mirror the source folders, and fakes for ports live in `tests/support/doubles`.

## Change the API or a table

Commit the regenerated contract in [`schema`](../schema/openapi.json) with the code.

```sh
uv run --locked fastapi-canon contracts export --app backend.main:app --output-dir schema
uv run --locked fastapi-canon db --config backend/pyproject.toml revision --autogenerate -m "add a table"
```
