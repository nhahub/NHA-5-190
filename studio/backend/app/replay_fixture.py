"""Reproducible end-to-end fixture replay through WARDIQ Studio's FastAPI recommendation endpoint.

Usage (from `studio/backend` with `<repo>/src` on PYTHONPATH or `wardiq` installed editable):
    python -m app.replay_fixture

Runs in an isolated temporary directory so it never touches any local database or uploads folder.
Demonstrates:
1. Garment photo upload validation, CLIP screening + 512-d embedding extraction, and LAB color
extraction.
2. Ranked outfit generation through `GET /api/recommendations` using WARDIQ M3/M4 modules.
3. Feedback-driven reranking via `POST /api/feedback` + `wardiq.personalization.rerank`.
4. Wardrobe gap discovery + missing-evidence-safe WUS scoring via
`wardiq.personalization.wus_integration`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import BACKEND_ROOT, REPO_ROOT, SEED_ASSETS_DIR, SecuritySettings
from app.garment_detector import PINNED_CLIP_VERSION_TAG
from app.main import create_app

DEFAULT_FIXTURE_PATH = BACKEND_ROOT / "tests" / "fixtures" / "prepared_wardrobe_v1.json"


def _git_head_short(repo_root: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            check=True,
            capture_output=True,
            text=True,
        )
        return out.stdout.strip()
    except Exception:
        return "unknown"


def run_fixture_replay(fixture_path: Path = DEFAULT_FIXTURE_PATH) -> dict[str, Any]:
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    occasion = str(fixture["occasion"])

    with tempfile.TemporaryDirectory(prefix="wardiq_studio_replay_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        app = create_app(
            db_path=tmp_root / "replay.db",
            storage_dir=tmp_root / "uploads",
            security_settings=SecuritySettings(
                session_secret="reproducible-fixture-replay-secret",
                cookie_secure=False,
                cookie_samesite="lax",
            ),
        )
        adapter = app.state.adapter

        with TestClient(app) as client:
            reg = client.post(
                "/api/auth/register",
                json={
                    "name": "Fixture Replay User",
                    "email": "fixture-replay@wardiq.local",
                    "password": "fixture replay passphrase 2026",
                },
            )
            assert reg.status_code == 201, reg.text
            csrf = reg.json()["csrf_token"]
            headers = {"X-CSRF-Token": csrf}

            uploaded_items: list[dict[str, Any]] = []
            for spec in fixture["items"]:
                asset_path = SEED_ASSETS_DIR / spec["seed_asset"]
                raw = asset_path.read_bytes()
                res = client.post(
                    "/api/wardrobe/items",
                    files={"file": (spec["seed_asset"], raw, "image/jpeg")},
                    data={
                        "name": spec["name"],
                        "category": spec["category"],
                        "style_tags": ",".join(spec.get("style_tags", [])),
                    },
                    headers=headers,
                )
                assert res.status_code == 201, f"Failed uploading {spec['slug']}: {res.text}"
                uploaded_items.append(res.json())

            # Step 1: Baseline recommendations (zero feedback -> preference is null)
            rec_before = client.get(f"/api/recommendations?occasion={occasion}&limit=30")
            assert rec_before.status_code == 200, rec_before.text
            before_json = rec_before.json()
            assert len(before_json["outfits"]) >= 3, "Fixture must produce at least 3 valid outfits"

            # Step 2: Dislike rank #1 and Like rank #last to demonstrate deterministic feedback
            # reranking
            initial_top_id = before_json["outfits"][0]["outfit_id"]
            promoted_target_id = before_json["outfits"][-1]["outfit_id"]

            fb_dislike = client.post(
                "/api/feedback",
                json={"outfit_id": initial_top_id, "action": "dislike"},
                headers=headers,
            )
            assert fb_dislike.status_code == 200, fb_dislike.text

            fb_like = client.post(
                "/api/feedback",
                json={"outfit_id": promoted_target_id, "action": "like"},
                headers=headers,
            )
            assert fb_like.status_code == 200, fb_like.text

            # Step 3: Re-fetch recommendations to verify feedback-driven rerank movement
            rec_after = client.get(f"/api/recommendations?occasion={occasion}&limit=30")
            assert rec_after.status_code == 200, rec_after.text
            after_json = rec_after.json()

            gap = after_json["gap"]
            records = gap["product_matching_records"]
            assert records, "Expected at least one validated product-matching record"
            first_record = records[0]
            evidence = first_record["wus_evidence"]
            assert first_record["wardrobe_ref"] == evidence["wardrobe_ref"]
            assert first_record["candidate_item_id"] == evidence["candidate_item_id"]
            assert first_record["config_ref"] != evidence["config_ref"]
            assert round(evidence["wus"], 4) == gap["wus_score"]

            before_ranks = {o["outfit_id"]: o["rank"] for o in before_json["outfits"]}
            after_ranks = {o["outfit_id"]: o["rank"] for o in after_json["outfits"]}

            def _compact_outfit(o: dict[str, Any]) -> dict[str, Any]:
                oid = o["outfit_id"]
                return {
                    "rank": o["rank"],
                    "outfit_id": oid,
                    "template_id": o["template_id"],
                    "pieces": [p["name"] for p in o["pieces"]],
                    "compatibility": o["scores"]["compatibility"],
                    "compatibility_source": o["scores"]["compatibility_source"],
                    "context": o["scores"]["context"],
                    "context_status": o["scores"]["context_status"],
                    "preference": o["scores"]["preference"],
                    "preference_method": o["scores"]["preference_method"],
                    "final": o["scores"]["final"],
                    "weights_used": o["scores"]["weights_used"],
                    "feedback_action": o["feedback_action"],
                }

            return {
                "fixture_id": fixture["fixture_id"],
                "fixture_path": str(fixture_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "occasion": occasion,
                "uploaded_item_count": len(uploaded_items),
                "versions": {
                    "git_commit": _git_head_short(REPO_ROOT),
                    "adapter_provider": adapter.PROVIDER_NAME,
                    "candidate_generation_config": (
                        "configs/m3/candidate_generation_v1.json@"
                        f"{adapter.candidate_rules['config_version']}"
                    ),
                    "pair_features_config": (
                        f"configs/m3/pair_features_v1.json@{adapter.pair_feature_config['version']}"
                    ),
                    "context_config": adapter.context_config_ref,
                    "rerank_config": adapter.rerank_config.config_ref,
                    "gap_analysis_config": (
                        f"configs/m4/gap_analysis_v1.json@{adapter.gap_config['config_version']}"
                    ),
                    "wus_config": f"configs/m4/wus.json@{adapter.wus_config['config_version']}",
                    "clip_model": PINNED_CLIP_VERSION_TAG,
                    "m3_lr_active": adapter.m3_lr_active,
                    "m3_lr_sha256": adapter.m3_lr_sha256,
                    "category_checkpoint_active": adapter.category_checkpoint_active,
                },
                "pipeline_summary": before_json["pipeline_summary"],
                "total_valid_candidates": before_json["total_valid_candidates"],
                "before_feedback_top3": [_compact_outfit(o) for o in before_json["outfits"][:3]],
                "feedback_submitted": [
                    {"outfit_id": initial_top_id, "action": "dislike"},
                    {"outfit_id": promoted_target_id, "action": "like"},
                ],
                "rank_movements": {
                    "disliked_outfit": {
                        "outfit_id": initial_top_id,
                        "rank_before": before_ranks[initial_top_id],
                        "rank_after": after_ranks[initial_top_id],
                        "delta": before_ranks[initial_top_id] - after_ranks[initial_top_id],
                    },
                    "liked_outfit": {
                        "outfit_id": promoted_target_id,
                        "rank_before": before_ranks[promoted_target_id],
                        "rank_after": after_ranks[promoted_target_id],
                        "delta": before_ranks[promoted_target_id] - after_ranks[promoted_target_id],
                    },
                },
                "after_feedback_top3": [_compact_outfit(o) for o in after_json["outfits"][:3]],
                "rerank_summary_after": after_json["rerank_summary"],
                "wardrobe_gap_with_wus": after_json["gap"],
            }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Replay prepared wardrobe fixture through WARDIQ Studio API"
    )
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE_PATH), help="Path to fixture JSON")
    args = parser.parse_args(argv)
    report = run_fixture_replay(Path(args.fixture).resolve())
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
