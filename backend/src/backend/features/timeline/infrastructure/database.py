import asyncio
import sqlite3
import sys
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from typing import override

from backend.features.timeline.application import Records
from backend.features.timeline.domain import (
    InvalidIntentError,
    InvalidReportError,
    UnavailableError,
)
from circadia.adapters.diagnostics import send_intent, send_speaker
from circadia.adapters.timeline import (
    EventFilter,
    Household,
    Page,
    Period,
    PeriodFilter,
    Snapshot,
    SpeakerReport,
    Stay,
    StayFilter,
    Timeline,
)
from circadia.config import Config, MqttSettings, load


class LocalRecords(Records):
    def __init__(self, database: Path | None, config: Path | None) -> None:
        self._database = database
        self._config = config

    @override
    async def events(self, filters: EventFilter, *, after: int, limit: int) -> Page:
        def read(history: Timeline) -> Page:
            return history.events(filters, after=after, limit=limit)

        return await self._read(read)

    @override
    async def state(self, room: str | None) -> Snapshot:
        def read(history: Timeline) -> Snapshot:
            return history.state(datetime.now(UTC), room=room)

        return await self._read(read)

    @override
    async def periods(
        self, filters: PeriodFilter, *, offset: int, limit: int
    ) -> tuple[Period, ...]:
        def read(history: Timeline) -> tuple[Period, ...]:
            return history.periods(
                datetime.now(UTC), filters, offset=offset, limit=limit
            )

        return await self._read(read)

    @override
    async def people(self) -> Household:
        def read(history: Timeline) -> Household:
            return history.people(datetime.now(UTC))

        return await self._read(read)

    @override
    async def stays(
        self, filters: StayFilter, *, offset: int, limit: int
    ) -> tuple[Stay, ...]:
        def read(history: Timeline) -> tuple[Stay, ...]:
            return history.stays(datetime.now(UTC), filters, offset=offset, limit=limit)

        return await self._read(read)

    @override
    async def request(self, room: str, body: bytes) -> None:
        config, settings = await self._connection()
        try:
            await _send(send_intent(config, room, body, settings=settings))
        except ValueError as exc:
            raise InvalidIntentError from exc

    @override
    async def speaker(self, report: SpeakerReport) -> None:
        config, settings = await self._connection()
        try:
            await _send(send_speaker(config, report, settings))
        except (ValueError, OverflowError) as exc:
            raise InvalidReportError from exc

    async def _connection(self) -> tuple[Config, MqttSettings]:
        if self._config is None:
            raise UnavailableError
        try:
            config = await asyncio.to_thread(load, self._config)
            return config, MqttSettings()
        except (ValueError, OSError) as exc:
            raise UnavailableError from exc

    async def _read[T](self, read: Callable[[Timeline], T]) -> T:
        if self._database is None:
            raise UnavailableError
        history = Timeline(self._database)
        try:
            return await asyncio.to_thread(read, history)
        except (sqlite3.Error, OSError, ValueError) as exc:
            raise UnavailableError from exc


type _Publish = Coroutine[object, object, None]


async def _send(publish: _Publish) -> None:
    try:
        if sys.platform == "win32" and not isinstance(
            asyncio.get_running_loop(), asyncio.SelectorEventLoop
        ):
            await asyncio.to_thread(_with_selector, publish)
        else:
            await publish
    except OSError as exc:
        raise UnavailableError from exc


def _with_selector(publish: _Publish) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(publish)
