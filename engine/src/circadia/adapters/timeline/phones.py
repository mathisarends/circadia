from collections.abc import Callable, Mapping
from dataclasses import dataclass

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
        self, config: Config, clock: Clock, report: Callable[[PersonPresence], None]
    ) -> None:
        presence = config.home.presence
        self.names = presence.personal_devices()
        self._people = presence.people
        self._delay = presence.away_after
        self._infer = presence.infer_single_occupant
        self._clock = clock
        self._report = report
        self._previous: dict[str, _Sample] = {}

    def observe(self, readings: Mapping[str, bool | None]) -> None:
        now = self._clock.elapsed()
        for person, profile in self._people.items():
            previous = self._previous.get(person)
            signals = [readings.get(name.casefold()) for name in profile.devices]
            home = _present(signals)
            start = None
            if home is False and previous is not None and previous.home is not False:
                start = previous.absent_since
                if start is None:
                    start = now
                if now - start < self._delay:
                    home = previous.home
            reported = previous.reported if previous else now
            if (
                previous is None
                or home != previous.home
                or now - reported >= _REFRESH_SECONDS
            ):
                self._report(
                    PersonPresence(
                        person=person,
                        home=home,
                        infer_room=self._infer,
                    )
                )
                reported = now
            self._previous[person] = _Sample(
                home=home, absent_since=start, reported=reported
            )


def _present(signals: list[bool | None]) -> bool | None:
    if any(signals):
        return True
    if not signals or None in signals:
        return None
    return False
