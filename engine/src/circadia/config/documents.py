from __future__ import annotations

import json
import re
import stat
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import yaml
from pydantic import JsonValue
from yaml.composer import ComposerError

from circadia.config.problems import ConfigError, Place, Problem

_INDENT = 2
_BLOCK_LEVELS_BY_SECTION = {"rooms": 3, "defaults": 2, "ids": 3}
_PLAIN = re.compile(r"[^\W\d_][\w ()/.-]*(?<! )")
_PLAIN_NUMBERLIKE = re.compile(
    r"\d[\d.]*(ms|s|m|h)|\d\d:\d\d|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
)
_NON_TEXT_SCALARS = (
    ("null", "~|null|", ["~", "n", ""]),
    ("bool", "true|false", ["t", "f"]),
    ("int", "-?(0|[1-9][0-9]*)", list("-0123456789")),
    ("float", r"-?(0|[1-9][0-9]*)\.[0-9]+", list("-0123456789")),
)


class _TextByDefaultLoader(yaml.SafeLoader):  # pylint: disable=too-many-ancestors # PyYAML builds loaders from mixins
    yaml_implicit_resolvers = {}  # noqa: RUF012 -- ty rejects a ClassVar here

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        if self.check_event(yaml.AliasEvent):
            event = self.peek_event()
            raise ComposerError(
                None,
                None,
                "Aliases are not supported. Write the value again.",
                event.start_mark,
            )
        return super().compose_node(parent, index)


for _tag, _pattern, _first_characters in _NON_TEXT_SCALARS:
    _TextByDefaultLoader.add_implicit_resolver(
        f"tag:yaml.org,2002:{_tag}", re.compile(f"^({_pattern})$"), _first_characters
    )


@dataclass(frozen=True, slots=True)
class Document:
    file: str
    text: str
    data: Mapping[str, JsonValue]
    lines: Mapping[Place, int]

    def line(self, place: Place) -> int:
        while place not in self.lines and place:
            place = place[:-1]
        return self.lines.get(place, 1)

    def with_value(
        self, place: Place, value: object, key_order: Sequence[str] = ()
    ) -> Document:
        expected = deepcopy(dict(self.data))
        parent: dict[Any, Any] = expected
        for key in place[:-1]:
            if not isinstance(parent.get(key), dict):
                parent[key] = {}
            parent = parent[key]
        parent[place[-1]] = value
        return self._checked(
            _set(self.text, place, value, key_order=key_order), expected, place
        )

    def without(self, place: Place) -> Document:
        expected = deepcopy(dict(self.data))
        parent: Any = expected
        for key in place[:-1]:
            parent = parent[key]
        del parent[place[-1]]
        return self._checked(_remove(self.text, place), expected, place)

    def _checked(self, text: str, expected: object, place: Place) -> Document:
        updated = read_document(self.file, text)
        if updated.data != expected:
            where = ".".join(map(str, place))
            raise ValueError(
                f"Cannot change {where} in {self.file} safely. Edit it by hand."
            )
        return updated


def read_document(file: str, text: str) -> Document:
    outline = _Outline(file)
    problems = outline.problems
    data = None
    try:
        loader = _TextByDefaultLoader(text)
        root = loader.get_single_node()
        data = outline.read(loader, root, ()) if root is not None else {}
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
    return Document(file, text, data, outline.lines)


def render(entries: Mapping[str, object]) -> str:
    return "".join(
        f"{_entry(key, value, _block_levels(key), key_column=0, newline='\n')}\n"
        for key, value in entries.items()
    )


def save(path: Path, original: bytes, updated: str) -> None:
    if path.is_symlink():
        raise ValueError(f"{path} is a link. Use the real file.")
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(updated.encode("utf-8"))
        temp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != original:
            raise ValueError(f"{path} changed in the meantime. Please try again.")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


class _Outline:
    def __init__(self, file: str) -> None:
        self._file = file
        self.problems: list[Problem] = []
        self.lines: dict[Place, int] = {}

    def read(
        self, loader: _TextByDefaultLoader, node: yaml.Node, place: Place
    ) -> JsonValue:
        self.lines.setdefault(place, node.start_mark.line + 1)
        if isinstance(node, yaml.SequenceNode):
            return [
                self.read(loader, item, (*place, i))
                for i, item in enumerate(node.value)
            ]
        if not isinstance(node, yaml.MappingNode):
            return loader.construct_object(node)
        content: dict[str, JsonValue] = {}
        for key, value in node.value:
            if not isinstance(key, yaml.ScalarNode):
                self._complain(key, place, "Use plain text as a key.")
                continue
            inner = (*place, key.value)
            if key.value in content:
                first = self.lines[inner]
                self._complain(key, inner, f"This entry is already on line {first}.")
                continue
            self.lines[inner] = key.start_mark.line + 1
            content[key.value] = self.read(loader, value, inner)
        return content

    def _complain(self, node: yaml.Node, place: Place, message: str) -> None:
        line = node.start_mark.line + 1
        self.problems.append(Problem(self._file, line, place, message))


