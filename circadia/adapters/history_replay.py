"""Translate recorded inputs to Circadia's existing, second-resolution replay format."""

from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import Any, TypedDict

from circadia.adapters.history_store import EventStore

_CONTEXT = ("devices", "bridge", "availability", "connectivity")
_INPUTS = (*_CONTEXT, "zigbee", "intent", "manual")


class _Message(TypedDict):
    at: int
    topic: str
    payload: object
    retained: bool


def export_trace(
    store: EventStore, start: datetime, end: datetime, room: str | None
) -> Iterator[Mapping[str, object]]:
    """Seed the decoder even when its retained inventory predates the requested range."""
    inventory: dict[str, list[dict[str, Any]]] = {}
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for name, kind, payload in _context(store, start, room):
        if kind == "devices":
            inventory[name] = payload["payload"]
        else:
            device = payload.get("light") or payload.get("sensor") or ""
            latest[name, kind, device] = payload
    if inventory:
        yield _catalog(0, inventory, retained=True)
    for (name, kind, _), payload in latest.items():
        yield _frame(0, name, kind, payload)
    for event in store.read(start, end, room, kinds=_INPUTS, include_global=True):
        at = int((datetime.fromisoformat(event["at"]) - start).total_seconds())
        if event["kind"] == "devices":
            payload = event["payload"]
            inventory[event["room"]] = payload["payload"]
            yield _catalog(at, inventory, retained=payload["retained"])
        elif event["kind"] in ("manual", "connectivity") or event["payload"]["payload"] is not None:
            yield _frame(at, event["room"], event["kind"], event["payload"])
    # Let the engine check the final deadline even if nobody moved again.
    yield {"at": int((end - start).total_seconds())}


def _context(
    store: EventStore, start: datetime, room: str | None
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    yield from store.replay_context(room)
    for event in store.read(None, start, room, kinds=_CONTEXT, include_global=True):
        yield event["room"], event["kind"], event["payload"]


def _catalog(at: int, inventory: dict[str, list[dict[str, Any]]], *, retained: bool) -> _Message:
    devices = []
    for group in inventory.values():
        devices.extend(group)
    return {
        "at": at,
        "topic": "zigbee2mqtt/bridge/devices",
        "payload": devices,
        "retained": retained,
    }


def _frame(at: int, room: str, kind: str, payload: dict[str, Any]) -> Mapping[str, object]:
    if kind in ("manual", "connectivity"):
        return {"at": at, kind: {"room": room, **payload}}
    return _Message(
        at=at, topic=payload["topic"], payload=payload["payload"], retained=payload["retained"]
    )
