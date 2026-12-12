
"""Helpers shared by the JSON configuration loaders (enemies, items, player)."""
from __future__ import annotations
import copy
import json
from os import PathLike
from typing import Any, Mapping, Union
StrPath = Union[str, "PathLike[str]"]
class ConfigError(ValueError):
    """Raised with *all* problems found in a configuration file."""
    title = "Invalid configuration"
    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__(f"{self.title}:\n  - " + "\n  - ".join(problems))
def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge ``override`` onto a copy of ``base``.
    Nested objects are merged key by key; lists and plain values are replaced.
    A nested object whose ``"type"`` changes (e.g. a movement going from
    ``approach`` to ``keep_distance``) is replaced outright, so it doesn't
    inherit parameters that only made sense for the old type.
    """
    result = copy.deepcopy(dict(base))
    for key, value in override.items():
        old = result.get(key)
        if isinstance(value, Mapping) and isinstance(old, Mapping) and value.get("type", old.get("type")) == old.get("type"):
            result[key] = deep_merge(old, value)
        else:
            result[key] = copy.deepcopy(value)
    return result
def resolve_extends(
    name: str,
    table: Mapping[str, Any],
    what: str,
    error: type[ConfigError] = ConfigError,
    resolving: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Follow ``"extends"`` chains in ``table`` (detecting cycles) and merge them."""
    if name in resolving:
        raise error([f"{what} inheritance cycle: {' -> '.join((*resolving, name))}"])
    if name not in table:
        owner = f"{what} {resolving[-1]!r}" if resolving else what
        raise error([f"{owner} extends unknown {what} {name!r}"])
    data = table[name]
    if not isinstance(data, Mapping):
        raise error([f"{what} {name!r} must be an object"])
    parent = data.get("extends")
    if parent is None:
        return dict(data)
    merged = deep_merge(resolve_extends(parent, table, what, error, (*resolving, name)), data)
    merged.pop("extends", None)
    return merged
def strip_comments(data: Any) -> Any:
    """Drop every key starting with ``_`` (used for comments), recursively."""
    if isinstance(data, Mapping):
        return {k: strip_comments(v) for k, v in data.items() if not str(k).startswith("_")}
    if isinstance(data, list):
        return [strip_comments(v) for v in data]
    return data
def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
def is_pair(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(map(is_number, value))
def is_color(value: Any) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in value)
    )
def load_json(path: StrPath, error: type[ConfigError] = ConfigError) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as exc:
            raise error([f"{path}: invalid JSON ({exc})"]) from exc
