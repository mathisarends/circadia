from typing import Protocol

from backend.features.assistant.domain import (
    Device,
    HeatingUnavailableError,
    Receipt,
    Room,
    TemperatureReport,
    UnknownRoomError,
)
from circadia.config import Config, HomeRoom


class Climate(Protocol):
    async def read(
        self, room: str, *, sensor: str | None, heating: bool
    ) -> TemperatureReport:
        """Read the current room and heating reports."""

    async def publish(
        self, room: str, *, temperature: float | None, duration: str | None
    ) -> Receipt:
        """Request or release a temporary setpoint."""


class Rooms:
    def __init__(self, config: Config, climate: Climate) -> None:
        self._config = config
        self._climate = climate

    def catalog(self) -> list[Room]:
        return [
            Room(
                id=room,
                name=settings.name or room,
                heating=room in self._config.heating,
                climate_sensor=self._sensor(room) is not None,
            )
            for room, settings in self._config.home.rooms.items()
        ]

    def devices(self, room: str | None) -> list[Device]:
        rooms = self._config.home.rooms if room is None else {room: self._room(room)}
        devices: list[Device] = []
        for name, settings in rooms.items():
            devices.extend(
                Device(name, alias, "lamp", area=lamp.spot)
                for alias, lamp in settings.lamps.items()
            )
            devices.extend(
                Device(name, alias, "sensor", sensor.detects, sensor.spot)
                for alias, sensor in settings.sensors.items()
            )
            devices.extend(
                Device(name, alias, "thermostat") for alias in settings.thermostats
            )
        return devices

    async def temperature(self, room: str) -> TemperatureReport:
        self._room(room)
        sensor = self._sensor(room)
        heating = room in self._config.heating
        if not heating and sensor is None:
            return TemperatureReport(room=room)
        return await self._climate.read(room, sensor=sensor, heating=heating)

    async def change(
        self, room: str, *, temperature: float | None, duration: str | None
    ) -> Receipt:
        self._room(room)
        if room not in self._config.heating:
            raise HeatingUnavailableError
        return await self._climate.publish(
            room, temperature=temperature, duration=duration
        )

    def _room(self, room: str) -> HomeRoom:
        if room not in self._config.home.rooms:
            raise UnknownRoomError
        return self._config.home.rooms[room]

    def _sensor(self, room: str) -> str | None:
        lighting = self._config.rooms.get(room)
        if lighting is None:
            return None
        return next(
            (
                alias
                for alias, sensor in lighting.settings.sensors.items()
                if sensor.detects == "climate"
            ),
            None,
        )
