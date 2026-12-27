import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import replace
from typing import cast

import pytest
from doubles.homes import HALLWAY, SAMPLE_HOME, FakeClock, FakeHomeStore

from backend.features.home.application import LiveHome
from backend.features.home.domain import (
    HomeChange,
    HomeEvent,
    HomeRejectedError,
    HomeSnapshot,
    LampId,
    LampState,
    Light,
)

_LIT = LampState(LampId("f1"), is_on=True, light=Light(50, 50))
_RENAMED = replace(HALLWAY, name="Diele")


@pytest.fixture
def store() -> FakeHomeStore:
    return FakeHomeStore()


@pytest.fixture
async def live(store: FakeHomeStore) -> LiveHome:
    live = LiveHome(store, FakeClock())
    await live.load()
    return live


def _watch(live: LiveHome) -> AsyncGenerator[HomeEvent]:
    return cast(AsyncGenerator[HomeEvent], live.watch())


async def test_a_new_watcher_first_gets_everything_that_is_known(
    live: LiveHome,
) -> None:
    live.report(_LIT)

    async with aclosing(_watch(live)) as events:
        assert await anext(events) == HomeSnapshot(
            720, SAMPLE_HOME, {_LIT.id: _LIT}, {}
        )


async def test_a_change_reaches_every_watcher(live: LiveHome) -> None:
    async with aclosing(_watch(live)) as first, aclosing(_watch(live)) as second:
        await anext(first)
        await anext(second)

        await live.change(HomeChange(rooms={_RENAMED.id: _RENAMED}))

        for events in (first, second):
            changed = await anext(events)
            assert changed == live.home
    assert live.home.rooms == (_RENAMED,)


async def test_an_edit_from_outside_reaches_the_watchers(
    live: LiveHome, store: FakeHomeStore
) -> None:
    async with aclosing(_watch(live)) as events:
        await anext(events)
        store.home = replace(SAMPLE_HOME, doors=())

        await live.reload()

        assert await anext(events) == store.home


async def test_a_slow_watcher_only_gets_the_latest_state_of_a_lamp(
    live: LiveHome,
) -> None:
    async with aclosing(_watch(live)) as events:
        await anext(events)
        dark = replace(_LIT, is_on=False)

        live.report(_LIT)
        live.report(dark)

        assert await anext(events) == dark


async def test_a_repeated_state_is_not_news(live: LiveHome) -> None:
    live.report(_LIT)
    async with aclosing(_watch(live)) as events:
        await anext(events)

        live.report(_LIT)
        live.report(replace(_LIT, id=LampId("f2")))

        assert await anext(events) == replace(_LIT, id=LampId("f2"))


async def test_a_rejected_change_leaves_the_home_alone(live: LiveHome) -> None:
    doubled = (*SAMPLE_HOME.doors, *SAMPLE_HOME.doors)

    with pytest.raises(HomeRejectedError, match="door"):
        await live.change(HomeChange(doors=doubled))

    assert live.home == SAMPLE_HOME


async def test_changes_from_two_screens_are_both_kept(live: LiveHome) -> None:
    await asyncio.gather(
        live.change(HomeChange(rooms={_RENAMED.id: _RENAMED})),
        live.change(HomeChange(doors=())),
    )

    assert live.home.rooms == (_RENAMED,)
    assert live.home.doors == ()
