"""Show what every configured lamp reports to the Hue bridge."""

import logging
from uuid import UUID

import httpx2
from hueify import Color, Hue, HueifyError, LightEvent
from hueify.clip.models import Light

from circadia.adapters.hue import follow_bridge
from circadia.config import Config
from circadia_server.home_view import HomeView
from circadia_server.status import LampReport

_LOG = logging.getLogger(__name__)
_MIREK_PER_KELVIN = 1_000_000


class LampFeed:
    """Pass every change of a configured lamp to the view, whoever made it.

    Unlike the engine's adapter it keeps the echoes of the engine's own writes,
    because the screens show what the lamps do, not who asked for it.
    """

    def __init__(self, hue: Hue, config: Config, view: HomeView) -> None:
        self._hue = hue
        self._view = view
        self._lamps = _lamps_by_light(config)

    async def run(self) -> None:
        """Follow the lamps until cancelled, catching up after every outage."""
        await follow_bridge(self._hue, self._watch)

    async def _watch(self) -> bool:
        async with self._hue.watch() as changes:
            await self._catch_up()
            async for event in changes:
                if isinstance(event, LightEvent):
                    self._report(event.id, event)
        return False

    async def _catch_up(self) -> None:
        try:
            lights = await self._hue.clip.lights.list()
            lights.raise_for_errors()
        except (HueifyError, httpx2.HTTPError, ValueError, OSError) as exc:
            _LOG.warning("Hue light states unavailable (%s)", type(exc).__name__)
            return
        for light in lights.data:
            self._report(light.id, light)

    def _report(self, light: UUID, state: Light | LightEvent) -> None:
        found = self._lamps.get(light)
        if found is not None:
            room, lamp = found
            self._view.report_lamp(room, lamp, _lamp_report(state))


def _lamps_by_light(config: Config) -> dict[UUID, tuple[str, str]]:
    """The room and name of each lamp, by its Hue id."""
    lamps = {}
    for room in config.rooms:
        for name, lamp in config.rooms[room].settings.lamps.items():
            lamps[lamp.hue] = (room, name)
    return lamps


def _lamp_report(state: Light | LightEvent) -> LampReport:
    kelvin = color = None
    temperature = state.color_temperature
    # In color mode the bridge marks the white temperature as invalid.
    mirek = temperature.mirek if temperature and temperature.mirek_valid is not False else None
    if mirek is not None:
        kelvin = round(_MIREK_PER_KELVIN / mirek)
    elif state.xy is not None:
        color = Color.from_xy(state.xy.x, state.xy.y).hex
    return LampReport(on=state.is_on, brightness=state.brightness, kelvin=kelvin, color=color)
