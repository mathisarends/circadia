from __future__ import annotations

from dataclasses import dataclass

from hueify.clip.models import LightEvent, LightUpdate

_ECHO_SECONDS = 3
_BRIGHTNESS_TOLERANCE = 0.6
_MIREK_TOLERANCE = 1
_COLOR_TOLERANCE = 0.002


@dataclass(frozen=True, slots=True)
class ExpectedUpdate:
    desired: LightUpdate
    start: LightUpdate | None
    sent: float
    duration_seconds: float
    echo_after_fade_seconds: float = _ECHO_SECONDS
    dynamic: bool = False

    def brightness_at(self, now: float) -> float | None:
        start, end = self.start, self.desired.brightness
        if end is None or self.desired.is_on is False:
            return None
        elapsed = now - self.sent
        if start is None or elapsed >= self.duration_seconds:
            return end
        before = 0 if start.is_on is False else start.brightness
        if before is None:
            return end
        return before + (end - before) * elapsed / self.duration_seconds

    def matches(self, event: LightEvent, now: float) -> bool:
        elapsed = now - self.sent
        too_late = elapsed > self.duration_seconds + self.echo_after_fade_seconds
        other_power = event.is_on is not None and event.is_on != self.desired.is_on
        if other_power:
            return False
        palette = (
            event.dynamics is not None and event.dynamics.status == "dynamic_palette"
        )
        if too_late and not (self.dynamic and palette):
            return False
        off_acknowledged = event.is_on is False
        if off_acknowledged:
            return True
        same_extras = all(
            value is None or value == expected
            for value, expected in zip(_extra(event), _extra(self.desired), strict=True)
        )
        fade = _Fade(elapsed, self.duration_seconds)
        same_color = self.dynamic or self._color_matches(event, fade)
        return same_extras and self._brightness_matches(event, fade) and same_color

    def _brightness_matches(self, event: LightEvent, fade: _Fade) -> bool:
        before = self.start
        initial = before.brightness if before else None
        if before and before.is_on is False:
            initial = 0
        target = 0 if self.desired.is_on is False else self.desired.brightness
        return fade.passes(
            event.brightness, initial, target, tolerance=_BRIGHTNESS_TOLERANCE
        )

    def _color_matches(self, event: LightEvent, fade: _Fade) -> bool:
        before, desired = self.start, self.desired
        mirek = before.mirek if before else None
        if not fade.passes(
            event.mirek, mirek, desired.mirek, tolerance=_MIREK_TOLERANCE
        ):
            return False
        if event.xy is None:
            return True
        if desired.xy is None:
            return False
        origin = before.xy if before else None
        x, y = (origin.x, origin.y) if origin else (None, None)
        x_matches = fade.passes(event.xy.x, x, desired.xy.x, tolerance=_COLOR_TOLERANCE)
        y_matches = fade.passes(event.xy.y, y, desired.xy.y, tolerance=_COLOR_TOLERANCE)
        return x_matches and y_matches


@dataclass(frozen=True, slots=True)
class _Fade:
    elapsed_seconds: float
    duration_seconds: float

    def passes(
        self,
        value: float | None,
        start: float | None,
        end: float | None,
        *,
        tolerance: float,
    ) -> bool:
        if value is None:
            return True
        if end is None:
            return False
        if abs(value - end) <= tolerance:
            return True
        running = self.duration_seconds > 0 and (
            self.elapsed_seconds <= self.duration_seconds
        )
        if start is None or not running:
            return False
        fraction = self.elapsed_seconds / self.duration_seconds
        delivery_margin = min(0.25, _ECHO_SECONDS / self.duration_seconds)
        expected_by_now = start + (end - start) * fraction
        deviation = tolerance + abs(end - start) * delivery_margin
        lowest, highest = min(start, end) - tolerance, max(start, end) + tolerance
        on_schedule = abs(value - expected_by_now) <= deviation
        return lowest <= value <= highest and on_schedule


def changed_properties(update: LightEvent) -> frozenset[str]:
    values = {
        "power": update.is_on,
        "brightness": update.brightness,
        "color_temperature": update.mirek,
        "color": update.xy,
        "gradient": update.gradient,
        "effects": update.effects,
        "timed_effects": update.timed_effects,
    }
    return frozenset(key for key, value in values.items() if value is not None)


def _extra(update: LightUpdate | LightEvent) -> tuple[object, ...]:
    return (update.gradient, update.effects, update.timed_effects)
