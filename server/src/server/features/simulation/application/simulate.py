from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from circadia.application import Clock
from circadia.config import Config
from circadia.preview import RoomPreview, simulate_home


@dataclass(frozen=True)
class SimulationResult:
    local: datetime
    phase: str | None
    rooms: tuple[RoomPreview, ...]


class SimulateHome:
    def __init__(self, config: Config, clock: Clock) -> None:
        self._config = config
        self._clock = clock
        self._zone = ZoneInfo(config.timezone)
        self._phase_at = config.phase_clock()

    async def __call__(
        self, *, day: date | None, minute: int, lux: float, occupied: bool
    ) -> SimulationResult:
        if day is None:
            day = self._clock.local().date()
        at = time(*divmod(minute, 60))
        local = datetime.combine(day, at, tzinfo=self._zone)
        rooms = await simulate_home(self._config, day, at, lux, occupied=occupied)
        return SimulationResult(local, self._phase_at(local), tuple(rooms))
