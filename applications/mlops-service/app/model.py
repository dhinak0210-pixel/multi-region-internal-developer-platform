"""Lightweight MLOps inference model."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PredictionResult:
    """Structured inference output."""

    prediction: float
    confidence: float
    model_version: str


class InferenceModel:
    """Simple linear scoring model for demonstration and SLO testing."""

    def __init__(self, version: str = "1.0.0") -> None:
        self.version = version
        self._weights = (0.45, 0.35, 0.20)
        self._bias = 0.10

    def predict(self, features: list[float]) -> PredictionResult:
        """Compute a bounded score from input features."""
        if not features:
            raise ValueError("features must not be empty")

        padded = (features + [0.0, 0.0, 0.0])[:3]
        raw_score = sum(w * x for w, x in zip(self._weights, padded)) + self._bias
        score = round(max(0.0, min(1.0, raw_score)), 4)
        confidence = round(0.75 + 0.20 * (1.0 - abs(score - 0.5)), 4)
        return PredictionResult(
            prediction=score,
            confidence=confidence,
            model_version=self.version,
        )
