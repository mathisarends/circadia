from collections.abc import Mapping
from pathlib import Path

from circadia.config import (
    Document,
    HomeRoom,
    Ids,
    compact_rooms,
    expanded,
    parse,
    read_document,
    read_text,
    save,
    unused_ids,
)

_ORDER = tuple(HomeRoom.model_fields)
_IDS_ORDER = tuple(Ids.model_fields)


class HomeFile:
    def __init__(self, path: Path) -> None:
        saved = read_document(path.name, read_text(path))
        self._path = path
        self._saved_text = saved.text
        self._changed: Document = saved
        self.config = parse(saved.text, path.name)

    def drop_unused_ids(self) -> None:
        self.change(dict.fromkeys(unused_ids(self._changed)))

    def change(self, changes: Mapping[tuple[str, ...], object]) -> None:
        document = self._changed
        if "hardware" in document.data and changes:
            changes = _project(document, changes)
        for place, value in changes.items():
            if value is not None:
                order = _IDS_ORDER if place[0] == "ids" else _ORDER
                document = document.with_value(place, value, order)
            elif place in document.lines:
                document = document.without(place)
        self.config = parse(document.text, self._path.name)
        self._changed = document

    def save(self) -> None:
        if self._changed.text != self._saved_text:
            save(self._path, self._saved_text.encode("utf-8"), self._changed.text)


def _project(
    document: Document, changes: Mapping[tuple[str, ...], object]
) -> dict[tuple[str, ...], object]:
    data: dict[str, object] = dict(expanded(document))
    result = {}
    for place, value in changes.items():
        if place[0] != "rooms":
            result[place] = value
            continue
        parent = data
        for key in place[:-1]:
            child = parent.setdefault(key, {})
            if not isinstance(child, dict):
                raise ValueError(f"Expected a mapping at {key}.")
            parent = child
        if value is None:
            parent.pop(place[-1], None)
        else:
            parent[place[-1]] = value
    rooms = data["rooms"]
    if not isinstance(rooms, dict):
        raise ValueError("Expected a mapping of rooms.")
    updated = compact_rooms(rooms)
    for section, entries in updated.items():
        _diff((section,), document.data[section], entries, result=result)
    return result


def _diff(
    place: tuple[str, ...],
    before: object,
    after: object,
    *,
    result: dict[tuple[str, ...], object],
) -> None:
    if before == after:
        return
    if isinstance(before, dict) and isinstance(after, dict) and after:
        for key in before.keys() - after.keys():
            result[(*place, key)] = None
        for key, value in after.items():
            _diff((*place, key), before.get(key), value, result=result)
    else:
        result[place] = after
