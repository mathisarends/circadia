# 💡 Circadia

![CI](https://github.com/mathisarends/circadia/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.13-blue)
![License](https://img.shields.io/badge/license-MIT-informational)

Circadia controls Philips Hue lights using motion and presence sensors from
[Zigbee2MQTT](https://www.zigbee2mqtt.io/). Walk into the hallway after dinner
and you get warm light. After midnight, you get a dim night light. In bright
daylight, the lamps stay off.

![A motion sensor turns on the light as someone enters the study. A presence sensor keeps it on while they sit still at the desk.](docs/study.webp)

## Quickstart

With [uv](https://docs.astral.sh/uv/), you can try the [example home](config/circadia.yml)
without hardware. Simulate someone walking into the hallway at 20:30.

```sh
git clone https://github.com/mathisarends/circadia.git
cd circadia
uv run circadia simulate hallway --motion --at 20:30 --lux 24
```

```text
Apply scene             warm
Daylight                24.0 lx (threshold 150 lx)
The room is occupied. Follow the schedule.
```

Try `--at 23:30` for the night light or `--lux 200` to see the lamps stay off.

## Install in another Python project

The base package includes Hue lighting and room occupancy from motion and
presence sensors. Circadia isn't published on PyPI yet. From a Python 3.13
project next to the `circadia` checkout, choose one command.

```sh
uv add ../circadia/engine                                # circadia
uv add ../circadia/engine --extra fritzbox               # circadia[fritzbox]
uv add ../circadia/engine --extra sonos                  # circadia[sonos]
uv add ../circadia/engine --extra fritzbox --extra sonos # circadia[fritzbox,sonos]
```

Use `fritzbox` to track phones on the home network and `sonos` to discover
speakers with `uv run circadia sonos`. [Pausing music when everyone leaves](docs/sonos.md)
needs both. If you're upgrading from `ambient-light-engine`, run
`uv remove ambient-light-engine` first. The CLI and Python imports stay the same.

## Set a schedule

Each scene sets brightness and warmth on a scale of 0 to 100. Rooms share
this schedule unless you give them their own.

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
```

## Tailor the lights to each room

- **Hallway** — With the [hallway profile](docs/configuration.md#manage-a-generated-home),
  the lights go out 30 seconds after the last movement.
- **Study** — A [presence sensor](docs/configuration.md#rooms-lamps-and-sensors)
  keeps the desk lamp on while you sit still.
- **Living room** — In [movie mode](config/ambient.yml), only the lamp behind
  the TV stays on, at 10% brightness.

## Air a room when it helps

The [climate example](config/climate.yml) pairs a temperature and humidity
sensor with the motion sensor. When someone enters a humid room and the
outdoor air is drier, the lights pulse twice. Try this winter visit offline.

```sh
uv run --locked circadia --config config/climate.yml replay examples/climate.jsonl
```

See [room climate](docs/configuration.md#room-climate) for weather access,
the optional radiator settings and the limits of temperature-based detection.

## Pause music when everyone leaves

[Connect Sonos](docs/sonos.md) to pause music once all tracked phones have
left the FRITZ!Box network. Run `uv run circadia sonos` to see the rooms and
their groups. Returning home leaves playback paused.

## Connect your lights

Circadia runs on your home network. You'll need a Hue Bridge, Zigbee2MQTT
and an MQTT broker. The [setup guide](docs/configuration.md#generate-the-file)
walks you through pairing, matching sensors to rooms and testing with
simulated lights. For a ready-to-run image, see [Docker](docs/docker.md)
or the [Raspberry Pi guide](docs/raspberry-pi.md).

> [!NOTE]
> Manual change detection and response times still need testing on physical lights.

[Configuration](docs/configuration.md) · [Replay](docs/replay.md) · [Home timeline](docs/timeline.md) · [MQTT API](docs/mqtt.md) · [Home context](docs/home-context.md) · [Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
