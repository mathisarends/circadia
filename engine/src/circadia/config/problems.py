from collections.abc import Iterable, Iterator, Mapping
from copy import deepcopy
from dataclasses import dataclass
from difflib import get_close_matches
from typing import Any, Protocol

from pydantic import JsonValue, ValidationError
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import ErrorDetails

from circadia.config.types import Model

_LONGEST_HELPFUL_LIST = 12
_GENERIC_EXAMPLE = "Write entries such as key: value."
_EXAMPLES = {
    "Light": "Write a light as {brightness: 40, warmth: 60}. {brightness: 0} is off.",
    "PhaseLight": (
        "Write a light as {brightness: 40, warmth: 60}. {brightness: 0} is off."
    ),
    "Phase": "Write a phase as evening: 18:30 or evening: {at: 18:30, fade: 30m}.",
    "Rule": "Write a rule as {at: sofa, scene: reading}.",
    "HomeRoom": "Write the lamps and sensors of the room below it.",
    "tuple_type": "Write a list, with a dash in front of each entry.",
}
_FIXED_EXPLANATIONS = {
    "missing": "This entry is missing.",
    "uuid_parsing": "Use the ID that circadia discover --hue shows.",
    "uuid_type": "Use the ID that circadia discover --hue shows.",
}
_RENAMED = {"vacant_after": "turn_off_after"}

type Place = tuple[str | int, ...]


@dataclass(frozen=True, slots=True)
class Problem:
    file: str
    line: int
    place: Place
    message: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}"
        return (
            f"{where}  {self.path}: {self.message}"
            if self.place
            else f"{where}  {self.message}"
        )

    @property
    def path(self) -> str:
        return dotted(self.place)


class ConfigError(ValueError):
    def __init__(self, problems: Iterable[Problem]) -> None:
        self.problems = tuple(sorted(set(problems), key=lambda item: item.line))
        super().__init__("\n".join(map(str, self.problems)))


class Source(Protocol):
    """The parts of a document that a problem refers to."""

    @property
    def file(self) -> str:
        """Return the name people know the file by."""

    @property
    def data(self) -> Mapping[str, JsonValue]:
        """Return the content of the file."""

    def line(self, place: Place) -> int:
        """Return the line of an entry or of the closest one that contains it."""


def dotted(place: Place) -> str:
    return "".join(map(_accessor, place)).removeprefix(".")


def suggest(message: str, name: object, choices: Iterable[str]) -> str:
    known = sorted(choices)
    if close := _closest(name, known):
        return f'{message} Did you mean "{close[0]}"?'
    if known and len(known) <= _LONGEST_HELPFUL_LIST:
        return f"{message} Possible: {', '.join(known)}."
    return message


def validate[T: Model](
    model: type[T], source: Source
) -> tuple[T | None, list[Problem]]:
    schema = model.model_json_schema()
    repaired = deepcopy(dict(source.data))
    problems: list[Problem] = []

    def complain(place: Place, message: str) -> None:
        problems.append(Problem(source.file, source.line(place), place, message))
        _repair(repaired, schema, place, number=len(problems))

    for place in _empty_entries(source.data):
        complain(place, _explain_empty(schema, place))
    try:
        return model.model_validate(repaired), problems
    except ValidationError as exc:
        errors = exc.errors(include_url=False)
    for error in errors:
        error["loc"] = tuple(
            part for part in error["loc"] if part not in ("@light", "@hue")
        )
    misspelled: set[Place] = set()
    for error in errors:
        if error["type"] == "extra_forbidden":
            *parent, name = error["loc"]
            misspelled.update(
                (*parent, key) for key in _closest(name, _allowed(schema, parent))
            )
    for error in errors:
        place = tuple(part for part in error["loc"] if part != "[key]")
        if error["type"] != "missing" or place not in misspelled:
            complain(place, _explain(error, schema))
    try:
        return model.model_validate(repaired), problems
    except ValidationError:
        return None, problems


def _accessor(part: str | int) -> str:
    return f"[{part}]" if isinstance(part, int) else f".{part}"


def _closest(name: object, choices: Iterable[str]) -> list[str]:
    return get_close_matches(str(name), choices, 1)


