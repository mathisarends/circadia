import asyncio
import contextlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from fritzconnection.core.exceptions import FritzConnectionException
from fritzconnection.lib.fritzhosts import FritzHosts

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


class PhoneWatch:
    def __init__(
        self,
        devices: tuple[str, ...],
        report: Callable[[PresenceEvent], None],
        journal: Journal,
    ) -> None:
        self._devices = devices
        self._report = report
        self._journal = journal
        self._changed = asyncio.Event()

    def rebind(self, devices: tuple[str, ...]) -> None:
        if devices != self._devices:
            self._devices = devices
            self._report(PresenceEvent(None if devices else True))
            self._changed.set()

    async def run(self) -> None:
        router = _FritzBox()
        while True:
            self._changed.clear()
            if not self._devices:
                await self._changed.wait()
                continue
            readings = await asyncio.to_thread(router.presence, self._devices)
            if self._changed.is_set():
                continue
            home: bool | None = any(readings)
            if not home and None in readings:
                home = None
                self._journal.record(
                    "presence_unknown", "", check="FRITZ!Box access and device names"
                )
            self._report(PresenceEvent(home))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), _POLL_SECONDS)


class _FritzBox:
    def __init__(self) -> None:
        self._hosts: FritzHosts | None = None
        self._known: dict[str, _Phone] = {}

    def presence(self, names: tuple[str, ...]) -> list[bool | None]:
        keys = [name.casefold() for name in names]
        try:
            if any(key not in self._known for key in keys):
                self._known = _unique(self._connect().get_hosts_info())
                return [
                    self._known[key].active if key in self._known else None
                    for key in keys
                ]
            hosts = self._connect()
            answers = [
                _status(hosts.get_host_status(self._known[key].mac)) for key in keys
            ]
            if None in answers:
                self._known.clear()
            return answers
        except _ERRORS:
            self._hosts = None
            return [None] * len(names)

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
