from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Literal

from circadia.domain.climate import RoomClimate
from circadia.domain.commands import LightCommand
from circadia.domain.controls import DaylightControl, Inputs
from circadia.domain.lighting import Waking, ZoneState


@dataclass(frozen=True, slots=True)
class SceneRequest:
    scene: str
    expires_at: float


@dataclass(frozen=True, slots=True)
class AmbientReading:
    sensor: str
    lux: float
    at: float
    dark: bool

    def still_dark(self, sensor: str, at: float, max_age_seconds: float) -> bool:
        same_place = self.sensor == sensor
        return self.dark and same_place and at - self.at <= max_age_seconds


@dataclass(frozen=True, slots=True)
class Recovery:
    at: float
    lights: frozenset[str]


@dataclass(frozen=True, slots=True)
class LampHold:
    light: str
    properties: frozenset[str]
    until: float | None


@dataclass(frozen=True, slots=True)
class Context:  # pylint: disable=too-many-instance-attributes # one flat snapshot per room
    lux: float | None = None
    ambient: AmbientReading | None = None
    mode: str | None = None
    inputs: Inputs = field(default_factory=Inputs)
    control: DaylightControl = field(default_factory=DaylightControl)
    manual_until: float | None = None
    fading_until: float | None = None
    leaving: bool = False
    warning: bool = False
    unreachable_lights: frozenset[str] = frozenset()
    recovery: Recovery | None = None
    holds: tuple[LampHold, ...] = ()
    zones: ZoneState = field(default_factory=ZoneState)
    hands_off: bool = False
    waking: Waking = field(default_factory=Waking)
    climate: RoomClimate = field(default_factory=RoomClimate)


@dataclass(frozen=True, slots=True)
class State:
    context: Context = Context()
    zigbee_bridge_online: bool = False
    online_sensors: frozenset[str] = frozenset()
    readings: Mapping[str, bool] = field(default_factory=dict)
    battery: Mapping[str, float] = field(default_factory=dict)
    occupied: bool | None = None
    light_on: bool | None = None
    applied_scene: str | None = None
    schedule_scene_at_last_write: str | None = None
    vacancy_deadline: float | None = None
    scene_override: float | SceneRequest | Literal["manual", "manual_off"] | None = None
    turn_off_retry_at: float | None = None
    automatic_scene_retry_at: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "readings", MappingProxyType(dict(self.readings)))
        object.__setattr__(self, "battery", MappingProxyType(dict(self.battery)))

    def with_context(self, **changes: object) -> State:
        return replace(self, context=replace(self.context, **changes))

    @property
    def climate(self) -> RoomClimate:
        return self.context.climate

    @property
    def lux(self) -> float | None:
        return self.context.lux

    @property
    def automatic_scenes_paused_until(self) -> float | None:
        return (
            self.scene_override
            if isinstance(self.scene_override, (int, float))
            else None
        )

    @property
    def requested_scene(self) -> SceneRequest | None:
        return (
            self.scene_override
            if isinstance(self.scene_override, SceneRequest)
            else None
        )

    @property
    def manual_override(self) -> bool:
        return (
            self.scene_override in ("manual", "manual_off")
            or self.requested_scene is not None
        )

    @property
    def adjusted_by_hand(self) -> bool:
        return self.manual_override or bool(self.context.holds)

    @property
    def in_use(self) -> bool:
        return bool(self.occupied) and not self.context.leaving

    @property
    def scene_write_pending(self) -> bool:
        retrying = self.automatic_scene_retry_at is not None
        return retrying or self.context.recovery is not None

    @property
    def automatic_scenes_blocked(self) -> bool:
        return self.context.hands_off or self.scene_override is not None


type Decision = tuple[State, LightCommand | None]
