"""Read YAML with line numbers, and change single entries without touching the rest.

Only null, true, false and decimal numbers are special. Times, `off` and addresses stay text,
so `18:30` and `06:30` need no quotes. Aliases are not supported.
"""

import json
import os
import re
import stat
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import yaml
from yaml.composer import ComposerError

from circadia.config.problems import ConfigError, Place, Problem

_INDENT = 2
# So deep do entries get lines of their own. A lamp, a sensor or a light fits on a single line.
_BLOCK_LEVELS = {"rooms": 3, "defaults": 2, "ids": 3}
_PLAIN = re.compile(r"[^\W\d_][\w ()/.-]*(?<! )")
_PLAIN_NUMBERLIKE = re.compile(
    r"\d[\d.]*(ms|s|m|h)|\d\d:\d\d|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
)


# SafeLoader supplies PyYAML's safe constructors through its inherited mixins.
class _Loader(yaml.SafeLoader):  # pylint: disable=too-many-ancestors
    yaml_implicit_resolvers: dict[str, list[tuple[str, re.Pattern[str]]]] = {}

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        if self.check_event(yaml.AliasEvent):
            event = self.peek_event()
            raise ComposerError(
                None, None, "Aliases are not supported. Write the value again.", event.start_mark
            )
        return super().compose_node(parent, index)


for _tag, _pattern, _first in (
    ("null", "~|null|", ["~", "n", ""]),
    ("bool", "true|false", ["t", "f"]),
    ("int", "-?(0|[1-9][0-9]*)", list("-0123456789")),
    ("float", r"-?(0|[1-9][0-9]*)\.[0-9]+", list("-0123456789")),
):
    _Loader.add_implicit_resolver(
        f"tag:yaml.org,2002:{_tag}", re.compile(f"^({_pattern})$"), _first
    )


@dataclass(frozen=True)
class Document:
    """The text of a YAML file with its content and the line of each entry."""

    file: str
    text: str
    data: Mapping[str, object]
    lines: Mapping[Place, int]

    def line(self, place: Place) -> int:
        """The line of an entry, or of the closest one that contains it."""
        while place not in self.lines and place:
            place = place[:-1]
        return self.lines.get(place, 1)

    def with_value(self, place: Place, value: object, order: Sequence[str] = ()) -> "Document":
        """Set one entry, keeping comments, quotes, line endings and all other entries.

        A new entry follows the closest one that comes before it in the given order of keys.
        """
        expected = deepcopy(dict(self.data))
        parent: dict[Any, Any] = expected
        for key in place[:-1]:
            if not isinstance(parent.get(key), dict):
                parent[key] = {}
            parent = parent[key]
        parent[place[-1]] = value
        return self._checked(_set(self.text, place, value, order), expected, place)

    def without(self, place: Place) -> "Document":
        """Remove one entry."""
        expected = deepcopy(dict(self.data))
        parent: Any = expected
        for key in place[:-1]:
            parent = parent[key]
        del parent[place[-1]]
        return self._checked(_remove(self.text, place), expected, place)

    def diff(self, updated: "Document") -> str:
        return "".join(
            unified_diff(
                self.text.splitlines(keepends=True),
                updated.text.splitlines(keepends=True),
                fromfile=self.file,
                tofile=self.file,
            )
        )

    def _checked(self, text: str, expected: object, place: Place) -> "Document":
        updated = read_document(self.file, text)
        if updated.data != expected:
            where = ".".join(map(str, place))
            raise ValueError(f"Cannot change {where} in {self.file} safely. Edit it by hand.")
        return updated


def read_document(file: str, text: str) -> Document:
    problems: list[Problem] = []
    lines: dict[Place, int] = {}

    def complain(node: yaml.Node, place: Place, message: str) -> None:
        problems.append(Problem(file, node.start_mark.line + 1, place, message))

    def walk(loader: _Loader, node: yaml.Node, place: Place) -> object:
        lines.setdefault(place, node.start_mark.line + 1)
        if isinstance(node, yaml.SequenceNode):
            return [walk(loader, item, (*place, i)) for i, item in enumerate(node.value)]
        if not isinstance(node, yaml.MappingNode):
            return loader.construct_object(node)
        content: dict[str, object] = {}
        for key, value in node.value:
            if not isinstance(key, yaml.ScalarNode):
                complain(key, place, "Use plain text as a key.")
                continue
            inner = (*place, key.value)
            if key.value in content:
                complain(key, inner, f"This entry is already on line {lines[inner]}.")
                continue
            lines[inner] = key.start_mark.line + 1
            content[key.value] = walk(loader, value, inner)
        return content

    data = None
    try:
        loader = _Loader(text)
        root = loader.get_single_node()
        data = walk(loader, root, ()) if root is not None else {}
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        message = f"This is not valid YAML: {exc.problem or exc.context}."
        problems.append(Problem(file, mark.line + 1 if mark else 1, (), message))
    except yaml.YAMLError as exc:
        problems.append(Problem(file, 1, (), f"This is not valid YAML: {exc}"))
    if not problems and not isinstance(data, dict):
        problems.append(Problem(file, 1, (), 'Expected entries such as "rooms:".'))
    if problems or not isinstance(data, dict):
        raise ConfigError(problems)
    return Document(file, text, data, lines)


