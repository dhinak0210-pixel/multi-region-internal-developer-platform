"""Health and readiness probe endpoints for the MLOps service."""

import os

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict[str, str]:
    """Liveness probe endpoint."""
    return {
        "status": "healthy",
        "service": os.getenv("SERVICE_NAME", "mlops-service"),
        "region": os.getenv("AWS_REGION", "local"),
    }


@router.get("/ready")
def readiness_check() -> dict[str, str]:
    """Readiness probe endpoint."""
    return {"status": "ready"}
