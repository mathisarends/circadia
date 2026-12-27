from dataclasses import replace

import pytest
from doubles.homes import HALLWAY, SAMPLE_HOME

from backend.features.home.domain import HomeChange, HomeRejectedError, RoomId


def test_rejects_a_device_that_is_placed_and_spare() -> None:
    with pytest.raises(HomeRejectedError, match=r"device .* repeated: .*f1"):
        replace(SAMPLE_HOME, spare=HALLWAY.lamps)


def test_a_change_keeps_everything_it_does_not_name() -> None:
    renamed = replace(HALLWAY, name="Diele")

    changed = SAMPLE_HOME.with_change(HomeChange(rooms={HALLWAY.id: renamed}))

    assert changed.rooms == (renamed,)
    assert changed.phases == SAMPLE_HOME.phases
    assert changed.doors == SAMPLE_HOME.doors


def test_a_change_takes_a_room_off_the_plan() -> None:
    assert SAMPLE_HOME.with_change(HomeChange(rooms={HALLWAY.id: None})).rooms == ()


def test_a_lamp_stays_in_the_room_it_has_in_hue() -> None:
    foreign = replace(HALLWAY.lamps[0], room_id=RoomId("bad"))

    with pytest.raises(
        HomeRejectedError, match="Hue keeps Hinten in another room than Flur"
    ):
        replace(SAMPLE_HOME, rooms=(replace(HALLWAY, lamps=(foreign,)),))
