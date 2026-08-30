from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="WeatherWise",
    description="Local weather conditions and short-range forecast.",
    version="0.1.0",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

WEATHER_BY_CITY: dict[str, dict[str, Any]] = {
    "seattle": {
        "city": "Seattle",
        "region": "Washington, USA",
        "condition": "Cloudy",
        "temperature_f": 58,
        "humidity_percent": 76,
        "wind_mph": 8,
        "feels_like_f": 56,
        "visibility_miles": 9,
        "pressure_mb": 1014,
        "uv_index": 2,
        "sunrise": "6:18 AM",
        "sunset": "7:54 PM",
    },
    "austin": {
        "city": "Austin",
        "region": "Texas, USA",
        "condition": "Sunny",
        "temperature_f": 91,
        "humidity_percent": 42,
        "wind_mph": 11,
        "feels_like_f": 94,
        "visibility_miles": 10,
        "pressure_mb": 1009,
        "uv_index": 8,
        "sunrise": "6:59 AM",
        "sunset": "8:05 PM",
    },
    "new-york": {
        "city": "New York",
        "region": "New York, USA",
        "condition": "Partly cloudy",
        "temperature_f": 73,
        "humidity_percent": 61,
        "wind_mph": 6,
        "feels_like_f": 75,
        "visibility_miles": 8,
        "pressure_mb": 1011,
        "uv_index": 5,
        "sunrise": "6:14 AM",
        "sunset": "7:42 PM",
    },
}

FORECAST_BY_CITY: dict[str, list[dict[str, Any]]] = {
    "seattle": [
        {"day": "Sun", "condition": "Rain", "high_f": 61, "low_f": 52},
        {"day": "Mon", "condition": "Clouds", "high_f": 63, "low_f": 51},
        {"day": "Tue", "condition": "Sunbreaks", "high_f": 66, "low_f": 53},
        {"day": "Wed", "condition": "Showers", "high_f": 60, "low_f": 50},
        {"day": "Thu", "condition": "Clouds", "high_f": 64, "low_f": 52},
    ],
    "austin": [
        {"day": "Sun", "condition": "Sunny", "high_f": 96, "low_f": 75},
        {"day": "Mon", "condition": "Clear", "high_f": 94, "low_f": 73},
        {"day": "Tue", "condition": "Hot", "high_f": 98, "low_f": 76},
        {"day": "Wed", "condition": "Storms", "high_f": 89, "low_f": 71},
        {"day": "Thu", "condition": "Sunny", "high_f": 93, "low_f": 72},
    ],
    "new-york": [
        {"day": "Sun", "condition": "Clouds", "high_f": 77, "low_f": 66},
        {"day": "Mon", "condition": "Rain", "high_f": 72, "low_f": 63},
        {"day": "Tue", "condition": "Clear", "high_f": 78, "low_f": 65},
        {"day": "Wed", "condition": "Partly cloudy", "high_f": 76, "low_f": 64},
        {"day": "Thu", "condition": "Sunny", "high_f": 80, "low_f": 67},
    ],
}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/weather")
def get_weather(city: str = Query("seattle", min_length=2)) -> dict[str, Any]:
    key = city.strip().lower().replace(" ", "-")
    weather = WEATHER_BY_CITY.get(key)
    if weather is None:
        weather = {
            "city": city.strip().title(),
            "region": "Current location",
            "condition": "Unknown",
            "temperature_f": None,
            "humidity_percent": None,
            "wind_mph": None,
            "feels_like_f": None,
            "visibility_miles": None,
            "pressure_mb": None,
            "uv_index": None,
            "sunrise": "n/a",
            "sunset": "n/a",
        }
    return {
        "source": "local-fixture",
        "weather": weather,
        "forecast": FORECAST_BY_CITY.get(key, []),
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, str]:
    return {"status": "ready"}


@app.get("/api/status")
def api_status() -> dict[str, str]:
    return {"service": "weather", "status": "ready"}
