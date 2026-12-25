from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from pydantic import JsonValue

from circadia.config import (
    DEFAULT_SCENES,
    Equipment,
    Home,
    Ids,
    Location,
    compact_rooms,
    parse,
    render,
)
from circadia.reconcile import Choose, Comparison, Inventory, reconcile

_LOCATION = "location: {{latitude: {latitude}, longitude: {longitude}}}\n"
_SHARED = """\
timezone: {timezone}
{location}
phases:
  day: 06:30
  evening: {evening}
  night: 23:00

{scenes}# Every room follows this unless it says otherwise.
defaults:
  schedule:
    day: bright
    evening: cosy
    night: dim
  turn_on_when: dark
  turn_off_after: 2m
  transitions: {{enter: 200ms, phase_change: 15m, leave: 8s}}

# circadia sync compares the rooms with Hue and Zigbee2MQTT.
"""
_IDS = (
    "# circadia init and sync keep this list. It ties each name above to its device.\n"
)
_IDS_ORDER = tuple(Ids.model_fields)


@dataclass(frozen=True, slots=True)
class Draft:
    text: str
    rooms: tuple[str, ...]
    warnings: tuple[str, ...]


def draft(
    inventory: object,
    timezone: str,
    assignments: Sequence[str],
    *,
    compact: bool = False,
    choose: Choose | None = None,
    location: Location | None = None,
) -> Draft:
    found = Inventory.model_validate(inventory)
    comparison = reconcile(
        Home(timezone=timezone, rooms={}),
        found,
        assignments=assignments,
        taken_scenes=DEFAULT_SCENES,
        choose=choose,
    )
    rooms, ids = _sections(comparison)
    automated = [name for name, room in rooms.items() if _is_complete(room)]
    if not automated:
        details = " ".join(comparison.notes)
        raise ValueError(
            f"No usable rooms. {details} Try --interactive or --assign IEEE=ROOM."
        )
    shared = _SHARED.format(
        scenes="" if compact else render({"scenes": DEFAULT_SCENES}) + "\n",
        timezone=timezone,
        location="" if location is None else _LOCATION.format(**location.model_dump()),
        evening="18:30" if location is None else "sunset",
    )
    if compact:
        sections = compact_rooms(rooms)
        body = render({"rooms": sections["rooms"]})
        body += "\n# Circadia maintains hardware and ids.\n" + render(
            {"hardware": sections["hardware"]}
        )
    else:
        body = render({"rooms": rooms}) + "\n" + _IDS
    text = shared + body + render({"ids": ids})
    hints = [f"{hint.place[1]}: {hint.message}" for hint in parse(text).hints]
    return Draft(text, tuple(automated), (*comparison.notes, *hints))


class _Sections(NamedTuple):
    rooms: dict[str, dict[str, JsonValue]]
    ids: dict[str, dict[str, JsonValue]]


def _sections(comparison: Comparison) -> _Sections:
    rooms: dict[str, dict[str, Any]] = {}
    ids: dict[str, Any] = {}
    for proposal in comparison.proposals:
        for (section, *place), value in proposal.changes.items():
            entry: dict[str, Any] = rooms if section == "rooms" else ids
            for key in place[:-1]:
                entry = entry.setdefault(key, {})
            entry[place[-1]] = value
    ordered = {name: _equipment_first(rooms[name]) for name in sorted(rooms)}
    ordered_ids = {kind: ids[kind] for kind in _IDS_ORDER if kind in ids}
    return _Sections(ordered, ordered_ids)


def _equipment_first(room: dict[str, JsonValue]) -> dict[str, JsonValue]:
    equipment = [key for key in Equipment.__annotations__ if key in room]
    behavior = [key for key in room if key not in equipment]
    return {key: room[key] for key in (*equipment, *behavior)}


def _is_complete(room: dict[str, Any]) -> bool:
    sensors = room.get("sensors", {}).values()
    return "lamps" in room and any(
        sensor["detects"] in ("motion", "presence") for sensor in sensors
    )
