"""Wardrobe Utility Score (WUS), with missing-evidence-safe scoring.

WUS = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy.
The defaults are proposed, untrained starting values, not validated user utility.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

POSITIVE = ("delta_n", "avg_ocs", "preference", "season")
WEIGHTS = (*POSITIVE, "redundancy")
DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "configs" / "m4" / "wus.json"


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_config(config: Mapping[str, Any]) -> None:
    if set(config.get("weights", {})) != set(WEIGHTS):
        raise ValueError(
            "weights must define exactly delta_n, avg_ocs, preference, season, redundancy"
        )
    weights = config["weights"]
    if any(not _number(weights[name]) or weights[name] < 0 for name in WEIGHTS):
        raise ValueError("weights must be finite nonnegative numbers")
    if not math.isclose(sum(weights[name] for name in POSITIVE), 1.0, abs_tol=1e-9):
        raise ValueError("positive WUS weights must sum to 1")
    if weights["redundancy"] > 1:
        raise ValueError("redundancy weight must be at most 1")
    if not _number(config.get("delta_n_cap")) or config["delta_n_cap"] <= 0:
        raise ValueError("delta_n_cap must be positive and finite")
    if not _number(config.get("min_wus")):
        raise ValueError("min_wus must be finite")


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    config = json.loads(Path(path or DEFAULT_CONFIG).read_text(encoding="utf-8"))
    check_config(config)
    return cast(dict[str, Any], config)


def _components(
    candidate: Mapping[str, Any], cap: float
) -> tuple[dict[str, float], list[dict[str, str]]]:
    values: dict[str, float] = {}
    missing: list[dict[str, str]] = []
    count = candidate.get("new_outfits")
    if count is None:
        missing.append({"component": "delta_n", "reason": "unavailable"})
    elif _number(count) and count >= 0:
        values["delta_n"] = min(float(count), cap) / cap
    else:
        missing.append({"component": "delta_n", "reason": "invalid"})
    for name in ("avg_ocs", "preference", "season", "redundancy"):
        value = candidate.get(name)
        if name == "avg_ocs" and count == 0:
            values[name] = 0.0
        elif value is None:
            missing.append({"component": name, "reason": "unavailable"})
        elif _number(value) and 0 <= value <= 1:
            values[name] = float(value)
        else:
            missing.append({"component": name, "reason": "invalid"})
    return values, missing


def score_candidate(candidate: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    check_config(config)
    candidate_id = candidate.get("candidate_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise ValueError("candidate_id must be a nonempty string")
    values, missing = _components(candidate, float(config["delta_n_cap"]))
    weights = config["weights"]
    used = [name for name in POSITIVE if name in values]
    total = sum(float(weights[name]) for name in used)
    result: dict[str, Any] = {
        "candidate_id": candidate_id,
        "wus": None,
        "improves": None,
        "status": "unscorable",
        "components": values,
        "contributions": {},
        "missing": missing,
    }
    if total <= 0:
        return result
    contributions = {name: float(weights[name]) / total * values[name] for name in used}
    if "redundancy" in values:
        contributions["redundancy"] = -float(weights["redundancy"]) * values["redundancy"]
    wus = math.fsum(contributions.values())
    result.update(
        wus=wus,
        improves=wus > float(config["min_wus"]),
        status="partial" if missing else "complete",
        contributions=contributions,
    )
    return result


def rank_candidates(
    candidates: Sequence[Mapping[str, Any]], config: Mapping[str, Any]
) -> dict[str, Any]:
    check_config(config)
    ids = [candidate.get("candidate_id") for candidate in candidates]
    if any(not isinstance(value, str) or not value.strip() for value in ids):
        raise ValueError("candidate_id must be a nonempty string")
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate candidate_id")
    scored = [score_candidate(candidate, config) for candidate in candidates]
    ranked = sorted(
        (r for r in scored if r["wus"] is not None), key=lambda r: (-r["wus"], r["candidate_id"])
    )
    unscorable = sorted((r for r in scored if r["wus"] is None), key=lambda r: r["candidate_id"])
    return {
        "config_version": config["config_version"],
        "weights": dict(config["weights"]),
        "ranked": [{"rank": i, **record} for i, record in enumerate(ranked, 1)],
        "unscorable": unscorable,
    }


def sensitivity(
    candidates: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    factors: Sequence[float] = (0.5, 1.5),
) -> list[dict[str, Any]]:
    check_config(config)
    base = [r["candidate_id"] for r in rank_candidates(candidates, config)["ranked"]]
    rows = []
    for name in WEIGHTS:
        for factor in factors:
            if not _number(factor) or factor < 0:
                raise ValueError("sensitivity factors must be finite and nonnegative")
            weights = dict(config["weights"])
            weights[name] *= factor
            if name in POSITIVE:
                total = sum(weights[n] for n in POSITIVE)
                if total <= 0:
                    raise ValueError("sensitivity produced zero positive weight")
                for n in POSITIVE:
                    weights[n] /= total
            order = [
                r["candidate_id"]
                for r in rank_candidates(candidates, {**config, "weights": weights})["ranked"]
            ]
            rows.append(
                {
                    "weight": name,
                    "factor": factor,
                    "order": order,
                    "order_changed": order != base,
                    "top1_changed": order[:1] != base[:1],
                }
            )
    return rows
