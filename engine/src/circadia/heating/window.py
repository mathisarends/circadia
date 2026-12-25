from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

_INTERVAL_SECONDS = 270
_TIMEOUT_SECONDS = 1800
_CHANGE = 1.5
AIRING_TEMPERATURE = 12


class _Point(NamedTuple):
    at: float
    temperature: float


@dataclass(frozen=True, slots=True)
class Window:
    history: tuple[_Point, ...] = ()
    until: float | None = None

    def observe(self, now: float, temperature: float) -> Window:
        history = tuple(
            item for item in self.history if now - item.at <= _INTERVAL_SECONDS
        )
        until = self.until
        if until is None:
            changed = any(value - temperature > _CHANGE for _, value in history)
            if changed:
                until = now + _TIMEOUT_SECONDS
        else:
            changed = any(temperature - value > _CHANGE for _, value in history)
            if changed:
                until = None
        point = _Point(now, temperature)
        return Window((point,) if changed else (*history[-128:], point), until)
