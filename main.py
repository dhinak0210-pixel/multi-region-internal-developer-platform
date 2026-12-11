"""Unified FastAPI entrypoint for AtlasIDP live web deployment (Portal + MLOps API).

Combines the Backstage-compatible Self-Service Developer Portal UI and template
scaffolder (`platform/backstage/portal/server.py`) with the MLOps inference service
(`/health`, `/ready`, `/predict`, `/metrics` from `applications/mlops-service`).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

REPO_ROOT = Path(__file__).resolve().parent
MLOPS_ROOT = REPO_ROOT / "applications" / "mlops-service"
PORTAL_SERVER_PATH = REPO_ROOT / "platform" / "backstage" / "portal" / "server.py"

if str(MLOPS_ROOT) not in sys.path:
    sys.path.insert(0, str(MLOPS_ROOT))


def _load_portal_module():
    """Load portal server module by path to avoid stdlib `platform` name shadowing."""
    spec = importlib.util.spec_from_file_location("atlasidp_portal_server", PORTAL_SERVER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load portal module at {PORTAL_SERVER_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


portal_module = _load_portal_module()

from app.health import router as health_router
from app.main import PredictRequest, PredictResponse, metrics, predict, record_metrics

DEFAULT_CORS_ORIGINS = (
    "https://dhinak0210-pixel.github.io,"
    "https://atlasidp-dhinak0210-pixels-projects.vercel.app,"
    "https://wquifgncqob3xodilpqtctenve0jqvkf.lambda-url.ap-southeast-2.on.aws,"
    "http://127.0.0.1:7007,"
    "http://localhost:7007,"
    "http://127.0.0.1:3000,"
    "http://localhost:3000,"
    "http://127.0.0.1:8000,"
    "http://localhost:8000"
)

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ATLASIDP_CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
    if origin.strip()
]

app = FastAPI(
    title="AtlasIDP — Self-Service Developer Portal & MLOps API",
    version="1.0.0",
    description=(
        "Live FastAPI control plane & MLOps reference inference service for AtlasIDP "
        "(Multi-Region Self-Service Internal Developer Platform on AWS)."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)
app.middleware("http")(record_metrics)


def _guarded_predict(
    payload: PredictRequest,
    request: Request,
) -> PredictResponse:
    """Apply token auth (when configured) and rate limiting before running model inference."""
    portal_module.require_predict_access(request)
    portal_module._enforce_rate_limit(request)
    return predict(payload)


app.include_router(portal_module.app.router)
app.include_router(health_router)
app.add_api_route("/predict", _guarded_predict, methods=["POST"], response_model=PredictResponse)
app.add_api_route("/metrics", metrics, methods=["GET"])


@app.get("/api/platform")
def platform_info() -> dict[str, object]:
    """Return runtime metadata and live endpoints for AtlasIDP."""
    return {
        "platform": "AtlasIDP",
        "tagline": "Build once. Deploy anywhere. Recover automatically.",
        "version": "1.0.0",
        "cloud_runtime": portal_module._is_cloud_runtime(),
        "environment": portal_module._portal_environment(),
        "region": os.getenv("VERCEL_REGION") or os.getenv("AWS_REGION") or "local",
        "auth_mode": portal_module._auth_mode(),
        "rate_limit_per_min": portal_module._rate_limit_per_min(),
        "cors_origins": ALLOWED_ORIGINS,
        "repository": portal_module.GITHUB_REPO_URL,
        "architecture_site": portal_module.GITHUB_PAGES_URL,
        "endpoints": [
            "/",
            "/healthcheck",
            "/health",
            "/ready",
            "/predict",
            "/metrics",
            "/api/catalog",
            "/api/scaffold",
            "/api/scaffold/download/{service_name}.zip",
            "/api/platform",
            "/docs",
        ],
    }
