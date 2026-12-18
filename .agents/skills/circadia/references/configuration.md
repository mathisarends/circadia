# Room settings

New files use Hue room names and lists of Zigbee2MQTT names. The CLI manages
`hardware`, `ids` and ignored device IDs. Use assign, move, ignore and sync for
equipment. Older files use per-room equipment maps. Keep their format.

Choose a profile when the room use is known. Hallway uses 30 seconds, kitchen
3 minutes, bedroom and bathroom 5 minutes, living 10 minutes and office 15 minutes.
Use lowercase English keys. An explicit room timeout wins over the profile,
which wins over defaults. Profiles only set the timeout.

In a generated file, bright, cosy and dim are built in. Keep existing phase
names when editing schedules. Set room-specific changes on the room. Keep
the hardware block and save the complete file atomically.

Verify with these subcommands after the config path.

```sh
check --json
show wohnzimmer --json
simulate wohnzimmer --presence --at 20:30 --lux 12 --json
```

Use `--motion` for motion detectors. Compare the chosen scene and lamps with
the request and try a bright reading for daylight-sensitive rooms.
