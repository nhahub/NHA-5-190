"""Evidence-based context scoring for WARDIQ M4.

Scores only explicit, source-labelled context and item evidence. Missing evidence
is excluded and available dimension weights are renormalized; no signal is inferred.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any, cast

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "configs" / "m4" / "context_scoring_v1.json"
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
    config = json.loads(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8"))
    if config.get("schema_version") != "wardiq.m4.context-config.v1":
        raise ValueError("Unsupported context config schema")
    weights = config.get("dimension_weights")
    if not isinstance(weights, dict) or set(weights) != EVIDENCE_FIELDS:
        raise ValueError("dimension_weights must define exactly the supported dimensions")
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
    if total <= 0:
        raise ValueError("Weight total must be positive")
    return cast(dict[str, Any], config)


class ContextScorer:
    """Compute per-outfit context fit from explicit item evidence."""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or load_context_config()
        self.weights = self.config["dimension_weights"]

    @staticmethod
    def _validate_context(context: dict[str, Any]) -> None:
        if not isinstance(context, dict):
            raise ValueError("context must be an object")
        allowed = {
            "schema_version",
            "context_id",
            "source",
            "observed_at",
            *CONTEXT_FIELDS,
            "temperature_c",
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
        temp = context.get("temperature_c")
        if temp is not None and (
            isinstance(temp, bool) or not isinstance(temp, (int, float)) or not math.isfinite(temp)
        ):
            raise ValueError("temperature_c must be a finite number")

    @staticmethod
    def _validate_evidence(evidence: dict[str, Any]) -> None:
        if not isinstance(evidence, dict) or set(evidence) - EVIDENCE_FIELDS:
            raise ValueError("item evidence must contain supported dimensions only")
        for field, record in evidence.items():
            if not isinstance(record, dict):
                raise ValueError(f"{field} evidence must be an object")
            _text(record.get("source"), f"{field}.source")
            if field == "temperature_c":
                low, high = record.get("min"), record.get("max")
                for value in (low, high):
                    if value is not None and (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not math.isfinite(value)
                    ):
                        raise ValueError("Temperature range must be finite")
                if low is None or high is None or low > high:
                    raise ValueError("Invalid temperature range")
            else:
                values = record.get("values")
                if not isinstance(values, list) or not values:
                    raise ValueError(f"{field}.values must be a nonempty list")
                if any(not isinstance(v, str) or not v for v in values):
                    raise ValueError(f"Invalid {field} evidence value")
                if any(v not in CONTEXT_FIELDS[field] for v in values):
                    raise ValueError(f"Unsupported {field} evidence value")

    def score(
        self,
        outfit_id: str,
        item_ids: list[str],
        context: dict[str, Any],
        item_evidence: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        _text(outfit_id, "outfit_id")
        self._validate_context(context)
        if (
            not isinstance(item_ids, list)
            or not item_ids
            or any(not isinstance(i, str) or not i.strip() for i in item_ids)
        ):
            raise ValueError("item_ids must be a nonempty list of nonempty strings")
        if len(set(item_ids)) != len(item_ids):
            raise ValueError("Duplicate item IDs")
        if not isinstance(item_evidence, dict):
            raise ValueError("item_evidence must be an object")
        for item_id in item_ids:
            if item_id in item_evidence:
                self._validate_evidence(item_evidence[item_id])

        dimensions: dict[str, dict[str, Any]] = {}
        weighted_total = available_weight = 0.0
        synthetic = context["source"] == "synthetic"
        for dimension in (*CONTEXT_FIELDS, "temperature_c"):
            requested = context.get(dimension)
            if requested is None:
                continue
            matches: list[float] = []
            for item_id in item_ids:
                record = item_evidence.get(item_id, {}).get(dimension)
                if record is None:
                    continue
                synthetic = synthetic or record["source"] == "synthetic"
                match = (
                    record["min"] <= requested <= record["max"]
                    if dimension == "temperature_c"
                    else requested in record["values"]
                )
                matches.append(float(match))
            if not matches:
                dimensions[dimension] = {
                    "score": None,
                    "evidence_count": 0,
                    "coverage": 0.0,
                    "status": "unavailable",
                }
                continue
            value = sum(matches) / len(matches)
            dimensions[dimension] = {
                "score": value,
                "evidence_count": len(matches),
                "coverage": len(matches) / len(item_ids),
                "status": "available",
            }
            weight = float(self.weights[dimension])
            weighted_total += value * weight
            available_weight += weight
        score = weighted_total / available_weight if available_weight > 0 else None
        return {
            "schema_version": "wardiq.context-score.v1",
            "outfit_id": outfit_id,
            "context_ref": context["context_id"],
            "context_score": score,
            "dimensions": dimensions,
            "status": "available" if score is not None else "unavailable",
            "contains_synthetic": synthetic,
            "config_version": self.config["config_version"],
        }
