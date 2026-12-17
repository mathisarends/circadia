# Circadia

**Presence-aware lighting that follows the time of day.**

Circadia is a small Python service for your home network. It reads Zigbee motion and presence sensors through [Zigbee2MQTT](https://www.zigbee2mqtt.io/), with [z2mify](https://github.com/mathisarends/z2mify), and controls Philips Hue lights. When you enter a room that isn't bright enough, it turns on the scene scheduled for that time of day. When you leave, it turns the lights off.

The [engine](engine/) runs from YAML on its own. Add the [server](server/) for
the [live API](docs/api.md) or use the [frontend](frontend/) to preview a day
without hardware.

## How it works

```mermaid
flowchart LR
    sensors[Zigbee sensors] --> z2m[Zigbee2MQTT]
    z2m --> mqtt[MQTT broker]
    mqtt <--> circadia[Circadia]
    circadia <--> hue[Hue Bridge]
    hue <--> lights[Lights]
```

| When | Circadia |
| --- | --- |
| Someone enters | Turns on the scheduled scene, unless there is enough daylight. |
| Someone stays | Keeps the light on while a presence sensor detects them. With motion sensors only, each movement restarts the countdown. |
| The schedule changes | Switches a lit, occupied room to the next scene. |
| You get up in the morning | An optional ramp starts the first visit of the day with the light of the night and brightens it over a few minutes. |
| A TV, desk or bedtime routine reports a state | An optional room mode lasts until release, expiry or the end of the visit. |
| Clouds or blinds change the daylight | An independent sensor can gradually adjust brightness and white temperature. |
| Two people use different parts of a room | Optional rules light the sofa or the table. The room schedule covers the other lamps. |
| The room is empty | Turns the light off after a timeout. A room can dim the lamps first, so that any movement brings the light back in time. |
| You change one lamp in Hue | Keeps that lamp as you set it while the other lamps follow the plan. Vacancy or an optional duration releases it. |
| You switch off the room in Hue | Keeps it dark during the visit. The next visit follows the current plan. |
| A lamp loses power and Hue reports it back online | Rechecks the room after the lamps settle. A manual choice still has priority. |
| A sensor goes offline | Another online detector can still light the room. A missing presence sensor blocks automatic lights-out. |
| The Zigbee bridge goes offline | Cancels shutdown timers. After recovery the room needs fresh evidence of vacancy from its presence sensors. |
| You light a room known to be empty | Allows at least the longer of `turn_off_after` and `pause_for` for the manual choice. |
| You move a lamp, replace a sensor or rename a room | `circadia sync` compares your rooms with Hue and Zigbee2MQTT and proposes the changes. The running service adopts them without a restart. |

The rules live in one synchronous function, `decide` in [decision.py](engine/src/circadia/domain/decision.py): current state and event in, next state and light command out. The live service and the offline replay both use it.

## Try it without hardware

You need [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv run --locked --package ambient-light-engine --no-dev circadia replay examples/hallway.jsonl
```

This replays a hallway visit with simulated lights and a virtual clock. The light turns on when someone enters at 1 s, stays on when they move again at 12 s, and turns off 30 seconds later. Use `--start` to run it at another time of day, or [write your own recording](docs/replay.md).

## Preview a day at home

Open the **light simulator** at [localhost:8765](http://localhost:8765) after starting the optional dashboard.
It runs on its own, without a broker, credentials or hardware.

```sh
docker run --rm -p 127.0.0.1:8765:8765 ghcr.io/mathisarends/circadia-dashboard
```

From a checkout, use `docker compose up -d --build dashboard` instead.

Drag the time slider, press play or select a change in **Tagesplan**. Each instant
compares a fresh visit in every room. Daylight is an independent input. Try 90 lx at
21:30 with the [four-room example](config/preview/circadia.yaml). Only the living room and
kitchen should light up. Select a room to see why. The images illustrate the mood,
while the values show the simulated lighting commands. No commands reach real lamps.

Set `CIRCADIA_CONFIG_DIR` in `.env` to the folder with your own `circadia.yaml`. The
dashboard and engine then use the same file. Without it, the dashboard uses the
four-room example and the engine `config/circadia.yaml`. After editing the file,
run `docker compose up -d --force-recreate dashboard` to reload it. To include
the dashboard when starting the other services, use `docker compose --profile dashboard up -d --build`.
The dashboard binds to loopback by default and has no authentication.

The simulation uses the first motion detector by address, or a presence sensor
if the room has no motion detector. Visits start with the lights off. For timeouts,
overrides and sequences across a visit, use [replay](docs/replay.md).

### From the command line

[The ambient example](config/ambient.yaml) has a different light for each lamp, local sunset and a movie mode. These commands work offline:

```sh
uv run circadia --config config/ambient.yaml check
uv run circadia --config config/ambient.yaml show wohnzimmer --date 2026-12-12
uv run circadia --config config/ambient.yaml simulate wohnzimmer --motion --at 20:30 --lux 12
uv run circadia --config config/ambient.yaml simulate wohnzimmer --presence --at 20:30 --mode movie --json
uv run circadia --config config/ambient.yaml simulate flur --motion --at 23:30 --lux 4
```

The [switch replay](docs/replay.md#try-both-kinds-of-switch) demonstrates a manual Hue off, a wall switch cutting power and a second visit after the night phase begins.

Try [two people sharing a ceiling lamp](docs/replay.md#two-people-in-one-room) with the
[zone example](config/zones.yaml). The sofa gets reading light after ten seconds.
The dining table takes priority for the ceiling lamp while someone sits there.

```sh
uv run circadia --config config/zones.yaml check
uv run circadia --config config/zones.yaml replay examples/zones.jsonl --start 2026-12-12T20:00:00+01:00
```

Try [playback, a missing stop signal and changing daylight](docs/replay.md#external-modes-and-changing-daylight)
with the [studio example](config/adaptive.yaml). Both recordings run offline.

```sh
uv run circadia --config config/adaptive.yaml replay examples/context.jsonl --start 2026-12-12T20:00:00+01:00
uv run circadia --config config/adaptive.yaml replay examples/daylight.jsonl --start 2026-12-12T20:00:00+01:00
```

## Configure your rooms

Your home is one YAML file. Each room says what is in it and how it behaves.

```yaml
timezone: Europe/Berlin

scenes:                         # both values run from 0 to 100
  bright: {brightness: 85, warmth: 20}
  warm: {brightness: 45, warmth: 63}

defaults:                       # every room follows this unless it says otherwise
  schedule:
    06:30: bright
    18:30: warm

rooms:
  hallway:
    name: Hallway
    dark_below_lux: 80          # circadia calibrate measures this for you
    lamps:
      ceiling: {hue: Hallway Ceiling}          # the name in the Hue app
    sensors:
      door: {zigbee: hallway/door, detects: motion}   # the name in Zigbee2MQTT

    turn_off_after: 30s

ids:                            # circadia init and sync keep this list
  hue_lamps:
    Hallway Ceiling: 00000000-0000-4000-8000-000000000001
  zigbee:
    hallway/door: "0x0000000000000001"
```

Already have Hue rooms and paired Zigbee sensors? Let Circadia write this file. Set
the MQTT and Hue credentials in a private `.env` file as described in
[first setup](docs/configuration.md#generate-the-file). The following commands
read your inventory, ask you to review the suggested sensor assignments and create
a new file. They never send lighting commands.

```sh
uv run --env-file .env circadia init --interactive --output local/home/circadia.yaml
uv run circadia --config local/home/circadia.yaml check
uv run --env-file .env circadia --config local/home/circadia.yaml run --simulate-lights
```

For a hardware-free preview, run `uv run circadia init --inventory examples/inventory.json`.

After a new lamp, a moved sensor or a renamed room,
[compare your rooms with the hardware](docs/configuration.md#keep-up-with-your-hardware)
and accept what fits.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml sync
```

When the daylight in a room reaches the point where you'd like the lights to come on,
[calibrate that room](docs/configuration.md#calibrate-daylight) from a second terminal.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml calibrate wohnzimmer
```

To write the file by hand, start from [config/circadia.yaml](config/circadia.yaml).
`check` finds mistakes and suggests fixes, `show hallway` prints everything that
applies to a room. Scenes per lamp, Hue scenes, modes and rules for parts of a room are
covered in the [configuration guide](docs/configuration.md).

## Run it

Every [release](https://github.com/mathisarends/circadia/releases) comes with Docker images
for PCs and the Raspberry Pi. To run one without cloning this repository,
[follow the Docker guide](docs/docker.md). `circadia --version` shows what you run.

The commands below use a checkout.

To keep a local event timeline, count quick returns after lights-out or replay a day
from your home, enable [event history](docs/history.md). Recording is off by default.

Copy `.env.example` to `.env` and set `MQTT_USERNAME` and `MQTT_PASSWORD`. The broker defaults to `localhost:1883`; set `MQTT_HOST` and `MQTT_PORT` to change it. Start with simulated lights:

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml run --simulate-lights
```

To control real lights, also set `HUE_BRIDGE_IP` and `HUE_APP_KEY` and drop `--simulate-lights`.

With the broker available, run `uv run --env-file .env circadia discover --hue` to list hardware and `uv run --env-file .env circadia --config local/home/circadia.yaml explain hallway` to inspect a running room. Both support `--json`. For a full setup with Docker Compose, follow the [Raspberry Pi guide](docs/raspberry-pi.md). To read room states or send requests from another client, see the [MQTT reference](docs/mqtt.md). To follow the home live on several screens, start the [live API](docs/api.md).

> [!NOTE]
> Manual-change detection and response times still need to be verified on physical lights.

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
