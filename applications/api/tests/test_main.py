"""Tests for the /weather/{location} endpoint's Redis caching behavior."""

import json
from unittest.mock import MagicMock, patch

import redis
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)

FAKE_OPEN_METEO_RESPONSE = {
    "current": {
        "temperature_2m": 18.5,
        "wind_speed_10m": 12.3,
        "weather_code": 1,
    }
}


def _fake_requests_response():
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.json.return_value = FAKE_OPEN_METEO_RESPONSE
    return response


def test_weather_cache_hit_skips_open_meteo():
    cached_payload = {
        "location": "London, UK",
        "coordinates": {"latitude": 51.5074, "longitude": -0.1278},
        "current_weather": {"temperature": 10.0, "wind_speed": 5.0, "weather_code": 2},
        "unit": "celsius",
        "source": "Open-Meteo API",
    }

    with (
        patch.object(
            main.redis_client, "get", return_value=json.dumps(cached_payload).encode()
        ) as mock_get,
        patch("main.requests.get") as mock_requests_get,
    ):
        response = client.get("/weather/london")

    assert response.status_code == 200
    body = response.json()
    assert body["cache"] == "hit"
    assert body["location"] == "London, UK"
    mock_get.assert_called_once_with("weather:london")
    mock_requests_get.assert_not_called()


def test_weather_cache_miss_fetches_and_stores():
    with (
        patch.object(main.redis_client, "get", return_value=None),
        patch.object(main.redis_client, "set") as mock_set,
        patch(
            "main.requests.get", return_value=_fake_requests_response()
        ) as mock_requests_get,
    ):
        response = client.get("/weather/paris")

    assert response.status_code == 200
    body = response.json()
    assert body["cache"] == "miss"
    assert body["current_weather"]["temperature"] == 18.5
    mock_requests_get.assert_called_once()

    mock_set.assert_called_once()
    args, kwargs = mock_set.call_args
    assert args[0] == "weather:paris"
    assert kwargs["ex"] == 300


def test_weather_redis_unavailable_falls_back_to_live_fetch():
    with (
        patch.object(
            main.redis_client, "get", side_effect=redis.exceptions.ConnectionError("down")
        ),
        patch.object(
            main.redis_client, "set", side_effect=redis.exceptions.ConnectionError("down")
        ),
        patch(
            "main.requests.get", return_value=_fake_requests_response()
        ) as mock_requests_get,
    ):
        response = client.get("/weather/tokyo")

    assert response.status_code == 200
    body = response.json()
    assert body["cache"] == "unavailable"
    assert body["current_weather"]["temperature"] == 18.5
    mock_requests_get.assert_called_once()
