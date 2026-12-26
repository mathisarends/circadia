import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from datetime import datetime

from circadia.adapters.timeline.events import Boundary, Observation, Payload, Recording
from circadia.adapters.timeline.store import EventStore
from circadia.application import Clock, Journal

_MAINTENANCE_SECONDS = 60
_CAPACITY = 1024


class Writer:
    def __init__(self, store: EventStore, clock: Clock, log: Journal) -> None:
        self._store = store
        self._clock = clock
        self._log = log
        self._ready = asyncio.Event()
        self._pending: list[Observation] = []
        self._overflow = 0
        self._closed = False

    def emit(
        self,
        source: str,
        payload: Payload,
        *,
        room: str | None = None,
        device: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        if len(self._pending) >= _CAPACITY:
            self._overflow += 1
            return
        self._pending.append(
            Observation(
                occurred_at=self._clock.local(),
                source=source,
                payload=payload,
                room=room,
                device=device,
                correlation_id=correlation_id,
            )
        )
        self._ready.set()

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        self.emit("engine", Recording(state=Boundary.START))
        task = asyncio.create_task(self._run())
        try:
            yield
        finally:
            self._closed = True
            self._ready.set()
            await task

    async def _run(self) -> None:
        lost = 0
        since = self._clock.local()
        while True:
            with suppress(TimeoutError):
                await asyncio.wait_for(self._ready.wait(), _MAINTENANCE_SECONDS)
            self._ready.clear()
            now = self._clock.local()
            stopping = self._closed
            batch = self._drain(now)
            if lost:
                batch.insert(0, _gap(since, lost))
            if stopping:
                batch.append(
                    Observation(
                        occurred_at=now,
                        source="engine",
                        payload=Recording(state=Boundary.STOP),
                    )
                )
            try:
                await asyncio.to_thread(self._store.append, batch, now=now)
            except (sqlite3.Error, OSError, ValueError, OverflowError) as exc:
                if not lost:
                    since = batch[0].occurred_at if batch else now
                lost += len(batch) - int(bool(lost))
                self._log.record(
                    "timeline_unavailable", "", lost=lost, error=type(exc).__name__
                )
            else:
                lost = 0
            if stopping:
                return

    def _drain(self, now: datetime) -> list[Observation]:
        batch = self._pending
        self._pending = []
        if self._overflow:
            self._log.record("timeline_overflow", "", lost=self._overflow)
            batch.append(_gap(now, self._overflow))
            self._overflow = 0
        return batch


def _gap(at: datetime, lost: int) -> Observation:
    return Observation(
        occurred_at=at,
        source="engine",
        payload=Recording(state=Boundary.GAP, lost=lost),
    )
