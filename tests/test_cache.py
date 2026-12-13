"""Unit tests for services/cache.py (caching and rate limiting).

A *unit test* checks one small piece in isolation, here using FakeRedis.
`pytestmark` marks every test in the file as async (run by the anyio plugin).
"""

import pytest

from app.exceptions import RateLimitExceeded
from app.schemas import WeatherResponse
from app.services import cache
from tests.fakes import SAMPLE_PAYLOAD, FakeRedis

pytestmark = pytest.mark.anyio

WEATHER = WeatherResponse.model_validate(SAMPLE_PAYLOAD)


async def test_set_then_get_roundtrip(fake_redis: FakeRedis):
    await cache.set_cached(fake_redis, "Lagos", WEATHER, ttl=60)
    result = await cache.get_cached(fake_redis, "Lagos")
    # Equality here proves the object survives JSON serialisation and parsing.
    assert result == WEATHER


async def test_set_applies_the_ttl(fake_redis: FakeRedis):
    await cache.set_cached(fake_redis, "Lagos", WEATHER, ttl=60)
    assert fake_redis.ttls["weather:lagos"] == 60  # entry will expire


async def test_miss_returns_none(fake_redis: FakeRedis):
    assert await cache.get_cached(fake_redis, "Nowhere") is None


async def test_key_is_case_and_space_insensitive(fake_redis: FakeRedis):
    await cache.set_cached(fake_redis, "Lagos", WEATHER, ttl=60)
    assert await cache.get_cached(fake_redis, "  LAGOS ") == WEATHER


async def test_corrupted_entry_is_treated_as_a_miss(fake_redis: FakeRedis):
    fake_redis.store["weather:lagos"] = '{"not": "weather"}'
    assert await cache.get_cached(fake_redis, "lagos") is None


async def test_cache_survives_redis_outage(fake_redis: FakeRedis):
    fake_redis.fail = True
    # Neither call may raise: the cache is optional ("fail open").
    assert await cache.get_cached(fake_redis, "Lagos") is None
    await cache.set_cached(fake_redis, "Lagos", WEATHER, ttl=60)


async def test_rate_limit_allows_up_to_the_limit(fake_redis: FakeRedis):
    for _ in range(3):
        await cache.check_rate_limit(fake_redis, "1.2.3.4", limit=3, window_seconds=60)


async def test_rate_limit_blocks_over_the_limit(fake_redis: FakeRedis):
    for _ in range(3):
        await cache.check_rate_limit(fake_redis, "1.2.3.4", limit=3, window_seconds=60)
    with pytest.raises(RateLimitExceeded) as excinfo:
        await cache.check_rate_limit(fake_redis, "1.2.3.4", limit=3, window_seconds=60)
    assert excinfo.value.retry_after == 60
    assert excinfo.value.headers == {"Retry-After": "60"}


async def test_rate_limit_counter_always_gets_an_expiry(fake_redis: FakeRedis):
    await cache.check_rate_limit(fake_redis, "1.2.3.4", limit=3, window_seconds=60)
    # Regression test for the old bug: a counter without TTL would block forever.
    assert fake_redis.ttls["ratelimit:1.2.3.4"] == 60


async def test_rate_limit_is_per_client(fake_redis: FakeRedis):
    for _ in range(3):
        await cache.check_rate_limit(fake_redis, "1.1.1.1", limit=3, window_seconds=60)
    # A different IP has its own counter, so it is unaffected.
    await cache.check_rate_limit(fake_redis, "2.2.2.2", limit=3, window_seconds=60)


async def test_rate_limit_fails_open_when_redis_is_down(fake_redis: FakeRedis):
    fake_redis.fail = True
    await cache.check_rate_limit(fake_redis, "1.2.3.4", limit=1, window_seconds=60)
