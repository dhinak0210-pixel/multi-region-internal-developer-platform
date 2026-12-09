"""Health and readiness probe endpoints for ${{ values.service_name }}."""

import os

from fastapi import APIRouter, HTTPException

router = APIRouter(tags=["health"])

_model_ready = True


def set_model_ready(ready: bool) -> None:
    """Update model readiness state for graceful startup and shutdown."""
    global _model_ready
    _model_ready = ready


@router.get("/health")
@router.get("/healthz/live", include_in_schema=False)
def health_check() -> dict[str, str]:
    """Liveness probe endpoint."""
    return {
        "status": "healthy",
        "service": os.getenv("SERVICE_NAME", "${{ values.service_name }}"),
        "team": os.getenv("TEAM_NAME", "${{ values.team_name }}"),
        "environment": os.getenv("ENVIRONMENT", "${{ values.environment }}"),
        "region": os.getenv("AWS_REGION", "${{ values.aws_region }}"),
        "application_type": os.getenv("APPLICATION_TYPE", "${{ values.application_type }}"),
    }


@router.get("/ready")
@router.get("/healthz/ready", include_in_schema=False)
def readiness_check() -> dict[str, str]:
    """Readiness probe endpoint."""
    if not _model_ready:
        raise HTTPException(status_code=503, detail="Model not ready")
    return {
        "status": "ready",
        "service": os.getenv("SERVICE_NAME", "${{ values.service_name }}"),
        "region": os.getenv("AWS_REGION", "${{ values.aws_region }}"),
    }
