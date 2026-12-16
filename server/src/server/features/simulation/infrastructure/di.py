from dishka import Provider, Scope, provide

from circadia.application import Clock
from circadia.config import Config
from server.features.simulation.application import SimulateHome


class SimulationProvider(Provider):
    @provide(scope=Scope.APP)
    def simulation(self, config: Config, clock: Clock) -> SimulateHome:
        return SimulateHome(config, clock)
