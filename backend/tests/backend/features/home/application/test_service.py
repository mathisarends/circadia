import pytest
from doubles.homes import SAMPLE_HOME, FakeHomeRepository

from backend.features.home.application import HomeService
from backend.features.home.domain import HomeNotFoundError


async def test_returns_the_home_that_was_saved() -> None:
    service = HomeService(FakeHomeRepository())

    await service.save(SAMPLE_HOME)

    assert await service.get() == SAMPLE_HOME


async def test_reports_a_missing_home_before_the_first_save() -> None:
    service = HomeService(FakeHomeRepository())

    with pytest.raises(HomeNotFoundError):
        await service.get()
