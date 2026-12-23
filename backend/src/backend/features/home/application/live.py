import asyncio
from collections.abc import AsyncIterator
from typing import assert_never

from backend.features.home.domain import (
    Home,
    HomeChange,
    HomeEvent,
    HomeSnapshot,
    LampId,
    LampState,
    SensorId,
    SensorState,
)

from .ports import HomeClock, HomeStore

type _Report = Home | LampState | SensorState


class LiveHome:
    def __init__(self, store: HomeStore, clock: HomeClock) -> None:
        self._store = store
        self._clock = clock
        self._home: Home | None = None
        self._lamps: dict[LampId, LampState] = {}
        self._sensors: dict[SensorId, SensorState] = {}
        self._watchers: set[_Watcher] = set()
        self._changing = asyncio.Lock()

    @property
    def home(self) -> Home:
        if self._home is None:
            raise RuntimeError("Load the home before using it")
        return self._home

    async def load(self) -> None:
        self._home = await self._store.load()

    async def reload(self) -> None:
        async with self._changing:
            changed = await self._store.reload()
            if changed is not None:
                self.report(changed)

    async def change(self, change: HomeChange) -> None:
        async with self._changing:
            self.home.with_change(change)
            changed = await self._store.change(change)
            self.report(changed)

    def report(self, report: _Report) -> None:
        match report:
            case Home():
                if report == self._home:
                    return
                self._home = report
            case LampState():
                if report == self._lamps.get(report.id):
                    return
                self._lamps[report.id] = report
            case SensorState():
                if report == self._sensors.get(report.id):
                    return
                self._sensors[report.id] = report
            case _:
                assert_never(report)
        for watcher in self._watchers:
            watcher.notify(report)

    async def watch(self) -> AsyncIterator[HomeEvent]:
        watcher = _Watcher()
        self._watchers.add(watcher)
        try:
            yield HomeSnapshot(
                self._clock.minute(), self.home, dict(self._lamps), dict(self._sensors)
            )
            while True:
                for report in await watcher.news():
                    yield report
        finally:
            self._watchers.discard(watcher)


class _Watcher:
    def __init__(self) -> None:
        self._latest: dict[str, _Report] = {}
        self._has_news = asyncio.Event()

    def notify(self, report: _Report) -> None:
        subject = "home" if isinstance(report, Home) else report.id
        self._latest[subject] = report
        self._has_news.set()

    async def news(self) -> list[_Report]:
        await self._has_news.wait()
        self._has_news.clear()
        reports, self._latest = list(self._latest.values()), {}
        return reports
