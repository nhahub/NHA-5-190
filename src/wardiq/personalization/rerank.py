"""Personalized re-ranking of M3 outfits: FinalScore = alpha*OCS + beta*Pref + gamma*Context.

Inputs: M3 ranked outfits, preference scores (Eyad's ``wardiq.preference-score.v1`` records)
and context scores (one 0-to-1 value per outfit, from the context owner). Output: the shared
``PersonalizedOutfit`` contract. The original M3 record is kept inside every result.

Missing values: a missing preference or context score is left out and the remaining weights are
renormalised. It is never replaced by 0 or by a neutral value. With no preference and no context
the final score is the OCS, so the order is exactly the M3 order. Candidates are never dropped:
one without a usable OCS (or not structurally valid) is carried through unranked.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from wardiq.contracts import PersonalizedOutfit, RankedOutfit
from wardiq.personalization.preferences import run_bundle

CONFIG_PATH = Path(__file__).resolve().parents[3] / "configs" / "m4" / "rerank_v1.json"
SCHEMA: Literal["wardiq.personalized-outfit.v1"] = "wardiq.personalized-outfit.v1"
CONFIG_VERSION = "wardiq.rerank.v1"


@dataclass(frozen=True)
class RerankConfig:
    """The three weights. They must be non-negative and sum to 1, and alpha must be positive."""

    alpha: float
    beta: float
    gamma: float

    def __post_init__(self) -> None:
        weights = (self.alpha, self.beta, self.gamma)
        if not all(math.isfinite(weight) for weight in weights):
            raise ValueError("Weights must be finite")
        if min(weights) < 0 or self.alpha <= 0 or abs(sum(weights) - 1.0) > 1e-9:
            raise ValueError("Weights must be non-negative, sum to 1, and alpha must be > 0")

    @property
    def config_ref(self) -> str:
        return f"{CONFIG_VERSION}:{self.alpha}/{self.beta}/{self.gamma}"


def load_config(path: Path = CONFIG_PATH) -> RerankConfig:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("version") != CONFIG_VERSION:
        raise ValueError(f"Unsupported rerank config version: {raw.get('version')}")
    return RerankConfig(float(raw["alpha"]), float(raw["beta"]), float(raw["gamma"]))


def _unit(value: float | None, name: str) -> float | None:
    """A 0-to-1 score or None. Anything else is an error, never silently clipped."""
    if value is None:
        return None
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
    return float(value)


def final_score(
    ocs: float | None, preference: float | None, context: float | None, config: RerankConfig
) -> float | None:
    """Weighted average over the components that are available. None if there is no OCS."""
    if ocs is None:
        return None
    parts = [(config.alpha, ocs), (config.beta, preference), (config.gamma, context)]
    available = [(w, v) for w, v in parts if v is not None]
    if len(available) == 1:
        return available[0][1]  # only the OCS: exactly the M3 score, no rounding noise
    return sum(w * v for w, v in available) / sum(w for w, _ in available)


def preferences_from_scores(scores: Iterable[Mapping[str, Any]]) -> tuple[dict[str, float], str]:
    """Outfit preference scores and the profile version from Eyad's score records."""
    found: dict[str, float] = {}
    versions: set[str] = set()
    for record in scores:
        versions.add(str(record["profile_version"]))
        if record["target_type"] == "outfit" and record["preference_score"] is not None:
            found[str(record["target_id"])] = float(record["preference_score"])
    if len(versions) > 1:
        raise ValueError("Preference scores come from more than one profile version")
    return found, versions.pop() if versions else "none"


