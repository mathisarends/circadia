import pytest
from doubles.homes import HALLWAY, SAMPLE_HOME

from backend.features.home.domain import Light, light_at


@pytest.mark.parametrize(
    ("minute", "expected"),
    [
        pytest.param(720, Light(80, 20), id="phase-is-over-its-fade"),
        pytest.param(1110, Light(80, 20), id="fade-starts"),
        pytest.param(1147.5, Light(57, 46), id="half-way"),
        pytest.param(1185, Light(34, 72), id="fade-is-over"),
        pytest.param(120, Light(34, 72), id="evening-lasts-past-midnight"),
    ],
)
def test_fades_from_the_previous_phase(minute: float, expected: Light) -> None:
    light = light_at(minute, SAMPLE_HOME.phases, lambda phase: HALLWAY.applied[phase])

    assert (light.brightness, light.warmth) == pytest.approx(
        (expected.brightness, expected.warmth)
    )


def test_a_lamp_uses_its_own_light_before_the_light_of_the_room() -> None:
    evening = HALLWAY.applied["abend"]

    assert evening.of("f1") == Light(20, 80)
    assert evening.of("f2") == Light(34, 72)
