"""Domain exceptions: our own error types for things that can go wrong.

Design: every exception inherits from `WeatherAppError` and carries the HTTP
status code it should produce. One single exception handler in main.py then
handles all of them (instead of one near-identical handler per exception, as
before). Adding a new error is now a 3-line class.
Docs: https://fastapi.tiangolo.com/tutorial/handling-errors/

Status codes: when OUR server depends on ANOTHER server (the weather API) and
that server fails, the correct code is 502 Bad Gateway (bad reply) or 504
Gateway Timeout (no reply in time), not 500, which means "a bug in our code".
"""


class WeatherAppError(Exception):
    """Base class: subclasses override `status_code` and `default_message`."""

    status_code: int = 500
    default_message: str = "Internal server error."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)

    @property
    def headers(self) -> dict[str, str] | None:
        """Extra HTTP headers for the response; subclasses may add some."""
        return None


class CityNotFoundErr(WeatherAppError):
    status_code = 404
    default_message = "Location not found. Try a valid location."


class ConnectionTimeout(WeatherAppError):
    status_code = 504  # Gateway Timeout
    default_message = "The weather service took too long to respond."


class ThirdPartyApiErr(WeatherAppError):
    status_code = 502  # Bad Gateway
    default_message = "The weather service returned an error."


class AuthenticationErr(WeatherAppError):
    # Our API key was rejected BY THE WEATHER PROVIDER. The visitor did nothing
    # wrong, so 401 ("you must log in") would be misleading. It is our
    # configuration problem -> 502. The client also gets a generic message so
    # we don't leak implementation details.
    status_code = 502
    default_message = "The weather service is temporarily unavailable."


class ProviderQuotaErr(WeatherAppError):
    status_code = 503  # Service Unavailable
    default_message = "The weather service quota was reached. Try again later."


class RateLimitExceeded(WeatherAppError):
    status_code = 429  # Too Many Requests
    default_message = "Too many requests."

    def __init__(self, retry_after: int, message: str | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after

    @property
    def headers(self) -> dict[str, str]:
        # `Retry-After` tells well-behaved clients how many seconds to wait.
        return {"Retry-After": str(self.retry_after)}
