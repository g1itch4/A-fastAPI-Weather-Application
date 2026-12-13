"""Integration tests for the JSON API, health check and middleware.

An *integration test* sends a real HTTP-style request through the whole app
(routing -> validation -> dependencies -> services -> response) and checks the
result. Only Redis and the weather provider are faked (see conftest.py).
"""

import httpx

from tests.fakes import FakeRedis, Upstream


def test_weather_success(client, upstream: Upstream):
    response = client.get("/weather/lagos")
    assert response.status_code == 200
    body = response.json()
    assert body["resolvedAddress"] == "Lagos, Nigeria"
    assert body["currentConditions"]["temp"] == 29.1
    assert len(upstream.calls) == 1


def test_second_request_is_served_from_cache(client, upstream: Upstream):
    client.get("/weather/lagos")
    response = client.get("/weather/lagos")
    assert response.status_code == 200
    # The provider was contacted ONCE: the second answer came from Redis.
    assert len(upstream.calls) == 1


def test_cache_ignores_letter_case(client, upstream: Upstream):
    client.get("/weather/Lagos")
    client.get("/weather/lagos")
    assert len(upstream.calls) == 1


def test_unknown_city_returns_404(client, upstream: Upstream):
    upstream.handler = lambda request: httpx.Response(400)
    response = client.get("/weather/Nowhereville")
    assert response.status_code == 404
    assert "doesn't exist" in response.json()["msg"]


def test_provider_auth_failure_is_hidden_from_clients(client, upstream: Upstream):
    upstream.handler = lambda request: httpx.Response(401)
    response = client.get("/weather/lagos")
    assert response.status_code == 502  # our problem, not the visitor's
    assert "test-key-123" not in response.text


def test_provider_timeout_returns_504(client, upstream: Upstream):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    upstream.handler = boom
    assert client.get("/weather/lagos").status_code == 504


def test_provider_server_error_returns_502(client, upstream: Upstream):
    upstream.handler = lambda request: httpx.Response(500)
    assert client.get("/weather/lagos").status_code == 502


def test_city_too_short_is_rejected(client):
    assert client.get("/weather/a").status_code == 422  # FastAPI validation


def test_city_with_illegal_characters_is_rejected(client):
    assert client.get("/weather/bad%3Cscript%3E").status_code == 422


def test_app_still_works_when_redis_is_down(client, fake_redis: FakeRedis, upstream: Upstream):
    fake_redis.fail = True
    response = client.get("/weather/lagos")
    assert response.status_code == 200  # degraded (no cache) but alive
    assert len(upstream.calls) == 1


def test_rate_limit_returns_429_with_retry_after(client):
    for _ in range(5):  # RATE_LIMIT=5 in conftest
        assert client.get("/weather/lagos").status_code == 200
    response = client.get("/weather/lagos")
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_health_reports_redis_up(client):
    assert client.get("/health").json() == {"status": "ok", "redis": True}


def test_health_reports_redis_down_but_stays_200(client, fake_redis: FakeRedis):
    fake_redis.fail = True
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "redis": False}


def test_security_headers_are_present(client):
    headers = client.get("/health").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "no-referrer"
    assert "default-src 'self'" in headers["content-security-policy"]


def test_docs_page_is_exempt_from_csp(client):
    # Swagger UI loads scripts from a CDN, which a strict CSP would block.
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
