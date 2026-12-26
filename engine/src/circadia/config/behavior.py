from collections.abc import Mapping
from typing import Annotated, Literal, Self, override

from pydantic import Field, model_validator

from circadia.config.types import (
    Color,
    Duration,
    Model,
    Name,
    Percent,
    Release,
    ScheduleKey,
    Wait,
    advise,
)


class Light(Model):
    """One setting for a lamp: brightness with either warmth or color."""

    brightness: Percent = Field(description="0 is off, 100 is full brightness.")
    warmth: Percent | None = Field(
        default=None,
        description="White light, from 0 (cold daylight) to 100 (candlelight).",
    )
    color: Color | None = Field(
        default=None, description="Colored light instead of warmth."
    )

    @model_validator(mode="after")
    def check_tone(self) -> Self:
        if self.warmth is not None and self.color is not None:
            raise advise("Use either warmth or color, not both.")
        return self

    @override
    def inherit(self, base: Model) -> Self:
        return self


class PhaseLight(Light):
    """The light of a room during a phase, with the lamps that differ from it."""

    lamps: Mapping[Name, Light] = Field(
        default_factory=dict,
        description="Lamps of this room with a light of their own.",
    )


class HueVariant(Model):
    """Adjust a scene from this room's hue_scenes without editing it on the bridge."""

    base: Name = Field(description="An alias in this room's hue_scenes.")
    brightness_factor: float | None = Field(
        default=None,
        gt=0,
        le=1,
        strict=True,
        description="Multiply each saved lamp level by this fraction, e.g. 0.8.",
    )
    brightness: float | None = Field(
        default=None,
        gt=0,
        le=100,
        strict=True,
        description="Absolute brightness in percent instead of brightness_factor.",
    )
    dynamic: bool = Field(
        default=False,
        strict=True,
        description="Play the Hue palette. Only absolute brightness can be adjusted.",
    )
    adaptive: bool = Field(
        default=False,
        strict=True,
        description="Scale by the room's adaptive brightness, keeping Hue colors.",
    )
    lamps: Mapping[Name, Light | Literal["off"]] = Field(
        default_factory=dict, description="Apply these lamp settings last."
    )

    @model_validator(mode="after")
    def check_options(self) -> Self:
        if self.brightness is not None and self.brightness_factor is not None:
            raise advise("Use either brightness or brightness_factor.")
        needs_lamps = self.lamps or self.adaptive or self.brightness_factor is not None
        if self.dynamic and needs_lamps:
            raise advise("Dynamic scenes only support an optional absolute brightness.")
        return self


class Fades(Model):
    enter: Duration = 0
    phase_change: Duration = 0
    leave: Duration = 0
    warn: Duration = Field(
        default=0, description="How long the lamps stay dimmed before they fade out."
    )


class Context(Model):
    """A device or app that asks for a mode while it reports a certain state."""

    states: Mapping[Name, Name | None] = Field(
        min_length=1, description="The mode for each reported state, or null for none."
    )
    priority: int = Field(
        default=0, strict=True, description="The highest active one wins."
    )
    debounce: Duration = 0
    ttl: Wait = Field(description="How long one report counts without a repeat.")

    @model_validator(mode="after")
    def check_lifetime(self) -> Self:
        if self.ttl <= self.debounce:
            raise advise("ttl must be longer than debounce.")
        return self


class AdaptiveRange(Model):
    dark: Annotated[Light, Field(description="The lamps without any daylight.")]
    bright: Annotated[Light, Field(description="The lamps at bright_above_lux.")]

    @model_validator(mode="after")
    def check_order(self) -> Self:
        for light in (self.dark, self.bright):
            if light.warmth is None or light.brightness == 0:
                raise advise("Adaptive light needs warmth and a brightness above 0.")
        if self.dark.brightness < self.bright.brightness or _warmth(
            self.dark
        ) < _warmth(self.bright):
            raise advise("dark must be at least as bright and as warm as bright.")
        return self


class Adaptive(AdaptiveRange):
    """Dim the lamps smoothly while daylight rises."""

    interval: Wait = Field(
        default=10, description="Shortest time between two adjustments."
    )
    phases: Mapping[Name, AdaptiveRange] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_interval(self) -> Self:
        if self.interval < 2:
            raise advise("Adaptive lights need an interval of at least 2s.")
        return self


class WakeUp(Model):
    """Start the first visit of a phase with the light of the night and brighten it."""

    after: Name = Field(description="The phase that begins the day.")
    over: Wait = Field(
        description="How long the lamps take to reach the scheduled light."
    )


type Temperature = Annotated[float, Field(strict=True, ge=5, le=30, multiple_of=0.5)]


class Heating(Model):
    """Setpoints in degrees Celsius. The away limit can only lower the target."""

    schedule: Mapping[ScheduleKey, Temperature | Literal["skip"]] = Field(
        default_factory=dict
    )
    away: Temperature | None = None
    manual_override: Wait | None = Field(
        default=None,
        description="A turn lasts until the next schedule or presence change.",
    )
    lower_early: Duration = 0
    window_detection: bool = Field(
        default=False,
        strict=True,
        description="Infer airing from radiator temperature changes.",
    )
    use_room_temperature: bool = Field(
        default=False, strict=True, description="Supply fresh room readings to a TRVZB."
    )


class Behavior(Model):
    """What a room does. Rooms inherit every setting from defaults, level by level."""

    heating: Heating | None = Field(
        default=None,
        description="Heating defaults apply to rooms with heating or thermostats.",
    )
    schedule: Mapping[ScheduleKey, Name] = Field(
        default_factory=dict,
        description=(
            "A scene for each phase or local time. off keeps the lamps off, manual "
            "leaves them alone and skip drops an inherited entry."
        ),
    )
    turn_on_when: Literal["dark", "always"] = Field(
        default="dark", description="dark compares the daylight with dark_below_lux."
    )
    turn_off_after: Wait = Field(
        default=120,
        description=(
            "Lights-out after the last motion, or after all presence sensors report "
            "clear."
        ),
    )
    transitions: Fades = Fades()
    manual_override: Release = Field(
        default="until_empty",
        description="How long a manual change of the lamps lasts.",
    )
    pause_for: Wait = Field(
        default=1800,
        description="How long the MQTT action set_override pauses the schedule.",
    )
    modes: Mapping[Name, Name] = Field(
        default_factory=dict,
        description="A scene for each mode that MQTT can switch on.",
    )
    contexts: Mapping[Name, Context] = Field(default_factory=dict)
    adaptive: Adaptive | None = None
    wake_up: WakeUp | None = None


class Rule(Model):
    """Light a part of the room while somebody is there."""

    at: Name = Field(description="One of the spots of this room.")
    scene: Name
    after: Duration = Field(
        default=0, description="How long somebody has to be there first."
    )
    phases: tuple[Name, ...] = Field(default=(), description="Only in these phases.")


def _warmth(light: Light) -> float:
    return light.warmth if light.warmth is not None else 0
