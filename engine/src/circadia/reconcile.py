import re
import unicodedata
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal, NamedTuple
from uuid import UUID

from pydantic import BaseModel

from circadia.config import Address, Home, HomeRoom

type Changes = Mapping[tuple[str, ...], object]
type Choose = Callable[[str, tuple[str, ...], str | None], str | None]

_DARK_BELOW_LUX = 100


class FoundSensor(BaseModel):
    name: str
    ieee: Address
    capabilities: tuple[str, ...]
    available: bool | None = None

    def alias(self, room: str, taken: Iterable[str]) -> str:
        local = self.name.partition("/")[2] or self.name
        return _unique(_slug_without_room(local, room, "sensor"), taken)

    @property
    def detects(self) -> str | None:
        if "presence" in self.capabilities:
            return "presence"
        if "occupancy" in self.capabilities:
            return "motion"
        if {"temperature", "humidity"}.issubset(self.capabilities):
            return "climate"
        return "daylight" if self.measures_light else None

    @property
    def measures_light(self) -> bool:
        return "illuminance" in self.capabilities


class FoundRoom(BaseModel):
    name: str
    id: UUID
    lights: tuple[UUID, ...]


class FoundLight(BaseModel):
    name: str
    id: UUID
    available: bool | None = None
    dimmable: bool = True
    temperature: bool = True


class FoundScene(BaseModel):
    name: str
    hue_scene_id: UUID
    room: UUID
    lights: tuple[UUID, ...]


class SensorInventory(BaseModel):
    devices: list[FoundSensor]


class Inventory(SensorInventory):
    """The output of circadia discover --hue."""

    rooms: list[FoundRoom]
    lights: list[FoundLight]
    scenes: list[FoundScene] = []


@dataclass(frozen=True, slots=True)
class Proposal:
    key: str
    message: str
    changes: Changes
    device: Mapping[str, str] | None = None

    @property
    def ignoring(self) -> Changes:
        if self.device is None:
            raise ValueError(f"{self.key} cannot be ignored. Your file already has it.")
        return {("ignored", self.key.replace(".", "_")): dict(self.device)}


@dataclass(frozen=True, slots=True)
class Comparison:
    proposals: tuple[Proposal, ...]
    notes: tuple[str, ...]


def reconcile(
    home: Home,
    inventory: Inventory,
    *,
    assignments: Sequence[str] = (),
    taken_scenes: Collection[str] = (),
    choose: Choose | None = None,
) -> Comparison:
    comparison = _Comparison(home, inventory, taken_scenes)
    return comparison.run(assignments, choose)


class _Owner(NamedTuple):
    room: str
    alias: str


# smelt: ignore[modeling/missing-dataclass-option] -- Matching fills it in step by step.
@dataclass(slots=True)
class _ProposedRoom:
    found: FoundRoom | None
    home: HomeRoom
    is_new: bool = False
    lamps: set[str] = field(default_factory=set)
    sensors: set[str] = field(default_factory=set)
    scenes: set[str] = field(default_factory=set)


