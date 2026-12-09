"""Instrumented MLOps scoring model for ${{ values.service_name }}."""

import math
from dataclasses import dataclass

from opentelemetry import trace

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class PredictionResult:
    """Structured inference output."""

    prediction: float
    confidence: float
    model_version: str


class InferenceModel:
    """Bounded linear scoring model supporting single and batch inference."""

    def __init__(
        self,
        version: str = "1.0.0",
        application_type: str = "${{ values.application_type }}",
    ) -> None:
        self.version = version
        self.application_type = application_type
        self._weights = (0.45, 0.35, 0.20)
        self._bias = 0.10

    def predict(self, features: list[float]) -> PredictionResult:
        """Compute a bounded prediction score and confidence from numeric features."""
        with tracer.start_as_current_span("mlops.model.predict") as span:
            span.set_attribute("mlops.model_version", self.version)
            span.set_attribute("mlops.application_type", self.application_type)
            span.set_attribute("mlops.feature_count", len(features))

            if not features:
                raise ValueError("features must not be empty")
            if any(not math.isfinite(x) for x in features):
                raise ValueError("features must contain only finite numbers")

            padded = (features + [0.0, 0.0, 0.0])[:3]
            raw_score = sum(w * x for w, x in zip(self._weights, padded)) + self._bias
            score = round(max(0.0, min(1.0, raw_score)), 4)
            confidence = round(0.75 + 0.20 * (1.0 - abs(score - 0.5)), 4)

            span.set_attribute("mlops.prediction", score)
            span.set_attribute("mlops.confidence", confidence)

            return PredictionResult(
                prediction=score,
                confidence=confidence,
                model_version=self.version,
            )

    def predict_batch(self, items: list[list[float]]) -> list[PredictionResult]:
        """Compute predictions for a batch of feature vectors."""
        with tracer.start_as_current_span("mlops.model.predict_batch") as span:
            span.set_attribute("mlops.batch_size", len(items))
            if not items:
                raise ValueError("items must not be empty")
            return [self.predict(features) for features in items]
