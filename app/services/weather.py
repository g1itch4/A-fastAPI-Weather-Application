"""Orchestration: "cache first, then the provider".

This is the *cache-aside* pattern:
  1. Look in the cache.   2. Hit -> return it.
  3. Miss -> call the provider.   4. Store the result with a TTL.   5. Return.

Both the JSON API and the HTML pages call this one function, so the logic
exists exactly once. Routes stay thin (HTTP in, HTTP out) and the logic lives
in the service layer, a basic separation of concerns.
"""

import httpx
from redis.asyncio import Redis

from app.config import Settings
from app.schemas import WeatherResponse
from app.services import cache
from app.services.weather_client import fetch_weather


async def get_weather(
    city: str, *, client: httpx.AsyncClient, redis: Redis, settings: Settings
) -> WeatherResponse:
    # " ".join(city.split()) collapses runs of whitespace ("New   York" ->
    # "New York") so equivalent spellings share a cache entry.
    city = " ".join(city.split())

    cached = await cache.get_cached(redis, city)
    if cached is not None:
        return cached

    weather = await fetch_weather(city, client=client, settings=settings)
    await cache.set_cached(redis, city, weather, ttl=settings.ttl)
    return weather
