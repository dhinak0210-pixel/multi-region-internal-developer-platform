"""FastAPI MLOps service with OpenTelemetry tracing and Prometheus metrics."""

import os
import time

from fastapi import FastAPI, HTTPException, Request, Response
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field

from app.health import router as health_router
from app.model import InferenceModel

SERVICE_NAME = os.getenv("SERVICE_NAME", "${{ values.service_name }}")
TEAM_NAME = os.getenv("TEAM_NAME", "${{ values.team_name }}")
ENVIRONMENT = os.getenv("ENVIRONMENT", "${{ values.environment }}")
AWS_REGION = os.getenv("AWS_REGION", "${{ values.aws_region }}")
APPLICATION_TYPE = os.getenv("APPLICATION_TYPE", "${{ values.application_type }}")
DEPLOYMENT_STRATEGY = os.getenv("DEPLOYMENT_STRATEGY", "${{ values.deployment_strategy }}")
APP_VERSION = "1.0.0"


def _configure_tracing() -> TracerProvider:
    """Configure OpenTelemetry TracerProvider with service and AWS region metadata."""
    resource = Resource.create(
        {
            "service.name": SERVICE_NAME,
            "service.version": APP_VERSION,
            "service.namespace": TEAM_NAME,
            "deployment.environment": ENVIRONMENT,
            "cloud.provider": "aws",
            "cloud.region": AWS_REGION,
            "atlasidp.application_type": APPLICATION_TYPE,
            "atlasidp.deployment_strategy": DEPLOYMENT_STRATEGY,
        }
    )
    provider = TracerProvider(resource=resource)
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if otlp_endpoint:
        traces_endpoint = f"{otlp_endpoint.rstrip('/')}/v1/traces"
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=traces_endpoint))
        )
    trace.set_tracer_provider(provider)
    return provider


tracer_provider = _configure_tracing()
tracer = trace.get_tracer(__name__)

app = FastAPI(
    title=f"AtlasIDP MLOps Service - {SERVICE_NAME}",
    version=APP_VERSION,
    description=(
        f"Managed {APPLICATION_TYPE} service for team {TEAM_NAME} "
        f"running in {ENVIRONMENT} ({AWS_REGION})."
    ),
)
app.include_router(health_router)
FastAPIInstrumentor.instrument_app(
    app,
    tracer_provider=tracer_provider,
    excluded_urls="health,ready,healthz/live,healthz/ready,metrics",
)

model = InferenceModel(version=APP_VERSION, application_type=APPLICATION_TYPE)

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status", "service", "region"],
)
REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint", "service", "region"],
)
INFERENCE_COUNT = Counter(
    "mlops_predictions_total",
    "Total model predictions served",
    ["service", "region", "application_type", "model_version"],
)
INFERENCE_LATENCY = Histogram(
    "mlops_inference_duration_seconds",
    "Model inference execution duration in seconds",
    ["service", "region", "application_type"],
)
SERVICE_INFO = Gauge(
    "atlasidp_service_info",
    "Static metadata labels for the AtlasIDP service",
    ["service", "team", "environment", "region", "application_type", "version"],
)
SERVICE_INFO.labels(
    SERVICE_NAME,
    TEAM_NAME,
    ENVIRONMENT,
    AWS_REGION,
    APPLICATION_TYPE,
    APP_VERSION,
).set(1)


class PredictRequest(BaseModel):
    """Input payload for single-record inference."""

    features: list[float] = Field(..., min_length=1, description="Numeric feature vector")


class PredictResponse(BaseModel):
    """Output payload for single-record inference."""

    prediction: float
    confidence: float
    model_version: str
    service: str
    region: str


class BatchPredictRequest(BaseModel):
    """Input payload for batch scoring."""

    items: list[list[float]] = Field(..., min_length=1, description="List of feature vectors")


class BatchPredictResponse(BaseModel):
    """Output payload for batch scoring."""

    predictions: list[PredictResponse]
    count: int


@app.middleware("http")
async def record_metrics(request: Request, call_next):
    """Record Prometheus request counts and latency histograms."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - start
    route = request.scope.get("route")
    endpoint = route.path if route is not None else request.url.path
    REQUEST_COUNT.labels(
        request.method,
        endpoint,
        str(response.status_code),
        SERVICE_NAME,
        AWS_REGION,
    ).inc()
    REQUEST_LATENCY.labels(
        request.method,
        endpoint,
        SERVICE_NAME,
        AWS_REGION,
    ).observe(elapsed)
    return response


@app.get("/")
def service_metadata() -> dict[str, str]:
    """Return service identity and regional metadata."""
    return {
        "service": SERVICE_NAME,
        "team": TEAM_NAME,
        "environment": ENVIRONMENT,
        "region": AWS_REGION,
        "application_type": APPLICATION_TYPE,
        "deployment_strategy": DEPLOYMENT_STRATEGY,
        "version": APP_VERSION,
    }


@app.post("/predict", response_model=PredictResponse)
def predict(payload: PredictRequest) -> PredictResponse:
    """Run model inference on the provided feature vector."""
    start = time.perf_counter()
    with tracer.start_as_current_span("api.predict") as span:
        span.set_attribute("service.name", SERVICE_NAME)
        span.set_attribute("aws.region", AWS_REGION)
        try:
            result = model.predict(payload.features)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        elapsed = time.perf_counter() - start
        INFERENCE_COUNT.labels(
            SERVICE_NAME, AWS_REGION, APPLICATION_TYPE, result.model_version
        ).inc()
        INFERENCE_LATENCY.labels(SERVICE_NAME, AWS_REGION, APPLICATION_TYPE).observe(elapsed)

        return PredictResponse(
            prediction=result.prediction,
            confidence=result.confidence,
            model_version=result.model_version,
            service=SERVICE_NAME,
            region=AWS_REGION,
        )


@app.post("/predict/batch", response_model=BatchPredictResponse)
def predict_batch(payload: BatchPredictRequest) -> BatchPredictResponse:
    """Run batch model scoring on multiple feature vectors."""
    start = time.perf_counter()
    with tracer.start_as_current_span("api.predict_batch") as span:
        span.set_attribute("service.name", SERVICE_NAME)
        span.set_attribute("aws.region", AWS_REGION)
        span.set_attribute("mlops.batch_size", len(payload.items))
        try:
            results = model.predict_batch(payload.items)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        elapsed = time.perf_counter() - start
        INFERENCE_COUNT.labels(
            SERVICE_NAME, AWS_REGION, APPLICATION_TYPE, model.version
        ).inc(len(results))
        INFERENCE_LATENCY.labels(SERVICE_NAME, AWS_REGION, APPLICATION_TYPE).observe(elapsed)

        responses = [
            PredictResponse(
                prediction=item.prediction,
                confidence=item.confidence,
                model_version=item.model_version,
                service=SERVICE_NAME,
                region=AWS_REGION,
            )
            for item in results
        ]
        return BatchPredictResponse(predictions=responses, count=len(responses))


@app.get("/metrics")
def metrics() -> Response:
    """Expose Prometheus metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
