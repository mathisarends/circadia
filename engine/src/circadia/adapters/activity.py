from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from circadia.adapters.encoding import encode
from circadia.adapters.feed import Feed
from circadia.adapters.topics import MqttTopic
from circadia.application import Clock
from circadia.config import Config

_MAX_AGE = timedelta(seconds=15)


@dataclass(frozen=True, slots=True)
class _Source:
    room: str
    alias: str
    kind: str
    area: str | None


class Activity:
    def __init__(self, feed: Feed, clock: Clock) -> None:
        self._feed = feed
        self._clock = clock
        self._sources: dict[str, _Source] = {}
        self._readings: dict[str, bool] = {}

    def rebind(self, config: Config) -> None:
        sources = {}
        for room, settings in config.home.rooms.items():
            for alias, sensor in settings.sensors.items():
                if sensor.activity:
                    sources[sensor.zigbee] = _Source(
                        room, alias, sensor.detects, sensor.spot
                    )
        for address, source in self._sources.items():
            if sources.get(address) != source:
                self.offline(address)
        self._sources = sources

    def report(self, address: str, at: datetime, *, active: bool) -> None:
        if address not in self._sources or self._readings.get(address) == active:
            return
        if self._clock.local().astimezone(UTC) - at > _MAX_AGE:
            return
        self._readings[address] = active
        self._emit(self._sources[address], at, active=active)

    def disconnect(self) -> None:
        for address in tuple(self._readings):
            self.offline(address)

    def offline(self, address: str) -> None:
        if address in self._readings:
            del self._readings[address]
            self._emit(self._sources[address], self._clock.local(), active=None)

    def _emit(self, source: _Source, at: datetime, *, active: bool | None) -> None:
        payload = encode(
            {
                "event_id": uuid4().hex,
                "sensor": source.alias,
                "type": source.kind,
                "area": source.area,
                "active": active,
                "observed_at": at.astimezone(UTC).isoformat(),
            }
        )
        self._feed.send(f"{MqttTopic.ROOMS}{source.room}/activity", payload)
