import pytest

from circadia_server.floorplan import (
    Fixture,
    Floorplan,
    FloorplanChanges,
    FloorplanRejected,
    FloorplanRoom,
    PlacedLamp,
    PlacedSensor,
    Point,
    RoomDevices,
    floorplan_of,
)

EQUIPMENT = {
    "hallway": RoomDevices(lamps=frozenset({"ceiling"}), sensors=frozenset({"door"})),
    "study": RoomDevices(lamps=frozenset({"desk"}), sensors=frozenset({"chair", "door"})),
}
SQUARE = (Point(0, 0), Point(3, 0), Point(3, 3), Point(0, 3))


def room(room_id: str, *devices: PlacedLamp | PlacedSensor, extra: bool = False) -> FloorplanRoom:
    return FloorplanRoom(room_id, room_id.title(), SQUARE, devices, extra=extra)


HALLWAY = room("hallway", PlacedLamp("ceiling", 1.5, 1.5, 2.5), PlacedSensor("door", 0, 1.5, 2.2))
STUDY = room("study", PlacedLamp("desk", 1, 1, 0.8, fixture=Fixture.TABLE))


def test_put_appends_new_rooms_and_replaces_known_ones_in_place() -> None:
    plan = Floorplan().put(HALLWAY, EQUIPMENT).put(STUDY, EQUIPMENT)
    moved = FloorplanRoom("hallway", "Flur", (Point(0, 0), Point(5, 0), Point(5, 2)))

    changed = plan.put(moved, EQUIPMENT)

    assert [r.id for r in plan.rooms] == ["hallway", "study"]
    assert changed.rooms == (moved, STUDY)


def test_remove_drops_the_room_and_ignores_unknown_ones() -> None:
    plan = Floorplan((HALLWAY, STUDY))

    assert plan.remove("hallway").rooms == (STUDY,)
    assert plan.remove("cellar") == plan


def test_changes_since_names_changed_and_removed_rooms() -> None:
    earlier = Floorplan((HALLWAY, STUDY))
    renamed = FloorplanRoom("study", "Office", SQUARE)
    cellar = room("cellar", extra=True)

    later = Floorplan((renamed, cellar))

    assert later.changes_since(earlier) == FloorplanChanges(
        changed=(renamed, cellar), removed=("hallway",)
    )
    assert earlier.changes_since(earlier) == FloorplanChanges()


def test_a_room_added_by_hand_needs_no_configuration() -> None:
    cellar = room("cellar", extra=True)

    assert Floorplan().put(cellar, EQUIPMENT).rooms == (cellar,)


def test_floorplan_of_keeps_the_order() -> None:
    assert floorplan_of([STUDY, HALLWAY], EQUIPMENT).rooms == (STUDY, HALLWAY)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (
            FloorplanRoom("hallway", "Hallway", (Point(0, 0), Point(1, 1), Point(0, 0))),
            "hallway needs at least 3 corners",
        ),
        (room("cellar"), "cellar is no room of the configuration"),
        (
            room("cellar", PlacedLamp("bulb", 0, 0, 2), extra=True),
            "cellar was added by hand and has no lamps or sensors",
        ),
        (room("study", extra=True), "study is a room of the configuration, not one added by hand"),
        (room("hallway", PlacedLamp("desk", 0, 0, 1)), "hallway has no lamp desk"),
        (room("hallway", PlacedSensor("ceiling", 0, 0, 1)), "hallway has no sensor ceiling"),
        (
            room("study", PlacedSensor("door", 0, 0, 2), PlacedSensor("door", 1, 1, 2)),
            "The sensor door sits in study twice",
        ),
    ],
)
def test_put_rejects_rooms_and_devices_the_home_does_not_have(
    change: FloorplanRoom, reason: str
) -> None:
    plan = Floorplan((HALLWAY,))

    with pytest.raises(FloorplanRejected, match=reason):
        plan.put(change, EQUIPMENT)
    assert plan.rooms == (HALLWAY,)


def test_a_lamp_and_a_sensor_may_share_a_name() -> None:
    door = room("study", PlacedLamp("desk", 1, 1, 1), PlacedSensor("door", 0, 1, 2))
    both = RoomDevices(lamps=frozenset({"desk", "door"}), sensors=frozenset({"door"}))
    shared = room("study", PlacedLamp("door", 1, 1, 1), PlacedSensor("door", 0, 1, 2))

    assert Floorplan().put(door, EQUIPMENT).rooms == (door,)
    assert Floorplan().put(shared, {"study": both}).rooms == (shared,)


def test_floorplan_of_rejects_a_room_named_twice() -> None:
    with pytest.raises(FloorplanRejected, match="The plan names hallway twice"):
        floorplan_of([HALLWAY, STUDY, HALLWAY], EQUIPMENT)
