# Pause music when everyone leaves

Circadia uses [Sonosify](https://github.com/mathisarends/sonosify) on the
local network. The FRITZ!Box supplies the same phone status that heating
uses. You can use Sonos without configuring any thermostats.

For read-only [music history](playback.md), configure `sonos.rooms` and the
timeline. You can use those settings on their own or together with departure pauses.

## Choose the rooms

List the visible Sonos rooms and their current group coordinators. This
only reads the speakers and works before you configure your home.

```sh
uv run circadia sonos
```

If multicast discovery cannot reach your speakers, for example in Docker,
run `uv run circadia sonos --speaker-ip 192.168.1.42` with the address of
one speaker. Set `speaker_ip` to that address below and reserve it in your
router. Otherwise omit the line.

Add these top-level entries to your existing `circadia.yml`. Use the device
names from the FRITZ!Box and the exact room names from Sonos.

```yaml
presence:
  devices: [Phone, Second phone]
sonos:
  pause_on_leave: [Wohnzimmer, Küche]
  after: 2m
  speaker_ip: 192.168.1.42
```

Set `FRITZ_USERNAME` and `FRITZ_PASSWORD` in the engine environment.
`FRITZ_HOST` defaults to `fritz.box`. The [hardware Compose file](../compose.hardware.yml)
passes these values through from your private `.env`.

## Try a departure

Start with `uv run circadia run --simulate-lights`. Connect a tracked phone,
play music and disconnect all tracked phones. Look for `sonos_would_pause`
in the log. Use `presence_unknown` to diagnose missing phones or router
access and `sonos_unavailable` to diagnose network or name problems.

Enable real pauses with `uv run circadia run --control-sonos`. In Compose,
add `--control-sonos` to the engine's `run` command, keeping any other flags.

Circadia checks the router about every 30 seconds. After seeing someone
home, it waits until every phone has been reported away for `after`
(default two minutes). This delay is independent of heating's
`presence.away_after`. An unknown reading or a returning phone cancels the
countdown. Include everyone who should keep music playing. Switching off
Wi-Fi can look like leaving, and the router can take time to detect it.

On departure, each selected room's **whole current group** pauses once,
even if only one member is listed. Circadia skips idle players, TV,
line-in and missing track sources. It never changes volume or grouping
and never restarts playback on return.
