from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from circadia.adapters.timeline import (
    Activity,
    Audience,
    Boundary,
    Doubt,
    Ending,
    EventFilter,
    EventStore,
    Evidence,
    Kind,
    Observation,
    PersonPresence,
    Place,
    Recognition,
    Recording,
    StayFilter,
    Timeline,
)
from circadia.history import inspect_timeline

_START = datetime(2026, 12, 26, 17, tzinfo=UTC)
_PRIVATE = EventFilter(audience=Audience.PEOPLE)


def test_two_people_can_share_a_room_then_take_different_paths(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    trace = Path("examples/household.jsonl")
    full = list(inspect_timeline(db, after=0, simulate=trace, rebuild=False))
    assert len(full) == 12
    timeline = Timeline(db)
    now = _at(220)
    paths = timeline.stays(now)
    EventStore(db).rebuild()
    assert paths == timeline.stays(now)
    assert [person.home for person in timeline.people(now).people] == [False, False]
    rooms = StayFilter(person="alex", metric=Place.ROOM)
    living, kitchen, guess = timeline.stays(now, rooms)
    assert (guess.room, guess.evidence, guess.duration_seconds) == (
        "kitchen",
        Evidence.INFERRED,
        23,
    )
    assert guess.ending == Ending.INTERRUPTED
    assert (kitchen.room, kitchen.duration_seconds) == ("kitchen", 80)
    assert kitchen.ending == Ending.CHANGED and kitchen.confidence == 0.96
    assert (living.room, living.duration_seconds) == ("living", 65)
    assert living.ended_at == _at(180)
    assert living.ending == Ending.CLEARED
    together = StayFilter(room="kitchen", since=_at(41), until=_at(80))
    sam, alex = timeline.stays(now, together)
    assert sam.person == "sam" and alex.person == "alex"
    assert sam.ended_at == _at(130)
    homes = timeline.stays(now, StayFilter(metric=Place.HOME))
    assert [stay.duration_seconds for stay in homes] == [185, 180]


def test_anonymous_views_filter_people_before_paging(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    trace = Path("examples/household.jsonl")
    list(inspect_timeline(db, after=0, simulate=trace, rebuild=False))
    timeline = Timeline(db)
    first = timeline.events(limit=2)
    assert [row.sequence for row in first.events] == [3, 4] and first.has_more
    last = timeline.events(after=first.cursor)
    assert [row.sequence for row in last.events] == [10] and last.cursor == 12
    assert not timeline.events(EventFilter(kind=Kind.PERSON)).events
    assert len(timeline.events(_PRIVATE).events) == 9
    only = EventFilter(audience=Audience.PEOPLE, person="sam", kind=Kind.SPEAKER)
    assert [row.sequence for row in timeline.events(only).events] == [6, 8]
    assert all(r.event.payload.kind == Kind.ACTIVITY for r in timeline.latest())
    assert [r.room for r in timeline.state(_at(220)).rooms] == ["kitchen"]
    assert len(timeline.periods(_at(220))) == 1


def test_a_voice_is_evidence_with_a_time_limit(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    store.append([_voice(1, "hall", 0.6)], now=_at(1))
    (unknown,) = timeline.people(_at(2)).people
    assert unknown.room is None and unknown.doubt == Doubt.WEAK
    assert timeline.stays(_at(2)) == ()
    store.append([_voice(3, "hall"), _voice(90, "hall")], now=_at(100))
    (known,) = timeline.people(_at(360)).people
    assert known.evidence == Evidence.VOICE and known.room_since == _at(3)
    assert known.doubt is None and known.confidence == 0.95
    assert timeline.people(_at(390)).people[0].room is None
    (stay,) = timeline.stays(_at(420))
    assert stay.ending == Ending.EXPIRED and stay.duration_seconds == 387


def test_future_windows_exclude_stays_that_are_still_open(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    store.append([_phone(1, home=True), _voice(2, "kitchen")], now=_at(5))
    assert len(timeline.stays(_at(5), StayFilter(since=_at(3)))) == 2
    assert not timeline.stays(_at(5), StayFilter(since=_at(6)))


def test_contradictory_reports_do_not_assign_rooms(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    store.append([_voice(1, "kitchen"), _voice(2, "hall")], now=_at(5))
    timeline = Timeline(db)
    (echo,) = timeline.people(_at(5)).people
    assert echo.room is None and echo.doubt == Doubt.CONFLICT
    assert timeline.stays(_at(5))[0].ending == Ending.INTERRUPTED
    store.append([_phone(10, home=False), _voice(12, "living")], now=_at(15))
    (away,) = timeline.people(_at(15)).people
    assert away.home is False and away.room is None
    assert away.doubt == Doubt.CONFLICT
    assert len(timeline.stays(_at(20))) == 1


def test_echoes_from_three_rooms_stay_uncertain_until_the_conflict_passes(
    tmp_path: Path,
) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    store.append([_voice(1, "kitchen"), _voice(3, "study")], now=_at(3))
    store.append([_voice(2, "hall"), _voice(4, "study")], now=_at(4))
    (person,) = timeline.people(_at(4)).people
    assert person.room is None and person.doubt == Doubt.CONFLICT
    assert len(timeline.stays(_at(4))) == 1
    store.append([_voice(7, "study")], now=_at(7))
    (confirmed,) = timeline.people(_at(7)).people
    assert confirmed.room == "study" and confirmed.room_since == _at(7)
    assert confirmed.doubt is None
    history = timeline.stays(_at(7))
    store.rebuild()
    assert timeline.stays(_at(7)) == history


def test_voice_conflicts_respect_recording_boundaries_and_confidence(
    tmp_path: Path,
) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    gap = Observation(
        id=UUID(int=2),
        source="engine",
        occurred_at=_at(2),
        payload=Recording(state=Boundary.GAP, lost=1),
    )
    store.append(
        [_voice(1, "hall"), gap, _voice(3, "kitchen", 0.79), _voice(4, "study")],
        now=_at(4),
    )
    (person,) = timeline.people(_at(4)).people
    assert person.room == "study" and person.doubt is None


def test_simultaneous_voices_are_compared_in_delivery_order_per_person(
    tmp_path: Path,
) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    sam = Observation(
        id=UUID(int=9),
        source="voice",
        occurred_at=_at(1),
        room="hall",
        payload=Recognition(person="sam", confidence=0.9),
    )
    reports = [
        _voice(1, "kitchen"),
        sam,
        _voice(2, "hall").model_copy(update={"occurred_at": _at(1)}),
        _voice(3, "study").model_copy(update={"occurred_at": _at(1)}),
    ]
    store.append(reports, now=_at(1))
    alex, other = timeline.people(_at(1)).people
    assert alex.room is None and alex.doubt == Doubt.CONFLICT
    assert other.room == "hall" and other.doubt is None
    original = timeline.stays(_at(1), StayFilter(person="alex"))
    assert len(original) == 1 and original[0].room == "kitchen"
    store.rebuild()
    assert timeline.stays(_at(1), StayFilter(person="alex")) == original


def test_a_partial_phone_baseline_after_a_gap_cannot_identify_a_resident(
    tmp_path: Path,
) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    timeline = Timeline(db)
    gap = Observation(
        id=UUID(int=3),
        source="engine",
        occurred_at=_at(3),
        payload=Recording(state=Boundary.GAP, lost=1),
    )
    store.append(
        [
            _phone(1, home=False, infer=True),
            _phone(2, person="sam", home=True, infer=True),
        ],
        now=_at(2),
    )
    store.append(
        [gap, _phone(4, home=True, infer=True), _motion(5, "hall")], now=_at(5)
    )
    alex, sam = timeline.people(_at(5)).people
    assert alex.room is None
    assert sam.home is None and sam.home_changed_at is None
    visits = StayFilter(metric=Place.ROOM)
    assert timeline.stays(_at(5), visits) == ()
    store.append(
        [_phone(6, person="sam", home=False, infer=True), _motion(7, "hall")],
        now=_at(7),
    )
    (visit,) = timeline.stays(_at(8), visits)
    assert (visit.person, visit.started_at) == ("alex", _at(7))
    store.rebuild()
    assert timeline.stays(_at(8), visits) == (visit,)


def test_ambiguous_movement_does_not_identify_a_person(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    store.append([_phone(1, home=True), _motion(2, "hall")], now=_at(2))
    timeline = Timeline(db)
    assert timeline.people(_at(2)).people[0].room is None
    store.append([_phone(3, home=True, infer=True), _motion(4, "hall")], now=_at(4))
    assert timeline.people(_at(4)).people[0].room == "hall"
    store.append([_motion(5, "kitchen")], now=_at(5))
    assert timeline.people(_at(5)).people[0].room is None
    store.append([_phone(6, home=None)], now=_at(6))
    assert timeline.people(_at(6)).people[0].home is None
    (home,) = timeline.stays(_at(10), StayFilter(metric=Place.HOME))
    assert home.ending == Ending.INTERRUPTED


def test_out_of_order_signals_and_gaps_rebuild_consistently(tmp_path: Path) -> None:
    db = tmp_path / "home.db"
    store = EventStore(db)
    store.append([_phone(1, home=True), _voice(30, "kitchen")], now=_at(40))
    store.append([_voice(15, "hall")], now=_at(45))
    gap = Observation(
        id=UUID(int=99),
        source="engine",
        occurred_at=_at(60),
        payload=Recording(state=Boundary.GAP),
    )
    store.append([gap], now=_at(60))
    timeline = Timeline(db)
    assert timeline.people(_at(61)).people == ()
    history = timeline.stays(_at(61), StayFilter(metric=Place.ROOM))
    assert [(s.room, s.duration_seconds) for s in history] == [
        ("kitchen", 30),
        ("hall", 15),
    ]
    assert history[0].ending == Ending.INTERRUPTED
    store.rebuild()
    assert timeline.stays(_at(61), StayFilter(metric=Place.ROOM)) == history


def _at(seconds: int) -> datetime:
    return _START + timedelta(seconds=seconds)


def _voice(seconds: int, room: str, confidence: float = 0.95) -> Observation:
    return Observation(
        id=UUID(int=seconds),
        source="voice",
        room=room,
        occurred_at=_at(seconds),
        payload=Recognition(person="alex", confidence=confidence),
    )


def _phone(
    seconds: int, *, home: bool | None, infer: bool = False, person: str = "alex"
) -> Observation:
    return Observation(
        id=UUID(int=seconds),
        source="phone",
        occurred_at=_at(seconds),
        payload=PersonPresence(person=person, home=home, infer_room=infer),
    )


def _motion(seconds: int, room: str) -> Observation:
    return Observation(
        id=UUID(int=seconds),
        source="zigbee",
        room=room,
        device="pir",
        occurred_at=_at(seconds),
        payload=Activity(detector="motion", active=True),
    )
