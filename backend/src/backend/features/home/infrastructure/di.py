from dishka import Provider, Scope, provide

from backend.features.home.application import HomeService
from backend.features.home.domain import HomeRepository
from backend.features.home.infrastructure.repository import SqlHomeRepository


class HomeProvider(Provider):
    repository = provide(SqlHomeRepository, provides=HomeRepository, scope=Scope.REQUEST)
    service = provide(HomeService, scope=Scope.REQUEST)
