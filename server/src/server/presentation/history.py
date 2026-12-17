"""Read the engine's history on the same session as the live view."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from itertools import islice
from typing import Annotated

from fastapi_canon import Error, Inject
from fastapi_canon.integrations.websockets import WebSocketChannel
from pydantic import AwareDatetime, Field

from circadia.adapters.history_store import EventNotFound, RecordedEvent
from circadia.config import Config
from circadia.history import History
from server.presentation.contracts import EventPage, HistoryEvent, HistorySnapshot, WeeklyStatistics

type _Id = Annotated[int, Field(gt=0, le=9_007_199_254_740_991)]


class _Unavailable(Exception):
    """The service has no readable history."""


class _InvalidRange(Exception):
    """The end must follow the start."""


channel = WebSocketChannel(
    namespace="history",
    raises=[
        Error(
            _Unavailable,
            status=503,
            code="history_unavailable",
            title="History is disabled or unavailable",
        ),
        Error(
            _InvalidRange, status=422, code="invalid_history_range", title="End must follow start"
        ),
        Error(EventNotFound, status=404, code="event_not_found", title="No such recorded event"),
    ],
)


@channel.method("events", summary="Page through the timeline in a half-open time interval.")
async def _events(
    start: AwareDatetime,
    end: AwareDatetime,
    config: Inject[Config],
    *,
    room: str | None = None,
    after_id: _Id | None = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 100,
) -> EventPage:
    _check_range(start, end)

    def page(history: History) -> EventPage:
        events = history.events(start, end, room, after_id=after_id)
        rows = list(islice(events, limit + 1))
        cursor = rows[limit - 1]["id"] if len(rows) > limit else None
        return EventPage(events=[_summary(row) for row in rows[:limit]], next_after_id=cursor)

    return await _read(config, page)


@channel.method("snapshot", summary="Last known values at an instant, by room and device name.")
async def _snapshot(
    at: AwareDatetime, config: Inject[Config], room: str | None = None
) -> HistorySnapshot:
    return await _read(
        config, lambda history: HistorySnapshot.model_validate(history.snapshot(at, room))
    )


@channel.method("explain", summary="Follow one request or input through the engine and Hue.")
async def _explain(event_id: _Id, config: Inject[Config]) -> list[HistoryEvent]:
    return await _read(config, lambda history: [_summary(row) for row in history.explain(event_id)])


@channel.method(
    "statistics", summary="Count shutoffs, quick returns and manual changes by local ISO week."
)
async def _statistics(
    start: AwareDatetime,
    end: AwareDatetime,
    config: Inject[Config],
    room: str | None = None,
    within_seconds: Annotated[int, Field(ge=1, le=86400)] = 20,
) -> list[WeeklyStatistics]:
    _check_range(start, end)
    reports = await _read(
        config, lambda history: history.statistics(start, end, room, within_seconds=within_seconds)
    )
    return [WeeklyStatistics.model_validate(report) for report in reports]


async def _read[T](config: Config, query: Callable[[History], T]) -> T:
    if config.home.history is None or not config.home.history.api:
        raise _Unavailable
    try:
        return await asyncio.to_thread(query, History(config))
    except EventNotFound:
        raise
    except (OSError, ValueError, OverflowError) as exc:
        raise _Unavailable from exc


def _check_range(start: datetime, end: datetime) -> None:
    if start >= end:
        raise _InvalidRange


def _summary(row: RecordedEvent) -> HistoryEvent:
    data = row["payload"]
    kind = row["kind"]
    action = {}
    if kind == "command":
        action = data["command"]
    elif kind == "intent" and not data["retained"]:
        action = data["payload"]
    return HistoryEvent(
        id=row["id"],
        at=datetime.fromisoformat(row["at"]),
        room=row["room"],
        kind=kind,
        correlation_id=row["correlation_id"],
        action=action.get("action"),
        reason=data.get("reason"),
        trigger=data.get("trigger"),
        scene=action.get("scene", data.get("scene")),
        lamp=data.get("lamp", data.get("light")),
        sensor=data.get("sensor") if kind in ("sensor", "availability", "zigbee") else None,
        active=data.get("active"),
        lux=data.get("lux"),
        online=data.get("online"),
        on=data.get("on", data.get("light_on")),
        echo=data.get("echo"),
    )
