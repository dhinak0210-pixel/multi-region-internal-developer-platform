"""Unit and real local HTTP integration tests for AtlasIDP live developer catalog."""

from __future__ import annotations

import json
import sys
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as unified_main

client = TestClient(unified_main.app)


class _IntegrationMockServer:
    """Real local HTTP server implementing Argo CD, Kubernetes, Argo Rollouts, and Prometheus endpoints."""

    def __init__(self) -> None:
        self.mode = "live"  # live | stale | error | slow
        self.seen_tokens: list[str] = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                auth = self.headers.get("Authorization", "")
                if auth:
                    parent.seen_tokens.append(auth)

                if parent.mode == "slow":
                    time.sleep(0.8)

                if parent.mode == "error":
                    self.send_response(500)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"message":"upstream integration failure"}')
                    return

                now_iso = datetime.now(UTC).isoformat()
                stale_iso = "2020-01-01T00:00:00+00:00"
                now_ts = time.time()
                stale_ts = now_ts - 3600.0

                if self.path.startswith("/api/v1/applications"):
                    rec_at = stale_iso if parent.mode == "stale" else now_iso
                    payload = {
                        "items": [
                            {
                                "metadata": {"name": "atlasidp-mlops-kind"},
                                "spec": {"destination": {"namespace": "mlops-production"}},
                                "status": {
                                    "sync": {"status": "Synced", "revision": "0639df3abcdef"},
                                    "health": {"status": "Healthy"},
                                    "reconciledAt": rec_at,
                                },
                            }
                        ]
                    }
                elif "/deployments" in self.path:
                    payload = {
                        "items": [
                            {
                                "metadata": {"name": "mlops-service-mlops", "namespace": "mlops-production"},
                                "spec": {"replicas": 2},
                                "status": {"readyReplicas": 2, "availableReplicas": 2},
                            }
                        ]
                    }
                elif "/pods" in self.path:
                    payload = {
                        "items": [
                            {
                                "metadata": {"name": "mlops-inference-api-abcde", "labels": {"app": "mlops-service"}},
                                "status": {
                                    "phase": "Running",
                                    "containerStatuses": [{"ready": True, "restartCount": 0}],
                                },
                            }
                        ]
                    }
                elif "/rollouts" in self.path:
                    payload = {
                        "items": [
                            {
                                "metadata": {"name": "mlops-inference-api", "namespace": "mlops-production"},
                                "spec": {"replicas": 2},
                                "status": {
                                    "phase": "Healthy",
                                    "readyReplicas": 2,
                                    "updatedReplicas": 2,
                                    "currentStepIndex": 4,
                                    "stableRS": "6c89d9b7f8",
                                    "currentPodHash": "6c89d9b7f8",
                                    "canary": {"weights": {"canary": {"weight": 0}}},
                                },
                            }
                        ]
                    }
                elif self.path.startswith("/api/v1/query"):
                    ts = stale_ts if parent.mode == "stale" else now_ts
                    if "histogram_quantile" in self.path:
                        val = "14.25"
                    elif "5.." in self.path:
                        val = "0.0"
                    else:
                        val = "4.2"
                    payload = {
                        "status": "success",
                        "data": {
                            "resultType": "vector",
                            "result": [{"metric": {}, "value": [ts, val]}],
                        },
                    }
                else:
                    self.send_response(404)
                    self.end_headers()
                    return

                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def _clear_catalog_env(monkeypatch) -> None:
    for var in (
        "ARGOCD_API_URL",
        "ARGOCD_TOKEN",
        "KUBERNETES_API_URL",
        "KUBE_API_URL",
        "K8S_BEARER_TOKEN",
        "ARGO_ROLLOUTS_API_URL",
        "PROMETHEUS_URL",
        "PROMETHEUS_TOKEN",
    ):
        monkeypatch.delenv(var, raising=False)


def test_catalog_unconfigured_keeps_static_metadata_without_fake_live_status(monkeypatch) -> None:
    _clear_catalog_env(monkeypatch)
    res = client.get("/api/catalog")
    assert res.status_code == 200
    body = res.json()
    assert body["catalog_state"] == "STATIC"

    mlops = client.get("/api/catalog/mlops-service").json()
    assert mlops["metadata_source"] == "STATIC"
    assert mlops["status_state"] == "UNAVAILABLE"
    assert mlops["ownership"] == "group:mlops"
    assert mlops["status"]["sync_status"] == "UNAVAILABLE"
    for source_name in ("argocd", "kubernetes", "argo_rollouts", "prometheus"):
        assert body["integrations"][source_name]["state"] == "UNAVAILABLE"
        assert body["integrations"][source_name]["configured"] is False


