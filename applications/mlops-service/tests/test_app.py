"""Unit tests for the MLOps FastAPI service."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_ready() -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_predict() -> None:
    response = client.post("/predict", json={"features": [0.8, 0.5, 0.2]})
    assert response.status_code == 200
    body = response.json()
    assert 0.0 <= body["prediction"] <= 1.0
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["model_version"] == "1.0.0"


def test_metrics() -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "http_requests_total" in response.text
