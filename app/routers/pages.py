"""HTML pages (the Jinja2 frontend).

The pages call the same service function as the JSON API; they only differ in
how the result is presented. `include_in_schema=False` keeps them out of the
/docs page, which is meant for the JSON API.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.dependencies import HttpClientDep, RedisDep, SettingsDep, enforce_rate_limit
from app.schemas import CITY_MAX_LENGTH, CITY_MIN_LENGTH, is_valid_city
from app.services.weather import get_weather
from app.templating import templates

router = APIRouter(include_in_schema=False)


@router.get("/")
async def home(request: Request):
    # Since Starlette 0.29 the signature is TemplateResponse(request, name, context);
    # the old (name, {"request": request}) form is deprecated.
    return templates.TemplateResponse(request, "index.html", {"city": "", "error": None})


# The rate limit is applied per route here (not on the whole router) because
# the home page triggers no external API call and needs no limit.
@router.get("/forecast", dependencies=[Depends(enforce_rate_limit)])
async def forecast(
    request: Request,
    client: HttpClientDep,
    redis: RedisDep,
    settings: SettingsDep,
    # A default of "" lets us show a friendly form error instead of FastAPI's
    # raw JSON 422; max_length still bounds the size of the input.
    city: Annotated[str, Query(max_length=200)] = "",
):
    city = " ".join(city.split())  # trim + collapse whitespace
    if not is_valid_city(city):
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "city": city,
                "error": (
                    f"Please enter a location of {CITY_MIN_LENGTH}-{CITY_MAX_LENGTH} "
                    "characters (letters, spaces, commas, dots, hyphens)."
                ),
            },
            status_code=422,
        )

    # Errors raised here (city not found, provider down, ...) are caught by the
    # global handler in main.py, which renders error.html for browsers.
    weather = await get_weather(city, client=client, redis=redis, settings=settings)
    return templates.TemplateResponse(request, "weather.html", {"weather": weather, "city": city})