def render(entries: Mapping[str, object]) -> str:
    """Write a new file."""
    return "".join(
        f"{_entry(key, value, _block_levels(key), 0, '\n')}\n" for key, value in entries.items()
    )


def save(path: Path, original: bytes, updated: str) -> None:
    """Replace the file at once, unless somebody changed it in the meantime."""
    if path.is_symlink():
        raise ValueError(f"{path} is a link. Use the real file.")
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(updated.encode("utf-8"))
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != original:
            raise ValueError(f"{path} changed in the meantime. Please try again.")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _block_levels(key: str | int) -> int:
    return _BLOCK_LEVELS.get(str(key), 1)


def _entry(key: str, value: object, levels: int, indent: int, newline: str) -> str:
    """One entry without its first indentation, as it follows existing text on that line."""
    inner = newline + " " * (indent + _INDENT)
    if isinstance(value, dict) and value:
        if levels > 0 or any(isinstance(item, dict) for item in value.values()):
            entries = [
                _entry(name, item, levels - 1, indent + _INDENT, newline)
                for name, item in value.items()
            ]
            return f"{_scalar(key)}:{inner}{inner.join(entries)}"
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return f"{_scalar(key)}:{inner}- {f'{inner}- '.join(map(_inline, value))}"
    return f"{_scalar(key)}: {_inline(value)}"


def _inline(value: object) -> str:
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_scalar(k)}: {_inline(v)}" for k, v in value.items()) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(map(_inline, value)) + "]"
    return _scalar(value)


def _scalar(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    plain = _PLAIN.fullmatch(text) or _PLAIN_NUMBERLIKE.fullmatch(text)
    if plain and text not in ("null", "true", "false"):
        return text
    return json.dumps(text, ensure_ascii=False)


def _set(text: str, place: Place, value: object, order: Sequence[str] = ()) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    parent = _find(text, place[:-1])
    key = str(place[-1])
    if parent is None or not parent.value:
        if len(place) > 1:
            # There is no entry yet to take the layout from, so write the parent as a whole.
            return _set(text, place[:-1], {key: value}, order)
        separator = newline if text and not text.endswith(newline) else ""
        return f"{text}{separator}{_entry(key, value, _block_levels(key), 0, newline)}{newline}"
    indent = parent.value[0][0].start_mark.column
    entry = f"{_scalar(key)}: {_inline(value)}"
    if not parent.flow_style:
        entry = _entry(key, value, _block_levels(place[0]) + 1 - len(place), indent, newline)
    for existing, old in parent.value:
        if existing.value == key:
            # Keep the key as it is, for example in quotes.
            start = existing.end_mark.index
            return text[:start] + entry.removeprefix(_scalar(key)) + text[_end(old) :]
    return _insert(text, parent, entry, _predecessor(parent, key, order), newline)


def _insert(
    text: str, parent: yaml.MappingNode, entry: str, previous: yaml.Node | None, newline: str
) -> str:
    first = parent.value[0][0].start_mark
    if previous is None:
        separator = ", " if parent.flow_style else newline + " " * first.column
        return f"{text[: first.index]}{entry}{separator}{text[first.index :]}"
    last = _end(previous)
    if parent.flow_style:
        return f"{text[:last]}, {entry}{text[last:]}"
    end = text.find(newline, last)
    at = end if end >= 0 else len(text)
    return f"{text[:at]}{newline}{' ' * first.column}{entry}{text[at:]}"


def _predecessor(parent: yaml.MappingNode, key: str, order: Sequence[str]) -> yaml.Node | None:
    """The entry that a new one goes behind, or None to put it first."""
    if key not in order:
        return parent.value[-1][1]
    existing = {name.value: value for name, value in parent.value}
    earlier = reversed(order[: order.index(key)])
    return next((existing[name] for name in earlier if name in existing), None)


def _remove(text: str, place: Place) -> str:
    parent = _find(text, place[:-1])
    if parent is None:
        raise ValueError(f"Cannot find {'.'.join(map(str, place))}")
    position = next(i for i, (key, _) in enumerate(parent.value) if key.value == place[-1])
    key, value = parent.value[position]
    if len(parent.value) == 1:
        if len(place) == 1:
            return ""
        return _set(text, place[:-1], {})
    if parent.flow_style:
        if position + 1 < len(parent.value):
            following = parent.value[position + 1][0]
            return text[: key.start_mark.index] + text[following.start_mark.index :]
        return text[: _end(parent.value[position - 1][1])] + text[_end(value) :]
    start = text.rfind("\n", 0, key.start_mark.index) + 1
    end = text.find("\n", _end(value))
    return text[:start] + (text[end + 1 :] if end >= 0 else "")


def _find(text: str, place: Place) -> yaml.MappingNode | None:
    loader = _Loader(text)
    node = loader.get_single_node()
    for key in place:
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((value for name, value in node.value if name.value == key), None)
    return node if isinstance(node, yaml.MappingNode) else None


def _end(node: yaml.Node) -> int:
    """Where the text of a node ends. PyYAML counts the blank lines after a block as part of it."""
    if isinstance(node, yaml.MappingNode) and node.value and not node.flow_style:
        return _end(node.value[-1][1])
    if isinstance(node, yaml.SequenceNode) and node.value and not node.flow_style:
        return _end(node.value[-1])
    return node.end_mark.index
