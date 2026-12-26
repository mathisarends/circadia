# Sonos playback

## Try a group without speakers

Use a new database file and the two-room [example](../examples/playback.jsonl).

```sh
uv run --locked circadia timeline music.db --simulate examples/playback.jsonl
uv run --locked circadia timeline music.db --rebuild
```

Open the file with the [timeline API](timeline-api.md#read-a-recording) by setting `BACKEND_TIMELINE` to its absolute path. Use a reader token to request `GET /api/v1/timeline/periods?metric=media.playing`. Both rooms play the same two tracks. Only the kitchen changes volume. The second track pauses for 25 seconds and resumes. Each room has three playing periods of 120, 35 and 90 seconds.

## Observe selected speakers

Enable [recording](timeline.md) with `CIRCADIA_TIMELINE`. Run `uv run circadia sonos` to find the speaker names. Map existing Circadia room IDs to exact, distinct Sonos room names. Matching ignores case. Omit `speaker_ip` to discover a speaker over multicast and reuse its address until a connection fails.

```yaml
sonos:
  rooms:
    kitchen: Kitchen
    study: Study
  speaker_ip: 192.168.1.42
```

This works without any phone tracking or control flags. Without a timeline or room mapping, the recorder makes no Sonos requests. To [pause on departure](sonos.md), configure that behavior separately.

The engine reads group membership, playback once per group and volume per selected speaker. It waits five seconds between polls. Very short tracks or pauses can go unnoticed. Playback times are estimates. A failed reading gives an unknown state and interrupts that room's period. Stopping, reconfiguring or losing the recorder can also interrupt a period.

## Read the history

Use a [reader token](timeline-api.md) for all three queries.

| HTTP request under `/api/v1/timeline` | What to read |
| --- | --- |
| `GET /state?room=kitchen` | `rooms[].playback` holds the latest reading. Check recording status and `playback.state` before saying a song is playing. |
| `GET /events?kind=media.playback&room=kitchen` | Complete readings when state, track details, group or volume changes. An unchanged reading refreshes once per hour. |
| `GET /periods?metric=media.playing&room=kitchen` | Whole playing periods, newest first. Each includes its starting `media` reading, duration and ending. |

The event device is the configured Sonos room name. `members` lists the mapped Circadia rooms in that group. `coordinator` is the corresponding room ID, or null if its speaker is outside the mapping. `volume` runs from 0 to 100. A change in playback state, track metadata, queue position or mapped group ends a playing period. A repeated track with identical metadata and queue position can look continuous.

Title, artist and album depend on the source. Circadia classifies the track URI, for example as Spotify, radio, TV or line-in. It discards the URI, artwork and speaker addresses. Track labels still reveal listening habits. Everyone with general timeline read access, including subscribers to the optional MQTT event feed, can see them.
