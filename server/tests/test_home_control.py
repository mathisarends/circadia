from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from circadia.adapters.offline import VirtualClock
from circadia.domain import (
    ModeEvent,
    OffRequestedEvent,
    PauseAutomaticScenesEvent,
    ResumeAutomaticScenesEvent,
    RoomRequest,
    SceneRequestedEvent,
)
from server.application.home_control import (
    FloorplanEditor,
    ModeNotFound,
    RequestNotDelivered,
    RoomControl,
    RoomNotFound,
    SceneNotFound,
)
from server.application.home_view import HomeView, RoomInfo, SensorInfo
from server.domain.floorplan import (
    Floorplan,
    FloorplanRejected,
    FloorplanRoom,
    PlacedLamp,
    PlacedSensor,
    Point,
)

ROOMS = (
    RoomInfo("hallway", "Hallway", lamps=("ceiling",), sensors=(SensorInfo("door", "motion"),)),
    RoomInfo(
        "study",
        "Study",
        lamps=("desk",),
        sensors=(SensorInfo("chair", "presence"),),
        scenes=("bright", "dim"),
        modes=("work",),
    ),
)
SQUARE = (Point(0, 0), Point(3, 0), Point(3, 3))
HALLWAY = FloorplanRoom("hallway", "Hallway", SQUARE, (PlacedLamp("ceiling", 1, 1, 2.5),))
STUDY = FloorplanRoom("study", "Study", SQUARE, (PlacedSensor("chair", 2, 2, 1),))


class Store:
    def __init__(self, fails: bool = False) -> None:
        self.saved: list[Floorplan] = []
        self.fails = fails

    async def load(self) -> Floorplan:
        return self.saved[-1] if self.saved else Floorplan()

    async def save(self, plan: Floorplan) -> None:
        if self.fails:
            raise OSError("disk full")
        self.saved.append(plan)


class Requests:
    def __init__(self, delivers: bool = True) -> None:
        self.sent: list[tuple[str, RoomRequest]] = []
        self.delivers = delivers

    async def send(self, room: str, request: RoomRequest) -> None:
        if not self.delivers:
            raise RequestNotDelivered("broker offline")
        self.sent.append((room, request))


def editor(
    *rooms: FloorplanRoom, store: Store | None = None
) -> tuple[FloorplanEditor, HomeView, Store]:
    clock = VirtualClock(datetime(2026, 3, 1, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    view = HomeView(ROOMS, Floorplan(rooms), clock)
    store = store or Store()
    return FloorplanEditor(view, store), view, store


async def test_put_room_saves_the_plan_before_screens_see_it() -> None:
    edit, view, store = editor()

    assert await edit.put_room(HALLWAY) == HALLWAY
    assert await edit.put_room(STUDY) == STUDY

    assert store.saved == [Floorplan((HALLWAY,)), Floorplan((HALLWAY, STUDY))]
    assert view.floorplan == Floorplan((HALLWAY, STUDY))
    assert view.snapshot().seq == 2


async def test_an_unchanged_room_is_not_saved_again() -> None:
    edit, view, store = editor(HALLWAY)

    await edit.put_room(HALLWAY)
    await edit.remove_room("study")

    assert store.saved == []
    assert view.snapshot().seq == 0


async def test_a_rejected_room_changes_nothing() -> None:
    edit, view, store = editor(HALLWAY)
    wrong = FloorplanRoom("hallway", "Hallway", SQUARE, (PlacedLamp("desk", 0, 0, 1),))

    with pytest.raises(FloorplanRejected, match="hallway has no lamp desk"):
        await edit.put_room(wrong)

    assert store.saved == []
    assert view.floorplan == Floorplan((HALLWAY,))


async def test_a_plan_that_cannot_be_saved_is_not_shown() -> None:
    edit, view, _ = editor(HALLWAY, store=Store(fails=True))

    with pytest.raises(OSError, match="disk full"):
        await edit.remove_room("hallway")

    assert view.floorplan == Floorplan((HALLWAY,))
    assert view.snapshot().seq == 0


async def test_replace_starts_over_with_the_new_rooms() -> None:
    edit, view, store = editor(HALLWAY, STUDY)
    cellar = FloorplanRoom("cellar", "Cellar", SQUARE, extra=True)

    plan = await edit.replace([cellar, STUDY])

    assert plan == Floorplan((cellar, STUDY))
    assert store.saved == [plan]
    assert view.floorplan == plan


async def test_replace_rejects_a_plan_with_a_room_twice() -> None:
    edit, view, store = editor(HALLWAY)

    with pytest.raises(FloorplanRejected, match="names study twice"):
        await edit.replace([STUDY, STUDY])

    assert store.saved == []
    assert view.floorplan == Floorplan((HALLWAY,))


async def test_room_control_sends_each_request_to_the_engine() -> None:
    requests = Requests()
    control = RoomControl(ROOMS, requests)

    await control.apply_scene("study", "dim")
    await control.turn_off("hallway")
    await control.pause("study")
    await control.resume("study")
    await control.set_mode("study", "work")
    await control.set_mode("study", None)

    assert requests.sent == [
        ("study", SceneRequestedEvent("dim")),
        ("hallway", OffRequestedEvent()),
        ("study", PauseAutomaticScenesEvent()),
        ("study", ResumeAutomaticScenesEvent()),
        ("study", ModeEvent("work")),
        ("study", ModeEvent(None)),
    ]


async def test_room_control_refuses_what_the_room_does_not_have() -> None:
    requests = Requests()
    control = RoomControl(ROOMS, requests)

    with pytest.raises(RoomNotFound, match="There is no room cellar"):
        await control.turn_off("cellar")
    with pytest.raises(RoomNotFound, match="There is no room cellar"):
        await control.apply_scene("cellar", "dim")
    with pytest.raises(SceneNotFound, match="study has no scene cinema"):
        await control.apply_scene("study", "cinema")
    with pytest.raises(ModeNotFound, match="hallway has no mode work"):
        await control.set_mode("hallway", "work")

    assert requests.sent == []


async def test_room_control_reports_a_request_that_cannot_be_delivered() -> None:
    control = RoomControl(ROOMS, Requests(delivers=False))

    with pytest.raises(RequestNotDelivered, match="broker offline"):
        await control.pause("hallway")
