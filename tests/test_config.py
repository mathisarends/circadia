import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from circadia.config import Config, load

CONFIG = Path("config/circadia.yaml")


def test_editor_schema_matches_cli() -> None:
    schema = CONFIG.with_name("circadia.schema.json")
    assert json.loads(schema.read_text(encoding="utf-8")) == Config.model_json_schema()


@pytest.mark.parametrize(
    "section,value",
    [
        ("timezone", "invalid/zone"),
        ("schedule", {"20:00": "missing"}),
        ("defaults", {"timeout": -1}),
        ("rooms", {}),
        ("unknown", {}),
    ],
)
def test_bad_config(section: str, value: object) -> None:
    data = load(CONFIG).model_dump()
    data[section] = value
    with pytest.raises(ValidationError):
        Config.model_validate(data)


def test_duplicate_room_configuration_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("timezone: UTC\ntimezone: Europe/Berlin\n")
    with pytest.raises(ValueError, match="Duplicate YAML key"):
        load(path)
