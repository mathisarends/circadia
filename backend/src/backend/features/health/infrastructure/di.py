from dishka import Provider, Scope, provide

from backend.features.health.application import ReadinessCheck

from .readiness import DatabaseReadinessCheck


class HealthProvider(Provider):
    readiness_check = provide(DatabaseReadinessCheck, provides=ReadinessCheck, scope=Scope.REQUEST)
