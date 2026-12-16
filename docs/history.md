# Local event history

To find out why a lamp went out, you need to see the last movement, the
decision and the response from Hue together. The engine can keep those events
locally, even with no API server or screen connected. Recording is off by default.

## Enable recording

Add this at the top level of the home YAML and restart the engine.

```yaml
history:
  path: data/history/history.sqlite3
  keep: 365d
  api: false
```

The path is relative to the engine's working directory. Use the same working
directory for the CLI or give an absolute path. `keep` takes whole days and
defaults to 365 days. Changes to `history`, including removing it, require a
restart. Omit the section to stop recording. This leaves an existing file in place.

For the read-only container, mount a writable **directory** for the database
and its SQLite WAL and shared-memory files. The [Compose override](../compose.history.yaml)
uses `./local/history` on the host and `/app/data/history` inside the containers.
For example, on a Raspberry Pi with the [hardware setup](raspberry-pi.md):

```sh
sudo install -d -m 700 -o 10001 -g 10001 ./local/history
docker compose -f compose.yaml -f compose.hardware.yaml -f compose.history.yaml up -d
docker compose -f compose.yaml -f compose.hardware.yaml -f compose.history.yaml exec ambient-engine circadia history report
```

Keep using the override on subsequent deployments. Treat the database and
exports as private. They can reveal occupancy, device addresses, schedules,
requests and manual adjustments. By default the history stays on the device.

## Inspect a decision

```sh
circadia history events --room hallway --from 2026-12-13T17:00:00+01:00 --to 2026-12-13T18:00:00+01:00
circadia history explain 42
circadia history snapshot --room hallway --at 2026-12-13T17:15:00+01:00
circadia history report --within 20
```

Times need a UTC offset. Ranges include the start and exclude the end.
`events` prints one JSON object per line, ordered by UTC time then durable event ID.
Use an ID from this output with `explain` to see the same room's related events.
A request can carry a unique [correlation ID](mqtt.md#what-you-can-ask-for).
Otherwise the engine assigns one. A command records an attempt with its reason.
A failed write produces `light_error`. An observed Hue update marked `echo`
matches the expected write or transition. This match is inferred from the
reported values and timing. A later timer or retry can have its own ID.

A snapshot shows last known room, sensor and lamp values as of the given time.
Missing values are unknown. Partial lamp and sensor updates leave other fields
alone. Check observation times and `last_gap` before assuming a value was current.
The snapshot contains no geometry. Join by configured room ID and the device
alias within that room. Renames create new keys.

The report groups successful timer shutoffs by room and local ISO week.
A first fresh positive motion or presence report within the window counts as
one possible false shutoff, even across a week boundary. A quick return is
worth investigating. It can also be a new visit. Manual corrections
count the manual changes detected by the Hue adapter. A single physical gesture
can generate several changes. Add `--from`, `--to` or `--room` to narrow the report.

## Replay a day

```sh
circadia history export --from 2026-12-13T00:00:00+01:00 --to 2026-12-14T00:00:00+01:00 --room hallway > local/hallway.jsonl
circadia replay local/hallway.jsonl --start 2026-12-13T00:00:00+01:00
```

Use the same start time for both commands. The export seeds Zigbee discovery
and availability, then includes readings, intents, manual adjustments and
connectivity changes. A final frame advances idle timers to the end of the range.
Hue echoes, commands and recorded decisions stay out of the replay so the new
engine can make its own decisions. Use a matching set of device aliases and
scene names. Replay starts with fresh timers and uses whole seconds. To include
a visit that began before the range, move the start earlier. See [replay](replay.md).

## Retention and deletion

The engine purges expired events on startup and daily in UTC. For the remaining
trace it keeps the last decoder setup at the retention boundary, including the
device definitions and connectivity needed to understand subsequent messages.
Older motion readings, commands and decisions are discarded.

```sh
circadia history forget --room hallway
circadia history forget
```

The first command deletes a room and its replay setup. The second clears all
rooms and shared events. Already queued events cannot undo the deletion.
Recording continues until disabled. SQLite reuses freed pages. Exported files,
backups and container logs have their own lifetimes.

The writer batches on a worker thread every three seconds, with a final flush
on orderly shutdown. An abrupt stop may lose the current batch. If storage
fails or the 4,096-item queue fills, lighting continues. Look for warnings
in the service log and a `gap` event when storage recovers.

In one synthetic day with 100 hallway visits, 1,000 motion messages, 200
commands and 200 Hue echoes, the closed database held 3,507 events in about
1.58 MB including indexes. This measures file size. SD card write traffic also
includes the write-ahead log and checkpoints.
Actual sizes depend on sensor frequency and payloads.

## Connection to the live home API

To let screens read summaries, set `api: true` under `history` and restart the
engine and the [API server](api.md#read-history). This is a separate opt-in
because the API has no sign-in. Every connected screen can then read historical
activity. Limit access to a trusted network. With Compose, use the override
above with the `api` profile. Both services need the same path. The API opens
SQLite in read-only mode. The shared directory allows SQLite to manage WAL
sidecar files separately from the API's floor plan.

The CLI and API share [the same queries](../engine/src/circadia/history.py). The engine
captures inputs before the live view combines changes. A repeated motion
reading can reset the timer even when the displayed state stays the same.
