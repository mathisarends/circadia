from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from circadia.adapters.timeline import (
    Activity,
    Availability,
    Boundary,
    Ending,
    EventStore,
    Metric,
    Observation,
    PeriodFilter,
    Recording,
    Status,
    Timeline,
)
from circadia.history import inspect_timeline

_START = datetime(2026, 12, 26, 17, tzinfo=UTC)


def test_kitchen_separates_visit_and_light_after_rebuild(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    trace = Path("examples/kitchen.jsonl")
    list(inspect_timeline(db, after=0, simulate=trace, rebuild=False))
    timeline = Timeline(db)
    now = _START + timedelta(hours=1)
    original = timeline.periods(now)
    store = EventStore(db)
    store.rebuild()
    assert timeline.periods(now) == original
    light, visit = original
    assert (light.metric, light.duration_seconds) == (Metric.LIGHT, 838)
    assert (visit.metric, visit.duration_seconds) == (Metric.VISIT, 720)
    assert visit.ending == Ending.CLEARED
    assert visit.start_sequence == 1 and visit.end_sequence == 5
    (kitchen,) = timeline.state(now).rooms
    assert kitchen.occupied is False
    (lamp,) = kitchen.lamps
    assert lamp.on is False and lamp.brightness == 42


def test_overlapping_detectors_form_one_visit(tmp_path: Path) -> None:
    path = tmp_path / "rooms.db"
    store = EventStore(path)
    store.append(
        [
            _radar(1, "table"),
            _radar(2, "kitchen"),
            _radar(10, "table", active=False),
            _radar(15, "kitchen", active=False),
        ],
        now=_START,
    )
    timeline = Timeline(path)
    now = _START + timedelta(minutes=2)
    visits = PeriodFilter(metric=Metric.VISIT, since=_START + timedelta(seconds=5))
    (visit,) = timeline.periods(now, visits)
    assert visit.duration_seconds == 14 and not visit.estimated
    later = PeriodFilter(since=visit.ended_at)
    assert not timeline.periods(now, later)


def test_pir_pulses_extend_estimate_but_not_across_large_gaps(tmp_path: Path) -> None:
    path = tmp_path / "motion.db"
    store = EventStore(path)
    store.append([_movement(5), _movement(55), _movement(150)], now=_START)
    timeline = Timeline(path)
    now = _START + timedelta(seconds=160)
    current, first = timeline.periods(now)
    assert first.duration_seconds == 110 and first.ending == Ending.EXPIRED
    assert current.duration_seconds == 10 and current.ended_at is None
    (room,) = timeline.state(now).rooms
    assert room.occupied and room.estimated
    later = now + timedelta(minutes=1)
    expired, _ = timeline.periods(later)
    assert expired.ending == Ending.EXPIRED and expired.duration_seconds == 60
    assert timeline.state(later).rooms[0].occupied is False


def test_detector_loss_is_an_interruption_not_departure(tmp_path: Path) -> None:
    path = tmp_path / "gap.db"
    store = EventStore(path)
    lost = Observation(
        id=UUID(int=5),
        occurred_at=_START + timedelta(seconds=5),
        source="zigbee",
        room="kitchen",
        device="table",
        payload=Availability(online=False),
    )
    store.append([_radar(1, "table"), lost], now=_START)
    timeline = Timeline(path)
    now = _START + timedelta(minutes=1)
    assert timeline.state(now).rooms[0].occupied is None
    (visit,) = timeline.periods(now)
    assert visit.ending == Ending.INTERRUPTED and visit.duration_seconds == 4


def test_recording_gap_clears_live_state_without_losing_history(tmp_path: Path) -> None:
    path = tmp_path / "gap.db"
    store = EventStore(path)
    at = _START + timedelta(seconds=15)
    gap = Observation(
        id=UUID(int=15),
        occurred_at=at,
        source="engine",
        payload=Recording(state=Boundary.GAP, lost=3),
    )
    store.append([_radar(2, "table"), gap], now=at)
    timeline = Timeline(path)
    assert not timeline.state(at).rooms
    (visit,) = timeline.periods(at)
    assert visit.ending == Ending.INTERRUPTED and visit.duration_seconds == 13


def test_new_recording_does_not_extend_a_visit_over_downtime(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    start = Observation(
        id=UUID(int=99),
        occurred_at=_START,
        source="engine",
        payload=Recording(state=Boundary.START),
    )
    store.append(
        [start, _radar(1, "table"), _radar(5, "table")],
        now=_START + timedelta(seconds=5),
    )
    tomorrow = _START + timedelta(days=1)
    assert timeline.state(tomorrow).status == Status.STALE
    assert timeline.periods(tomorrow)[0].duration_seconds == 4
    restart = Observation(
        id=UUID(int=100),
        occurred_at=tomorrow,
        source="engine",
        payload=Recording(state=Boundary.START),
    )
    store.append([restart], now=tomorrow)
    store.rebuild()
    assert timeline.state(tomorrow).status == Status.LIVE
    (interrupted,) = timeline.periods(tomorrow)
    assert interrupted.duration_seconds == 4
    assert interrupted.ending == Ending.INTERRUPTED


def test_recording_health_outlives_the_retained_start_event(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db, keep_days=1)
    timeline = Timeline(db)
    start = Observation(
        occurred_at=_START, source="engine", payload=Recording(state=Boundary.START)
    )
    store.append([start], now=_START)
    later = _START + timedelta(days=2)
    delay = 2 * 24 * 3600
    store.append([_radar(delay, "table")], now=later)
    assert timeline.events().discarded_through == 1
    assert timeline.state(later).status == Status.LIVE
    tick = later + timedelta(seconds=55)
    store.append([], now=tick)
    store.rebuild()
    idle = later + timedelta(minutes=5)
    assert timeline.state(tick).status == Status.LIVE
    assert timeline.state(idle).status == Status.STALE
    assert timeline.periods(idle)[0].duration_seconds == 55
    assert not timeline.periods(idle, PeriodFilter(since=tick + timedelta(seconds=1)))
    stop = Observation(
        occurred_at=idle, source="engine", payload=Recording(state=Boundary.STOP)
    )
    store.append([stop], now=idle)
    assert timeline.state(idle).status == Status.STOPPED


def test_a_fresh_clear_resolves_an_unknown_room_without_an_extra_visit(
    tmp_path: Path,
) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    lost = Observation(
        id=UUID(int=6),
        occurred_at=_START + timedelta(seconds=6),
        source="zigbee",
        room="kitchen",
        device="table",
        payload=Availability(online=False),
    )
    store.append(
        [_radar(1, "table"), _radar(2, "sofa"), lost, _radar(7, "sofa", active=False)],
        now=_START,
    )
    timeline = Timeline(db)
    now = _START + timedelta(minutes=1)
    assert timeline.state(now).rooms[0].occupied is None
    store.append([_radar(9, "table", active=False)], now=now)
    assert timeline.state(now).rooms[0].occupied is False
    (interrupted,) = timeline.periods(now)
    assert interrupted.ending == Ending.INTERRUPTED


def _radar(seconds: int, device: str, *, active: bool = True) -> Observation:
    return Observation(
        id=UUID(int=seconds),
        occurred_at=_START + timedelta(seconds=seconds),
        source="zigbee",
        room="kitchen",
        device=device,
        payload=Activity(detector="presence", active=active),
    )


def _movement(seconds: int) -> Observation:
    return Observation(
        id=UUID(int=seconds),
        occurred_at=_START + timedelta(seconds=seconds),
        source="zigbee",
        room="kitchen",
        device="door",
        payload=Activity(detector="motion", active=True),
    )
