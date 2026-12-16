from pathlib import Path

import pytest
import yaml

from circadia_server.adapters.floorplan_file import FloorplanFile
from circadia_server.floorplan import (
    Fixture,
    Floorplan,
    FloorplanRoom,
    PlacedLamp,
    PlacedSensor,
    Point,
)

PLAN = Floorplan(
    (
        FloorplanRoom(
            "hallway",
            "Flur",
            (Point(0.0, 0.0), Point(4.5, 0.0), Point(4.5, 1.2), Point(0.0, 1.2)),
            (
                PlacedLamp("ceiling", 2.25, 0.6, 2.5),
                PlacedLamp("strip", 0.1, 0.6, 0.2, facing=90.0, fixture=Fixture.FLOOR),
                PlacedSensor("door", 0.0, 0.6, 2.1, facing=270.0),
            ),
            corridor=True,
        ),
        FloorplanRoom(
            "storage",
            "Abstellkammer",
            (Point(4.5, 0.0), Point(6.0, 0.0), Point(6.0, 1.2)),
            extra=True,
        ),
    )
)


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


async def test_a_saved_plan_reads_back_the_same(tmp_path: Path) -> None:
    file = FloorplanFile(tmp_path / "floorplan.yaml")

    await file.save(PLAN)

    assert await file.load() == PLAN
    assert names(tmp_path) == ["floorplan.yaml"]


async def test_the_file_stays_readable_for_people(tmp_path: Path) -> None:
    path = tmp_path / "floorplan.yaml"

    await FloorplanFile(path).save(PLAN)

    text = path.read_text(encoding="utf-8")
    assert text.startswith("# The floor plan of the home.")
    assert yaml.safe_load(text) == {
        "rooms": {
            "hallway": {
                "name": "Flur",
                "corridor": True,
                "outline": [[0.0, 0.0], [4.5, 0.0], [4.5, 1.2], [0.0, 1.2]],
                "lamps": {
                    "ceiling": {"at": [2.25, 0.6, 2.5], "facing": 0.0, "fixture": "ceiling"},
                    "strip": {"at": [0.1, 0.6, 0.2], "facing": 90.0, "fixture": "floor"},
                },
                "sensors": {"door": {"at": [0.0, 0.6, 2.1], "facing": 270.0}},
            },
            "storage": {
                "name": "Abstellkammer",
                "extra": True,
                "outline": [[4.5, 0.0], [6.0, 0.0], [6.0, 1.2]],
            },
        }
    }


async def test_a_missing_file_is_an_empty_plan(tmp_path: Path) -> None:
    assert await FloorplanFile(tmp_path / "floorplan.yaml").load() == Floorplan()


async def test_an_empty_file_is_an_empty_plan(tmp_path: Path) -> None:
    path = tmp_path / "floorplan.yaml"
    path.write_text("# nothing yet\n", encoding="utf-8")

    assert await FloorplanFile(path).load() == Floorplan()


async def test_written_defaults_may_be_left_out(tmp_path: Path) -> None:
    path = tmp_path / "floorplan.yaml"
    path.write_text(
        "rooms:\n"
        "  study:\n"
        "    name: Study\n"
        "    outline: [[0, 0], [3, 0], [3, 3]]\n"
        "    lamps: {desk: {at: [1, 1, 0.8]}}\n",
        encoding="utf-8",
    )

    plan = await FloorplanFile(path).load()

    assert plan == Floorplan(
        (
            FloorplanRoom(
                "study",
                "Study",
                (Point(0, 0), Point(3, 0), Point(3, 3)),
                (PlacedLamp("desk", 1, 1, 0.8),),
            ),
        )
    )


@pytest.mark.parametrize(
    "text",
    [
        "rooms: [hallway]\n",
        "rooms:\n  hallway: {name: Flur, outline: [[0, 0]], door: true}\n",
        "rooms:\n  hallway: {name: Flur, outline: [[0, .nan]]}\n",
        "rooms: {hallway: [\n",
    ],
)
async def test_a_file_that_holds_no_plan_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "floorplan.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match="floorplan.yaml holds no floor plan"):
        await FloorplanFile(path).load()
