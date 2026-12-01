"""Wardrobe Utility Score (WUS) for a proposed wardrobe addition.

WUS(x) = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy

Every component is scaled to [0, 1] first. A missing signal is never treated as zero:
it is dropped and listed in `missing`.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

POSITIVE = ("delta_n", "avg_ocs", "preference", "season")
WEIGHTS = (*POSITIVE, "redundancy")


def load_config(path: str | Path) -> dict[str, Any]:
    config: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    check_config(config)
    return config


def check_config(config: Mapping[str, Any]) -> None:
    weights = config["weights"]
    if any(weights[name] < 0 for name in WEIGHTS):
        raise ValueError("weights must not be negative")
    if not math.isclose(sum(weights[name] for name in POSITIVE), 1.0, abs_tol=1e-9):
        raise ValueError("delta_n, avg_ocs, preference and season weights must sum to 1")
    if weights["redundancy"] > 1:
        raise ValueError("redundancy weight must be at most 1")
    if config["delta_n_cap"] <= 0:
        raise ValueError("delta_n_cap must be positive")


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _components(
    candidate: Mapping[str, Any], cap: float
) -> tuple[dict[str, float], list[dict[str, str]]]:
    """Scale each signal to [0, 1]. Returns (usable values, missing/invalid list)."""
    values: dict[str, float] = {}
    missing: list[dict[str, str]] = []

    new_outfits = candidate.get("new_outfits")
    if new_outfits is None:
        missing.append({"component": "delta_n", "reason": "unavailable"})
    elif _is_number(new_outfits) and new_outfits >= 0:
        values["delta_n"] = min(new_outfits, cap) / cap
    else:
        missing.append({"component": "delta_n", "reason": "invalid"})

    for name in ("avg_ocs", "preference", "season", "redundancy"):
        value = candidate.get(name)
        if name == "avg_ocs" and new_outfits == 0:
            values[name] = 0.0  # no new outfits, so no compatibility value (a definition)
        elif value is None:
            missing.append({"component": name, "reason": "unavailable"})
        elif _is_number(value) and 0 <= value <= 1:
            values[name] = float(value)
        else:
            missing.append({"component": name, "reason": "invalid"})
    return values, missing


def score_candidate(candidate: Mapping[str, Any], config: Mapping[str, Any]) -> dict[str, Any]:
    values, missing = _components(candidate, config["delta_n_cap"])
    weights = config["weights"]
    used = [name for name in POSITIVE if name in values]
    total = sum(weights[name] for name in used)

    result: dict[str, Any] = {
        "candidate_id": candidate["candidate_id"],
        "wus": None,
        "improves": None,
        "status": "unscorable",
        "components": values,
        "contributions": {},
        "missing": missing,
    }
    if total == 0:
        return result

    # Positive weights are re-spread over the signals we have, so they still sum to 1.
    contributions = {name: weights[name] / total * values[name] for name in used}
    if "redundancy" in values:
        contributions["redundancy"] = -weights["redundancy"] * values["redundancy"]
    wus = math.fsum(contributions.values())
    result.update(
        wus=wus,
        improves=wus > config["min_wus"],
        status="partial" if missing else "complete",
        contributions=contributions,
    )
    return result


def rank_candidates(
    candidates: Sequence[Mapping[str, Any]], config: Mapping[str, Any]
) -> dict[str, Any]:
    """Score all candidates. Highest WUS first; ties go to the smaller candidate_id."""
    ids = [c["candidate_id"] for c in candidates]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate candidate_id")
    results = [score_candidate(c, config) for c in candidates]
    scored = sorted((r for r in results if r["wus"] is not None), key=_order)
    return {
        "config_version": config["config_version"],
        "weights": dict(config["weights"]),
        "ranked": [{"rank": i, **r} for i, r in enumerate(scored, start=1)],
        "unscorable": sorted(
            (r for r in results if r["wus"] is None), key=lambda r: r["candidate_id"]
        ),
    }


def _order(result: Mapping[str, Any]) -> tuple[float, str]:
    return (-result["wus"], result["candidate_id"])


def sensitivity(
    candidates: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    factors: Sequence[float] = (0.5, 1.5),
) -> list[dict[str, Any]]:
    """Re-rank after scaling one weight at a time (positive weights re-normalised to sum 1)."""
    base = [r["candidate_id"] for r in rank_candidates(candidates, config)["ranked"]]
    rows = []
    for name in WEIGHTS:
        for factor in factors:
            weights = dict(config["weights"])
            weights[name] *= factor
            if name in POSITIVE:
                total = sum(weights[n] for n in POSITIVE)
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
