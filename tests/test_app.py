from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_weather_defaults_to_seattle() -> None:
    response = client.get("/api/weather")

    assert response.status_code == 200
    assert response.json()["weather"]["city"] == "Seattle"


def test_unknown_city_uses_placeholder_data() -> None:
    response = client.get("/api/weather?city=chicago")

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "local-fixture"
    assert body["weather"]["city"] == "Chicago"
    assert body["weather"]["temperature_f"] is None


def test_api_status_returns_service_readiness() -> None:
    response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json() == {"service": "weather", "status": "ready"}
