import asyncio
import contextlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from fritzconnection.core.exceptions import FritzConnectionException
from fritzconnection.lib.fritzhosts import FritzHosts

from circadia.adapters.timeline import Profiles
from circadia.application import Journal
from circadia.config.settings import FritzSettings
from circadia.heating import PresenceEvent

_TIMEOUT_SECONDS = 5
_POLL_SECONDS = 30
_ERRORS = (
    FritzConnectionException,
    OSError,
    LookupError,
    ValueError,
    TypeError,
    SyntaxError,
)


@dataclass(frozen=True, slots=True)
class _Phone:
    mac: str
    active: bool | None


class _Poll:
    def __init__(self, names: tuple[str, ...]) -> None:
        self.names = names
        self._changed = asyncio.Event()

    def rebind(self, names: tuple[str, ...]) -> None:
        self.names = names
        self._changed.set()

    async def run(self, report: Callable[[Mapping[str, bool | None]], None]) -> None:
        router = _FritzBox()
        while True:
            self._changed.clear()
            if not self.names:
                await self._changed.wait()
                continue
            readings = await asyncio.to_thread(router.presence, self.names)
            if self._changed.is_set():
                continue
            report(readings)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), _POLL_SECONDS)


class PhoneWatch:
    def __init__(
        self,
        devices: tuple[str, ...],
        report: Callable[[PresenceEvent], None],
        journal: Journal,
        *,
        profiles: Profiles | None = None,
    ) -> None:
        self._profiles = profiles
        self._automation = _Poll(devices)
        self._personal = _Poll(_separate_devices(devices, profiles))
        self._report = report
        self._journal = journal

    def rebind(
        self, devices: tuple[str, ...], *, profiles: Profiles | None = None
    ) -> None:
        if self._automation.names != devices:
            self._report(PresenceEvent(None if devices else True))
        elif self._profiles is profiles:
            return
        if profiles is not None and self._profiles is not None:
            profiles.resume(self._profiles)
        self._profiles = profiles
        self._automation.rebind(devices)
        self._personal.rebind(_separate_devices(devices, profiles))

    async def run(self) -> None:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._automation.run(self._aggregate))
            tasks.create_task(self._personal.run(self._observe))

    def _aggregate(self, readings: Mapping[str, bool | None]) -> None:
        home: bool | None = any(readings.values())
        if not home and None in readings.values():
            home = None
            self._journal.record(
                "presence_unknown", "", check="FRITZ!Box access and device names"
            )
        self._report(PresenceEvent(home))
        if not self._personal.names:
            self._observe(readings)

    def _observe(self, readings: Mapping[str, bool | None]) -> None:
        if self._profiles is not None:
            self._profiles.observe(readings)


def _separate_devices(
    devices: tuple[str, ...], profiles: Profiles | None
) -> tuple[str, ...]:
    if profiles is None or set(profiles.names).issubset(map(str.casefold, devices)):
        return ()
    return profiles.names


class _FritzBox:
    def __init__(self) -> None:
        self._hosts: FritzHosts | None = None
        self._known: dict[str, _Phone] = {}

    def presence(self, names: tuple[str, ...]) -> dict[str, bool | None]:
        keys = [name.casefold() for name in names]
        try:
            if any(key not in self._known for key in keys):
                self._known = _unique(self._connect().get_hosts_info())
                return {
                    key: self._known[key].active if key in self._known else None
                    for key in keys
                }
            hosts = self._connect()
            answers = {
                key: _status(hosts.get_host_status(self._known[key].mac))
                for key in keys
            }
            if None in answers.values():
                self._known.clear()
            return answers
        except _ERRORS:
            self._hosts = None
            return dict.fromkeys(keys)

    def _connect(self) -> FritzHosts:
        if self._hosts is None:
            settings = FritzSettings()
            self._hosts = FritzHosts(
                address=settings.host,
                user=settings.username,
                password=settings.password.get_secret_value(),
                use_tls=True,
                use_cache=False,
                timeout=_TIMEOUT_SECONDS,
            )
        return self._hosts


def _unique(entries: Sequence[Mapping[str, object]]) -> dict[str, _Phone]:
    unique: dict[str, _Phone] = {}
    seen = set()
    for entry in entries:
        name, mac = entry.get("name"), entry.get("mac")
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            continue
        key = name.strip().casefold()
        if key in seen:
            unique.pop(key, None)
        elif isinstance(mac, str) and mac:
            unique[key] = _Phone(mac, _status(entry.get("status")))
        seen.add(key)
    return unique


def _status(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    return None
