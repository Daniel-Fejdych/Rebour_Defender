"""Frame-rate independent helpers."""

from __future__ import annotations

import random
from typing import Callable

from .config import FPS, MAX_FRAME_TIME


def frame_adjusted_probability(probability_at_60_fps: float, dt: float) -> float:
    """Convert a per-frame probability tuned at 60 FPS into one for ``dt`` seconds.

    If several frames' worth of time pass at once, the chance is adjusted so the
    average behaviour stays approximately the same as it is at 60 FPS.
    """
    probability = max(0.0, min(1.0, probability_at_60_fps))
    if dt <= 0:
        return 0.0
    return 1.0 - (1.0 - probability) ** (dt * FPS)


def chance_this_frame(
    probability_at_60_fps: float,
    dt: float,
    rng: Callable[[], float] = random.random,
) -> bool:
    """Roll a probability calibrated for 60 FPS without tying it to frame rate.

    ``rng`` can be replaced (e.g. in tests) with any callable returning a float
    in ``[0, 1)``.
    """
    return rng() < frame_adjusted_probability(probability_at_60_fps, dt)


def clamp_frame_time(dt: float, max_dt: float = MAX_FRAME_TIME) -> float:
    """Clamp a frame delta into ``[0, max_dt]`` to keep physics stable."""
    return max(0.0, min(dt, max_dt))
