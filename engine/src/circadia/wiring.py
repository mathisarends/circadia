from dishka import Container, Provider, Scope, from_context, make_container, provide

from circadia.application import Clock, Engine, Journal, Lights, Publisher
from circadia.config import Config, MqttSettings


class Components(Provider):
    scope = Scope.APP
    config = from_context(Config)
    clock = from_context(Clock)
    lights = from_context(Lights)
    publisher = from_context(Publisher)
    journal = from_context(Journal)

    @provide
    def mqtt_settings(self) -> MqttSettings:
        return MqttSettings()

    @provide
    def engine(
        self,
        *,
        config: Config,
        clock: Clock,
        lights: Lights,
        publisher: Publisher,
        journal: Journal,
    ) -> Engine:
        return Engine(
            policies=config.policies(),
            clock=clock,
            lights=lights,
            publisher=publisher,
            journal=journal,
        )


def assemble(
    *,
    config: Config,
    clock: Clock,
    lights: Lights,
    publisher: Publisher,
    journal: Journal,
) -> Container:
    return make_container(
        Components(),
        context={
            Config: config,
            Clock: clock,
            Lights: lights,
            Publisher: publisher,
            Journal: journal,
        },
    )
