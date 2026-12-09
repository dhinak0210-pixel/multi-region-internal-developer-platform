"""Unit tests for ${{ values.service_name }} MLOps FastAPI service."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

client = TestClient(app)


def test_metadata() -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "${{ values.service_name }}"
    assert body["team"] == "${{ values.team_name }}"
    assert body["environment"] == "${{ values.environment }}"
    assert body["region"] == "${{ values.aws_region }}"
    assert body["application_type"] == "${{ values.application_type }}"


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "healthy"
    assert body["service"] == "${{ values.service_name }}"
    assert body["region"] == "${{ values.aws_region }}"


def test_ready() -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["service"] == "${{ values.service_name }}"


def test_predict() -> None:
    response = client.post("/predict", json={"features": [0.8, 0.5, 0.2]})
    assert response.status_code == 200
    body = response.json()
    assert 0.0 <= body["prediction"] <= 1.0
    assert 0.0 <= body["confidence"] <= 1.0
    assert body["model_version"] == "1.0.0"
    assert body["service"] == "${{ values.service_name }}"
    assert body["region"] == "${{ values.aws_region }}"


def test_predict_batch() -> None:
    response = client.post(
        "/predict/batch",
        json={"items": [[0.8, 0.5, 0.2], [0.1, 0.2, 0.3]]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert len(body["predictions"]) == 2
    for item in body["predictions"]:
        assert 0.0 <= item["prediction"] <= 1.0
        assert 0.0 <= item["confidence"] <= 1.0


def test_predict_rejects_empty_features() -> None:
    response = client.post("/predict", json={"features": []})
    assert response.status_code == 422


def test_metrics() -> None:
    client.get("/health")
    client.post("/predict", json={"features": [0.5, 0.5, 0.5]})
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "http_requests_total" in response.text
    assert "http_request_duration_seconds" in response.text
    assert "mlops_predictions_total" in response.text
    assert "atlasidp_service_info" in response.text
