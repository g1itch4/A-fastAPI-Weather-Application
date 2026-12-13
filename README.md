# Weather App

An async **FastAPI** weather service. It fetches current conditions and a
forecast from the [Visual Crossing Timeline API](https://www.visualcrossing.com/resources/documentation/weather-api/timeline-weather-api/),
caches results in **Redis**, rate-limits clients per IP, and ships with a small
**Jinja2** web frontend, tests, and a Docker setup.

Built as a [roadmap.sh Weather API project](https://roadmap.sh/projects/weather-api-wrapper-service).

## Features

- JSON API: `GET /weather/{city}`
- HTML frontend: search form and results page (Jinja2 templates, light/dark theme)
- Fully async (`httpx.AsyncClient`, `redis.asyncio`)
- Redis **cache-aside** caching with a configurable TTL
- Per-IP **fixed-window rate limiting** (HTTP 429 + `Retry-After`)
- Graceful degradation: the app keeps working if Redis is down
- Input validation, safe URL building, security headers, secrets kept out of logs
- Automated tests (pytest), Docker image, Docker Compose, GitHub Actions CI

## How a request flows

```
Browser / curl
     |
     v
 FastAPI route ---> rate limiter dependency ---> Redis (counter per IP)
     |
     v
 get_weather(city)
     |-- cache hit  ---> Redis ---------------------------> response
     '-- cache miss ---> Visual Crossing API --> store in Redis (TTL) --> response
```

## Project structure

```
app/
  main.py            app creation, lifespan (startup/shutdown), error handler, middleware
  config.py          settings loaded from environment variables
  exceptions.py      domain errors, each carrying its HTTP status code
  schemas.py         Pydantic models + city validation rules
  dependencies.py    dependency injection: Redis, HTTP client, rate limiting
  templating.py      shared Jinja2 environment
  routers/           api.py (JSON), pages.py (HTML), health.py
  services/          weather_client.py (provider), cache.py (Redis), weather.py (orchestration)
  templates/         base.html, index.html, weather.html, error.html
  static/style.css
tests/               pytest suite with a fake Redis and a fake weather provider
Dockerfile, docker-compose.yml, .github/workflows/ci.yml
```

## Quick start (local)

Requirements: Python 3.14+, [uv](https://docs.astral.sh/uv/), a Redis (or Valkey) server, and a free Visual Crossing API key.

```bash
cp .env.example .env            # then put your API key in .env
uv sync                         # install dependencies into .venv
uv run uvicorn app.main:app --reload
```

Open <http://localhost:8000> (web UI) or <http://localhost:8000/docs> (interactive API docs).

```bash
curl http://localhost:8000/weather/Lagos
```

## Configuration

All settings are environment variables (or entries in `.env`).

| Variable | Default | Meaning |
|---|---|---|
| `API_KEY` | **required** | Visual Crossing API key |
| `API_URL` | Visual Crossing timeline URL | Base URL; the city is appended |
| `REDIS_URL` | `redis://localhost:6379/0` | Use `rediss://` for TLS |
| `TTL` | `600` | Seconds a cached result lives |
| `KEY_EXPIRE_SECONDS` | `60` | Rate-limit window (seconds) |
| `RATE_LIMIT` | `5` | Max requests per window per IP |
| `REQUEST_TIMEOUT` | `10` | Seconds to wait for the weather API |
| `REDIS_TIMEOUT` | `2` | Seconds to wait for Redis |
| `TRUSTED_PROXY_HOPS` | `0` | Reverse proxies in front of the app (see below) |
| `LOG_LEVEL` | `INFO` | Python logging level |

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | Search page |
| GET | `/forecast?city=Lagos` | Results page (HTML) |
| GET | `/weather/{city}` | Weather as JSON |
| GET | `/health` | Liveness check, reports Redis status |
| GET | `/docs` | Swagger UI |

Errors: `404` unknown location, `422` invalid input, `429` rate limit exceeded
(see the `Retry-After` header), `502`/`503`/`504` weather provider problems.
JSON clients get `{"msg": "..."}`; browsers get an HTML error page.

## Tests

```bash
uv run pytest -v
```

Tests run offline: Redis and the weather provider are replaced by fakes
(`tests/fakes.py`). They cover caching, rate limiting, error translation, input
validation, HTML escaping, security headers and client-IP handling.

## Docker

```bash
cp .env.example .env            # set API_KEY
docker compose up --build       # app + Redis -> http://localhost:8000
```

Or just the image: `docker build -t weather-app .`

## Deploying to Render (free tier)

1. **Push to GitHub** (make sure `uv.lock` is committed and `.env` is not).
2. **Create a Redis-compatible store**: Render dashboard -> *New* -> *Key Value*, choose the *Free* plan and the region you will use for the app. Copy its **Internal** connection URL.
3. **Create the app**: *New* -> *Web Service* -> connect the GitHub repo -> Language **Docker** -> same region as step 2 -> instance type **Free**.
4. **Environment variables**: `API_KEY` (your key), `REDIS_URL` (the internal URL from step 2), `TRUSTED_PROXY_HOPS` (see below).
5. **Health check path**: `/health`. Then deploy.

Free instances spin down after a period of inactivity, so the first request after
a pause can take about a minute. Free tier terms change; check Render's current docs.

### Client IPs behind a proxy

Behind a proxy every request appears to come from the proxy, which would make all
visitors share one rate limit. Proxies pass the real address in `X-Forwarded-For`,
but clients can forge that header, so the app only trusts entries added by *your*
proxies, counted from the right. To find the right `TRUSTED_PROXY_HOPS`:

1. Set `LOG_LEVEL=DEBUG` and `TRUSTED_PROXY_HOPS=1` and redeploy.
2. Visit the site and read the `rate-limit ip=... x-forwarded-for=...` log line.
3. Raise the number until `ip=` equals your real public IP, then set `LOG_LEVEL` back to `INFO`.

## Design notes

- **Async**: while a request waits for Redis or the weather API, the server handles other requests.
- **Cache-aside**: check Redis, call the API on a miss, store with a TTL.
- **Fail open**: Redis problems are logged and skipped; the app stays up.
- **Dependency injection**: Redis and HTTP clients are created once in the lifespan and injected, which also makes testing easy.
- **Security**: `SecretStr` for the key, URL-encoded city (no parameter injection), no key in logs, Jinja2 autoescaping, strict CSP, non-root container.

## Ideas for next steps

HSTS and trusted-host checks, a Redis-backed sliding-window limiter, structured JSON logging, metrics, caching "not found" results briefly, and a lock to avoid cache stampedes.