class _Comparison:
    def __init__(
        self, home: Home, inventory: Inventory, taken_scenes: Collection[str]
    ) -> None:
        self._home = home
        self._inventory = inventory
        self._taken_scenes = {*taken_scenes, "off", "manual", "skip"}
        self._lights = {light.id: light for light in inventory.lights}
        self._names = home.ids.names()
        self._twins = _twins(light.name for light in inventory.lights)
        self._lamp_names: set[str] = set()
        self._ignored = _ignored_devices(home)
        self._targets: dict[str, _ProposedRoom] = {}
        self._proposals: list[Proposal] = []
        self._notes: list[str] = []

    def run(self, assignments: Sequence[str], choose: Choose | None) -> Comparison:
        self._link_hue_rooms()
        for name, target in self._targets.items():
            if target.is_new and target.found is not None:
                self._propose_room(name, target, target.found)
        sensors = self._group_sensors(assignments, choose)
        for name, target in self._targets.items():
            if target.found is not None and not target.is_new:
                self._compare_lamps(name, target, target.found)
            if target.found is not None:
                self._compare_scenes(name, target, target.found)
            self._add_sensors(name, target, sensors.get(name, []))
        self._find_renames()
        self._find_missing()
        return Comparison(
            tuple(_merge_new_rooms(self._proposals, self._targets)), tuple(self._notes)
        )

    def _link_hue_rooms(self) -> None:
        free = {
            room.id: room
            for room in self._inventory.rooms
            if str(room.id) not in self._ignored
        }
        unlinked = []
        for name, room in self._home.rooms.items():
            found = free.pop(room.hue_room, None) if room.hue_room else None
            self._targets[name] = _ProposedRoom(
                found,
                room,
                lamps=set(room.lamps),
                sensors=set(room.sensors),
                scenes=set(room.hue_scenes),
            )
            if found is None:
                unlinked.append(name)
                continue
            if found.name != room.name:
                message = f'Hue calls this room "{found.name}".'
                self._propose(
                    f"{name}.name", message, {("rooms", name, "name"): found.name}
                )
            self._rename_hue_room(name, found)
        for name in unlinked:
            target = self._targets[name]
            lamps = {lamp.hue for lamp in target.home.lamps.values()}
            match = next(
                (room for room in free.values() if lamps.intersection(room.lights)),
                None,
            )
            if match is not None:
                del free[match.id]
                target.found = match
                self._propose(
                    f"{name}.hue_room",
                    f'Its lamps are in the Hue room "{match.name}".',
                    self._name_with_id(
                        ("rooms", name, "hue_room"),
                        "hue_rooms",
                        name=match.name,
                        identifier=match.id,
                    ),
                )
            elif target.home.hue_room is not None:
                message = (
                    "Hue no longer has this room. Accepting removes all its settings."
                )
                self._propose(name, message, {("rooms", name): None})
        twins = _twins(room.name for room in self._inventory.rooms)
        for room in sorted(free.values(), key=lambda item: (item.name, item.id)):
            if room.name in twins:
                self._notes.append(
                    f'Several Hue rooms are called "{room.name}". Rename them in the '
                    "Hue app."
                )
                continue
            name = _unique(_slug(room.name, "room"), self._targets)
            self._targets[name] = _ProposedRoom(room, HomeRoom(), is_new=True)

    def _propose_room(self, name: str, target: _ProposedRoom, found: FoundRoom) -> None:
        changes: dict[tuple[str, ...], object] = {
            ("rooms", name, "name"): found.name,
            **self._name_with_id(
                ("rooms", name, "hue_room"),
                "hue_rooms",
                name=found.name,
                identifier=found.id,
            ),
        }
        for light in self._by_name(found.lights):
            changes.update(self._lamp_changes(name, target, light))
        self._propose(
            name,
            f'New Hue room "{found.name}" with {len(target.lamps)} lamp(s).',
            changes,
            device={"hue": str(found.id)},
        )

    def _compare_lamps(
        self, name: str, target: _ProposedRoom, found: FoundRoom
    ) -> None:
        known = {lamp.hue for lamp in target.home.lamps.values()}
        for light in self._by_name(found.lights):
            if light in known:
                continue
            changes = self._lamp_changes(name, target, light)
            if not changes:
                continue
            owner = self._owner(light)
            alias = next(
                place[3] for place, value in changes.items() if value is not None
            )
            label = self._lights[light].name
            message = f'New lamp "{label}".'
            if owner is not None:
                message = f'Hue has moved the lamp "{label}" here from {owner.room}.'
            device = None if owner else {"hue": str(light)}
            self._propose(f"{name}.lamps.{alias}", message, changes, device=device)

    def _compare_scenes(
        self, name: str, target: _ProposedRoom, found: FoundRoom
    ) -> None:
        known = set(target.home.hue_scenes.values())
        usable = {light for light in found.lights if self._is_usable(light)}
        scenes = [scene for scene in self._inventory.scenes if scene.room == found.id]
        twins = _twins(scene.name for scene in scenes)
        label = self._names.get(str(found.id), found.name)
        for scene in sorted(scenes, key=lambda item: (item.name, item.hue_scene_id)):
            identifier = scene.hue_scene_id
            if identifier in known or str(identifier) in self._ignored:
                continue
            if scene.name in twins:
                self._notes.append(
                    f'{name}: Several Hue scenes are called "{scene.name}", so they '
                    "stay out."
                )
                continue
            if not scene.lights or not usable.issuperset(scene.lights):
                self._notes.append(
                    f'{name}: The Hue scene "{scene.name}" also controls other '
                    "devices, so it stays out."
                )
                continue
            alias = _unique(
                _slug(scene.name, "scene"), target.scenes | self._taken_scenes
            )
            target.scenes.add(alias)
            self._propose(
                f"{name}.hue_scenes.{alias}",
                f'New Hue scene "{scene.name}".',
                self._name_with_id(
                    ("rooms", name, "hue_scenes", alias),
                    "hue_scenes",
                    label,
                    name=scene.name,
                    identifier=identifier,
                ),
                device={"hue": str(identifier)},
            )

    def _add_sensors(
        self, name: str, target: _ProposedRoom, sensors: list[FoundSensor]
    ) -> None:
        home = target.home
        sources = [
            key for key, sensor in home.sensors.items() if sensor.detects == "daylight"
        ]
        label = target.found.name if target.found is not None else home.name or name
        added: dict[str, FoundSensor] = {}
        for sensor in sensors:
            alias = sensor.alias(label, target.sensors)
            target.sensors.add(alias)
            added[alias] = sensor
            place = ("rooms", name, "sensors", alias)
            changes = self._name_with_id(
                place, "zigbee", name=sensor.name, identifier=sensor.ieee
            )
            changes[place] = {"zigbee": sensor.name, "detects": sensor.detects}
            if sensor.detects == "daylight":
                sources.append(alias)
                if len(sources) == 2 and home.daylight_from is None:
                    changes["rooms", name, "daylight_from"] = sources[0]
                    self._notes.append(
                        f"{name}: Several sensors detect daylight. "
                        f"daylight_from picks {sources[0]}."
                    )
            self._propose(
                f"{name}.sensors.{alias}",
                f'New sensor "{sensor.name}", which detects {sensor.detects}.',
                changes,
                device={"zigbee": sensor.ieee},
            )
        if not target.is_new:
            return
        measuring = [alias for alias, sensor in added.items() if sensor.measures_light]
        if measuring:
            self._propose(
                name, "", {("rooms", name, "dark_below_lux"): _DARK_BELOW_LUX}
            )
        elif added:
            self._propose(name, "", {("rooms", name, "turn_on_when"): "always"})
            self._notes.append(
                f"{name}: No sensor measures light, so the lamps also turn on by day."
            )
        if len(measuring) > 1 and not sources:
            self._propose(name, "", {("rooms", name, "daylight_from"): measuring[0]})
            self._notes.append(
                f"{name}: Several sensors measure light. daylight_from picks "
                f"{measuring[0]}."
            )

    def _rename_hue_room(self, name: str, found: FoundRoom) -> None:
        old = self._names.get(str(found.id))
        if old is None or old == found.name:
            return
        changes = self._name_with_id(
            ("rooms", name, "hue_room"),
            "hue_rooms",
            name=found.name,
            identifier=found.id,
        )
        scenes = {scene.hue_scene_id: scene.name for scene in self._inventory.scenes}
        for alias, scene in self._home.rooms[name].hue_scenes.items():
            pinned = self._names[str(scene)]
            current = scenes.get(scene, pinned)
            if current != pinned:
                changes["rooms", name, "hue_scenes", alias] = current
            changes["ids", "hue_scenes", found.name, current] = str(scene)
        message = f'Hue now calls the room "{old}" "{found.name}".'
        self._propose(f"{name}.hue_room", message, changes)

    def _find_renames(self) -> None:
        sensors = {device.ieee: device.name for device in self._inventory.devices}
        scenes = {scene.hue_scene_id: scene.name for scene in self._inventory.scenes}
        for name, room in self._home.rooms.items():
            for alias, lamp in room.lamps.items():
                light = self._lights.get(lamp.hue)
                if light is not None and light.name not in self._twins:
                    place = ("rooms", name, "lamps", alias, "hue")
                    self._rename(
                        place, "hue_lamps", identifier=lamp.hue, new=light.name
                    )
            for alias, sensor in room.sensors.items():
                if sensor.zigbee in sensors:
                    place = ("rooms", name, "sensors", alias, "zigbee")
                    self._rename(
                        place,
                        "zigbee",
                        identifier=sensor.zigbee,
                        new=sensors[sensor.zigbee],
                    )
            found = self._targets[name].found
            label = self._names.get(str(room.hue_room))
            room_kept_its_name = found is not None and label == found.name
            if not room_kept_its_name:
                continue
            for alias, scene in room.hue_scenes.items():
                if scene in scenes:
                    place = ("rooms", name, "hue_scenes", alias)
                    self._rename(
                        place, "hue_scenes", label, identifier=scene, new=scenes[scene]
                    )

    def _rename(
        self,
        place: tuple[str, ...],
        kind: Literal["hue_lamps", "zigbee", "hue_scenes"],
        *within: str,
        identifier: object,
        new: str,
    ) -> None:
        old = self._names.get(str(identifier))
        if old is None or old == new:
            return
        app = "Zigbee2MQTT" if kind == "zigbee" else "Hue"
        changes = self._name_with_id(
            place, kind, *within, name=new, identifier=identifier
        )
        self._propose(
            ".".join(place[1:4]), f'{app} now calls "{old}" "{new}".', changes
        )

    def _find_missing(self) -> None:
        sensors = {device.ieee for device in self._inventory.devices}
        scenes = {scene.hue_scene_id for scene in self._inventory.scenes}
        for name, room in self._home.rooms.items():
            for alias, lamp in room.lamps.items():
                if lamp.hue not in self._lights:
                    message = "Hue no longer has this lamp."
                    self._propose(
                        f"{name}.lamps.{alias}",
                        message,
                        self._without_lamp(name, alias),
                    )
            for alias, scene in room.hue_scenes.items():
                if scene not in scenes:
                    self._remove(
                        "Hue no longer has this scene.", name, "hue_scenes", alias
                    )
            for alias, sensor in room.sensors.items():
                if sensor.zigbee not in sensors:
                    self._remove(
                        "Zigbee2MQTT no longer has this sensor.", name, "sensors", alias
                    )

    def _remove(self, message: str, *place: str) -> None:
        self._propose(".".join(place), message, {("rooms", *place): None})

    def _propose(
        self,
        key: str,
        message: str,
        changes: Changes,
        *,
        device: Mapping[str, str] | None = None,
    ) -> None:
        self._proposals.append(Proposal(key, message, changes, device))

    def _by_name(self, lights: Iterable[UUID]) -> list[UUID]:
        known = [self._lights[light] for light in lights if light in self._lights]
        return [
            light.id for light in sorted(known, key=lambda item: (item.name, item.id))
        ]

    def _lamp_changes(
        self, name: str, target: _ProposedRoom, light: UUID
    ) -> dict[tuple[str, ...], object]:
        found = self._lights.get(light)
        if found is None or str(light) in self._ignored:
            return {}
        if not found.dimmable:
            self._notes.append(
                f'{name}: "{found.name}" cannot be dimmed, so it stays out.'
            )
            return {}
        changes: dict[tuple[str, ...], object] = {}
        owner = self._owner(light)
        if owner is not None:
            changes.update(self._without_lamp(owner.room, owner.alias))
        label = target.found.name if target.found is not None else name
        alias = _unique(_slug_without_room(found.name, label, "lamp"), target.lamps)
        target.lamps.add(alias)
        place = ("rooms", name, "lamps", alias)
        changes.update(
            self._name_with_id(
                place, "hue_lamps", name=self._lamp_name(found, label), identifier=light
            )
        )
        entry = {"hue": changes[place]}
        if not found.temperature:
            entry["tone"] = "fixed"
        changes[place] = entry
        return changes

    def _lamp_name(self, light: FoundLight, room: str) -> str:
        pinned = self._names.get(str(light.id))
        if pinned is not None:
            return pinned
        if light.name not in self._twins:
            return light.name
        taken = self._home.ids.hue_lamps
        base = f"{light.name} ({room})"
        candidate, suffix = base, 1
        while candidate in taken or candidate in self._lamp_names:
            suffix += 1
            candidate = f"{base} {suffix}"
        self._lamp_names.add(candidate)
        return candidate

    def _without_lamp(self, room: str, alias: str) -> dict[tuple[str, ...], object]:
        changes: dict[tuple[str, ...], object] = {("rooms", room, "lamps", alias): None}
        for phase, light in self._home.rooms[room].light.items():
            if alias in light.lamps:
                changes["rooms", room, "light", phase, "lamps", alias] = None
        return changes

    def _owner(self, light: UUID) -> _Owner | None:
        for name, room in self._home.rooms.items():
            for alias, lamp in room.lamps.items():
                if lamp.hue == light:
                    return _Owner(name, alias)
        return None

    def _is_usable(self, light: UUID) -> bool:
        found = self._lights.get(light)
        return found is not None and found.dimmable and str(light) not in self._ignored

    def _group_sensors(
        self, assignments: Sequence[str], choose: Choose | None
    ) -> dict[str, list[FoundSensor]]:
        wanted = self._assigned_rooms(assignments)
        known: set[str] = set()
        for home in self._home.rooms.values():
            known.update(sensor.zigbee for sensor in home.sensors.values())
            known.update(valve.zigbee for valve in home.thermostats.values())
        grouped: dict[str, list[FoundSensor]] = {}
        for sensor in sorted(
            self._inventory.devices, key=lambda item: (item.name, item.ieee)
        ):
            if (
                sensor.detects is None
                or sensor.ieee in known
                or sensor.ieee in self._ignored
            ):
                continue
            room = wanted.pop(sensor.ieee, None) or self._room_in_name(sensor)
            label = f'"{sensor.name}" ({sensor.ieee}, {sensor.detects})'
            if choose is not None:
                room = choose(label, tuple(self._targets), room)
            if room is None:
                self._notes.append(
                    f"The sensor {label} has no room. Add --assign {sensor.ieee}=ROOM."
                )
                continue
            grouped.setdefault(room, []).append(sensor)
        if wanted:
            raise ValueError(f"Not a new sensor: {', '.join(wanted)}")
        return grouped

    def _assigned_rooms(self, assignments: Sequence[str]) -> dict[str, str]:
        rooms: dict[str, str] = {}
        for item in assignments:
            address, _, room = item.rpartition("=")
            matches = [
                device.ieee
                for device in self._inventory.devices
                if address in (device.ieee, device.name)
            ]
            if len(matches) > 1:
                raise ValueError(
                    f"Ambiguous {address}. Choose from {', '.join(matches)}."
                )
            if matches:
                address = matches[0]
            if room not in self._targets or address in rooms:
                names = ", ".join(self._targets)
                raise ValueError(f"Expected unique IEEE=ROOM. Available rooms: {names}")
            rooms[address] = room
        return rooms

    def _room_in_name(self, sensor: FoundSensor) -> str | None:
        head, separator, _ = sensor.name.partition("/")
        key = _slug(head, "")
        matches = []
        for name, target in self._targets.items():
            label = _slug(
                target.found.name if target.found else target.home.name or name, ""
            )
            if not label:
                continue
            if key == label or (not separator and key.startswith(label + "_")):
                matches.append(name)
        return matches[0] if len(matches) == 1 else None

    def _name_with_id(
        self,
        place: tuple[str, ...],
        kind: str,
        *within: str,
        name: str,
        identifier: object,
    ) -> dict[tuple[str, ...], object]:
        changes: dict[tuple[str, ...], object] = {place: name}
        if str(self._home.ids.table(kind, *within).get(name)) != str(identifier):
            changes["ids", kind, *within, name] = str(identifier)
        return changes