def rerank(
    outfits: Sequence[RankedOutfit],
    preferences: Mapping[str, float] | None = None,
    context: Mapping[str, float] | None = None,
    profile_version: str = "none",
    context_ref: str = "none",
    config: RerankConfig | None = None,
) -> list[PersonalizedOutfit]:
    """Re-rank M3 outfits. Every input outfit appears in the output exactly once."""
    config = config or load_config()
    ids = [o["outfit_id"] for o in outfits]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate outfit_id in the M3 candidates")
    results: list[PersonalizedOutfit] = []
    for outfit in outfits:
        usable = outfit["structurally_valid"] and outfit["ocs"] is not None
        pref = _unit((preferences or {}).get(outfit["outfit_id"]), "preference")
        ctx = _unit((context or {}).get(outfit["outfit_id"]), "context")
        score = None
        if usable:
            score = final_score(_unit(outfit["ocs"], "ocs"), pref, ctx, config)
        results.append(
            {
                "schema_version": SCHEMA,
                "original": outfit,
                "profile_version": profile_version,
                "context_ref": context_ref,
                "preference_score": pref,
                "context_score": ctx,
                "final_score": score,
                "new_rank": None,
                "config_ref": config.config_ref,
            }
        )

    def order(item: PersonalizedOutfit) -> tuple[float, float, str]:
        rank = item["original"]["rank"]
        return (
            -(item["final_score"] or 0.0),
            math.inf if rank is None else rank,
            item["original"]["outfit_id"],
        )

    scored = sorted((r for r in results if r["final_score"] is not None), key=order)
    rest = sorted((r for r in results if r["final_score"] is None), key=order)
    for position, record in enumerate(scored, start=1):
        record["new_rank"] = position
    return scored + rest


def compare(personalized: Sequence[PersonalizedOutfit]) -> dict[str, Any]:
    """Generic (M3) order versus personalized order over the re-ranked outfits."""
    scored = [r for r in personalized if r["new_rank"] is not None]
    generic = sorted(scored, key=lambda r: (r["original"]["rank"] or 0, r["original"]["outfit_id"]))
    before = {r["original"]["outfit_id"]: i for i, r in enumerate(generic, start=1)}
    n = len(scored)
    shifts = {
        r["original"]["outfit_id"]: before[r["original"]["outfit_id"]] - (r["new_rank"] or 0)
        for r in scored
    }
    spearman = None
    if n > 1:
        spearman = 1.0 - 6.0 * sum(d * d for d in shifts.values()) / (n * (n * n - 1))
    top = {}
    for k in (1, 3, 5):
        if k <= n:
            now = {r["original"]["outfit_id"] for r in scored if (r["new_rank"] or 0) <= k}
            top[str(k)] = len(now & {r["original"]["outfit_id"] for r in generic[:k]}) / k
    moves = sorted(
        scored, key=lambda r: (-abs(shifts[r["original"]["outfit_id"]]), r["original"]["outfit_id"])
    )
    return {
        "outfits_reranked": n,
        "outfits_carried_through_unranked": len(personalized) - n,
        "outfits_that_moved": sum(1 for d in shifts.values() if d),
        "mean_absolute_rank_change": sum(abs(d) for d in shifts.values()) / n if n else None,
        "spearman_vs_generic": spearman,
        "top_k_overlap": top,
        "biggest_moves": [
            {
                "outfit_id": r["original"]["outfit_id"],
                "generic_position": before[r["original"]["outfit_id"]],
                "new_rank": r["new_rank"],
                "ocs": r["original"]["ocs"],
                "preference_score": r["preference_score"],
                "context_score": r["context_score"],
                "final_score": r["final_score"],
            }
            for r in moves[:3]
            if shifts[r["original"]["outfit_id"]]
        ],
    }


def run_scenarios(scenarios: Mapping[str, Any], config: RerankConfig) -> dict[str, Any]:
    """Generic versus personalized comparison for each user of a scenario file."""
    candidates: list[RankedOutfit] = scenarios["candidates"]
    users = []
    for user in scenarios["users"]:
        bundle = {**scenarios["catalog"], "user_id": user["user_id"], "events": user["events"]}
        bundle["queries"] = [
            {"target_type": "outfit", "target_id": o["outfit_id"]} for o in candidates
        ]
        if user.get("as_of"):
            bundle["as_of"] = user["as_of"]
        preferences, profile_version = preferences_from_scores(run_bundle(bundle)["scores"])
        result = rerank(
            candidates,
            preferences,
            user.get("context"),
            profile_version,
            user.get("context_ref", "none"),
            config,
        )
        users.append(
            {"user_id": user["user_id"], "comparison": compare(result), "personalized": result}
        )
    return {
        "config_ref": config.config_ref,
        "synthetic": scenarios.get("synthetic", False),
        "users": users,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenarios", type=Path)
    parser.add_argument("--config", type=Path, default=CONFIG_PATH)
    args = parser.parse_args()
    scenarios = json.loads(args.scenarios.read_text(encoding="utf-8"))
    print(json.dumps(run_scenarios(scenarios, load_config(args.config)), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
