"""Monotonic deadlines for external modes."""

from dataclasses import dataclass, replace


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
