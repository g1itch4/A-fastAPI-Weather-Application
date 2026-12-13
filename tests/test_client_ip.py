"""Tests for get_client_ip: the logic behind per-IP rate limiting.

We build a bare Starlette Request from an ASGI "scope" dict (the data a server
hands to the app) instead of starting the whole app.
"""

from starlette.requests import Request

from app.dependencies import get_client_ip

PEER = "9.9.9.9"


def make_request(xff: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "headers": headers, "client": (PEER, 1234)})


def test_zero_hops_ignores_the_header_entirely():
    # With no trusted proxy, a forged header must have no effect.
    assert get_client_ip(make_request("6.6.6.6"), trusted_hops=0) == PEER


def test_one_hop_uses_the_rightmost_entry():
    request = make_request("1.1.1.1, 2.2.2.2")
    assert get_client_ip(request, trusted_hops=1) == "2.2.2.2"


def test_two_hops_uses_second_from_right():
    request = make_request("6.6.6.6, 1.1.1.1, 2.2.2.2")
    # 6.6.6.6 is a client-supplied forgery and is never selected.
    assert get_client_ip(request, trusted_hops=2) == "1.1.1.1"


def test_header_shorter_than_hops_falls_back_to_peer():
    assert get_client_ip(make_request("1.1.1.1"), trusted_hops=3) == PEER


def test_missing_header_falls_back_to_peer():
    assert get_client_ip(make_request(None), trusted_hops=1) == PEER
