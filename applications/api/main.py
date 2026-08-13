"""
Simple weather service demonstrating Kubernetes concepts.
Fetches weather for hardcoded locations and returns JSON.
"""

import json
import logging
import os

import redis
import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from redis.backoff import NoBackoff
from redis.retry import Retry

logger = logging.getLogger(__name__)

app = FastAPI(title="Weather Service", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Hardcoded locations and their coordinates
LOCATIONS = {
    "london": {"lat": 51.5074, "lon": -0.1278, "name": "London, UK"},
    "paris": {"lat": 48.8566, "lon": 2.3522, "name": "Paris, France"},
    "tokyo": {"lat": 35.6762, "lon": 139.6503, "name": "Tokyo, Japan"},
    "sydney": {"lat": -33.8688, "lon": 151.2093, "name": "Sydney, Australia"},
}

@app.get("/health")
def health():
    """Health check endpoint for Kubernetes liveness probe."""
    return {"status": "healthy"}

@app.get("/ready")
def ready():
    """Readiness check endpoint for Kubernetes readiness probe."""
    return {"status": "ready"}

@app.get("/locations")
def list_locations():
    """Return available locations."""
    return {"locations": list(LOCATIONS.keys()), "count": len(LOCATIONS)}

WEATHER_API_TIMEOUT_SECONDS = int(os.getenv("WEATHER_API_TIMEOUT_SECONDS", "5"))

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "300"))

# Created once at import time so connections are reused across requests.
# A missing/unreachable Redis is a valid runtime state (falls back to
# fetching live weather each time), not a startup failure - the short
# socket timeouts below are what make that fallback fail fast per-call.
# retry=Retry(NoBackoff(), 0) disables redis-py's default connection retry
# (which otherwise backs off up to ~1s per attempt across several attempts,
# turning a "fail fast" per-call timeout into several seconds of delay).
redis_client = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    socket_connect_timeout=1,
    socket_timeout=1,
    retry=Retry(NoBackoff(), 0),
)

@app.get("/weather/{location}")
def get_weather(location: str):
    """
    Fetch weather for a location.
    Uses Open-Meteo API (free, no auth required), cached in Redis.
    """
    location_lower = location.lower()

    if location_lower not in LOCATIONS:
        raise HTTPException(
            status_code=404,
            detail={
                "error": f"Location '{location}' not found",
                "available": list(LOCATIONS.keys()),
            },
        )

    loc_data = LOCATIONS[location_lower]
    cache_key = f"weather:{location_lower}"

    cache_status = "miss"
    try:
        cached = redis_client.get(cache_key)
        if cached is not None:
            payload = json.loads(cached)
            payload["cache"] = "hit"
            return payload
    except redis.exceptions.RedisError as e:
        logger.warning("Redis GET failed for key %s: %s", cache_key, e)
        cache_status = "unavailable"

    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={loc_data['lat']}&longitude={loc_data['lon']}"
            f"&current=temperature_2m,weather_code,wind_speed_10m"
        )

        response = requests.get(url, timeout=WEATHER_API_TIMEOUT_SECONDS)
        response.raise_for_status()
        weather_data = response.json()

        current = weather_data.get("current", {})

        payload = {
            "location": loc_data["name"],
            "coordinates": {
                "latitude": loc_data["lat"],
                "longitude": loc_data["lon"],
            },
            "current_weather": {
                "temperature": current.get("temperature_2m"),
                "wind_speed": current.get("wind_speed_10m"),
                "weather_code": current.get("weather_code"),
            },
            "unit": "celsius",
            "source": "Open-Meteo API",
        }

        try:
            redis_client.set(cache_key, json.dumps(payload), ex=CACHE_TTL_SECONDS)
        except redis.exceptions.RedisError as e:
            logger.warning("Redis SET failed for key %s: %s", cache_key, e)
            cache_status = "unavailable"

        payload["cache"] = cache_status
        return payload

    except requests.exceptions.RequestException as e:
        raise HTTPException(
            status_code=500,
            detail={"error": "Failed to fetch weather data", "details": str(e)},
        )

@app.get("/")
def index():
    """Root endpoint."""
    return {
        "name": "Weather Service",
        "version": "1.1.0",
        "environment": os.getenv("APP_ENV", "unset"),
        "weather_api_timeout_seconds": WEATHER_API_TIMEOUT_SECONDS,
        "endpoints": {
            "/health": "Health check",
            "/ready": "Readiness check",
            "/locations": "List available locations",
            "/weather/{location}": "Get current weather for a location",
        },
    }

if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "3001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
