"""Read the same recorded facts from the CLI or a local API."""

from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from circadia.adapters.history_replay import export_trace
from circadia.adapters.history_store import EventStore, RecordedEvent
from circadia.config import Config


class WeeklyReport(TypedDict):
    room: str
    week: str
    shutoffs: int
    false_shutoffs: int
    manual_corrections: int


class RoomHistory(TypedDict):
    status: dict[str, Any] | None
    lamps: dict[str, dict[str, Any]]
    sensors: dict[str, dict[str, Any]]


class Snapshot(TypedDict):
    rooms: dict[str, RoomHistory]
    last_gap: str | None


class History:
    """Blocking, local operations. An async server should run reads on a worker thread."""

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
        *,
        after_id: int | None = None,
    ) -> Iterator[RecordedEvent]:
        _check_interval(start, end)
        return self._store.read(start, end, room, after_id=after_id)

    def explain(self, event_id: int) -> list[RecordedEvent]:
        """Return the input, decision and feedback sharing a cause in the same room."""
        return self._store.related(event_id)

    def snapshot(self, at: datetime, room: str | None = None) -> Snapshot:
        """Last known values as observed, leaving missing readings unknown."""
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
        """Attribute a quick return to the local ISO week of the automatic switch-off."""
        _check_interval(start, end)
        if within_seconds <= 0:
            raise ValueError("The return window must be positive")
        window = timedelta(seconds=within_seconds)
        until = _utc(end) + window if end is not None else None
        reports: dict[tuple[str, str], WeeklyReport] = {}
        pending: dict[str, tuple[datetime, WeeklyReport]] = {}
        for event in self._store.read(start, until, room, kinds=("state", "sensor", "manual")):
            name = event["room"]
            when = datetime.fromisoformat(event["at"])
            if event["kind"] == "sensor":
                if event["payload"].get("active") and name in pending:
                    off, report = pending.pop(name)
                    if when - off <= window:
                        report["false_shutoffs"] += 1
                continue
            if end is not None and when >= end:
                continue
            if event["kind"] == "state" and not event["payload"].get("automatic_off"):
                continue
            week = when.astimezone(self._zone).strftime("%G-W%V")
            report = reports.setdefault(
                (name, week),
                WeeklyReport(
                    room=name, week=week, shutoffs=0, false_shutoffs=0, manual_corrections=0
                ),
            )
            if event["kind"] == "manual":
                report["manual_corrections"] += 1
            else:
                report["shutoffs"] += 1
                pending[name] = (when, report)
        return list(reports.values())

    def export(
        self, start: datetime, end: datetime, room: str | None = None
    ) -> Iterator[Mapping[str, object]]:
        _check_interval(start, end)
        return export_trace(self._store, _utc(start), _utc(end), room)

    def forget(self, room: str | None = None) -> int:
        return self._store.forget(room)


def _utc(at: datetime) -> datetime:
    if at.tzinfo is None:
        raise ValueError("History timestamps need a UTC offset")
    return at.astimezone(UTC)


def _check_interval(start: datetime | None, end: datetime | None) -> None:
    if start is not None and end is not None and _utc(start) >= _utc(end):
        raise ValueError("--to must be later than --from")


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
    elif kind == "sensor" and data.get("sensor"):
        sensor = room["sensors"].setdefault(data["sensor"], {})
        _update(sensor, data, ("online", "active", "lux", "battery"))
        if "active" in data:
            sensor["reported_at"] = event["at"]
    elif kind == "connectivity":
        room["lamps"].setdefault(data["light"], {})["reachable"] = data["online"]
    elif kind == "hue":
        lamp = room["lamps"].setdefault(data["lamp"], {})
        if "kelvin" in data:
            lamp.pop("color", None)
        if "color" in data:
            lamp.pop("kelvin", None)
        _update(lamp, data, ("on", "brightness", "kelvin", "color"))
        lamp["observed_at"] = event["at"]


def _update(target: dict[str, Any], source: dict[str, Any], keys: tuple[str, ...]) -> None:
    for key in keys:
        if source.get(key) is not None:
            target[key] = source[key]
