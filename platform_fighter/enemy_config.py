"""Loading and validating enemy definitions from ``enemies.json``.

File layout::

    {
      "behaviors": {                 # reusable AI definitions (see ai.py)
        "melee_patroller": { "initial": "patrol", "states": { ... } }
      },
      "enemies": {
        "grunt": {
          "symbol": "G",             # level-file character (A-Z, not P)
          "name": "Grunt",           # display name (defaults to the key)
          "color": [200, 0, 0],
          "size": [28, 28],
          "health": 100,
          "speed": 150,              # base speed; movements may scale it
          "jump_speed": 420,
          "gravity": true,           # false = flies / floats
          "boss": false,             # true = big health bar at the bottom
          "attacks": { "melee": { ...attack definition... } },
          "drops": [ {"resource": "scrap", "amount": [1, 3], "chance": 1.0} ],
          "ai": "melee_patroller"    # behavior name, or an inline AI object
        },
        "elite_grunt": { "extends": "grunt", "symbol": "E", "health": 180 }
      }
    }

``extends`` copies another enemy and deep-merges the overrides on top (nested
objects are merged key by key; lists and plain values are replaced). An
inline ``ai`` object may itself contain ``"extends": "<behavior name>"``.
Any key starting with ``_`` is treated as a comment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .config_tools import (
    ConfigError,
    StrPath,
    deep_merge,
    is_color,
    load_json,
    resolve_extends,
    strip_comments,
)

from .ai import validate_ai
from .attack_data import AttackDefinition, normalise_attack, validate_attack
from .config import DEFAULT_ENEMIES_PATH, ENTITY_SIZE
from .loot import Drop

RESERVED_SYMBOLS = frozenset("P#.")
ENEMY_FIELDS = frozenset(
    {
        "extends", "symbol", "name", "color", "size", "health", "speed",
        "jump_speed", "gravity", "boss", "attacks", "drops", "ai", "knockback_resistance",
    }
)


class EnemyConfigError(ConfigError):
    """Raised with *all* problems found in an enemy configuration."""

    title = "Invalid enemy configuration"


@dataclass(frozen=True)
class EnemySpec:
    """A fully resolved, validated enemy type."""

    kind: str
    symbol: str | None
    name: str
    color: tuple[int, int, int]
    size: tuple[int, int]
    health: int
    speed: float
    jump_speed: float
    gravity: bool
    boss: bool
    attacks: Mapping[str, AttackDefinition]
    drops: tuple[Drop, ...]
    ai: Mapping[str, Any] = field(repr=False)
    # 0 = full knockback/hitstun from hits, 1 = immovable (bosses, turrets).
    knockback_resistance: float = 0.0


def _resolve_extends(name: str, table: Mapping[str, Any], what: str) -> dict[str, Any]:
    return resolve_extends(name, table, what, EnemyConfigError)


_is_color = is_color


def _positive_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


class EnemyRegistry:
    """All enemy types, addressable by kind (``"grunt"``) or level symbol."""

    def __init__(self, specs: Mapping[str, EnemySpec]) -> None:
        self.specs = dict(specs)
        self.by_symbol = {spec.symbol: spec for spec in specs.values() if spec.symbol}

    def __getitem__(self, kind: str) -> EnemySpec:
        return self.specs[kind]

    def __contains__(self, kind: object) -> bool:
        return kind in self.specs

    def __iter__(self):
        return iter(self.specs.values())

    def __len__(self) -> int:
        return len(self.specs)

    @property
    def symbols(self) -> frozenset[str]:
        return frozenset(self.by_symbol)

    def for_symbol(self, symbol: str) -> EnemySpec:
        return self.by_symbol[symbol]


def parse_enemy_registry(data: Any) -> EnemyRegistry:
    """Validate raw (JSON-decoded) data and build an :class:`EnemyRegistry`."""
    if not isinstance(data, Mapping):
        raise EnemyConfigError(["the top level must be an object"])
    unknown_top = {k for k in data if not k.startswith("_")} - {"behaviors", "enemies"}
    if unknown_top:
        raise EnemyConfigError([f"unknown top-level key(s): {', '.join(sorted(unknown_top))}"])
    behaviors = data.get("behaviors", {})
    enemies = data.get("enemies")
    if not isinstance(behaviors, Mapping):
        raise EnemyConfigError(["'behaviors' must be an object"])
    if not isinstance(enemies, Mapping) or not enemies:
        raise EnemyConfigError(["'enemies' must be a non-empty object"])
    enemies = {k: v for k, v in enemies.items() if not k.startswith("_")}
    behaviors = {k: v for k, v in behaviors.items() if not k.startswith("_")}

    problems: list[str] = []
    resolved: dict[str, dict[str, Any]] = {}
    for kind in enemies:
        try:
            resolved[kind] = strip_comments(_resolve_extends(kind, enemies, "enemy"))
        except EnemyConfigError as exc:
            problems.extend(exc.problems)
    if problems:
        raise EnemyConfigError(problems)

    specs: dict[str, EnemySpec] = {}
    symbols: dict[str, str] = {}
    for kind, raw in resolved.items():
        where = f"enemy {kind!r}"
        unknown = set(raw) - ENEMY_FIELDS
        if unknown:
            problems.append(f"{where}: unknown field(s) {', '.join(sorted(unknown))}")

        symbol = raw.get("symbol")
        if symbol is not None:
            if not (isinstance(symbol, str) and len(symbol) == 1 and symbol.isascii() and symbol.isupper()):
                problems.append(f"{where}: 'symbol' must be one uppercase letter A-Z")
            elif symbol in RESERVED_SYMBOLS:
                problems.append(f"{where}: symbol {symbol!r} is reserved")
            elif symbol in symbols:
                problems.append(f"{where}: symbol {symbol!r} already used by {symbols[symbol]!r}")
            else:
                symbols[symbol] = kind

        color = raw.get("color", [200, 0, 0])
        if not _is_color(color):
            problems.append(f"{where}: 'color' must be [r, g, b] with values 0-255")
            color = [200, 0, 0]
        size = raw.get("size", [ENTITY_SIZE, ENTITY_SIZE])
        if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and 4 <= v <= 128 for v in size)):
            problems.append(f"{where}: 'size' must be [width, height] integers between 4 and 128")
            size = [ENTITY_SIZE, ENTITY_SIZE]
        health = raw.get("health")
        if not (isinstance(health, int) and not isinstance(health, bool) and health > 0):
            problems.append(f"{where}: 'health' must be a positive integer")
            health = 1
        speed = raw.get("speed", 100)
        if not (isinstance(speed, (int, float)) and not isinstance(speed, bool) and speed >= 0):
            problems.append(f"{where}: 'speed' must be a number >= 0")
            speed = 0
        jump_speed = raw.get("jump_speed", 400)
        if not _positive_number(jump_speed):
            problems.append(f"{where}: 'jump_speed' must be a positive number")
            jump_speed = 400
        resistance = raw.get("knockback_resistance", 0.0)
        if not (isinstance(resistance, (int, float)) and not isinstance(resistance, bool) and 0 <= resistance <= 1):
            problems.append(f"{where}: 'knockback_resistance' must be between 0 and 1")
            resistance = 0.0
        for flag in ("gravity", "boss"):
            if flag in raw and not isinstance(raw[flag], bool):
                problems.append(f"{where}: {flag!r} must be true or false")

        attacks_raw = raw.get("attacks", {})
        attacks: dict[str, AttackDefinition] = {}
        if not isinstance(attacks_raw, Mapping):
            problems.append(f"{where}: 'attacks' must be an object")
        else:
            for attack_name, attack in attacks_raw.items():
                errors = validate_attack(attack_name, attack)
                problems.extend(f"{where}: {e}" for e in errors)
                if not errors:
                    attacks[attack_name] = normalise_attack(attack)

        drops: list[Drop] = []
        drops_raw = raw.get("drops", [])
        if not isinstance(drops_raw, list):
            problems.append(f"{where}: 'drops' must be a list")
        else:
            for drop in drops_raw:
                try:
                    drops.append(Drop.from_config(drop))
                except ValueError as exc:
                    problems.append(f"{where}: {exc}")

        ai = raw.get("ai")
        if isinstance(ai, str):
            if ai not in behaviors:
                problems.append(f"{where}: unknown behavior {ai!r}")
                ai = None
            else:
                ai = _resolve_behavior(ai, behaviors, problems)
        elif isinstance(ai, Mapping):
            if "extends" in ai:
                base = ai["extends"]
                if base not in behaviors:
                    problems.append(f"{where}: ai extends unknown behavior {base!r}")
                    ai = None
                else:
                    ai = deep_merge(_resolve_behavior(base, behaviors, problems) or {}, ai)
                    ai.pop("extends", None)
        else:
            problems.append(f"{where}: 'ai' must be a behavior name or an AI object")
            ai = None
        if ai is not None:
            ai = strip_comments(ai)
            problems.extend(
                validate_ai(ai, attacks_raw if isinstance(attacks_raw, Mapping) else {}, enemies.keys(), f"{where} ai")
            )

        specs[kind] = EnemySpec(
            kind=kind,
            symbol=symbol if isinstance(symbol, str) else None,
            name=str(raw.get("name", kind.replace("_", " ").title())),
            color=tuple(color),  # type: ignore[arg-type]
            size=tuple(size),  # type: ignore[arg-type]
            health=health,
            speed=float(speed),
            jump_speed=float(jump_speed),
            gravity=bool(raw.get("gravity", True)),
            boss=bool(raw.get("boss", False)),
            attacks=attacks,
            drops=tuple(drops),
            ai=ai or {"states": {"idle": {}}},
            knockback_resistance=float(resistance),
        )

    if problems:
        raise EnemyConfigError(problems)
    return EnemyRegistry(specs)


def _resolve_behavior(name: str, behaviors: Mapping[str, Any], problems: list[str]) -> dict[str, Any] | None:
    try:
        return strip_comments(_resolve_extends(name, behaviors, "behavior"))
    except EnemyConfigError as exc:
        problems.extend(exc.problems)
        return None


def load_enemy_registry(path: StrPath = DEFAULT_ENEMIES_PATH) -> EnemyRegistry:
    """Load and validate an enemy configuration file."""
    return parse_enemy_registry(load_json(path, EnemyConfigError))
