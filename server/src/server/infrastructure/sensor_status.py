"""Show what the configured sensors report, read the same way the engine reads them."""

from dataclasses import replace

from z2mify.transport import Transport

from circadia.adapters.zigbee import ZigbeeLink, mqtt_transport
from circadia.application import Journal
from circadia.config import Config, MqttSettings
from circadia.domain import (
    Event,
    SensorAvailabilityEvent,
    SensorReportEvent,
    ZigbeeBridgeAvailabilityEvent,
)
from server.application.home_view import HomeView

# The engine connects as circadia-zigbee. Sharing its client ID would log it out.
_CLIENT_ID = "circadia-api"


class SensorFeed:
    """Pass the sensor reports to the view, with each sensor by its name in the configuration."""

    def __init__(self, config: Config, view: HomeView, journal: Journal) -> None:
        self._config = config
        self._view = view
        self._journal = journal
        self._names = _names_by_address(config)

    async def run(self, transport: Transport) -> None:
        """Follow the sensors until cancelled, across broker outages."""
        link = ZigbeeLink(self._config, self._deliver, self._journal, client_id=_CLIENT_ID)
        await link.run(transport, _no_deadlines)

    def _deliver(self, room: str, event: Event) -> None:
        match event:
            case SensorReportEvent() | SensorAvailabilityEvent():
                name = self._names.get(event.sensor)
                if name is not None:
                    self._view.report_sensor(room, replace(event, sensor=name))
            case ZigbeeBridgeAvailabilityEvent():
                self._view.report_sensor(room, event)


def sensor_transport(settings: MqttSettings) -> Transport:
    return mqtt_transport(settings, client_id=_CLIENT_ID)


def _names_by_address(config: Config) -> dict[str, str]:
    """The name of each sensor in the configuration, by its IEEE address."""
    names = {}
    for room in config.rooms:
        for name, sensor in config.rooms[room].settings.sensors.items():
            names[sensor.zigbee] = name
    return names


def _no_deadlines() -> None:
    """The screens keep no deadlines of their own, unlike the engine's rooms."""
