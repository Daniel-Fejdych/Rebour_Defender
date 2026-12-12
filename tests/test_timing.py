"""Tests for frame-rate independent helpers."""

from __future__ import annotations

import pytest

from platform_fighter.config import MAX_FRAME_TIME
from platform_fighter.timing import (
    chance_this_frame,
    clamp_frame_time,
    frame_adjusted_probability,
)


def test_probability_is_unchanged_at_60_fps():
    assert frame_adjusted_probability(0.25, 1 / 60) == pytest.approx(0.25)


def test_probability_compounds_over_multiple_frames():
    # Two frames' worth of time == two independent 60 FPS rolls.
    assert frame_adjusted_probability(0.5, 2 / 60) == pytest.approx(0.75)


def test_probability_is_smaller_for_shorter_frames():
    assert frame_adjusted_probability(0.1, 1 / 120) < 0.1


@pytest.mark.parametrize("p, expected", [(-1.0, 0.0), (2.0, 1.0)])
def test_probability_is_clamped(p, expected):
    assert frame_adjusted_probability(p, 1 / 60) == pytest.approx(expected)


@pytest.mark.parametrize("dt", [0.0, -0.5])
def test_no_time_passed_means_no_chance(dt):
    assert frame_adjusted_probability(1.0, dt) == 0.0
    assert chance_this_frame(1.0, dt, rng=lambda: 0.0) is False


def test_chance_this_frame_uses_injected_rng():
    assert chance_this_frame(0.5, 1 / 60, rng=lambda: 0.49) is True
    assert chance_this_frame(0.5, 1 / 60, rng=lambda: 0.51) is False


def test_chance_this_frame_default_rng_respects_extremes():
    assert all(chance_this_frame(1.0, 1 / 60) for _ in range(50))
    assert not any(chance_this_frame(0.0, 1 / 60) for _ in range(50))


@pytest.mark.parametrize(
    "dt, expected",
    [(0.01, 0.01), (MAX_FRAME_TIME, MAX_FRAME_TIME), (5.0, MAX_FRAME_TIME), (-1.0, 0.0)],
)
def test_clamp_frame_time(dt, expected):
    assert clamp_frame_time(dt) == pytest.approx(expected)


def test_clamp_frame_time_custom_limit():
    assert clamp_frame_time(1.0, max_dt=0.1) == pytest.approx(0.1)
