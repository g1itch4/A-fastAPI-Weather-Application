"""Test doubles: stand-ins for the real Redis server and the real weather API.

Why fakes? Tests must be FAST, REPEATABLE and OFFLINE. A real weather API call
would be slow, cost quota, and return different data every day. A fake Redis
needs no server. The app's *dependencies* make swapping them easy.
"""

import httpx
from redis.exceptions import ConnectionError as RedisConnectionError

# A valid response in the shape of the Visual Crossing API (matches schemas.py).
SAMPLE_PAYLOAD = {
    "resolvedAddress": "Lagos, Nigeria",
    "timezone": "Africa/Lagos",
    "latitude": 6.455,
    "longitude": 3.394,
    "currentConditions": {
        "datetime": "14:30:00",
        "temp": 29.1,
        "feelslike": 33.0,
        "humidity": 74.0,
        "precip": None,  # null in real data; our schema allows it
        "precipprob": 10.0,
        "windspeed": 12.2,
        "windgust": None,
        "winddir": 210.0,
        "pressure": 1011.0,
        "visibility": 10.0,
        "cloudcover": 40.0,
        "uvindex": 7.0,
        "conditions": "Partially cloudy",
        "icon": "partly-cloudy-day",
        "sunrise": "06:30:00",
        "sunset": "18:40:00",
    },
    "days": [
        {
            "datetime": "2026-12-03",
            "tempmax": 31.0,
            "tempmin": 24.0,
            "temp": 27.5,
            "feelslikemax": 35.0,
            "feelslikemin": 24.0,
            "humidity": 75.0,
            "precip": 0.0,
            "precipprob": 20.0,
            "preciptype": None,
            "windspeed": 14.0,
            "windgust": 25.0,
            "cloudcover": 45.0,
            "uvindex": 8.0,
            "sunrise": "06:30:00",
            "sunset": "18:40:00",
            "conditions": "Partially cloudy",
            "description": "Partly cloudy throughout the day.",
            "icon": "partly-cloudy-day",
        }
    ],
}


class FakePipeline:
    """Mimics redis-py's async pipeline: commands are queued, then executed."""

    def __init__(self, redis: "FakeRedis") -> None:
        self._redis = redis
        self._queue: list[tuple[str, str]] = []

    async def __aenter__(self) -> "FakePipeline":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False  # don't swallow exceptions

    # Like the real client, queuing methods are synchronous and return the pipeline.
    def incr(self, key: str) -> "FakePipeline":
        self._queue.append(("incr", key))
        return self

    def ttl(self, key: str) -> "FakePipeline":
        self._queue.append(("ttl", key))
        return self

    async def execute(self) -> list[int]:
        self._redis._check()
        results = [
            self._redis._incr(key) if name == "incr" else self._redis._ttl(key)
            for name, key in self._queue
        ]
        self._queue.clear()
        return results


class FakeRedis:
    """A tiny in-memory stand-in implementing only what the app uses.

    It does NOT really expire keys; it records the requested expiry in
    `self.ttls`, which is enough to assert the app asks for the right TTL.
    Set `fail = True` to simulate a Redis outage.
    """

    def __init__(self) -> None:
        self.store: dict[str, str | int] = {}
        self.ttls: dict[str, int] = {}
        self.fail = False

    def _check(self) -> None:
        if self.fail:
            raise RedisConnectionError("simulated outage")

    def _incr(self, key: str) -> int:
        self.store[key] = int(self.store.get(key, 0)) + 1
        return self.store[key]  # type: ignore[return-value]

    def _ttl(self, key: str) -> int:
        if key not in self.store:
            return -2  # real Redis: key does not exist
        return self.ttls.get(key, -1)  # real Redis: -1 = exists but no expiry

    async def get(self, key: str):
        self._check()
        return self.store.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._check()
        self.store[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def expire(self, key: str, seconds: int) -> bool:
        self._check()
        self.ttls[key] = seconds
        return True

    async def ping(self) -> bool:
        self._check()
        return True

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        return FakePipeline(self)


class Upstream:
    """Fake weather provider for httpx.MockTransport.

    Records every request in `calls` (so tests can count API calls) and answers
    with `handler(request)`, which tests may replace to simulate errors.
    """

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.handler = lambda request: httpx.Response(200, json=SAMPLE_PAYLOAD)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return self.handler(request)
