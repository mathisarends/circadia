from math import isfinite
from typing import TypeGuard

from z2mify import (
    Z2M,
    AnyEvent,
    AvailabilityChanged,
    BridgeStateChanged,
    Climate,
    ConnectionLost,
    Device,
    DeviceAdded,
    DeviceRemoved,
    Resynced,
    StateReported,
    Z2MError,
)
from z2mify.exposes import Expose

from circadia.application import Journal
from circadia.config import Config
from circadia.heating import (
    BridgeAvailabilityEvent,
    HeatingCommand,
    SetTemperature,
    ThermostatAvailabilityEvent,
    ThermostatReportEvent,
)
from circadia.thermostats import HeatingUnavailable, Inbox


class Radiators:
    def __init__(
        self, config: Config, inbox: Inbox, journal: Journal, *, control: bool
    ) -> None:
        self._inbox = inbox
        self._journal = journal
        self._control = control
        self._z2m: Z2M | None = None
        self._resyncing = False
        self._reported: dict[str, float] = {}
        self._rooms: dict[str, str] = {}
        self.rebind(config)

    def rebind(self, config: Config) -> None:
        rooms = {}
        for name, plan in config.heating.items():
            if not plan.thermostats:
                self._journal.record("no_thermostat", name)
            for address in plan.thermostats:
                rooms[address] = name
        self._reported = {
            key: value
            for key, value in self._reported.items()
            if key in rooms and rooms[key] == self._rooms.get(key)
        }
        self._rooms = rooms
        if self._z2m is not None and not self._resyncing:
            self._bridge(online=self._z2m.bridge_online is True)

    def attach(self, client: Z2M) -> None:
        self._z2m = client
        self._resyncing = False
        client.on(None, self._handle)

    def disconnect(self) -> None:
        self._z2m = None
        self._bridge(online=False)

    async def apply(self, room: str, command: HeatingCommand) -> None:
        errors = []
        for address in sorted(command.thermostats):
            if self._rooms.get(address) != room:
                continue
            if not self._control:
                if isinstance(command, SetTemperature):
                    self._inbox.put(
                        room, ThermostatReportEvent(address, command.temperature)
                    )
                continue
            client = self._z2m
            if client is None or self._resyncing or not client.bridge_online:
                raise HeatingUnavailable("Zigbee bridge unavailable")
            try:
                device = client.device(ieee=address)
                if device.available is False or not device.has(Climate):
                    raise ValueError(f"Thermostat {device.name} unavailable")
                if isinstance(command, SetTemperature):
                    await self._set(room, device, command.temperature)
                else:
                    await _ask(device)
            except (Z2MError, ValueError) as exc:
                errors.append(str(exc))
        if errors:
            raise HeatingUnavailable("; ".join(errors))

    async def _set(self, room: str, device: Device, temperature: float) -> None:
        climate = device.climate
        target = climate.heating_setpoint
        if target is None or not target.settable:
            raise ValueError(f"No writable setpoint for {device.name}")
        if climate.system_mode == "off":
            return
        if climate.system_mode == "auto":
            await climate.set_mode("heat")
        if self._rooms.get(device.ieee) == room and climate.system_mode != "off":
            await climate.set_temperature(temperature)

    def _handle(self, event: AnyEvent) -> None:
        match event:
            case ConnectionLost():
                self._resyncing = True
                self._bridge(online=False)
            case Resynced() if self._z2m is not None:
                self._resyncing = False
                self._bridge(online=self._z2m.bridge_online is True)
            case BridgeStateChanged(online=online) if not self._resyncing:
                self._bridge(online=online)
            case DeviceRemoved(device=device):
                self._availability(device, online=False)
            case DeviceAdded(device=device):
                self._availability(device, online=device.available is not False)
            case AvailabilityChanged(device=device, available=available):
                self._availability(device, online=available is not False)
            case StateReported() if not self._resyncing and not event.retained:
                self._report(event)

    def _bridge(self, *, online: bool) -> None:
        if online and self._z2m is not None:
            for device in self._z2m.devices:
                self._availability(device, online=device.available is not False)
        self._inbox.put(None, BridgeAvailabilityEvent(online))

    def _availability(self, device: Device, *, online: bool) -> None:
        room = self._rooms.get(device.ieee)
        if room is not None:
            self._inbox.put(room, ThermostatAvailabilityEvent(device.ieee, online))

    def _report(self, report: StateReported) -> None:
        address = report.device.ieee
        room = self._rooms.get(address)
        if room is None or not report.device.has(Climate):
            return
        climate = report.device.climate
        value = _reported(report, climate.heating_setpoint)
        temperature = None
        changed = self._control or self._reported.get(address) != value
        if changed and _valid_temperature(value):
            temperature = value
            self._reported[address] = value
        mode = _reported(report, climate.mode_expose)
        if temperature is not None or mode is not None:
            off = None if mode is None else mode == "off"
            self._inbox.put(room, ThermostatReportEvent(address, temperature, off))


def _valid_temperature(value: object) -> TypeGuard[float]:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
    )


async def _ask(device: Device) -> None:
    climate = device.climate
    for expose in (climate.mode_expose, climate.heating_setpoint):
        if expose is not None and expose.key is not None and expose.gettable:
            await device.feature(expose.key).refresh()


def _reported(report: StateReported, expose: Expose | None) -> object:
    return (
        None if expose is None or expose.key is None else report.payload.get(expose.key)
    )
