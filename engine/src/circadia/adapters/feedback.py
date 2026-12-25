from dataclasses import dataclass

from hueify.clip.models import LightEvent, LightUpdate

_ECHO_SECONDS = 3
_COLOR_TOLERANCE = 0.002


@dataclass(frozen=True, slots=True)
class ExpectedUpdate:
    desired: LightUpdate
    start: LightUpdate | None
    sent: float
    duration_seconds: float
    echo_after_fade_seconds: float = _ECHO_SECONDS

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
        if elapsed > self.duration_seconds + self.echo_after_fade_seconds:
            return False
        if event.is_on is not None and event.is_on != self.desired.is_on:
            return False
        off_acknowledged = event.is_on is False
        if off_acknowledged:
            return True
        if any(
            value is not None and value != expected
            for value, expected in zip(_extra(event), _extra(self.desired), strict=True)
        ):
            return False

        def follows(
            value: float | None,
            start: float | None,
            end: float | None,
            tolerance: float,
        ) -> bool:
            if value is None:
                return True
            if end is None:
                return False
            if abs(value - end) <= tolerance:
                return True
            if (
                start is None
                or not self.duration_seconds
                or elapsed > self.duration_seconds
            ):
                return False
            fraction = elapsed / self.duration_seconds
            delivery_margin = min(0.25, _ECHO_SECONDS / self.duration_seconds)
            expected_by_now = start + (end - start) * fraction
            between_endpoints = (
                min(start, end) - tolerance <= value <= max(start, end) + tolerance
            )
            on_schedule = (
                abs(value - expected_by_now)
                <= tolerance + abs(end - start) * delivery_margin
            )
            return between_endpoints and on_schedule

        before = self.start
        initial = before.brightness if before else None
        if before and before.is_on is False:
            initial = 0
        target = 0 if self.desired.is_on is False else self.desired.brightness
        if not follows(event.brightness, initial, target, 0.6):
            return False
        if not follows(
            event.mirek, before.mirek if before else None, self.desired.mirek, 1
        ):
            return False
        if event.xy is None:
            return True
        origin = before.xy if before else None
        color = self.desired.xy
        return color is not None and (
            follows(event.xy.x, origin.x if origin else None, color.x, _COLOR_TOLERANCE)
            and follows(
                event.xy.y, origin.y if origin else None, color.y, _COLOR_TOLERANCE
            )
        )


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
