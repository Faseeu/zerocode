import random
from collections import OrderedDict

import pytest

from zerocode.core.lru_map import LRUMap


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        LRUMap(0)
    with pytest.raises(ValueError):
        LRUMap(-3)


def test_empty_map():
    cache = LRUMap(2)
    assert len(cache) == 0
    assert "a" not in cache


def test_put_get_and_membership():
    cache = LRUMap(3)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    assert cache.get("b") == 2
    assert len(cache) == 2
    assert "a" in cache


def test_miss_returns_default():
    cache = LRUMap(2)
    assert cache.get("x") is None
    assert cache.get("x", 9) == 9


def test_none_value_is_a_hit():
    cache = LRUMap(2)
    cache.put("a", None)
    assert cache.get("a", "MISS") is None
    assert "a" in cache


def test_update_replaces_value_without_growing_and_refreshes_recency():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 99)
    assert len(cache) == 2
    assert cache.get("a") == 99
    cache.put("c", 3)
    assert "b" not in cache


def test_get_refreshes_recency_before_eviction():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert "b" not in cache
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_contains_does_not_refresh_recency():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" in cache
    cache.put("c", 3)
    assert "a" not in cache


def test_capacity_one():
    cache = LRUMap(1)
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" not in cache
    assert cache.get("b") == 2
    assert len(cache) == 1


def test_evicted_key_can_be_reinserted():
    cache = LRUMap(1)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 3)
    assert cache.get("a") == 3
    assert "b" not in cache
    assert len(cache) == 1


def test_random_operations_match_ordered_dict():
    rng = random.Random(0)
    capacity = 5
    cache = LRUMap(capacity)
    reference = OrderedDict()

    for _ in range(3000):
        key = rng.randrange(12)
        if rng.random() < 0.5:
            value = rng.randrange(1000)
            cache.put(key, value)
            if key in reference:
                reference.move_to_end(key)
            reference[key] = value
            if len(reference) > capacity:
                reference.popitem(last=False)
        else:
            result = cache.get(key, "MISS")
            if key in reference:
                reference.move_to_end(key)
                assert result == reference[key]
            else:
                assert result == "MISS"

        assert len(cache) == len(reference)
        for candidate in range(12):
            assert (candidate in cache) == (candidate in reference)
