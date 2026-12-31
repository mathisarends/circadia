from dishka import Provider, Scope, provide

from backend.env import EnvSettings
from backend.features.timeline.application import Access, Records
from backend.features.timeline.domain import Permission

from .database import LocalRecords


class TimelineProvider(Provider):
    scope = Scope.APP

    @provide
    def records(self) -> Records:
        settings = EnvSettings()
        return LocalRecords(settings.timeline, settings.engine_config)

    @provide
    def access(self) -> Access:
        settings = EnvSettings()
        configured = {
            Permission.READ: settings.timeline_read_token,
            Permission.CONTROL: settings.timeline_control_token,
            Permission.PEOPLE: settings.timeline_people_token,
            Permission.OBSERVE: settings.timeline_observe_token,
        }
        tokens = {
            name: secret.get_secret_value()
            for name, secret in configured.items()
            if secret is not None
        }
        return Access(tokens)
