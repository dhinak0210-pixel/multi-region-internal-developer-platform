"""FastAPI MLOps inference service with Prometheus metrics."""

import time

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from app.health import router as health_router
from app.model import InferenceModel

app = FastAPI(
    title="AtlasIDP MLOps Service",
    version="1.0.0",
    description="Reference MLOps inference service for AtlasIDP.",
)
app.include_router(health_router)

model = InferenceModel(version="1.0.0")

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"],
)


class PredictRequest(BaseModel):
    """Input payload for /predict."""

    features: list[float] = Field(..., min_length=1, description="Numeric feature vector")


class PredictResponse(BaseModel):
    """Output payload for /predict."""

    prediction: float
    confidence: float
    model_version: str


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    """Record request count and latency for Prometheus."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    endpoint = request.url.path
    REQUEST_COUNT.labels(request.method, endpoint, str(response.status_code)).inc()
    REQUEST_LATENCY.labels(request.method, endpoint).observe(elapsed)
    return response


@app.post("/predict", response_model=PredictResponse)
def predict(payload: PredictRequest) -> PredictResponse:
    """Run model inference on the provided feature vector."""
    try:
        result = model.predict(payload.features)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PredictResponse(
        prediction=result.prediction,
        confidence=result.confidence,
        model_version=result.model_version,
    )


@app.get("/metrics")
def metrics() -> Response:
    """Expose Prometheus metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
