# Contributing

Open an issue for bugs and ideas. For larger changes, please discuss the approach there first.

## Setup

Install [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv sync --locked
```

## Where things live

The uv workspace has two packages. The engine runs independently with a YAML
file. Installing the server adds the `api` command through the Python entry point
group `circadia.commands`. The server depends on the engine for configuration,
simulation and device protocols. Live room requests go over MQTT.

Run these from the repository root to use the engine on its own.

```sh
uv run --locked --package ambient-light-engine --no-dev circadia check
uv run --locked --package ambient-light-engine --no-dev circadia replay examples/hallway.jsonl
```

| Path | Purpose |
| --- | --- |
| [domain.py](engine/circadia/domain.py) | Lighting rules, without I/O |
| [application.py](engine/circadia/application.py) | Queues events per room and handles them one at a time, so a slow light only delays its own room. Records a light as changed only after the write succeeds. |
| [config](engine/circadia/config) | Layout of the YAML file, error messages with line numbers, and `resolve.py`, which turns each room with its defaults into one policy |
| [files.py](engine/circadia/files.py) | Changes single entries of the file. Keeps comments and saves only a valid result. |
| [reconcile.py](engine/circadia/reconcile.py), [onboarding.py](engine/circadia/onboarding.py) | Compare the rooms with the hardware for `sync`, and draft the file for `init` |
| [overview.py](engine/circadia/overview.py) | Everything that applies to a room, for `show` |
| [adapters](engine/circadia/adapters) | Zigbee2MQTT (z2mify), MQTT (aiomqtt) and Hue (hueify) |
| [simulation](engine/circadia/simulation) | Stand-ins for running without hardware |
| [wiring.py](engine/circadia/wiring.py) | Dependency injection with Dishka |
| [runtime.py](engine/circadia/runtime.py), [replay.py](engine/circadia/replay.py) | Live service and offline replay |
| [api](server/circadia_server/api), [home_view.py](server/circadia_server/home_view.py), [home_control.py](server/circadia_server/home_control.py), [floorplan.py](server/circadia_server/floorplan.py) | The [live API](docs/api.md) for the floor plan and other screens |

The Zigbee adapter follows the configured sensors through z2mify on a connection of its own. Live operation and replay use `StateReported.reading()` for the values in each message and `contains()` to distinguish invalid readings from missing ones. A repeated movement restarts the countdown. A message with only a light level leaves the countdown alone. Retained readings are skipped.

The synchronous Zigbee handler queues each report in the inbox of its room. Every half second the service awaits `z2m.sync()` before calling `inbox.tick()`. Reports preceding the broker echo are then queued, even under continuous traffic. Rooms with pending work skip that check. The MQTT adapter queues requests in the same inboxes.

The Hue adapter checks intermediate brightness, white temperature and color against the expected fade progress. The target remains eligible for acknowledgement for another three seconds. Verify real bridge feedback before relying on long fades.

It follows lights and their Zigbee connectivity through a single hueify watch, because a lamp's startup reports only make sense after its connectivity change. Each time the event stream drops, it subscribes again first and reads the current state once the stream is back. Tests run the real hueify client against [hue_bridge.py](engine/tests/hue_bridge.py), which serves REST and the event stream in memory.

## Configuration format

A room combines its equipment ([home.py](engine/circadia/config/home.py)) with its behavior
([behavior.py](engine/circadia/config/behavior.py)). `defaults` only takes behavior. Keep one way
to write each thing: no second name for a key, no shorthand next to a long form, no bare
numbers for durations. Error messages say what to write instead.

After changing the models, refresh the checked-in editor schema in a UTF-8 shell. The
tests compare it with the models.

```sh
uv run circadia schema > config/circadia.schema.json
```

## Frontend

The single frontend lives in [frontend](frontend/). Its [api](frontend/api/)
workspace contains the generated TypeScript client. Change the server and
regenerate the [contracts](contracts/) and client together.


The standalone simulator uses React, TypeScript, Vite and an aiohttp application
that calls the same offline simulation as the CLI. From the project root using Node 24,
run the following commands.

```sh
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run build
uv run --locked python -m circadia_server.dashboard --config config/preview/circadia.yaml
```

Open [localhost:8765](http://localhost:8765) for the built app. For live frontend
changes, keep the Python service running and use `npm --prefix frontend run dev`
in another terminal. Vite proxies `/api` to the local service. The production
image serves the built files and API together. Check the image with
`docker compose build dashboard`.

## Checks

Add tests for behavior changes and run everything before opening a pull request:

```sh
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked smelt check --fail-on warning
uv run --locked ty check
uv run --locked --directory engine pylint --rcfile ../pyproject.toml circadia
uv run --locked --directory server pylint --rcfile ../pyproject.toml circadia_server
uv run --locked pytest --cov=circadia --cov=circadia_server --cov-report=term-missing
uv run --locked fastapi-canon generate --check --diff
uv build --all-packages
```

Run Pylint from each package directory so it identifies local imports consistently
regardless of the checkout folder's name. Both packages use the root configuration.

CI runs these checks and builds the container images. After changing the API, regenerate its client with `uv run --locked fastapi-canon generate`. The broker integration test uses Mosquitto if installed and aMQTT otherwise.

[smelt.yml](smelt.yml) defines the layer boundaries and code rules. Use `uv run --locked smelt explain <rule>` to look up a finding. To install the optional Codex skill, run `uv run --locked smelt skill install`, adding `--force` after a Smelt upgrade.

Never commit credentials, network keys or private device data. `.env` and `local/` are ignored by Git. Remove private data from recordings before using them as fixtures.

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
