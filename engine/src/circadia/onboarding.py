"""Turn a read-only hardware inventory into the first YAML file."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from circadia.config import Equipment, Home, Ids, Location, parse, render
from circadia.reconcile import Choose, Comparison, Inventory, reconcile

_LOCATION = "location: {{latitude: {latitude}, longitude: {longitude}}}\n"
_SHARED = """\
timezone: {timezone}
{location}
phases:
  day: 06:30
  evening: {evening}
  night: 23:00

# One light for every lamp of a room. Both values run from 0 to 100.
scenes:
  bright: {{brightness: 85, warmth: 28}}
  cosy: {{brightness: 40, warmth: 63}}
  dim: {{brightness: 5, warmth: 87}}

# Every room follows this unless it says otherwise.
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
_IDS = "# circadia init and sync keep this list. It ties each name above to its device.\n"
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
    choose: Choose | None = None,
    location: Location | None = None,
) -> Draft:
    found = Inventory.model_validate(inventory)
    comparison = reconcile(
        Home(timezone=timezone, rooms={}),
        found,
        assignments=assignments,
        taken_scenes=("bright", "cosy", "dim"),
        choose=choose,
    )
    rooms, ids = _sections(comparison)
    automated = [name for name, room in rooms.items() if _is_complete(room)]
    if not automated:
        details = " ".join(comparison.notes)
        raise ValueError(f"No usable rooms. {details} Try --interactive or --assign IEEE=ROOM.")
    shared = _SHARED.format(
        timezone=timezone,
        location="" if location is None else _LOCATION.format(**location.model_dump()),
        evening="18:30" if location is None else "sunset",
    )
    text = f"{shared}{render({'rooms': rooms})}\n{_IDS}{render({'ids': ids})}"
    hints = [f"{hint.place[1]}: {hint.message}" for hint in parse(text).hints]
    return Draft(text, tuple(automated), (*comparison.notes, *hints))


def _sections(comparison: Comparison) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """The rooms, and the ID of each name in them."""
    rooms: dict[str, dict[str, Any]] = {}
    ids: dict[str, Any] = {}
    for proposal in comparison.proposals:
        for (section, *place), value in proposal.changes.items():
            entry: dict[str, Any] = rooms if section == "rooms" else ids
            for key in place[:-1]:
                entry = entry.setdefault(key, {})
            entry[place[-1]] = value
    ordered = {name: _ordered(rooms[name]) for name in sorted(rooms)}
    return ordered, {kind: ids[kind] for kind in _IDS_ORDER if kind in ids}


def _ordered(room: dict[str, Any]) -> dict[str, Any]:
    """Put the light level first and the behavior last, whatever was proposed first."""
    equipment = [key for key in Equipment.__annotations__ if key in room]
    behavior = [key for key in room if key not in equipment]
    return {key: room[key] for key in (*equipment, *behavior)}


def _is_complete(room: dict[str, Any]) -> bool:
    sensors = room.get("sensors", {}).values()
    return "lamps" in room and any(sensor["detects"] != "daylight" for sensor in sensors)
