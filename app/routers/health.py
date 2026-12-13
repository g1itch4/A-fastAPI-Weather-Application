"""Health check endpoint.

Hosting platforms call this URL periodically; if it stops answering they
restart your service. It must be cheap, fast and need no authentication.
"""

from fastapi import APIRouter
from redis.exceptions import RedisError

from app.dependencies import RedisDep

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(redis: RedisDep) -> dict[str, str | bool]:
    # We answer 200 even when Redis is down because the app still works without
    # it (see "fail open" in services/cache.py). The `redis` flag exposes the
    # state for monitoring. PING is Redis's built-in "are you alive?" command.
    try:
        await redis.ping()
        redis_ok = True
    except RedisError:
        redis_ok = False
    return {"status": "ok", "redis": redis_ok}
