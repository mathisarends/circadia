from collections.abc import Iterator
from datetime import datetime
from typing import NamedTuple, NotRequired, TypedDict

from pydantic import JsonValue

from circadia.adapters.history_store import ContextEntry, EventStore

_CONTEXT = ("devices", "bridge", "availability", "connectivity")
_INPUTS = (*_CONTEXT, "zigbee", "intent", "manual")


class _Source(NamedTuple):
    room: str
    kind: str
    device: str


class ExportFrame(TypedDict):
    at: int
    topic: NotRequired[str]
    payload: NotRequired[JsonValue]
    retained: NotRequired[bool]
    manual: NotRequired[dict[str, JsonValue]]
    connectivity: NotRequired[dict[str, JsonValue]]


def export_trace(
    store: EventStore, start: datetime, end: datetime, room: str | None
) -> Iterator[ExportFrame]:
    inventory: dict[str, list[JsonValue]] = {}
    latest: dict[_Source, dict[str, JsonValue]] = {}
    for name, kind, payload in _decoder_setup_before(store, start, room):
        if kind == "devices":
            inventory[name] = _devices(payload)
        else:
            device = payload.get("light") or payload.get("sensor") or ""
            if not isinstance(device, str):
                raise ValueError("Expected a device name in the recorded state")
            latest[_Source(name, kind, device)] = payload
    if inventory:
        yield _catalog(0, inventory, retained=True)
    for source, payload in latest.items():
        yield _frame(0, source.room, source.kind, payload)
    for event in store.read(start, end, room, kinds=_INPUTS):
        at = int((datetime.fromisoformat(event["at"]) - start).total_seconds())
        if event["kind"] == "devices":
            payload = event["payload"]
            inventory[event["room"]] = _devices(payload)
            yield _catalog(at, inventory, retained=_retained(payload))
        elif event["kind"] in ("manual", "connectivity") or event["payload"]["payload"] is not None:
            yield _frame(at, event["room"], event["kind"], event["payload"])
    yield {"at": int((end - start).total_seconds())}


def _decoder_setup_before(
    store: EventStore, start: datetime, room: str | None
) -> Iterator[ContextEntry]:
    yield from store.replay_context(room)
    for event in store.read(None, start, room, kinds=_CONTEXT):
        yield ContextEntry(event["room"], event["kind"], event["payload"])


def _devices(payload: dict[str, JsonValue]) -> list[JsonValue]:
    devices = payload["payload"]
    if not isinstance(devices, list):
        raise ValueError("Expected a device list in the recorded inventory")
    return devices


def _frame(at: int, room: str, kind: str, payload: dict[str, JsonValue]) -> ExportFrame:
    if kind == "manual":
        return {"at": at, "manual": {"room": room, **payload}}
    if kind == "connectivity":
        return {"at": at, "connectivity": {"room": room, **payload}}
    topic = payload["topic"]
    if not isinstance(topic, str):
        raise ValueError("Expected a topic in the recorded message")
    return {
        "at": at,
        "topic": topic,
        "payload": payload["payload"],
        "retained": _retained(payload),
    }


def _retained(payload: dict[str, JsonValue]) -> bool:
    retained = payload["retained"]
    if not isinstance(retained, bool):
        raise ValueError("Expected a boolean retained flag in the recorded message")
    return retained


def _catalog(at: int, inventory: dict[str, list[JsonValue]], *, retained: bool) -> ExportFrame:
    devices = []
    for group in inventory.values():
        devices.extend(group)
    return {
        "at": at,
        "topic": "zigbee2mqtt/bridge/devices",
        "payload": devices,
        "retained": retained,
    }
