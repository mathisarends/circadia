from collections.abc import Mapping

import pytest

from backend.features.home.application import PreviewSession, RoomPreview
from backend.features.home.domain import LampId, Light, PreviewNotHeldError, RoomId

_ROOM = RoomId("flur")
_LAMP = LampId("f1")


class _FakePreview(RoomPreview):
    def __init__(self) -> None:
        self.held: list[RoomId] = []
        self.shown: dict[LampId, Light] = {}

    async def hold(self, room_id: RoomId) -> None:
        self.held.append(room_id)

    async def show(self, room_id: RoomId, lights: Mapping[LampId, Light]) -> None:
        self.shown |= lights

    async def release(self, room_id: RoomId) -> None:
        self.held.remove(room_id)


async def test_shows_light_only_while_the_room_is_held() -> None:
    preview = _FakePreview()
    session = PreviewSession(preview)

    async with session.hold(_ROOM):
        await session.show(_ROOM, {_LAMP: Light(50, 50)})

    assert preview.shown == {_LAMP: Light(50, 50)}
    with pytest.raises(PreviewNotHeldError):
        await session.show(_ROOM, {_LAMP: Light(10, 10)})
    assert preview.shown == {_LAMP: Light(50, 50)}


async def test_releases_the_room_when_the_screen_fails() -> None:
    preview = _FakePreview()

    with pytest.raises(ConnectionError):
        async with PreviewSession(preview).hold(_ROOM):
            assert preview.held == [_ROOM]
            raise ConnectionError

    assert preview.held == []
