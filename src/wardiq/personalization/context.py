"""Evidence-based context scoring for WARDIQ M4."""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_CONFIG = (
    Path(__file__).resolve().parents[3]
    / "configs" / "m4" / "context_scoring_v1.json"
)

CONTEXT_FIELDS = {
    "season": {"spring", "summer", "autumn", "winter"},
    "occasion": {"casual", "work", "formal_event", "party", "sport", "travel"},
    "weather_condition": {"sunny", "cloudy", "rainy", "snowy", "windy"},
    "formality": {"casual", "smart_casual", "business_formal", "black_tie"},
}

EVIDENCE_FIELDS = set(CONTEXT_FIELDS) | {"temperature_c"}


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def load_context_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else DEFAULT_CONFIG
    config = json.loads(config_path.read_text(encoding="utf-8"))

    if config.get("schema_version") != "wardiq.m4.context-config.v1":
        raise ValueError("Unsupported context config schema")

    weights = config.get("dimension_weights")
    if not isinstance(weights, dict) or not weights:
        raise ValueError("dimension_weights must be a nonempty object")

    if set(weights) != set(CONTEXT_FIELDS) | {"temperature_c"}:
        raise ValueError("Unexpected context dimensions in weights")

    total = 0.0
    for name, value in weights.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"Invalid weight for {name}")
        total += value

    if total <= 0 or not math.isfinite(total):
        raise ValueError("Weight total must be positive and finite")

    return config


class ContextScorer:
    """Score an outfit only from explicitly supplied context and item evidence."""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or load_context_config()
        self.weights = self.config["dimension_weights"]

    @staticmethod
    def _validate_context(context: dict[str, Any]) -> None:
        if not isinstance(context, dict):
            raise ValueError("context must be an object")

        allowed = {
            "schema_version", "context_id", "source", "observed_at",
            "season", "occasion", "weather_condition", "temperature_c",
            "formality",
        }
        if set(context) - allowed:
            raise ValueError("Unsupported context fields")

        if context.get("schema_version") != "wardiq.context-input.v1":
            raise ValueError("Unsupported context schema")

        _text(context.get("context_id"), "context_id")
        _text(context.get("source"), "source")

        timestamp = _text(context.get("observed_at"), "observed_at")
        try:
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("observed_at must be ISO-8601") from exc

        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("observed_at must include a timezone")

        for field, values in CONTEXT_FIELDS.items():
            value = context.get(field)
            if value is not None and value not in values:
                raise ValueError(f"Unsupported {field}: {value}")

        temperature = context.get("temperature_c")
        if temperature is not None and (
            isinstance(temperature, bool)
            or not isinstance(temperature, (int, float))
            or not math.isfinite(temperature)
        ):
            raise ValueError("temperature_c must be a finite number")

    @staticmethod
    def _validate_evidence(evidence: dict[str, Any]) -> None:
        if not isinstance(evidence, dict):
            raise ValueError("item evidence must be an object")

        if set(evidence) - EVIDENCE_FIELDS:
            raise ValueError("Unsupported item evidence fields")

        for field, record in evidence.items():
            if not isinstance(record, dict):
                raise ValueError(f"{field} evidence must be an object")

            _text(record.get("source"), f"{field}.source")

            if field == "temperature_c":
                minimum = record.get("min")
                maximum = record.get("max")
                for value in (minimum, maximum):
                    if value is not None and (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not math.isfinite(value)
                    ):
                        raise ValueError("Temperature range must be finite")
                if minimum is None or maximum is None or minimum > maximum:
                    raise ValueError("Invalid temperature range")
            else:
                values = record.get("values")
                if not isinstance(values, list) or not values:
                    raise ValueError(f"{field}.values must be a nonempty list")
                if any(not isinstance(value, str) or not value for value in values):
                    raise ValueError(f"Invalid {field} evidence value")

    def score(
        self,
        outfit_id: str,
        item_ids: list[str],
        context: dict[str, Any],
        item_evidence: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        _text(outfit_id, "outfit_id")
        self._validate_context(context)

        if not isinstance(item_ids, list) or not item_ids:
            raise ValueError("item_ids must be a nonempty list")
        if any(not isinstance(i, str) or not i.strip() for i in item_ids):
            raise ValueError("Every item ID must be a nonempty string")
        if len(set(item_ids)) != len(item_ids):
            raise ValueError("Duplicate item IDs")

        if not isinstance(item_evidence, dict):
            raise ValueError("item_evidence must be an object")

        for item_id, evidence in item_evidence.items():
            if item_id in item_ids:
                self._validate_evidence(evidence)

        field_map = {
            "season": "season",
            "occasion": "occasion",
            "weather_condition": "weather_condition",
            "temperature_c": "temperature_c",
            "formality": "formality",
        }

        dimensions = {}
        weighted_total = 0.0
        available_weight = 0.0
        contains_synthetic = context["source"] == "synthetic"

        for dimension, evidence_field in field_map.items():
            requested = context.get(dimension)
            if requested is None:
                continue

            values = []
            for item_id in item_ids:
                evidence = item_evidence.get(item_id, {}).get(evidence_field)
                if evidence is None:
                    continue

                record = evidence
                if record.get("source") == "synthetic":
                    contains_synthetic = True

                if dimension == "temperature_c":
                    match = record["min"] <= requested <= record["max"]
                else:
                    match = requested in record["values"]

                values.append(1.0 if match else 0.0)

            if not values:
                dimensions[dimension] = {
                    "score": None,
                    "evidence_count": 0,
                    "coverage": 0.0,
                    "status": "unavailable",
                }
                continue

            dimension_score = sum(values) / len(values)
            dimensions[dimension] = {
                "score": dimension_score,
                "evidence_count": len(values),
                "coverage": len(values) / len(item_ids),
                "status": "available",
            }

            weight = float(self.weights[dimension])
            if weight > 0:
                weighted_total += dimension_score * weight
                available_weight += weight

        context_score = (
            weighted_total / available_weight if available_weight > 0 else None
        )

        return {
            "schema_version": "wardiq.context-score.v1",
            "outfit_id": outfit_id,
            "context_ref": context["context_id"],
            "context_score": context_score,
            "dimensions": dimensions,
            "status": "available" if context_score is not None else "unavailable",
            "contains_synthetic": contains_synthetic,
            "config_version": self.config["config_version"],
        }
