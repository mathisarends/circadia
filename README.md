# 💡 Circadia

![CI](https://github.com/mathisarends/circadia/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-informational)

Circadia controls your Philips Hue lights using motion and presence sensors
from [Zigbee2MQTT](https://www.zigbee2mqtt.io/). Walk into the hallway after
dinner and you get warm light. After midnight, the same movement brings up
a dim night light. In bright daylight, the lamps stay off.

## Quickstart

You'll need [uv](https://docs.astral.sh/uv/). Simulate a visit to the hallway
at 20:30 with a sensor reading of 24 lux. This works offline without hardware.

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv sync --locked
uv run circadia simulate hallway --motion --at 20:30 --lux 24 --date 2026-12-12
```

```text
hallway  /  2026-12-12T20:30:00+01:00
Apply scene             warm
Daylight                24.0 lx (threshold 150 lx)
The room is occupied. Follow the schedule.
```

Change `--at` to `23:30` and Circadia picks `dim`. Keep the original time and
try `--lux 200` to see why it skips the evening scene.

## Choose the light for each time of day

In the [example home](config/circadia.yaml), three scenes cover the whole
day. Brightness and warmth both run from 0 to 100, with warmth ranging
from cool white to warm white.

```yaml
scenes:
  bright: {brightness: 85, warmth: 20}
  warm: {brightness: 45, warmth: 63}
  dim: {brightness: 10, warmth: 87}

defaults:
  schedule:
    06:30: bright
    18:30: warm
    23:00: dim
  turn_off_after: 2m
```

Each room inherits these settings. The hallway only needs 30 seconds, so it
overrides `turn_off_after`. Run `uv run circadia show hallway` to see the
schedule, lamps and sensors together.

If you're still in the room at 23:00, the lights change to `dim`. You can
also [start the evening at sunset](docs/configuration.md#schedule) or
[brighten the lights gradually on your first morning visit](docs/configuration.md#wake-up-slowly).

## Replay a visit

What happens if you walk back through the hallway before the light goes out?
Replay [two motion reports](examples/hallway.jsonl) with a virtual clock.

```sh
uv run circadia replay examples/hallway.jsonl --start 2026-12-12T20:30:00+01:00
```

Replay and the live service use the same [lighting rules](engine/src/circadia/domain/decision.py).
The light comes on 1 second into the recording. At 12 seconds, another
movement restarts the 30-second countdown. The light goes out at 42 seconds.

With a presence sensor, you can sit still. The countdown only starts when
the sensor reports that you've left. If the sensor goes offline, Circadia
[waits for a fresh reading](docs/configuration.md#daylight-and-failures)
before switching off.

## Control individual lamps

In the [living room example](config/ambient.yaml), the evening scene lights
the floor lamp and the lamp behind the TV. Switch to `movie` mode and only
the TV light stays on, at 10% brightness.

```sh
uv run circadia --config config/ambient.yaml simulate wohnzimmer --presence --at 20:30 --lux 12 --mode movie
```

```text
Apply scene             kino
Mode                    movie
Daylight                12.0 lx (threshold 100 lx)
The active mode chooses the scene.
```

You can [link a mode to playback](docs/replay.md#external-modes-and-changing-daylight)
so a short pause keeps the lights low. Or give the sofa and dining table
[separate lighting rules](docs/replay.md#two-people-in-one-room). If both
need the same ceiling lamp, the first matching rule wins.

## Set up your rooms

Circadia can build a home file from your Hue rooms and Zigbee2MQTT sensors.
Try it with the [sample inventory](examples/inventory.json) to see the YAML
it generates.

```sh
uv run circadia init --inventory examples/inventory.json
```

You can edit the rooms at the top of the file and leave the device IDs to
Circadia. For example, add `profile: hallway` to the room called `flur` to
shorten its timeout from two minutes to 30 seconds.

```yaml
rooms:
  flur:
    hue_room: Flur
    dark_below_lux: 100
    profile: hallway
    sensors: [Flur/Tür]
```

See [room profiles and sensor assignments](docs/configuration.md#manage-a-generated-home)
for the other timeouts and how to move a sensor to another room.

## Connect your own lights

Circadia runs on your home network. It reads sensor reports from your MQTT
broker with [z2mify](https://github.com/mathisarends/z2mify) and sends light
commands to your Hue Bridge. To run a [release](https://github.com/mathisarends/circadia/releases)
on a PC or Raspberry Pi, follow the [Docker guide](docs/docker.md). The
commands below use the checkout from the quickstart.

Group your lamps into rooms in Hue and pair your sensors in Zigbee2MQTT.
Copy [.env.example](.env.example) to `.env` and fill in `MQTT_USERNAME`,
`MQTT_PASSWORD`, `HUE_BRIDGE_IP` and `HUE_APP_KEY`. If your broker runs
elsewhere, set `MQTT_HOST` and `MQTT_PORT` too. The
[setup guide](docs/configuration.md#generate-the-file) covers Hue pairing
and MQTT permissions.

Circadia reads your Hue rooms and suggests a room for each sensor. Review
the matches, then try the result with live sensors and simulated lights.

```sh
uv run --env-file .env circadia init --interactive --output local/home/circadia.yaml
uv run circadia --config local/home/circadia.yaml check
uv run --env-file .env circadia --config local/home/circadia.yaml run --simulate-lights
```

To control real lights, stop the service and run the last command again
without `--simulate-lights`.

Turn up a reading lamp in Hue and the other lamps keep following the
schedule. Switch off the whole room and it stays dark for the rest of your
visit. By default, the next visit follows the schedule again. You can
[change how long a manual choice lasts](docs/configuration.md#manual-control-and-wall-switches)
or [replay a visit with a wall switch](docs/replay.md#try-both-kinds-of-switch).

> [!NOTE]
> Manual change detection and response times still need testing on physical lights.

## Fine-tune a room

At dusk, leave the lamps off until you'd like them to come on. With Circadia
running, open a second terminal and replace `hallway` with your room ID.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml explain hallway
uv run --env-file .env circadia --config local/home/circadia.yaml calibrate hallway
```

`explain` shows the latest decision. `calibrate` previews a daylight threshold.
Add `--apply` to [take a new reading and save it](docs/configuration.md#calibrate-daylight).

Wondering why a lamp went out earlier? Enable [local event history](docs/history.md)
to see the last sensor report, Circadia's decision and the response from Hue
together. Recording is off by default.

Moved a lamp or replaced a sensor? [Review the changes](docs/configuration.md#keep-up-with-your-hardware)
and choose which ones to save. The running service picks them up automatically.

```sh
uv run --env-file .env circadia --config local/home/circadia.yaml sync --interactive
```

[Configuration](docs/configuration.md) · [MQTT API](docs/mqtt.md) · [Raspberry Pi setup](docs/raspberry-pi.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
