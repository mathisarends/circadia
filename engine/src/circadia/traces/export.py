from collections.abc import Iterator
from datetime import datetime
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, JsonValue, StrictBool

from circadia.adapters.history_store import ContextEntry, EventStore
from circadia.traces.frames import TraceFrame

_CONTEXT = ("devices", "bridge", "availability", "connectivity")
_INPUTS = (*_CONTEXT, "zigbee", "intent", "manual")


class _Source(NamedTuple):
    room: str
    kind: str
    device: str


class _Inventory(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    payload: list[dict[str, JsonValue]]
    retained: StrictBool


def export_trace(
    store: EventStore, start: datetime, end: datetime, room: str | None
) -> Iterator[TraceFrame]:
    inventory: dict[str, list[dict[str, JsonValue]]] = {}
    latest: dict[_Source, dict[str, JsonValue]] = {}
    for name, kind, payload in _decoder_setup_before(store, start, room):
        if kind == "devices":
            inventory[name] = _Inventory.model_validate(payload).payload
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
            recorded = _Inventory.model_validate(event["payload"])
            inventory[event["room"]] = recorded.payload
            yield _catalog(at, inventory, retained=recorded.retained)
        elif event["kind"] in ("manual", "connectivity") or event["payload"]["payload"] is not None:
            yield _frame(at, event["room"], event["kind"], event["payload"])
    yield TraceFrame(at=int((end - start).total_seconds()))


def _decoder_setup_before(
    store: EventStore, start: datetime, room: str | None
) -> Iterator[ContextEntry]:
    yield from store.replay_context(room)
    for event in store.read(None, start, room, kinds=_CONTEXT):
        yield ContextEntry(event["room"], event["kind"], event["payload"])


def _frame(at: int, room: str, kind: str, payload: dict[str, JsonValue]) -> TraceFrame:
    if kind in ("manual", "connectivity"):
        return TraceFrame.model_validate({"at": at, kind: {**payload, "room": room}})
    return TraceFrame.model_validate(
        {
            "at": at,
            "topic": payload.get("topic"),
            "payload": payload["payload"],
            "retained": payload.get("retained"),
        },
        strict=True,
    )


def _catalog(
    at: int, inventory: dict[str, list[dict[str, JsonValue]]], *, retained: bool
) -> TraceFrame:
    devices = []
    for group in inventory.values():
        devices.extend(group)
    return TraceFrame(at=at, topic="zigbee2mqtt/bridge/devices", payload=devices, retained=retained)