def test_live_catalog_integrates_real_backends_and_protects_tokens(monkeypatch) -> None:
    _clear_catalog_env(monkeypatch)
    srv = _IntegrationMockServer()
    secret_argo = "super-secret-argocd-bearer-value-991"
    secret_k8s = "super-secret-k8s-bearer-value-992"
    secret_prom = "super-secret-prom-bearer-value-993"
    try:
        monkeypatch.setenv("ARGOCD_API_URL", srv.base_url)
        monkeypatch.setenv("ARGOCD_TOKEN", secret_argo)
        monkeypatch.setenv("KUBERNETES_API_URL", srv.base_url)
        monkeypatch.setenv("K8S_BEARER_TOKEN", secret_k8s)
        monkeypatch.setenv("PROMETHEUS_URL", srv.base_url)
        monkeypatch.setenv("PROMETHEUS_TOKEN", secret_prom)
        monkeypatch.setenv("ATLASIDP_K8S_NAMESPACE", "mlops-production")
        monkeypatch.setenv("ATLASIDP_CATALOG_STALE_SECONDS", "300")
        monkeypatch.setenv("ATLASIDP_CATALOG_TIMEOUT_SECONDS", "1.5")

        res = client.get("/api/catalog")
        assert res.status_code == 200
        body = res.json()
        raw_text = res.text

        # Credentials must NEVER appear in API responses
        assert secret_argo not in raw_text
        assert secret_k8s not in raw_text
        assert secret_prom not in raw_text

        assert body["catalog_state"] == "LIVE"
        for src in ("argocd", "kubernetes", "argo_rollouts", "prometheus"):
            assert body["integrations"][src]["state"] == "LIVE"

        mlops = next(e for e in body["entities"] if e["metadata"]["name"] == "mlops-service")
        assert mlops["status_state"] == "LIVE"
        assert mlops["ownership"] == "group:mlops"
        assert mlops["environment"] == "production"
        assert mlops["status"]["sync_status"] == "Synced"
        assert mlops["status"]["rollout_phase"] == "Healthy"
        assert mlops["status"]["pods_ready"] == "1/1"
        assert mlops["status"]["slo_availability_pct"] == 100.0
        assert mlops["status"]["p95_latency_ms"] == 14.25

        # Non-workload Backstage entities remain explicitly STATIC
        domain_ent = next(e for e in body["entities"] if e["kind"] == "Domain")
        assert domain_ent["status_state"] == "STATIC"

        # Stale telemetry transitions state to STALE cleanly
        srv.mode = "stale"
        stale_res = client.get("/api/catalog")
        assert stale_res.status_code == 200
        stale_body = stale_res.json()
        assert stale_body["catalog_state"] == "STALE"
        assert stale_body["integrations"]["argocd"]["state"] == "STALE"
        assert stale_body["integrations"]["prometheus"]["state"] == "STALE"
        stale_mlops = next(e for e in stale_body["entities"] if e["metadata"]["name"] == "mlops-service")
        assert stale_mlops["status_state"] == "STALE"

        # Error backend marks UNAVAILABLE cleanly with non-sensitive error details and strict=true -> 503
        srv.mode = "error"
        err_res = client.get("/api/catalog?strict=true")
        assert err_res.status_code == 503
        err_body = err_res.json()
        assert err_body["catalog_state"] == "UNAVAILABLE"
        assert secret_argo not in err_res.text
        assert err_body["integrations"]["argocd"]["error"]["code"] == "HTTP_ERROR"
    finally:
        srv.close()


def test_live_catalog_handles_timeouts_cleanly(monkeypatch) -> None:
    _clear_catalog_env(monkeypatch)
    srv = _IntegrationMockServer()
    srv.mode = "slow"
    try:
        monkeypatch.setenv("PROMETHEUS_URL", srv.base_url)
        monkeypatch.setenv("PROMETHEUS_TOKEN", "secret-prom-timeout-token")
        monkeypatch.setenv("ATLASIDP_CATALOG_TIMEOUT_SECONDS", "0.2")

        res = client.get("/api/catalog")
        assert res.status_code == 200
        body = res.json()
        assert body["integrations"]["prometheus"]["state"] == "UNAVAILABLE"
        assert body["integrations"]["prometheus"]["error"]["code"] == "TIMEOUT"
        assert "secret-prom-timeout-token" not in res.text
    finally:
        srv.close()
