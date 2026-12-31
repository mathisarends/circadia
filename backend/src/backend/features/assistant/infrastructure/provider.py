import asyncio

from dishka import Provider, Scope, provide

from backend.env import EnvSettings
from backend.features.assistant.application import Rooms
from backend.features.assistant.domain import UnavailableError
from circadia.config import load

from .broker import BrokerClimate


class AssistantProvider(Provider):
    scope = Scope.REQUEST

    @provide
    async def rooms(self, settings: EnvSettings) -> Rooms:
        if settings.engine_config is None:
            raise UnavailableError
        try:
            config = await asyncio.to_thread(load, settings.engine_config)
        except (ValueError, OSError) as exc:
            raise UnavailableError from exc
        return Rooms(config, BrokerClimate())
