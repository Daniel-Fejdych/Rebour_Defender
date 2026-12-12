"""Tests for resource pools (stamina, mana, rage...)."""

from __future__ import annotations

import pytest

from platform_fighter.pools import Pool, Pools, PoolSpec
from platform_fighter.stats import Modifier, Stats

STATS = {"max_st": 100, "st_regen": 50, "max_rage": 100, "rage_regen": -10}


@pytest.fixture
def stats():
    return Stats(STATS)


def stamina(stats, **kw):
    return Pool(PoolSpec("stamina", "max_st", "st_regen", **kw), stats)


def test_starts_full_empty_or_at_a_value(stats):
    assert stamina(stats).current == 100
    assert stamina(stats, start="empty").current == 0
    assert stamina(stats, start=30).current == 30
    assert stamina(stats, start=500).current == 100


def test_spend_and_afford(stats):
    pool = stamina(stats)
    assert pool.can_afford(100) and not pool.can_afford(101)
    assert pool.spend(40) and pool.current == 60
    assert not pool.spend(70) and pool.current == 60
    assert pool.spend(0)
    assert pool.fraction == pytest.approx(0.6)


def test_regen_waits_for_delay_after_spending(stats):
    pool = stamina(stats, regen_delay=0.5)
    pool.spend(50)
    pool.update(0.4)
    assert pool.current == 50
    pool.update(0.2)  # 0.6 s since spending: regen for this frame
    assert pool.current == pytest.approx(60)
    pool.update(10)
    assert pool.current == 100, "clamped to the maximum"


def test_decaying_pool_pauses_after_gaining(stats):
    rage = Pool(PoolSpec("rage", "max_rage", "rage_regen", regen_delay=1.0, start="empty"), stats)
    rage.gain(50)
    rage.update(0.5)
    assert rage.current == 50, "decay paused right after gaining"
    rage.update(1.0)
    assert rage.current == pytest.approx(40)
    rage.update(100)
    assert rage.current == 0, "never below zero"


def test_spending_a_decaying_pool_does_not_pause_decay(stats):
    rage = Pool(PoolSpec("rage", "max_rage", "rage_regen", regen_delay=1.0), stats)
    rage.update(2.0)
    before = rage.current
    rage.spend(10)
    rage.update(1 / 60)
    assert rage.current < before - 10


def test_maximum_follows_stats(stats):
    pool = stamina(stats)
    stats.set_source("ring", [Modifier("max_st", add=50)])
    assert pool.maximum == 150
    pool.gain(100)
    assert pool.current == 150


def test_pool_without_regen_stays_put(stats):
    pool = Pool(PoolSpec("gold", "max_st"), stats)
    pool.spend(10)
    pool.update(10)
    assert pool.current == 90
    assert pool.name == "gold"


def test_zero_maximum_fraction():
    pool = Pool(PoolSpec("x", "m"), Stats({"m": 0}))
    assert pool.fraction == 0


def test_pools_collection(stats):
    pools = Pools([PoolSpec("stamina", "max_st", "st_regen"), PoolSpec("rage", "max_rage", start="empty")], stats)
    assert "stamina" in pools and pools.get("mana") is None
    assert [p.name for p in pools] == ["stamina", "rage"]
    assert pools.can_afford({"stamina": 50})
    assert not pools.can_afford({"stamina": 50, "rage": 1})
    assert not pools.can_afford({"mana": 1}), "unknown pools can't be paid"
    assert not pools.spend_all({"stamina": 50, "rage": 1})
    assert pools["stamina"].current == 100, "all or nothing"
    assert pools.spend_all({"stamina": 30})
    snapshot = pools.snapshot()
    assert snapshot == {"stamina": 70, "rage": 0}
    pools["stamina"].spend(70)
    pools.restore({**snapshot, "ghost": 1})
    assert pools["stamina"].current == 70
    pools.update(1.0)
    pools.reset()
    assert pools["stamina"].current == 100


def test_pools_accept_a_mapping(stats):
    pools = Pools({"stamina": PoolSpec("stamina", "max_st")}, stats)
    assert pools["stamina"].current == 100


@pytest.mark.parametrize(
    "data, message",
    [
        ("x", "object"),
        ({"max": "nope"}, "'max'"),
        ({"max": "max_st", "regen": "nope"}, "'regen'"),
        ({"max": "max_st", "regen_delay": -1}, "regen_delay"),
        ({"max": "max_st", "start": "half"}, "'start'"),
        ({"max": "max_st", "color": [1, 2]}, "'color'"),
        ({"max": "max_st", "size": 3}, "unknown field"),
    ],
)
def test_pool_spec_errors(data, message):
    with pytest.raises(ValueError, match=message):
        PoolSpec.from_config("p", data, STATS)


def test_pool_spec_from_config():
    spec = PoolSpec.from_config("stamina", {"max": "max_st", "regen": "st_regen", "regen_delay": 0.5,
                                            "start": "empty", "color": [1, 2, 3]}, STATS)
    assert spec == PoolSpec("stamina", "max_st", "st_regen", 0.5, "empty", (1, 2, 3))
