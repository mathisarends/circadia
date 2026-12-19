from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple, TypedDict
from zoneinfo import ZoneInfo

from pydantic import JsonValue

from circadia.adapters.history_store import EventStore, RecordedEvent
from circadia.config import Config
from circadia.traces.export import export_trace


class WeeklyReport(TypedDict):
    room: str
    week: str
    shutoffs: int
    false_shutoffs: int
    manual_corrections: int


class _Week(NamedTuple):
    room: str
    week: str


class RoomHistory(TypedDict):
    status: dict[str, JsonValue] | None
    lamps: dict[str, dict[str, JsonValue]]
    sensors: dict[str, dict[str, JsonValue]]


class Snapshot(TypedDict):
    rooms: dict[str, RoomHistory]
    last_gap: str | None


class History:
    def __init__(self, config: Config) -> None:
        settings = config.home.history
        if settings is None:
            raise ValueError("History is disabled. Configure history.path and restart the engine.")
        self._store = EventStore(Path(settings.path))
        self._zone = ZoneInfo(config.timezone)

    def events(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        room: str | None = None,
    ) -> Iterator[RecordedEvent]:
        _check_interval(start, end)
        return self._store.read(start, end, room)

    def explain(self, event_id: int) -> list[RecordedEvent]:
        return self._store.related(event_id)

    def snapshot(self, at: datetime, room: str | None = None) -> Snapshot:
        snapshot = Snapshot(rooms={}, last_gap=None)
        kinds = ("state", "hue", "sensor", "connectivity", "gap", "bridge")
        end = _utc(at) + timedelta(microseconds=1)
        for event in self._store.read(None, end, room, kinds=kinds):
            _apply(snapshot, event)
        return snapshot

    def statistics(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        room: str | None = None,
        *,
        within_seconds: int = 20,
    ) -> list[WeeklyReport]:
        _check_interval(start, end)
        if within_seconds <= 0:
            raise ValueError("The return window must be positive")
        window = timedelta(seconds=within_seconds)
        until = _utc(end) + window if end is not None else None
        reports: dict[_Week, WeeklyReport] = {}
        last_shutoff: dict[str, tuple[datetime, WeeklyReport]] = {}
        for event in self._store.read(start, until, room, kinds=("state", "sensor", "manual")):
            name = event["room"]
            when = datetime.fromisoformat(event["at"])
            if event["kind"] == "sensor":
                if event["payload"].get("active") and name in last_shutoff:
                    off, report = last_shutoff.pop(name)
                    if when - off <= window:
                        report["false_shutoffs"] += 1
                continue
            if end is not None and when >= end:
                continue
            if event["kind"] == "state" and not event["payload"].get("automatic_off"):
                continue
            week = when.astimezone(self._zone).strftime("%G-W%V")
            report = reports.setdefault(
                _Week(name, week),
                WeeklyReport(
                    room=name, week=week, shutoffs=0, false_shutoffs=0, manual_corrections=0
                ),
            )
            if event["kind"] == "manual":
                report["manual_corrections"] += 1
            else:
                report["shutoffs"] += 1
                last_shutoff[name] = (when, report)
        return list(reports.values())

    def export(
        self, start: datetime, end: datetime, room: str | None = None
    ) -> Iterator[dict[str, JsonValue]]:
        _check_interval(start, end)
        frames = export_trace(self._store, _utc(start), _utc(end), room)
        return (frame.model_dump(mode="json", exclude_unset=True) for frame in frames)

    def forget(self, room: str | None = None) -> int:
        return self._store.forget(room)


def _check_interval(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and _utc(start) >= _utc(end):
        raise ValueError("--to must be later than --from")


def _utc(at: datetime) -> datetime:
    if at.tzinfo is None:
        raise ValueError("History timestamps need a UTC offset")
    return at.astimezone(UTC)


def _apply(snapshot: Snapshot, event: RecordedEvent) -> None:
    kind, data = event["kind"], event["payload"]
    if kind == "gap":
        snapshot["last_gap"] = event["at"]
        return
    if kind == "bridge":
        state = data["payload"]
        if isinstance(state, dict):
            state = state.get("state")
        if state == "offline":
            for known in snapshot["rooms"].values():
                for sensor in known["sensors"].values():
                    sensor["online"] = False
        return
    room = snapshot["rooms"].setdefault(
        event["room"], RoomHistory(status=None, lamps={}, sensors={})
    )
    if kind == "state":
        room["status"] = {
            key: value for key, value in data.items() if key not in ("automatic_off", "trigger")
        }
    elif kind == "sensor" and isinstance(name := data.get("sensor"), str) and name:
        sensor = room["sensors"].setdefault(name, {})
        _copy_known(sensor, data, ("online", "active", "lux", "battery"))
        if "active" in data:
            sensor["reported_at"] = event["at"]
    elif kind == "connectivity" and isinstance(name := data.get("light"), str):
        room["lamps"].setdefault(name, {})["reachable"] = data["online"]
    elif kind == "hue" and isinstance(name := data.get("lamp"), str):
        lamp = room["lamps"].setdefault(name, {})
        if "kelvin" in data:
            lamp.pop("color", None)
        if "color" in data:
            lamp.pop("kelvin", None)
        _copy_known(lamp, data, ("on", "brightness", "kelvin", "color"))
        lamp["observed_at"] = event["at"]


def _copy_known(
    target: dict[str, JsonValue], source: dict[str, JsonValue], keys: tuple[str, ...]
) -> None:
    for key in keys:
        if source.get(key) is not None:
            target[key] = source[key]
