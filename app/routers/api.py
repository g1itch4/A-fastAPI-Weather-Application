"""JSON API (your original endpoint, now async).

An APIRouter groups related routes so main.py stays small; it is included into
the app with `app.include_router(...)`.
Docs: https://fastapi.tiangolo.com/tutorial/bigger-applications/
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.dependencies import HttpClientDep, RedisDep, SettingsDep, enforce_rate_limit
from app.schemas import (
    CITY_MAX_LENGTH,
    CITY_MIN_LENGTH,
    CITY_PATTERN,
    WeatherResponse,
)
from app.services.weather import get_weather

# `dependencies=[...]` on the router runs enforce_rate_limit before EVERY route
# in it, so no route can forget the rate limit.
router = APIRouter(tags=["weather"], dependencies=[Depends(enforce_rate_limit)])

# Path(...) validates the URL segment: FastAPI answers 422 automatically if the
# city is too short/long or contains characters outside the allowed pattern.
CityPath = Annotated[
    str,
    Path(
        min_length=CITY_MIN_LENGTH,
        max_length=CITY_MAX_LENGTH,
        pattern=CITY_PATTERN,
        description="City or location, e.g. 'Lagos' or 'Paris, France'",
    ),
]


# `async def`: while this route waits for Redis or the weather API, the event
# loop is free to serve other requests (the point of the async rewrite).
# The return annotation doubles as the response model: FastAPI validates and
# documents the output from it.
@router.get("/weather/{city}")
async def weather_json(
    city: CityPath,
    client: HttpClientDep,
    redis: RedisDep,
    settings: SettingsDep,
) -> WeatherResponse:
    return await get_weather(city, client=client, redis=redis, settings=settings)
