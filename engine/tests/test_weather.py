from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx2
import pytest

from circadia.adapters.offline import SilentJournal, VirtualClock
from circadia.adapters.weather import Forecast, Weather
from circadia.config import load
from circadia.domain import AirReportEvent


@pytest.mark.parametrize("age", [2700, -120])
def test_stale_and_future_weather_rejected(age: int) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    forecast = Forecast.model_validate(
        {
            "current": {
                "time": int(now.timestamp()) - age,
                "temperature_2m": 4,
                "relative_humidity_2m": 92,
            }
        }
    )
    with pytest.raises(ValueError, match="out of date"):
        forecast.observation(now)


@pytest.mark.parametrize("age", [0, 900])
async def test_weather_only_for_opted_in_rooms(age: int) -> None:
    clock = VirtualClock(datetime(2026, 1, 1, tzinfo=UTC), ZoneInfo("Europe/Berlin"))
    requests: list[httpx2.Request] = []
    reports: dict[str, AirReportEvent] = {}

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        assert request.url.params["longitude"] == "13.4"
        return httpx2.Response(
            200,
            json={
                "current": {
                    "time": int(clock.start.timestamp()) - age,
                    "temperature_2m": -4,
                    "relative_humidity_2m": 92,
                }
            },
        )

    weather = Weather(clock, SilentJournal(), reports.__setitem__)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as client:
        weather.rebind(load(Path("config/comfort.yml")))
        await weather.refresh(client)
        assert not requests
        weather.rebind(load(Path("config/climate.yml")))
        await weather.refresh(client)
        assert reports == {
            "wohnzimmer": AirReportEvent(
                None,
                temperature=-4,
                humidity=92,
                temperature_age=age,
                humidity_age=age,
            )
        }
        assert len(requests) == 1