def _explain(error: ErrorDetails, schema: JsonSchemaValue) -> str:
    context = error.get("ctx", {})
    value = error["input"]
    kind = error["type"]
    match kind:
        case "advice":
            return context["advice"]
        case "extra_forbidden":
            return _explain_unknown(error["loc"], schema)
        case "literal_error":
            options = context["expected"].replace(" or ", ", ").split(", ")
            message = f'"{value}" is not possible here.'
            choices = [option.strip("'") for option in options]
            return suggest(message, value, choices)
        case "model_type" | "dict_type" | "tuple_type":
            example = _EXAMPLES.get(context.get("class_name", kind), _GENERIC_EXAMPLE)
            misfit = f'"{value}"' if isinstance(value, str) else "This"
            return f"{misfit} does not fit here. {example}"
        case _:
            return _FIXED_EXPLANATIONS.get(kind, f"{error['msg']}.")


def _explain_unknown(place: Place, schema: JsonSchemaValue) -> str:
    *parent, name = place
    if str(name) in _RENAMED:
        return f"{name} is now called {_RENAMED[str(name)]}."
    message = f'There is no setting "{name}" here.'
    return suggest(message, name, _allowed(schema, parent))


def _empty_entries(node: object, place: Place = ()) -> Iterator[Place]:
    entries: Iterable[tuple[str | int, object]] = ()
    match node:
        case dict():
            entries = node.items()
        case list():
            entries = enumerate(node)
    may_name_no_mode = place[-1:] == ("states",)
    for key, value in entries:
        if value is not None:
            yield from _empty_entries(value, (*place, key))
        elif not may_name_no_mode:
            yield (*place, key)


def _explain_empty(schema: JsonSchemaValue, place: Place) -> str:
    if place[-1] == "color":
        return 'The value is missing. Write the color in quotes, for example "#FF914D".'
    name, _ = _descend(schema, place)[-1]
    return f"The value is missing. {_EXAMPLES.get(name, '')}".strip()


def _allowed(schema: JsonSchemaValue, parent: Iterable[str | int]) -> Iterable[str]:
    _, node = _descend(schema, parent)[-1]
    return node.get("properties", {})


def _repair(
    content: dict[str, JsonValue], schema: JsonSchemaValue, place: Place, *, number: int
) -> None:
    identifier = f"00000000-0000-0000-0000-{number:012d}"
    models: dict[str, object] = {
        "Light": {"brightness": 50, "warmth": 50},
        "PhaseLight": {"brightness": 50, "warmth": 50},
        "Phase": f"{number % 24:02d}:59",
        "Lamp": {"hue": identifier},
        "Sensor": {"zigbee": f"0xffffffff{number:08x}", "detects": "motion"},
        "Location": {"latitude": 0, "longitude": 0},
        "Context": None,
        "Adaptive": None,
    }
    entries: dict[str, object] = {
        "hue_scenes": identifier,
        "modes": "off",
        "rooms": {},
    }
    stand_in = entries.get(str(place[-2])) if len(place) > 1 else None
    if place == ("timezone",):
        stand_in = "UTC"
    for depth, (name, _) in enumerate(_descend(schema, place)):
        if name in models:
            place, stand_in = place[:depth], models[name]
            break
    removal_would_shift_rules = "rules" in place
    if removal_would_shift_rules:
        place, stand_in = place[: place.index("rules") + 1], None
    node: Any = content
    for part in place[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
    if isinstance(node, dict):
        node.pop(place[-1], None)
        if stand_in is not None:
            node[place[-1]] = stand_in


def _descend(
    schema: JsonSchemaValue, place: Iterable[str | int]
) -> list[tuple[str, JsonSchemaValue]]:
    levels: list[tuple[str, JsonSchemaValue]] = [("", schema)]
    for part in place:
        _, node = levels[-1]
        inner = node.get("properties", {}).get(part)
        if inner is None:
            inner = node.get(
                "items" if isinstance(part, int) else "additionalProperties"
            )
        if not isinstance(inner, dict):
            inner = {}
        inner = next(
            (item for item in inner.get("anyOf", ()) if item.get("$ref")), inner
        )
        name = inner.get("$ref", "").removeprefix("#/$defs/")
        if name.startswith("SceneChoice_"):
            inner = schema["$defs"][name]["oneOf"][0]
            name = inner.get("$ref", "").removeprefix("#/$defs/")
        levels.append((name, schema["$defs"][name] if name else inner))
    return levels
