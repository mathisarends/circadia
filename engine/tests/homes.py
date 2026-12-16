"""Change single entries of the bundled configurations in a test."""

from collections.abc import Mapping
from pathlib import Path

from circadia.config import Config, parse, read_document

type Entries = Mapping[str, object]


def edited(name: str, entries: Entries | None = None) -> str:
    """Return the text after setting entries such as rooms/flur/max_age. None removes one."""
    document = read_document(
        "circadia.yaml", (Path("config") / f"{name}.yaml").read_text(encoding="utf-8")
    )
    for path, value in (entries or {}).items():
        place = tuple(path.split("/"))
        document = document.without(place) if value is None else document.with_value(place, value)
    return document.text


def example(name: str, entries: Entries | None = None) -> Config:
    return parse(edited(name, entries))


def write_example(folder: Path, name: str, entries: Entries | None = None) -> Path:
    """Write a file that the test may change, and return its path."""
    path = folder / "circadia.yaml"
    path.write_text(edited(name, entries), encoding="utf-8", newline="")
    return path
