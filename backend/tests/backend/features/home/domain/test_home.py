from dataclasses import replace

import pytest
from doubles.homes import HALLWAY, SAMPLE_HOME

from backend.features.home.domain import InconsistentHomeError


def test_rejects_two_rooms_with_the_same_id() -> None:
    with pytest.raises(InconsistentHomeError, match="room .* repeated: .*flur"):
        replace(SAMPLE_HOME, rooms=(HALLWAY, replace(HALLWAY, lamps=(), sensors=())))


def test_rejects_a_spare_device_that_also_stands_in_a_room() -> None:
    with pytest.raises(InconsistentHomeError, match="device .* repeated: .*f1"):
        replace(SAMPLE_HOME, spare=HALLWAY.lamps)


def test_rejects_an_occupied_room_that_does_not_exist() -> None:
    with pytest.raises(InconsistentHomeError, match="occupied room 'keller'"):
        replace(SAMPLE_HOME, occupied_room_id="keller")
