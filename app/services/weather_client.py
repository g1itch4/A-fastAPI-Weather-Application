"""Async client for the Visual Crossing Timeline API.

Replaces services/weather_req.py. Main changes:
  * `requests` (blocking) -> `httpx.AsyncClient` (non-blocking). With `requests`
    inside an `async def` route, the whole server freezes during each call.
  * The city is URL-encoded (see the security note below).
  * The response is validated into a WeatherResponse right here.
Docs: https://www.visualcrossing.com/resources/documentation/weather-api/timeline-weather-api/
"""

import logging
from urllib.parse import quote

import httpx

from app.config import Settings
from app.exceptions import (
    AuthenticationErr,
    CityNotFoundErr,
    ConnectionTimeout,
    ProviderQuotaErr,
    ThirdPartyApiErr,
)
from app.schemas import WeatherResponse

logger = logging.getLogger(__name__)


async def fetch_weather(
    city: str, *, client: httpx.AsyncClient, settings: Settings
) -> WeatherResponse:
    """Fetch current conditions and forecast for `city`.

    `client` is a shared httpx.AsyncClient created once at startup (see
    main.py). Reusing one client keeps TCP/TLS connections open between
    requests, which is much faster than a fresh connection each time.
    """
    # SECURITY: `city` comes from a user. Appended raw, "x?unitGroup=us" would
    # smuggle extra query parameters into OUR request to the provider (parameter
    # injection). quote(..., safe="") percent-encodes every special character
    # (including "/" and "?") so the city can only ever be ONE path segment.
    url = settings.api_url + quote(city.strip(), safe="")

    try:
        res = await client.get(
            url,
            params={
                "key": settings.api_key.get_secret_value(),
                "unitGroup": "metric",
                "include": "current",
            },
        )
        res.raise_for_status()  # turns 4xx/5xx responses into HTTPStatusError

    # Order matters: TimeoutException is a *subclass* of RequestError, so it
    # must be caught first or the generic branch would swallow it.
    except httpx.TimeoutException:
        raise ConnectionTimeout() from None
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        # SECURITY: the provider wants the API key in the query string, and
        # httpx puts the full URL in its exception messages. Chaining the
        # original exception would print the key in logs/tracebacks, so we use
        # `from None` and log only the status code.
        logger.error("Weather provider answered HTTP %s", status)
        if status in (400, 404):
            raise CityNotFoundErr(
                f"Location '{city}' doesn't exist. Try a valid location."
            ) from None
        if status == 401:
            raise AuthenticationErr() from None
        if status == 429:
            raise ProviderQuotaErr() from None
        raise ThirdPartyApiErr() from None  # 5xx and anything unexpected
    except httpx.RequestError as exc:  # DNS failure, refused connection, ...
        logger.error("Weather provider unreachable (%s)", type(exc).__name__)
        raise ThirdPartyApiErr("Could not reach the weather service.") from None

    try:
        # Validating HERE means a changed/odd response becomes a clean 502
        # instead of an unexplained 500 later on.
        # (pydantic's ValidationError and json errors are both ValueErrors.)
        return WeatherResponse.model_validate(res.json())
    except ValueError:
        logger.error("Weather provider returned an unexpected response shape")
        raise ThirdPartyApiErr("Unexpected response from the weather service.") from None
