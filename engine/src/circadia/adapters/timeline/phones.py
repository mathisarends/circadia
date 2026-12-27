from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Self

from circadia.adapters.timeline.events import PersonPresence
from circadia.application import Clock
from circadia.config import Config

_REFRESH_SECONDS = 3600


@dataclass(frozen=True, slots=True, kw_only=True)
class _Sample:
    home: bool | None
    absent_since: float | None
    reported: float


class Profiles:
    def __init__(
        self,
        config: Config,
        clock: Clock,
        report: Callable[[PersonPresence], None] | None = None,
    ) -> None:
        presence = config.home.presence
        self.names = presence.personal_devices()
        self._people = presence.people
        self._delay = presence.away_after
        self._infer = presence.infer_single_occupant
        self._clock = clock
        self._report = report
        self.live: Callable[[PersonPresence], None] | None = None
        self._previous: dict[str, _Sample] = {}
        self._refresh = False

    def resume(self, previous: Self) -> None:
        for person, profile in self._people.items():
            sample = previous.last_sample(person, profile.devices)
            if sample is not None:
                self._previous[person] = sample
        self.refresh()

    def last_sample(self, person: str, devices: tuple[str, ...]) -> _Sample | None:
        profile = self._people.get(person)
        if profile is None or profile.devices != devices:
            return None
        return self._previous.get(person)

    def refresh(self) -> None:
        self._refresh = True

    def observe(self, readings: Mapping[str, bool | None]) -> None:
        now = self._clock.elapsed()
        changed: set[str] = set()
        for person, profile in self._people.items():
            previous = self._previous.get(person)
            signals = [readings.get(name.casefold()) for name in profile.devices]
            sample = self._sample(signals, previous, now)
            self._previous[person] = sample
            due = now - sample.reported >= _REFRESH_SECONDS
            if previous is None or sample.home != previous.home or due:
                changed.add(person)
        if self._refresh or (self._infer and changed):
            changed.update(self._people)
        for person, sample in self._previous.items():
            reading = PersonPresence(
                person=person, home=sample.home, infer_room=self._infer
            )
            if self.live is not None:
                self.live(reading)
            if person not in changed or self._report is None:
                continue
            self._report(reading)
            self._previous[person] = replace(sample, reported=now)
        self._refresh = False

    def _sample(
        self, signals: list[bool | None], previous: _Sample | None, now: float
    ) -> _Sample:
        home = _present(signals)
        start = None
        if home is False and previous is not None and previous.home is not False:
            start = previous.absent_since
            if start is None:
                start = now
            if now - start < self._delay:
                home = previous.home
        reported = previous.reported if previous else now
        return _Sample(home=home, absent_since=start, reported=reported)


def _present(signals: list[bool | None]) -> bool | None:
    if any(signals):
        return True
    if not signals or None in signals:
        return None
    return False
