from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from screens import watch

from circadia.adapters.offline import VirtualClock
from circadia.domain import (
    ScheduledChange,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from circadia.status import LampReport, RoomStatus
from server.application.home_view import (
    FloorplanChanged,
    FloorplanRemoved,
    HomeView,
    LampChanged,
    RoomChanged,
    RoomInfo,
    SensorChanged,
    SensorInfo,
)
from server.domain.floorplan import Floorplan, FloorplanRoom, Point
from server.domain.status import LampStatus, SensorStatus

BERLIN = ZoneInfo("Europe/Berlin")
ROOMS = (
    RoomInfo("hallway", "Hallway", lamps=("ceiling",), sensors=(SensorInfo("door", "motion"),)),
    RoomInfo(
        "study",
        "Study",
        lamps=("desk", "shelf"),
        sensors=(SensorInfo("chair", "presence"), SensorInfo("door", "motion")),
        scenes=("bright", "dim"),
        modes=("work",),
    ),
)
SQUARE = (Point(0, 0), Point(3, 0), Point(3, 3))
HALLWAY = FloorplanRoom("hallway", "Hallway", SQUARE)
STUDY = FloorplanRoom("study", "Study", SQUARE)


def home(*rooms: FloorplanRoom) -> tuple[HomeView, VirtualClock]:
    clock = VirtualClock(datetime(2026, 3, 1, 18, tzinfo=UTC), BERLIN)
    return HomeView(ROOMS, Floorplan(rooms), clock), clock


async def test_the_snapshot_starts_with_every_configured_device_unknown() -> None:
    view, _ = home(HALLWAY)

    snapshot = view.snapshot()

    assert snapshot.seq == 0
    assert snapshot.floorplan == Floorplan((HALLWAY,))
    assert [room.info for room in snapshot.rooms] == list(ROOMS)
    study = snapshot.rooms[1]
    assert dict(study.lamps) == {"desk": LampStatus(), "shelf": LampStatus()}
    assert dict(study.sensors) == {"chair": SensorStatus(), "door": SensorStatus()}
    assert study.status is None


async def test_lamp_reports_merge_and_count_only_real_changes() -> None:
    view, _ = home()
    screen = await watch(view)

    view.report_lamp("study", "desk", LampReport(on=True, brightness=40.0, kelvin=2700))
    view.report_lamp("study", "desk", LampReport(brightness=40.0))
    view.report_lamp("study", "desk", LampReport(color="#ff0000"))
    view.report_lamp("study", "lamp", LampReport(on=True))
    view.report_lamp("cellar", "desk", LampReport(on=True))

    assert await screen.take(2) == [
        LampChanged(1, "study", "desk", LampStatus(on=True, brightness=40.0, kelvin=2700)),
        LampChanged(2, "study", "desk", LampStatus(on=True, brightness=40.0, color="#ff0000")),
    ]
    assert await screen.nothing_left()
    assert view.snapshot().seq == 2
    assert view.snapshot().rooms[1].lamps["desk"].color == "#ff0000"
    await screen.close()


async def test_a_white_temperature_replaces_the_color() -> None:
    colored = LampStatus(on=True, color="#00ff00")

    assert colored.reported(LampReport(kelvin=4000)) == LampStatus(on=True, kelvin=4000)
    assert colored.reported(LampReport(on=False)) == LampStatus(on=False, color="#00ff00")


async def test_sensor_reports_carry_the_time_they_arrived() -> None:
    view, clock = home()
    screen = await watch(view)

    view.report_sensor("study", SensorAvailabilityEvent("chair", online=True))
    clock.seconds = 90
    view.report_sensor("study", SensorReportEvent("chair", active=True, lux=12.5))
    view.report_sensor("study", SensorReportEvent("chair", active=None, battery=80.0))
    view.report_sensor("study", SensorReportEvent("window", active=True))

    arrived = datetime(2026, 3, 1, 18, 1, 30, tzinfo=UTC).astimezone(BERLIN)
    assert await screen.take(3) == [
        SensorChanged(1, "study", "chair", SensorStatus(online=True)),
        SensorChanged(
            2,
            "study",
            "chair",
            SensorStatus(online=True, active=True, lux=12.5, reported_at=arrived),
        ),
        SensorChanged(
            3,
            "study",
            "chair",
            SensorStatus(online=True, active=True, lux=12.5, battery=80.0, reported_at=arrived),
        ),
    ]
    assert await screen.nothing_left()
    await screen.close()


async def test_without_the_bridge_every_sensor_of_the_room_goes_offline() -> None:
    view, _ = home()
    for room, sensor in (("study", "chair"), ("study", "door"), ("hallway", "door")):
        view.report_sensor(room, SensorAvailabilityEvent(sensor, online=True))
    screen = await watch(view)

    view.report_sensor("study", ZigbeeBridgeAvailabilityEvent(online=False))
    view.report_sensor("study", ZigbeeBridgeAvailabilityEvent(online=True))

    assert await screen.take(2) == [
        SensorChanged(4, "study", "chair", SensorStatus(online=False)),
        SensorChanged(5, "study", "door", SensorStatus(online=False)),
    ]
    assert await screen.nothing_left()
    assert view.snapshot().rooms[0].sensors["door"] == SensorStatus(online=True)
    await screen.close()


async def test_a_room_status_also_tells_which_lamps_are_unreachable() -> None:
    view, _ = home()
    screen = await watch(view)
    status = RoomStatus(
        reason="occupied",
        occupied=True,
        scene="bright",
        unreachable_lamps=frozenset({"shelf"}),
        next_change=ScheduledChange(datetime(2026, 3, 1, 21, tzinfo=BERLIN), "dim"),
    )

    view.report_room("study", status)
    view.report_room("study", status)
    view.report_room("study", RoomStatus(reason="vacant"))
    view.report_room("cellar", status)

    assert await screen.take(4) == [
        RoomChanged(1, "study", status),
        LampChanged(2, "study", "shelf", LampStatus(reachable=False)),
        RoomChanged(3, "study", RoomStatus(reason="vacant")),
        LampChanged(4, "study", "shelf", LampStatus()),
    ]
    assert await screen.nothing_left()
    assert view.snapshot().rooms[1].status == RoomStatus(reason="vacant")
    await screen.close()


async def test_a_new_floorplan_shows_its_changed_and_removed_rooms() -> None:
    view, _ = home(HALLWAY, STUDY)
    screen = await watch(view)
    office = FloorplanRoom("study", "Office", SQUARE)

    view.show_floorplan(Floorplan((office,)))

    assert await screen.take(2) == [FloorplanChanged(1, office), FloorplanRemoved(2, "hallway")]
    assert view.floorplan == Floorplan((office,))
    assert view.snapshot().floorplan == Floorplan((office,))
    await screen.close()


async def test_every_screen_gets_every_change() -> None:
    view, _ = home()
    phone = await watch(view)
    laptop = await watch(view)

    view.report_lamp("hallway", "ceiling", LampReport(on=True))

    expected = [LampChanged(1, "hallway", "ceiling", LampStatus(on=True))]
    assert await phone.take(1) == expected
    assert await laptop.take(1) == expected
    await phone.close()
    await laptop.close()


async def test_a_screen_that_falls_behind_keeps_the_newest_changes() -> None:
    view, _ = home()
    screen = await watch(view)

    for level in range(2000):
        view.report_lamp("hallway", "ceiling", LampReport(brightness=float(level)))

    first, second = await screen.take(2)
    assert (first.seq, second.seq) == (977, 978)
    await screen.close()
