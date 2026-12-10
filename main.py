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

from fastapi import FastAPI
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
from app.main import PredictResponse, metrics, predict, record_metrics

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
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
app.middleware("http")(record_metrics)

app.include_router(portal_module.app.router)
app.include_router(health_router)
app.add_api_route("/predict", predict, methods=["POST"], response_model=PredictResponse)
app.add_api_route("/metrics", metrics, methods=["GET"])


@app.get("/api/platform")
def platform_info() -> dict[str, object]:
    """Return runtime metadata and live endpoints for AtlasIDP."""
    return {
        "platform": "AtlasIDP",
        "tagline": "Build once. Deploy anywhere. Recover automatically.",
        "version": "1.0.0",
        "cloud_runtime": portal_module._is_cloud_runtime(),
        "region": os.getenv("VERCEL_REGION") or os.getenv("AWS_REGION") or "local",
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
            "/api/platform",
            "/docs",
        ],
    }
