"""Monotonic deadlines for external modes and independent daylight control."""

from dataclasses import dataclass, replace
from math import exp


@dataclass(frozen=True)
class Source:
    name: str
    states: tuple[tuple[str, str | None], ...]
    debounce_seconds: float
    ttl_seconds: float


@dataclass(frozen=True)
class Signal:
    source: str
    state: str
    received_at: float | None = None


@dataclass(frozen=True)
class Lease:
    source: str
    mode: str | None
    requested: str | None
    switch_at: float
    expires_at: float

    @property
    def ends_at(self) -> float:
        if self.requested != self.mode:
            return min(self.expires_at, self.switch_at)
        return self.expires_at

    def advance(self, now: float) -> "Lease | None":
        if now >= self.expires_at:
            return None
        if now >= self.switch_at:
            return replace(self, mode=self.requested) if self.requested else None
        return self


@dataclass(frozen=True)
class Inputs:
    # Ordered by descending priority, including pending and temporarily masked sources.
    leases: tuple[Lease, ...] = ()

    @property
    def winner(self) -> Lease | None:
        return next((item for item in self.leases if item.mode), None)

    def update(self, rules: tuple[Source, ...], signal: Signal | None, now: float) -> "Inputs":
        previous = {item.source: item for item in self.leases}
        leases = []
        for rule in rules:
            item = previous.get(rule.name)
            if signal and rule.name == signal.source and signal.state in dict(rule.states):
                at = now if signal.received_at is None else signal.received_at
                item = _receive(rule, item.advance(at) if item else None, signal.state, at)
            if item and (current := item.advance(now)):
                leases.append(current)
        return Inputs(tuple(leases))


@dataclass(frozen=True)
class Levels:
    brightness: float
    kelvin: int


@dataclass(frozen=True)
class Bounds:
    brightness: tuple[float, float]
    kelvin: tuple[int, int]

    def target(self, fraction: float) -> Levels:
        low, high = self.brightness
        warm, cool = self.kelvin
        return Levels(
            max(low, min(high, round(high - (high - low) * fraction, 1))),
            round(warm + (cool - warm) * fraction),
        )

    def limit(self, desired: Levels, previous: Levels) -> Levels:
        # Keep each step small even when a blind opens in one movement.
        brightness = _step(previous.brightness, desired.brightness, 5)
        kelvin = _step(previous.kelvin, desired.kelvin, 150)
        return Levels(
            max(self.brightness[0], min(self.brightness[1], round(brightness, 1))),
            round(max(self.kelvin[0], min(self.kelvin[1], kelvin))),
        )


@dataclass(frozen=True)
class AdaptivePlan:
    target_lux: float
    bounds: Bounds
    phases: tuple[tuple[str, Bounds], ...]
    interval_seconds: float
    hysteresis_lux: float
    exempt_scenes: frozenset[str]


@dataclass(frozen=True)
class DaylightControl:
    at: float | None = None
    lux: float = 0
    filtered: float = 0
    reference: float = 0
    applied: Levels | None = None
    next_at: float = 0

    def observe(
        self, plan: AdaptivePlan, lux: float, at: float, max_age_seconds: float
    ) -> "DaylightControl":
        if self.at is not None and at <= self.at:
            return self
        if self.at is None or at - self.at > max_age_seconds:
            return replace(self, at=at, lux=lux, filtered=lux, reference=lux)
        filtered, reference = self._smoothed(plan, at)
        return replace(self, at=at, lux=lux, filtered=filtered, reference=reference)

    def levels(
        self, plan: AdaptivePlan, phase: str | None, now: float, max_age_seconds: float
    ) -> Levels:
        bounds = dict(plan.phases).get(phase, plan.bounds) if phase else plan.bounds
        if self.at is None or now - self.at > max_age_seconds or now < self.next_at:
            # Hold through sensor loss, still respecting an explicit change of phase.
            if self.applied:
                return bounds.limit(self.applied, self.applied)
            return bounds.target(0)
        _, reference = self._smoothed(plan, now)
        desired = bounds.target(min(1, reference / plan.target_lux))
        if self.applied is None:
            return desired
        return bounds.limit(desired, self.applied)

    def confirm(
        self, plan: AdaptivePlan, levels: Levels, now: float, *, next_at: float
    ) -> "DaylightControl":
        """Record written levels and the smoothed daylight they were chosen for."""
        _, reference = self._smoothed(plan, now)
        return replace(self, applied=levels, reference=reference, next_at=next_at)

    def _smoothed(self, plan: AdaptivePlan, now: float) -> tuple[float, float]:
        # A sensor that only reports changes goes quiet after a step. Its last reading
        # still holds, so keep approaching it between reports.
        if self.at is None:
            return self.filtered, self.reference
        weight = 1 - exp(-max(0, now - self.at) / plan.interval_seconds)
        filtered = self.filtered + weight * (self.lux - self.filtered)
        settled = abs(filtered - self.reference) < plan.hysteresis_lux
        return filtered, self.reference if settled else filtered


def _receive(rule: Source, old: Lease | None, state: str, at: float) -> Lease | None:
    requested = dict(rule.states)[state]
    if not requested and not old:
        return None
    expiry = at + rule.ttl_seconds
    if old and not requested:
        # A pause cannot extend the old playing signal.
        expiry = old.expires_at
    if old and old.requested == requested:
        return replace(old, expires_at=expiry)
    return Lease(
        rule.name, old.mode if old else None, requested, at + rule.debounce_seconds, expiry
    )


def _step(start: float, end: float, delta: float) -> float:
    return max(start - delta, min(start + delta, end))
