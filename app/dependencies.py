"""FastAPI dependencies (dependency injection).

A *dependency* is a function FastAPI calls for you and whose result it passes
into your route as an argument: `client: HttpClientDep`. Benefits:
  * routes don't build their own Redis/HTTP clients (no globals);
  * tests can swap any dependency for a fake with `app.dependency_overrides`.
Docs: https://fastapi.tiangolo.com/tutorial/dependencies/
"""

import logging
from typing import Annotated

import httpx
from fastapi import Depends, Request
from redis.asyncio import Redis

from app.config import Settings, get_settings
from app.services.cache import check_rate_limit

logger = logging.getLogger(__name__)

# `Annotated[Type, Depends(fn)]` creates a reusable alias, so routes can write
# `settings: SettingsDep` instead of repeating `Depends(get_settings)`.
SettingsDep = Annotated[Settings, Depends(get_settings)]


# These two are `async def` even though they just read an attribute: FastAPI
# runs plain `def` dependencies in a thread pool, which is wasted effort here.
async def get_redis(request: Request) -> Redis:
    # The client is created once in the lifespan (main.py) and kept on app.state.
    return request.app.state.redis


async def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


RedisDep = Annotated[Redis, Depends(get_redis)]
HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]


def get_client_ip(request: Request, trusted_hops: int) -> str:
    """Work out the real client IP for rate limiting.

    Behind a reverse proxy (Nginx, Render's load balancer...) the TCP peer is
    the PROXY, so every visitor would look identical. Proxies pass the real IP
    in `X-Forwarded-For: client, proxy1, proxy2`, each proxy APPENDING the
    address it received the request from.

    SECURITY: any client can send its own X-Forwarded-For, so the LEFT side is
    forgeable. Only the entries added by proxies YOU trust (counted from the
    RIGHT) are reliable. `trusted_hops` is how many such proxies exist:
      0 -> ignore the header, use the direct connection (safe default);
      N -> use the Nth entry from the right.
    If the header has fewer entries than expected we fall back to the peer
    address rather than trusting something forgeable.
    """
    peer = request.client.host if request.client else "unknown"
    if trusted_hops <= 0:
        return peer

    header = request.headers.get("x-forwarded-for", "")
    parts = [p.strip() for p in header.split(",") if p.strip()]
    if len(parts) < trusted_hops:
        return peer
    return parts[-trusted_hops]


async def enforce_rate_limit(request: Request, redis: RedisDep, settings: SettingsDep) -> None:
    """Dependency that rejects clients exceeding the request limit (HTTP 429)."""
    ip = get_client_ip(request, settings.trusted_proxy_hops)
    # DEBUG-only: lets you verify TRUSTED_PROXY_HOPS after deploying (README).
    logger.debug(
        "rate-limit ip=%s peer=%s x-forwarded-for=%r",
        ip,
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
    )
    await check_rate_limit(
        redis, ip, limit=settings.rate_limit, window_seconds=settings.key_expire_seconds
    )
