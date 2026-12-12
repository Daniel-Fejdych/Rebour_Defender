"""Shared pytest fixtures.

PyGame is forced into headless mode (dummy video/audio drivers) *before* it is
imported so the suite runs on CI machines without a display or sound card.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pygame  # noqa: E402
import pytest  # noqa: E402

from platform_fighter.entities import Entity, Tile  # noqa: E402


@pytest.fixture(autouse=True)
def pygame_session():
    """Make sure PyGame is initialised for every test (``Game.run`` quits it)."""
    pygame.init()
    yield


@pytest.fixture
def make_entity():
    """Factory for plain entities with a given team / health / facing."""

    def factory(x=0, y=0, health=100, team=None, facing=1, color=(1, 2, 3)):
        entity = Entity(x, y, color, health)
        entity.team = team
        entity.facing = facing
        return entity

    return factory


@pytest.fixture
def floor():
    """A row of tiles whose top edge is at y=64, spanning x=0..320."""
    return [Tile(x, 64) for x in range(0, 320, 32)]
