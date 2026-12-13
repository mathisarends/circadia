"""Change single entries of the YAML file, and write it only if everything still fits."""

from collections.abc import Mapping
from pathlib import Path

from circadia.config import Document, HomeRoom, parse, read_document, read_text, save

_ORDER = tuple(HomeRoom.model_fields)


class HomeFile:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._saved = read_document(path.name, read_text(path))
        self._changed: Document = self._saved
        self.config = parse(self._saved.text, path.name)

    def change(self, changes: Mapping[tuple[str, ...], object]) -> None:
        """Set entries by their place. None removes an entry."""
        document = self._changed
        for place, value in changes.items():
            if value is not None:
                document = document.with_value(place, value, _ORDER)
            elif place in document.lines:
                document = document.without(place)
        self.config = parse(document.text, self._path.name)
        self._changed = document

    def diff(self) -> str:
        return self._saved.diff(self._changed)

    def save(self) -> None:
        if self._changed.text != self._saved.text:
            save(self._path, self._saved.text.encode("utf-8"), self._changed.text)
