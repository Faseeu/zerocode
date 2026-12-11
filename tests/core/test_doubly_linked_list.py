import random
from collections import OrderedDict

import pytest

from zerocode.core.lru_map import LRUMap


# ---------- Stage 1: construction ----------
def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        LRUMap(0)
    with pytest.raises(ValueError):
        LRUMap(-3)


def test_empty():
    c = LRUMap(2)
    assert len(c) == 0
    assert "a" not in c


# ---------- Stage 2: get / put, no eviction yet ----------
def test_put_get_basic():
    c = LRUMap(3)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1
    assert c.get("b") == 2
    assert len(c) == 2
    assert "a" in c


def test_miss_returns_default():
    c = LRUMap(2)
    assert c.get("x") is None
    assert c.get("x", 9) == 9


def test_none_value_is_a_hit_not_a_miss():
    c = LRUMap(2)
    c.put("a", None)
    assert c.get("a", "MISS") is None
    assert "a" in c


def test_update_does_not_grow():
    c = LRUMap(3)
    c.put("a", 1)
    c.put("a", 5)
    assert len(c) == 1
    assert c.get("a") == 5


# ---------- Stage 3: eviction ----------
def test_evicts_least_recently_used():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("c", 3)                 # full -> evicts "a" (oldest)
    assert "a" not in c
    assert c.get("b") == 2 and c.get("c") == 3
    assert len(c) == 2


def test_get_refreshes_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.get("a")                    # a is now newer than b
    c.put("c", 3)                 # evicts b, not a
    assert "b" not in c
    assert c.get("a") == 1


def test_update_refreshes_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("a", 10)                # update counts as a use
    c.put("c", 3)                 # evicts b
    assert "b" not in c
    assert c.get("a") == 10


def test_contains_does_not_refresh_recency():
    c = LRUMap(2)
    c.put("a", 1)
    c.put("b", 2)
    assert "a" in c               # must NOT make a "recent"
    c.put("c", 3)                 # so a is still the oldest -> evicted
    assert "a" not in c


def test_capacity_one():
    c = LRUMap(1)
    c.put("a", 1)
    c.put("b", 2)
    assert "a" not in c
    assert c.get("b") == 2
    assert len(c) == 1


def test_evicted_key_can_be_reinserted():
    c = LRUMap(1)
    c.put("a", 1)
    c.put("b", 2)                 # evicts a
    c.put("a", 3)                 # evicts b; a must work like a brand new key
    assert c.get("a") == 3
    assert "b" not in c
    assert len(c) == 1


# ---------- Safety net: compare against Python's OrderedDict ----------
def test_random_ops_match_ordereddict():
    rng = random.Random(0)
    cap = 5
    c = LRUMap(cap)
    ref = OrderedDict()           # most recent at the END
    for _ in range(3000):
        k = rng.randrange(12)
        if rng.random() < 0.5:
            v = rng.randrange(1000)
            c.put(k, v)
            if k in ref:
                ref.move_to_end(k)
            ref[k] = v
            if len(ref) > cap:
                ref.popitem(last=False)
        else:
            got = c.get(k, "MISS")
            if k in ref:
                ref.move_to_end(k)
                assert got == ref[k]
            else:
                assert got == "MISS"
        assert len(c) == len(ref)
        for key in range(12):
            assert (key in c) == (key in ref)
