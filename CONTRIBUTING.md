# Contributing

Open an issue for bugs and ideas. Discuss larger changes there first.

## Setup

Install [uv](https://docs.astral.sh/uv/), then:

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv sync --locked
```

Setup includes both extras. If the CLI disappears after upgrading from
`ambient-light-engine`, run `uv sync --locked --reinstall-package circadia`.

## Where things live

The [backend](backend/README.md) edits homes and simulates lamps for the frontend.
Try the [engine](engine/) CLI offline from the repository root.

```sh
uv run --locked --package circadia --no-dev circadia check
uv run --locked --package circadia --no-dev circadia replay examples/hallway.jsonl
```

| Path | Purpose |
| --- | --- |
| [domain/decision.py](engine/src/circadia/domain/decision.py) | Lighting rules, without I/O |
| [application.py](engine/src/circadia/application.py) | Queues events per room and handles them one at a time, so a slow light only delays its own room. Records a light as changed only after the write succeeds. |
| [config](engine/src/circadia/config) | Layout of the YAML file, error messages with line numbers, and `resolve.py`, which turns each room with its defaults into one policy |
| [files.py](engine/src/circadia/files.py) | Changes single entries of the file. Keeps comments and saves only a valid result. |
| [reconcile.py](engine/src/circadia/reconcile.py), [onboarding.py](engine/src/circadia/onboarding.py) | Compare the rooms with the hardware for `sync`, and draft the file for `init` |
| [overview.py](engine/src/circadia/overview.py) | Everything that applies to a room, for `show` |
| [adapters](engine/src/circadia/adapters) | Zigbee2MQTT (z2mify), MQTT (aiomqtt) and Hue (hueify) |
| [offline.py](engine/src/circadia/adapters/offline.py) | Stand-ins for running without hardware |
| [wiring.py](engine/src/circadia/wiring.py) | Dependency injection with Dishka |
| [runtime.py](engine/src/circadia/runtime.py), [replay.py](engine/src/circadia/replay.py) | Live service and offline replay |

The Zigbee adapter follows the configured sensors through z2mify on a connection of its own. Live operation and replay use `StateReported.reading()` for the values in each message and `contains()` to distinguish invalid readings from missing ones. A repeated movement restarts the countdown. A message with only a light level leaves the countdown alone. Retained readings are skipped.

The synchronous Zigbee handler queues each report in the inbox of its room. Every half second the service awaits `z2m.sync()` before calling `inbox.tick()`. Reports preceding the broker echo are then queued, even under continuous traffic. Rooms with pending work skip that check. The MQTT adapter queues requests in the same inboxes.

The Hue adapter checks intermediate brightness, white temperature and color against the expected fade progress. The target remains eligible for acknowledgement for another three seconds. Verify real bridge feedback before relying on long fades.

It follows lights and their Zigbee connectivity through a single hueify watch, because a lamp's startup reports only make sense after its connectivity change. Each time the event stream drops, it subscribes again first and reads the current state once the stream is back. Tests run the real hueify client against [hue_bridge.py](engine/tests/hue_bridge.py), which serves REST and the event stream in memory.

## Configuration format

A room combines its equipment ([home.py](engine/src/circadia/config/home.py)) with its behavior
([behavior.py](engine/src/circadia/config/behavior.py)). `defaults` only takes behavior.
A generated home has a `hardware` block and lists sensors by name. An explicit home keeps
equipment maps inside each room. Keep one representation per file. Both layouts resolve
to the same room model. Keep key names unique and require units for durations.

After changing the models, refresh the checked-in editor schema in a UTF-8 shell. The
tests compare it with the models.

```sh
uv run circadia schema > config/circadia.schema.json
```

Do the same for [backend/.env.example](backend/.env.example) after changing the
backend's settings:

```sh
uv run fastapi-canon settings export backend.app:create_application > backend/.env.example
```

## Checks

Add tests for behavior changes and run everything before opening a pull request:

```sh
uv run --locked smelt policy check --active
uv run --locked ruff check --no-fix --no-fix-only
uv run --locked ruff format --check
uv run --locked smelt check
uv run --locked ty check
uv run --locked --directory engine pylint --rcfile ../pyproject.toml src/circadia
uv run --locked --directory backend pylint --rcfile ../pyproject.toml --disable duplicate-code src/backend
uv run --locked pytest --cov=engine/src/circadia --cov-report=term-missing
uv run --locked pytest backend/tests --cov=backend/src/backend --cov-report=term-missing
uv run --locked fastapi-canon check composition --fail-on warning --require-complete
uv run --locked fastapi-canon check errors
uv run --locked fastapi-canon check structure --require-complete
uv run --locked fastapi-canon generate --check --diff
uv build --all-packages
```

Run Pylint from the package directory so it identifies local imports
regardless of the checkout folder's name.

CI runs these checks and builds the engine image. The broker integration test uses Mosquitto if installed and aMQTT otherwise.

The settings extend the shared [Smelt Policy](https://github.com/mathisarends/smelt/blob/v0.42.0/docs/policy.md). After upgrades, renew [.smelt/base.yml](.smelt/base.yml) with `uv run smelt policy sync`, not by hand. The project owns the Ruff settings in [.smelt/ruff.toml](.smelt/ruff.toml).

[smelt.yml](smelt.yml) defines which modules may import each library. [backend/smelt.yml](backend/smelt.yml) and [engine/smelt.yml](engine/smelt.yml) define the layers and the libraries each of them may use. The engine also lists where it deviates from the policy, for example with absolute imports. [.smelt/rules](.smelt/rules) holds the project's own rules. They name the modules that may read the system clock, so that a replay decides like the live engine.

Use `uv run --locked smelt explain <rule>` to look up a finding. To install the optional Codex skill, run `uv run --locked smelt skill install`, adding `--force` after a Smelt upgrade.

Never commit credentials, network keys or private device data. `.env` and `local/` are ignored by Git. Remove private data from recordings before using them as fixtures.

For the [frontend](frontend/README.md), install Node.js 24 and run the checks in its README. CI runs them except for the browser tests, which need Chrome on Windows.

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).

## Release

Bump the engine version in a pull request.

```sh
uv version --package circadia 0.2.0
```

Once merged, tag that commit on `main`:

```sh
git switch main && git pull
git tag v0.2.0
git push origin v0.2.0
```

The [release workflow](.github/workflows/release.yml) compares the tag with the version, runs
the checks, publishes the [engine image](docs/docker.md) for `amd64` and `arm64` and creates the
GitHub release with notes from the merged pull requests. A pull request that changes the
Dockerfile or `uv.lock` builds the same image without publishing it.

GHCR creates each new package as private. The first release therefore stops before the
GitHub release and links to the package settings. Make the package public and re-run the
failed job.
