from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from circadia.adapters.timeline import (
    Boundary,
    Ending,
    EventFilter,
    EventStore,
    Kind,
    Media,
    Metric,
    Observation,
    PeriodFilter,
    PlayState,
    Recording,
    Timeline,
)
from circadia.history import inspect_timeline

_START = datetime(2026, 12, 26, 17, tzinfo=UTC)


def test_grouped_playback_replays_each_room_with_its_own_volume(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    trace = Path("examples/playback.jsonl")
    list(inspect_timeline(db, after=0, simulate=trace, rebuild=False))
    timeline = Timeline(db)
    now = _START + timedelta(minutes=10)
    sessions = timeline.periods(
        now, PeriodFilter(metric=Metric.PLAYING, room="kitchen")
    )
    assert [s.duration_seconds for s in sessions] == [90, 35, 120]
    assert [s.ending for s in sessions] == [
        Ending.CLEARED,
        Ending.CLEARED,
        Ending.CHANGED,
    ]
    assert all(s.estimated for s in sessions)
    assert [s.media.title for s in sessions if s.media] == [
        "Copper Sky",
        "Copper Sky",
        "Late Platform",
    ]
    first = sessions[-1].media
    assert first and first.members == ("kitchen", "study") and first.volume == 18
    events = timeline.events(EventFilter(kind=Kind.MEDIA, device="Kitchen"))
    second = events.events[1].event.payload
    assert isinstance(second, Media) and second.volume == 22
    kitchen, study = timeline.state(now).rooms
    assert kitchen.playback and kitchen.playback.state == PlayState.STOPPED
    assert study.playback and study.playback.volume == 14
    assert kitchen.occupied is None
    original = timeline.periods(now)
    assert len(original) == 6
    EventStore(db).rebuild()
    assert timeline.periods(now) == original


def test_new_group_and_unknown_reading_interrupt_the_session(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    now = _START + timedelta(minutes=1)
    store = EventStore(db)
    store.append(
        [
            _sample(0),
            _sample(25, state=PlayState.UNKNOWN),
            _sample(50),
            _sample(10, members=("kitchen", "study")),
        ],
        now=now,
    )
    timeline = Timeline(db)
    resumed, grouped, solo = timeline.periods(now)
    assert solo.ending == Ending.CHANGED and solo.duration_seconds == 10
    assert grouped.ending == Ending.INTERRUPTED and grouped.duration_seconds == 15
    assert resumed.ending is None and resumed.duration_seconds == 10
    room = timeline.state(now).rooms[0]
    assert room.playback and room.playback.title == "Skylight"
    store.append(
        [
            Observation(
                occurred_at=now, source="engine", payload=Recording(state=Boundary.GAP)
            )
        ],
        now=now,
    )
    assert timeline.periods(now)[0].ending == Ending.INTERRUPTED
    assert not timeline.state(now).rooms


def test_playback_validates_speaker_and_volume() -> None:
    with pytest.raises(ValueError, match="less than or equal to 100"):
        Media(state=PlayState.PLAYING, volume=101)
    with pytest.raises(ValueError, match="needs a device"):
        Observation(
            occurred_at=_START,
            source="sonos",
            room="kitchen",
            payload=Media(state=PlayState.STOPPED),
        )


def _sample(
    seconds: int,
    *,
    state: PlayState = PlayState.PLAYING,
    members: tuple[str, ...] = ("kitchen",),
) -> Observation:
    return Observation(
        occurred_at=_START + timedelta(seconds=seconds),
        room="kitchen",
        device="Kitchen",
        source="sonos",
        payload=Media(state=state, members=members, title="Skylight"),
    )
