"""Shared pytest fixtures (pytest loads this file automatically).

Docs: https://fastapi.tiangolo.com/tutorial/testing/
      https://fastapi.tiangolo.com/advanced/testing-dependencies/
"""

import os

# IMPORTANT: set the environment BEFORE importing the app. Real environment
# variables take priority over a local .env file, so tests can never use your
# real API key or touch your real Redis, whatever is in .env.
os.environ["API_KEY"] = "test-key-123"
os.environ["API_URL"] = "https://weather.test/timeline/"
os.environ["REDIS_URL"] = "redis://localhost:6379/15"
os.environ["TTL"] = "60"
os.environ["KEY_EXPIRE_SECONDS"] = "60"
os.environ["RATE_LIMIT"] = "5"
os.environ["TRUSTED_PROXY_HOPS"] = "0"

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.dependencies import get_http_client, get_redis  # noqa: E402
from app.main import app  # noqa: E402
from tests.fakes import FakeRedis, Upstream  # noqa: E402


@pytest.fixture
def anyio_backend() -> str:
    # Tells the anyio pytest plugin to run `async def` tests on asyncio.
    return "asyncio"


@pytest.fixture
def fake_redis() -> FakeRedis:
    return FakeRedis()  # a fresh, empty "Redis" for every test


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def client(fake_redis: FakeRedis, upstream: Upstream):
    """A TestClient whose Redis and HTTP client are fakes.

    `dependency_overrides` maps a real dependency to a replacement: whenever a
    route asks for get_redis, FastAPI calls our lambda instead.
    """
    http_client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    app.dependency_overrides[get_redis] = lambda: fake_redis
    app.dependency_overrides[get_http_client] = lambda: http_client
    # `with TestClient(app)` also runs the lifespan (startup/shutdown).
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()  # don't leak overrides into other tests
