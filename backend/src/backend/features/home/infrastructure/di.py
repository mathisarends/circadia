from dishka import Provider, Scope, provide, provide_all

from backend.env import EnvSettings
from backend.features.home.application import (
    HomeClock,
    HomeStore,
    LiveHome,
    OutsideWorld,
    PreviewSession,
    RoomPreview,
)

from .clock import LocalClock
from .files import HomeFiles
from .simulation import SimulatedHouse


class HomeProvider(Provider):
    scope = Scope.APP

    clock = provide(LocalClock, provides=HomeClock)
    shared = provide_all(LiveHome, SimulatedHouse)
    preview_session = provide(PreviewSession, scope=Scope.SESSION)

    @provide
    def settings(self) -> EnvSettings:
        return EnvSettings()

    @provide
    def store(self, settings: EnvSettings) -> HomeStore:
        return HomeFiles(settings.home_directory)

    @provide
    def preview(self, house: SimulatedHouse) -> RoomPreview:
        return house

    @provide
    def outside_world(self, house: SimulatedHouse) -> OutsideWorld:
        return house
