"""Pydantic models describing the weather data we accept and return.

Pydantic validates data: if the weather API ever changes shape, parsing fails
loudly here instead of silently passing bad data around. The models are the
same as yours, with two small changes marked below.
"""

import re
from datetime import date, time

from pydantic import BaseModel

# --- Rules for the city name (shared by the JSON API and the HTML form) -------
CITY_MIN_LENGTH = 2
CITY_MAX_LENGTH = 40  # was 15; "San Francisco, US" would not have fitted
# Allowed: letters (any language), digits, whitespace, comma, dot, ' and -.
# `\w` matches Unicode letters, so "São Paulo" and "Zürich" work.
CITY_CHARS = r"[\w\s,.'-]+"
CITY_PATTERN = rf"^{CITY_CHARS}$"  # used by FastAPI's Path(pattern=...)


def is_valid_city(city: str) -> bool:
    """Same rules as Path(...) in the API, for places FastAPI can't check for us."""
    return (
        CITY_MIN_LENGTH <= len(city) <= CITY_MAX_LENGTH
        and re.fullmatch(CITY_CHARS, city) is not None
    )


class CurrentConditions(BaseModel):
    datetime: time
    temp: float
    feelslike: float
    humidity: float
    precip: float | None = None  # `| None = None` -> may be null/missing
    precipprob: float
    windspeed: float
    windgust: float | None = None
    winddir: float
    pressure: float
    visibility: float
    cloudcover: float
    uvindex: float
    conditions: str
    icon: str
    sunrise: time
    sunset: time


class Day(BaseModel):
    datetime: date
    tempmax: float
    tempmin: float
    temp: float
    feelslikemax: float
    feelslikemin: float
    humidity: float
    # CHANGED: precip and windgust are now optional. The API can send null for
    # them (your own CurrentConditions already allowed it); with them required,
    # one null would make the whole response fail validation.
    precip: float | None = None
    precipprob: float
    preciptype: list[str] | None = None  # null on dry days, ["rain"] otherwise
    windspeed: float
    windgust: float | None = None
    cloudcover: float
    uvindex: float
    sunrise: time
    sunset: time
    conditions: str
    description: str
    icon: str


class WeatherResponse(BaseModel):
    resolvedAddress: str
    timezone: str
    latitude: float
    longitude: float
    currentConditions: CurrentConditions
    days: list[Day]
