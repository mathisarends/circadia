from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from circadia.adapters.offline import VirtualClock
from circadia.config import load
from server.features.simulation.application import SimulateHome


async def test_default_day_follows_local_midnight_between_visits() -> None:
    config = load(Path("config/preview/circadia.yaml"))
    clock = VirtualClock(datetime(2026, 12, 13, 22, 59, tzinfo=UTC), ZoneInfo(config.timezone))
    simulate = SimulateHome(config, clock)

    before = await simulate(day=None, minute=1290, lux=15, occupied=True)
    clock.seconds += 60
    after = await simulate(day=None, minute=1290, lux=15, occupied=False)

    assert before.local.date() == date(2026, 12, 13)
    assert after.local.date() == date(2026, 12, 14)
    assert before.rooms[0]["scene"] == "abendrot"
    assert after.rooms[0]["scene"] is None