def _remove(text: str, place: Place) -> str:
    parent = _find(text, place[:-1])
    if parent is None:
        raise ValueError(f"Cannot find {'.'.join(map(str, place))}")
    position = next(
        i for i, (key, _) in enumerate(parent.value) if key.value == place[-1]
    )
    key, value = parent.value[position]
    if len(parent.value) == 1:
        if len(place) == 1:
            return ""
        return _set(text, place[:-1], {})
    if parent.flow_style:
        if position + 1 < len(parent.value):
            following = parent.value[position + 1][0]
            return text[: key.start_mark.index] + text[following.start_mark.index :]
        return (
            text[: _content_end(parent.value[position - 1][1])]
            + text[_content_end(value) :]
        )
    start = text.rfind("\n", 0, key.start_mark.index) + 1
    end = text.find("\n", _content_end(value))
    return text[:start] + (text[end + 1 :] if end >= 0 else "")


def _set(
    text: str, place: Place, value: object, *, key_order: Sequence[str] = ()
) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    parent = _find(text, place[:-1])
    key = str(place[-1])
    if parent is None or not parent.value:
        if len(place) > 1:
            return _set(text, place[:-1], {key: value}, key_order=key_order)
        separator = newline if text and not text.endswith(newline) else ""
        entry = _entry(key, value, _block_levels(key), key_column=0, newline=newline)
        return f"{text}{separator}{entry}{newline}"
    key_column = parent.value[0][0].start_mark.column
    entry = f"{_scalar(key)}: {_inline(value)}"
    if not parent.flow_style:
        entry = _entry(
            key,
            value,
            _block_levels(place[0]) + 1 - len(place),
            key_column=key_column,
            newline=newline,
        )
    for written_key, old_value in parent.value:
        if written_key.value == key:
            new_value = entry.removeprefix(_scalar(key))
            return (
                text[: written_key.end_mark.index]
                + new_value
                + text[_content_end(old_value) :]
            )
    return _insert(
        text,
        parent,
        entry,
        previous=_predecessor(parent, key, key_order),
        newline=newline,
    )


def _block_levels(section: str | int) -> int:
    return _BLOCK_LEVELS_BY_SECTION.get(str(section), 1)


def _entry(
    key: str, value: object, levels: int, *, key_column: int, newline: str
) -> str:
    inner = newline + " " * (key_column + _INDENT)
    if isinstance(value, dict) and value:
        nested = any(isinstance(item, dict) for item in value.values())
        if levels > 0 or nested:
            entries = [
                _entry(
                    name,
                    item,
                    levels - 1,
                    key_column=key_column + _INDENT,
                    newline=newline,
                )
                for name, item in value.items()
            ]
            return f"{_scalar(key)}:{inner}{inner.join(entries)}"
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return f"{_scalar(key)}:{inner}- {f'{inner}- '.join(map(_inline, value))}"
    return f"{_scalar(key)}: {_inline(value)}"


def _inline(value: object) -> str:
    match value:
        case dict():
            entries = (f"{_scalar(k)}: {_inline(v)}" for k, v in value.items())
            return "{" + ", ".join(entries) + "}"
        case list() | tuple():
            return "[" + ", ".join(map(_inline, value)) + "]"
    return _scalar(value)


def _scalar(value: object) -> str:
    match value:
        case None:
            return "null"
        case bool():
            return str(value).lower()
        case float() if value.is_integer():
            return str(int(value))
        case int() | float():
            return str(value)
    text = str(value)
    plain = _PLAIN.fullmatch(text) or _PLAIN_NUMBERLIKE.fullmatch(text)
    if plain and text not in ("null", "true", "false"):
        return text
    return json.dumps(text, ensure_ascii=False)


def _insert(
    text: str,
    parent: yaml.MappingNode,
    entry: str,
    *,
    previous: yaml.Node | None,
    newline: str,
) -> str:
    first = parent.value[0][0].start_mark
    if previous is None:
        separator = ", " if parent.flow_style else newline + " " * first.column
        return f"{text[: first.index]}{entry}{separator}{text[first.index :]}"
    last = _content_end(previous)
    if parent.flow_style:
        return f"{text[:last]}, {entry}{text[last:]}"
    end = text.find(newline, last)
    at = end if end >= 0 else len(text)
    return f"{text[:at]}{newline}{' ' * first.column}{entry}{text[at:]}"


def _predecessor(
    parent: yaml.MappingNode, key: str, key_order: Sequence[str]
) -> yaml.Node | None:
    if key not in key_order:
        return parent.value[-1][1]
    existing = {name.value: value for name, value in parent.value}
    earlier = reversed(key_order[: key_order.index(key)])
    return next((existing[name] for name in earlier if name in existing), None)


def _find(text: str, place: Place) -> yaml.MappingNode | None:
    loader = _TextByDefaultLoader(text)
    node = loader.get_single_node()
    for key in place:
        if not isinstance(node, yaml.MappingNode):
            return None
        node = next((value for name, value in node.value if name.value == key), None)
    return node if isinstance(node, yaml.MappingNode) else None


def _content_end(node: yaml.Node) -> int:
    match node:
        case yaml.MappingNode() if node.value and not node.flow_style:
            return _content_end(node.value[-1][1])
        case yaml.SequenceNode() if node.value and not node.flow_style:
            return _content_end(node.value[-1])
    return node.end_mark.index