def _ignored_devices(home: Home) -> set[str]:
    return {str(device.hue or device.zigbee) for device in home.ignored.values()}


def _twins(names: Iterable[str]) -> set[str]:
    seen: set[str] = set()
    twins = set()
    for name in names:
        if name in seen:
            twins.add(name)
        seen.add(name)
    return twins


def _merge_new_rooms(
    proposals: Iterable[Proposal], targets: Mapping[str, _ProposedRoom]
) -> Iterable[Proposal]:
    rooms: dict[str, Proposal] = {}
    others = []
    for proposal in proposals:
        name = proposal.key.partition(".")[0]
        if not targets[name].is_new:
            others.append(proposal)
        elif name not in rooms:
            rooms[name] = proposal
        else:
            first = rooms[name]
            changes = {**first.changes, **proposal.changes}
            rooms[name] = Proposal(first.key, first.message, changes, first.device)
    return [*rooms.values(), *others]


def _slug_without_room(value: str, room: str, fallback: str) -> str:
    key = _slug(value, fallback)
    short = key.removeprefix(_slug(room, "") + "_")
    return short if short[:1].isalpha() else key


def _slug(value: str, fallback: str) -> str:
    folded = value.casefold().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    text = unicodedata.normalize("NFKD", folded).encode("ascii", "ignore").decode()
    key = re.sub("[^a-z0-9]+", "_", text).strip("_")
    if not key:
        return fallback
    return key if key[0].isalpha() else f"{fallback}_{key}"


def _unique(key: str, taken: Iterable[str]) -> str:
    candidate = key
    suffix = 1
    while candidate in taken:
        suffix += 1
        candidate = f"{key}_{suffix}"
    return candidate
