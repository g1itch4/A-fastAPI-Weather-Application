"""Application entry point: builds the FastAPI app and wires everything together.

Run locally with:  uv run uvicorn app.main:app --reload
(`app.main:app` means: module app/main.py, variable `app`.)
"""

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis

from app.config import get_settings
from app.exceptions import WeatherAppError
from app.routers import api, health, pages
from app.templating import BASE_DIR, templates


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Code that runs once at startup (before `yield`) and once at shutdown.

    We create the expensive, shareable objects here: ONE HTTP client and ONE
    Redis client for the whole app, instead of one per request. Both keep a
    pool of open connections, which is far more efficient.
    Docs: https://fastapi.tiangolo.com/advanced/events/
    """
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # httpx.Timeout(10.0) applies 10 s to connecting, reading, writing and
    # waiting for a pooled connection. Redirects are NOT followed (the default),
    # so the provider can't bounce us to another host.
    app.state.http_client = httpx.AsyncClient(timeout=httpx.Timeout(settings.request_timeout))

    # from_url() builds the client but does not connect yet; the first command
    # does. decode_responses=True returns str instead of bytes. The socket
    # timeouts keep a dead Redis from hanging every request.
    app.state.redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=settings.redis_timeout,
        socket_timeout=settings.redis_timeout,
    )

    yield  # <- the application serves requests while we are paused here

    # Shutdown: release sockets cleanly.
    await app.state.http_client.aclose()
    await app.state.redis.aclose()


app = FastAPI(
    title="Weather App",
    description="Current conditions and forecast by city, cached in Redis.",
    version="1.0.0",
    lifespan=lifespan,
)

# Serve CSS/JS/images from app/static at /static/...
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.exception_handler(WeatherAppError)
async def weather_error_handler(request: Request, exc: WeatherAppError):
    """One handler for every domain error (they all inherit WeatherAppError).

    Content negotiation: browsers send `Accept: text/html` and get a friendly
    page; API clients (curl, JavaScript, Swagger UI) get the original
    {"msg": ...} JSON.
    """
    if "text/html" in request.headers.get("accept", ""):
        return templates.TemplateResponse(
            request,
            "error.html",
            {"status_code": exc.status_code, "message": exc.message},
            status_code=exc.status_code,
            headers=exc.headers,
        )
    return JSONResponse({"msg": exc.message}, status_code=exc.status_code, headers=exc.headers)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Add defensive HTTP headers to every response.

    Middleware wraps every request/response. These headers tell the browser to
    behave more safely (docs: https://fastapi.tiangolo.com/tutorial/middleware/).
    """
    response = await call_next(request)
    # Don't "sniff" content types: a text file must never be run as a script.
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    # Forbid putting the site in an <iframe> (clickjacking protection).
    response.headers.setdefault("X-Frame-Options", "DENY")
    # Don't leak our URLs to other sites through the Referer header.
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    # Content-Security-Policy: only load resources (CSS, images...) from our own
    # origin. That is why the templates use NO inline <style>/<script>.
    # /docs and /redoc are skipped because Swagger UI loads assets from a CDN.
    if not request.url.path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers.setdefault(
            "Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"
        )
    return response


app.include_router(health.router)
app.include_router(api.router)
app.include_router(pages.router)
