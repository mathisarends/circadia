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

## Record the live home

Set `CIRCADIA_TIMELINE` to a new SQLite file in a private, writable local folder and start `circadia run` as usual. The folder must exist. Without the variable the recorder is off. Keep the database and its WAL files out of source control. The older optional history format is incompatible. The recorder refuses a database belonging to another application.

For Compose, give the engine a writable folder owned by UID 10001, mount it at `/data` and set `CIRCADIA_TIMELINE=/data/home.db` in the service environment. Leave the configuration mount read-only.

- `CIRCADIA_KEEP_DAYS` defaults to 30. The writer keeps the current UTC day and this many complete days, measured from recording time. It prunes during operation, including idle periods. A stopped service does not prune.
- `CIRCADIA_MOTION_SECONDS` defaults to 60. Each motion observation carries this estimate independently of the light's timeout.
- Sensor reports enter the timeline when accepted by the running engine. Hue writes enter after the bridge accepts them. A matching echo adds no second change. A snapshot after connection has unknown origin. An unexpected update follows the engine's manual-change detection and cannot identify the person responsible. Simulated lights never claim a physical write.

SQLite writes run in a worker. Slow or unavailable storage cannot hold up an automation. A bounded queue can drop observations, and a crash can lose a pending batch. Check the log for `timeline_overflow` or `timeline_unavailable`. On recovery the writer records a gap. Restarts, stops and configuration reloads also interrupt continuous observations.
