"""The camera: which part of the room is on screen, and how big.

The world is drawn ``zoom`` times larger than its physics size. Rooms that
fit in the view are centred; bigger rooms scroll to keep the player in view,
clamped so the camera never shows outside the room.
"""

from __future__ import annotations

import math

import pygame


class Camera:
    def __init__(self, view: pygame.Rect, zoom: float = 1.0) -> None:
        # ``view`` is the screen area the room is drawn into (below the HUD).
        self.view = pygame.Rect(view)
        self.zoom = zoom
        # Top-left of the visible part of the room, in room (world) pixels.
        # Negative when a small room is centred in the view.
        self.x = 0
        self.y = 0
        self.room_size = (0, 0)

    @property
    def world_view_size(self) -> tuple[int, int]:
        """How much of the world fits in the view, in world pixels."""
        return (math.ceil(self.view.width / self.zoom), math.ceil(self.view.height / self.zoom))

    def follow(self, target: pygame.Rect, room_width: int, room_height: int) -> None:
        self.room_size = (room_width, room_height)
        self.x = self._axis(target.centerx, room_width, self.view.width)
        self.y = self._axis(target.centery, room_height, self.view.height)

    def _axis(self, center: int, room: int, view_pixels: int) -> float:
        visible = view_pixels / self.zoom
        if room <= visible:
            return -(visible - room) / 2  # centre small rooms
        return max(0.0, min(center - visible / 2, room - visible))

    def _screen_x(self, world_x: float) -> int:
        return self.view.x + round((world_x - self.x) * self.zoom)

    def _screen_y(self, world_y: float) -> int:
        return self.view.y + round((world_y - self.y) * self.zoom)

    @property
    def offset(self) -> tuple[int, int]:
        """Screen position of the room's top-left corner."""
        return self._screen_x(0), self._screen_y(0)

    @property
    def visible_area(self) -> pygame.Rect:
        """The part of the room that is on screen (room coordinates)."""
        width, height = self.world_view_size
        return pygame.Rect(math.floor(self.x), math.floor(self.y), width + 1, height + 1)

    def to_screen(self, rect: pygame.Rect) -> pygame.Rect:
        """A world rectangle on screen. Both edges are converted separately,
        so neighbouring tiles always meet exactly (no gaps or overlaps)."""
        left, top = self._screen_x(rect.left), self._screen_y(rect.top)
        return pygame.Rect(left, top, self._screen_x(rect.right) - left, self._screen_y(rect.bottom) - top)

    def scale(self, pixels: float) -> int:
        """A world-space length (e.g. a bar's thickness) on screen."""
        return max(1, round(pixels * self.zoom))

    def is_visible(self, rect: pygame.Rect, margin: int = 0) -> bool:
        return self.visible_area.inflate(2 * margin, 2 * margin).colliderect(rect)
