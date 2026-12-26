# Home timeline

## Try a visit without hardware

Run these commands at the repository root. Choose an unused database name.

```sh
uv run --locked circadia timeline kitchen.db --simulate examples/kitchen.jsonl
uv run --locked circadia timeline kitchen.db --after 4
uv run --locked circadia timeline kitchen.db --rebuild
```

The [example](../examples/kitchen.jsonl) starts with movement at 18:02. A detector reports continuous presence until 18:14. The lamp stays on another two minutes. Its brightness changes once by hand. Each line is a version 1 observation with an ID, an offset-aware time, a source and a typed payload. A device name belongs to its room.

Simulation needs a new file. Rebuilding recalculates the projections from retained observations in event time order. Neither operation connects to any devices. The CLI writes one JSON record per line in delivery order. Keep the last sequence to resume. A sequence belongs to one database, even after a rebuild.

When updating an existing timeline, start the updated engine before its readers. For an offline file, run the rebuild command once to bring the projections up to date.

## Record the live home

Set `CIRCADIA_TIMELINE` to a new SQLite file in a private, writable local folder and start `circadia run` as usual. The folder must exist. Without the variable the recorder is off. Keep the database and its WAL files out of source control. The older optional history format is incompatible. The recorder refuses a database belonging to another application.

For Compose, give the engine a writable folder owned by UID 10001, mount it at `/data` and set `CIRCADIA_TIMELINE=/data/home.db` in the service environment. Leave the configuration mount read-only.

- `CIRCADIA_KEEP_DAYS` defaults to 30. The writer keeps the current UTC day and this many complete days, measured from recording time. It prunes during operation, including idle periods. A stopped service does not prune.
- `CIRCADIA_MOTION_SECONDS` defaults to 60. Each motion observation carries this estimate independently of the light's timeout.
- Sensor reports enter the timeline when accepted by the running engine. Hue writes enter after the bridge accepts them. A matching echo adds no second change. A snapshot after connection has unknown origin. An unexpected update follows the engine's manual-change detection and cannot identify the person responsible. Simulated lights never claim a physical write.

SQLite writes run in a worker. Slow or unavailable storage cannot hold up an automation. A bounded queue can drop observations, and a crash can lose a pending batch. Check the log for `timeline_overflow` or `timeline_unavailable`. On recovery the writer records a gap. Restarts, stops and configuration reloads also interrupt continuous observations.

To read recordings from a client or follow the live stream, see the [timeline API](timeline-api.md).

## What a time span means

- `room.visit` begins with movement or a positive presence report. Repeated movement extends the estimate. A presence detector keeps a visit open until the last detector clears. Losing the only detector interrupts the visit and leaves occupancy unknown. The light timer plays no part.
- `light.on` runs from a lamp's first known on state until power goes off. Dimming the lamp does not split this time. A snapshot of an already lit lamp gives an estimated start.
- `lighting.override` follows the engine's room and individual manual choices. Scene and mode changes appear in `lighting.changed`. A simulated light decision carries `simulated=true`.
- `media.playing` covers one continuous track in one room. It includes [Sonos playback](playback.md) at the start of the period. Volume changes keep the period open.

The kitchen trace gives a 720-second visit and 838 seconds of light. Its manual change preserves the previous power state. Each period points back to its starting event and, where available, its ending event. Windows include the lower bound and exclude the upper bound. Period queries return the **whole** overlapping periods.

The current view groups the last observations by room. `climate.measured` contains indoor temperature and humidity. `heating.target` gives the requested temperature and its reason. A valve reports its actual reading and setpoint in `thermostat.reported`.

An idle writer updates a heartbeat once a minute. The recorder keeps its operating state even after the start event expires. After two minutes without an update, treat the view as stale. Durations stop growing at the last update. A query window that begins after that point returns no periods or stays. A new recording interrupts unfinished periods at the last observed event. The status of a simulated timeline with no writer is offline.
