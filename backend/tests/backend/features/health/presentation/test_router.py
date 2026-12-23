from dishka import Provider, Scope, provide
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi_canon import Composition, Feature

from backend.features.health.application import ReadinessCheck
from backend.features.health.domain import ServiceNotReadyError
from backend.features.health.presentation import health_router


class _ReadinessCheckStub(ReadinessCheck):
    def __init__(self, ready: bool) -> None:
        self._ready = ready

    async def check(self) -> None:
        if not self._ready:
            raise ServiceNotReadyError


class _StubProvider(Provider):
    def __init__(self, ready: bool) -> None:
        super().__init__()
        self._ready = ready

    @provide(scope=Scope.APP)
    def readiness_check(self) -> ReadinessCheck:
        return _ReadinessCheckStub(self._ready)


def _client(*, ready: bool) -> TestClient:
    feature = Feature(name="health", routers=[health_router], providers=[_StubProvider(ready)])
    composition = Composition(features=[feature])
    return TestClient(composition.build(FastAPI()))


def test_is_healthy_while_the_database_is_unreachable() -> None:
    with _client(ready=False) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_is_ready_with_a_database() -> None:
    with _client(ready=True) as client:
        response = client.get("/readiness")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_is_unavailable_without_a_database() -> None:
    with _client(ready=False) as client:
        response = client.get("/readiness")

    assert response.status_code == 503
    assert response.json()["code"] == "service_not_ready"
