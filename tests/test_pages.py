"""Tests for the HTML (Jinja2) pages."""

import httpx

from tests.fakes import Upstream

# Browsers announce they want HTML with this header; the error handler uses it.
HTML = {"accept": "text/html"}


def test_home_page_has_search_form(client):
    response = client.get("/", headers=HTML)
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "<form" in response.text


def test_forecast_page_shows_weather(client):
    response = client.get("/forecast", params={"city": "Lagos"}, headers=HTML)
    assert response.status_code == 200
    assert "Lagos, Nigeria" in response.text
    assert "Partially cloudy" in response.text


def test_forecast_without_city_shows_form_error(client):
    response = client.get("/forecast", headers=HTML)
    assert response.status_code == 422
    assert "Please enter a location" in response.text


def test_user_input_is_html_escaped(client):
    # The XSS test: the dangerous text must come back as harmless entities.
    evil = "<script>alert(1)</script>"
    response = client.get("/forecast", params={"city": evil}, headers=HTML)
    assert evil not in response.text
    assert "&lt;script&gt;" in response.text


def test_provider_error_renders_an_html_error_page(client, upstream: Upstream):
    upstream.handler = lambda request: httpx.Response(400)
    response = client.get("/forecast", params={"city": "Nowhereville"}, headers=HTML)
    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "Nowhereville" in response.text


def test_same_error_is_json_for_api_clients(client, upstream: Upstream):
    upstream.handler = lambda request: httpx.Response(400)
    response = client.get("/forecast", params={"city": "Nowhereville"})  # no Accept: html
    assert response.status_code == 404
    assert "msg" in response.json()


def test_static_stylesheet_is_served(client):
    response = client.get("/static/style.css")
    assert response.status_code == 200
    assert "text/css" in response.headers["content-type"]
