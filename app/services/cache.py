"""Redis helpers: weather caching and rate limiting (async version).

Concepts:
* Redis is an in-memory key-value store. A *key* is a string name, a *value* is
  the data stored under it. Reading from memory is far faster than calling an
  external API, and it protects your API quota. That is "caching".
* TTL (time to live): Redis deletes a key automatically after N seconds, so
  cached weather never becomes stale for longer than that.
* `redis.asyncio` is the async flavour of the same client: every command is
  `await`ed, so while we wait for Redis the event loop can serve other requests.

Design choice, "fail open": if Redis is down we log a warning and carry on
without cache/rate limiting instead of returning 500s. The cache is an
optimisation, not a source of truth. (Trade-off: during an outage the rate
limiter is off. For a stricter app you would "fail closed" instead.)

This module was services/redis.py. It is renamed because a file called
redis.py next to `import redis` is confusing.
"""

import logging

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.exceptions import RateLimitExceeded
from app.schemas import WeatherResponse

logger = logging.getLogger(__name__)


def _weather_key(city: str) -> str:
    # A consistent key: "Lagos", " lagos " and "LAGOS" must share ONE cache
    # entry. The "weather:" prefix namespaces our keys inside Redis.
    return f"weather:{city.strip().lower()}"


async def get_cached(redis: Redis, city: str) -> WeatherResponse | None:
    """Return the cached weather for `city`, or None on a cache miss."""
    key = _weather_key(city)
    try:
        data = await redis.get(key)  # a JSON string, or None if missing/expired
    except RedisError as exc:
        # Log only the exception TYPE: messages can contain connection details.
        logger.warning("Cache read failed (%s); continuing without cache", type(exc).__name__)
        return None

    if data is None:
        return None
    try:
        # Re-validating cached data protects us if the schema changed after a
        # deploy and old entries no longer match the new models.
        return WeatherResponse.model_validate_json(data)
    except ValidationError:
        logger.warning("Discarding invalid cache entry %s", key)
        return None


async def set_cached(redis: Redis, city: str, weather: WeatherResponse, ttl: int) -> None:
    """Store `weather` as JSON under the city's key, expiring after `ttl` seconds."""
    try:
        # Redis stores strings/bytes, so the Pydantic object is serialised to
        # JSON. `ex=ttl` sets the expiry atomically together with the value.
        await redis.set(_weather_key(city), weather.model_dump_json(), ex=ttl)
    except RedisError as exc:
        logger.warning("Cache write failed (%s); result not cached", type(exc).__name__)


async def check_rate_limit(
    redis: Redis, identifier: str, *, limit: int, window_seconds: int
) -> None:
    """Fixed-window rate limiter. Raises RateLimitExceeded when over `limit`.

    How it works: one counter per client in Redis.
      1. INCR adds 1 to the counter (creating it at 1 if missing).
      2. The first request in a window gives the counter an expiry, so the
         counter vanishes when the window ends and the client starts fresh.

    Fixes compared with the original version:
      * The key was f"ratelimit: {ip}" (note the stray space) -> no space now.
      * The limit was hard-coded as 5 -> comes from settings now.
      * INCR then EXPIRE as two separate steps could leave a counter WITHOUT an
        expiry if the app crashed in between, blocking that IP forever. Now
        every request checks the TTL and repairs a missing one.
    """
    key = f"ratelimit:{identifier}"
    try:
        # A pipeline sends several commands in ONE network round trip.
        # transaction=True wraps them in MULTI/EXEC so they run together.
        # (In redis-py, commands on a pipeline are queued, not awaited one by
        # one; only `execute()` is awaited.)
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)  # -> new counter value
            pipe.ttl(key)  # -> seconds left; -1 = no expiry set, -2 = no key
            count, ttl = await pipe.execute()

        if ttl < 0:  # first request of the window (or a repaired immortal key)
            await redis.expire(key, window_seconds)
            ttl = window_seconds
    except RedisError as exc:
        logger.warning("Rate limiter unavailable (%s); allowing request", type(exc).__name__)
        return

    if count > limit:
        raise RateLimitExceeded(retry_after=max(ttl, 1))
