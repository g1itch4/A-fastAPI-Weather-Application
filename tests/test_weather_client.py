"""Tests for services/weather_client.py against a fake provider.

`httpx.MockTransport` intercepts requests inside httpx itself: no network, but
the real client code (URL building, error handling) runs for real.
"""

import httpx
import pytest

from app.config import get_settings
from app.exceptions import (
    AuthenticationErr,
    CityNotFoundErr,
    ConnectionTimeout,
    ProviderQuotaErr,
    ThirdPartyApiErr,
)
from app.services.weather_client import fetch_weather
from tests.fakes import SAMPLE_PAYLOAD

pytestmark = pytest.mark.anyio


async def call(handler, city: str = "Lagos"):
    """Run fetch_weather against a fake provider answering with `handler`."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        return await fetch_weather(city, client=client, settings=get_settings())


async def test_success_returns_validated_model():
    result = await call(lambda request: httpx.Response(200, json=SAMPLE_PAYLOAD))
    assert result.resolvedAddress == "Lagos, Nigeria"
    assert result.currentConditions.temp == 29.1


async def test_sends_expected_query_parameters():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=SAMPLE_PAYLOAD)

    await call(handler)
    params = seen[0].url.params
    assert params["key"] == "test-key-123"
    assert params["unitGroup"] == "metric"
    assert params["include"] == "current"


# parametrize runs the same test once per (status, exception) pair.
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (400, CityNotFoundErr),
        (404, CityNotFoundErr),
        (401, AuthenticationErr),
        (429, ProviderQuotaErr),
        (500, ThirdPartyApiErr),
        (503, ThirdPartyApiErr),
        (418, ThirdPartyApiErr),  # anything unexpected -> generic upstream error
    ],
)
async def test_http_errors_are_translated(status: int, expected: type[Exception]):
    with pytest.raises(expected):
        await call(lambda request: httpx.Response(status))


async def test_timeout_becomes_connection_timeout():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(ConnectionTimeout):
        await call(handler)


async def test_network_failure_becomes_third_party_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ThirdPartyApiErr):
        await call(handler)


async def test_garbage_response_becomes_third_party_error():
    with pytest.raises(ThirdPartyApiErr):
        await call(lambda request: httpx.Response(200, content=b"<html>not json</html>"))


async def test_response_with_wrong_shape_becomes_third_party_error():
    with pytest.raises(ThirdPartyApiErr):
        await call(lambda request: httpx.Response(200, json={"unexpected": True}))


async def test_api_key_never_leaks_into_raised_errors():
    with pytest.raises(AuthenticationErr) as excinfo:
        await call(lambda request: httpx.Response(401))
    assert "test-key-123" not in str(excinfo.value)
    # `from None` hides the original exception, whose text contains the URL+key.
    assert excinfo.value.__suppress_context__ is True


async def test_city_cannot_inject_query_parameters():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=SAMPLE_PAYLOAD)

    await call(handler, city="x?unitGroup=us&evil=1")
    request = seen[0]
    # The malicious "?" was percent-encoded into the path (%3F)...
    assert b"%3F" in request.url.raw_path
    # ...so it did not become real query parameters.
    assert request.url.params["unitGroup"] == "metric"
    assert "evil" not in request.url.params
