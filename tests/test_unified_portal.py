"""Tests for the unified AtlasIDP Portal + MLOps API entrypoint (`main.py`)."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as unified_main

client = TestClient(unified_main.app)


def test_portal_and_mlops_routes(monkeypatch) -> None:
    unified_main.portal_module._reset_rate_limiter()
    monkeypatch.delenv("ATLASIDP_ALLOW_DEMO_MODE", raising=False)
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"test-admin-tok":{"subject":"ci-admin","roles":["developer","platform-admin"]}}',
    )
    auth_hdrs = {"Authorization": "Bearer test-admin-tok"}

    home = client.get("/")
    assert home.status_code == 200
    assert '<meta name="viewport"' in home.text
    assert "@media (max-width: 768px)" in home.text

    assert client.get("/healthcheck").json()["status"] == "ok"
    monkeypatch.setenv("PORTAL_ENV", "vercel-uat")
    hc = client.get("/healthcheck").json()
    assert hc["portal"] == "vercel-uat"
    assert hc["environment"] == "vercel-uat"
    monkeypatch.delenv("PORTAL_ENV")

    assert client.get("/health").json()["status"] == "healthy"
    assert client.get("/ready").json()["status"] == "ready"
    assert client.get("/api/platform").json()["platform"] == "AtlasIDP"

    cors_allowed = client.options(
        "/predict",
        headers={"Origin": "https://dhinak0210-pixel.github.io", "Access-Control-Request-Method": "POST"},
    )
    assert cors_allowed.headers.get("access-control-allow-origin") == "https://dhinak0210-pixel.github.io"
    cors_blocked = client.options(
        "/predict",
        headers={"Origin": "https://evil-untrusted.example.com", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in cors_blocked.headers

    catalog = client.get("/api/catalog").json()
    assert catalog["count"] >= 1
    assert catalog["catalog_state"] in {"LIVE", "STALE", "UNAVAILABLE", "STATIC"}

    # Anonymous /predict must be rejected cleanly
    assert client.post("/predict", json={"features": [0.8, 0.5, 0.2]}).status_code == 401

    pred = client.post("/predict", json={"features": [0.8, 0.5, 0.2]}, headers=auth_hdrs)
    assert pred.status_code == 200
    assert 0.0 <= pred.json()["prediction"] <= 1.0

    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    assert "http_requests_total" in metrics_res.text


def test_cloud_scaffold_preview(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(tmp_path))
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"test-admin-tok":{"subject":"ci-admin","roles":["developer","platform-admin"]}}',
    )

    res = client.post(
        "/api/scaffold",
        headers={"Authorization": "Bearer test-admin-tok"},
        data={
            "service_name": "vercel-smoke-api",
            "team_name": "mlops",
            "environment": "staging",
            "aws_region": "ap-south-1",
            "application_type": "inference-api",
            "cpu_limit": "500m",
            "memory_limit": "512Mi",
            "deployment_strategy": "canary",
            "init_git": "true",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "created"
    assert body["output_mode"] == "cloud-ephemeral"
    assert body["git_commit"] == "cloud-ephemeral-preview"
    assert body["files_created"] == 25
    assert body["terraform_enabled"] is True
    assert (tmp_path / "vercel-smoke-api" / "catalog-info.yaml").exists()
    assert (tmp_path / "vercel-smoke-api" / "terraform" / "main.tf").exists()


def test_scaffold_skips_compiled_pyc_files(monkeypatch, tmp_path: Path) -> None:
    skeleton_copy = tmp_path / "skeleton"
    out_dir = tmp_path / "out"
    shutil.copytree(unified_main.portal_module.SKELETON_DIR, skeleton_copy)
    pyc_dir = skeleton_copy / "app" / "__pycache__"
    pyc_dir.mkdir(parents=True, exist_ok=True)
    # Write invalid UTF-8 bytes mimicking Vercel bytecode compilation (`0xcb` header)
    (pyc_dir / "main.cpython-312.pyc").write_bytes(b"\xcb\x0d\x0d\x0a\x00\x00\x00\x00")

    monkeypatch.setattr(unified_main.portal_module, "SKELETON_DIR", skeleton_copy)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ATLASIDP_OUTPUT_BASE", str(out_dir))
    monkeypatch.setenv(
        "ATLASIDP_RBAC_TOKENS_JSON",
        '{"test-admin-tok":{"subject":"ci-admin","roles":["developer","platform-admin"]}}',
    )

    res = client.post(
        "/api/scaffold",
        headers={"Authorization": "Bearer test-admin-tok"},
        data={
            "service_name": "bytecode-safe-api",
            "team_name": "mlops",
            "environment": "production",
            "aws_region": "ap-south-1",
            "application_type": "inference-api",
            "cpu_limit": "500m",
            "memory_limit": "512Mi",
            "deployment_strategy": "canary",
        },
    )
    assert res.status_code == 200
    assert res.json()["files_created"] == 25
