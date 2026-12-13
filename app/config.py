"""Application settings, loaded from environment variables (and a local .env file).

Why: configuration (API keys, URLs, limits) must live OUTSIDE the code so that
the same code can run on your laptop, in Docker and on a hosting provider with
different values, and so secrets never get committed to Git.
Docs: https://fastapi.tiangolo.com/advanced/settings/
"""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # pydantic-settings matches each field to an environment variable with the
    # same name, case-insensitively: `api_key` <- API_KEY, `ttl` <- TTL, ...
    # Field names are kept identical to your original config.py so your
    # existing .env file keeps working.

    # SecretStr hides the value in repr()/logs/tracebacks (it prints '**********').
    # You must call .get_secret_value() to read it, which makes accidental leaks
    # much harder. It has NO default, so the app refuses to start without it.
    api_key: SecretStr

    # Base URL of the Visual Crossing Timeline API; the city is appended to it.
    api_url: str = (
        "https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
    )

    # `rediss://` (two s) means Redis over TLS, which most hosted Redis services use.
    redis_url: str = "redis://localhost:6379/0"

    # How long a cached weather result lives in Redis (seconds).
    ttl: int = Field(default=600, gt=0)

    # Rate limiting: at most `rate_limit` requests per `key_expire_seconds`
    # window for each client IP. (Previously the limit "5" was hard-coded.)
    key_expire_seconds: int = Field(default=60, gt=0)
    rate_limit: int = Field(default=5, gt=0)

    # Timeouts (seconds). Without timeouts a slow server could hang your app forever.
    request_timeout: float = Field(default=10.0, gt=0)  # calls to the weather API
    redis_timeout: float = Field(default=2.0, gt=0)  # calls to Redis

    # How many reverse proxies sit in front of the app (see README, "Client IPs").
    # 0 = trust only the direct connection. Wrongly trusting X-Forwarded-For
    # lets attackers forge their IP and dodge the rate limiter.
    trusted_proxy_hops: int = Field(default=0, ge=0)

    log_level: str = "INFO"

    # `extra="ignore"` -> unknown variables in .env don't crash the app.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("api_url")
    @classmethod
    def _ensure_trailing_slash(cls, value: str) -> str:
        # The city name is appended to api_url, so it must end with "/".
        # Normalising here prevents a hard-to-spot bug caused by a typo in .env.
        return value if value.endswith("/") else value + "/"


@lru_cache
def get_settings() -> Settings:
    """Create the Settings object once and reuse it.

    `lru_cache` memoises the result, so .env is read a single time instead of on
    every request. Using a function (instead of a module-level `settings = ...`
    like before) also lets tests override it, and means that merely importing
    this module doesn't require the environment to be configured.
    """
    return Settings()
