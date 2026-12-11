"""Single backend pipeline adapter connecting WARDIQ M2/M3/M4 modules with explicit fallback
labeling.

Integration boundary:
- M2 Color: `wardiq.clothing.color_extraction.extract_palette` (`wardiq.color.v1`)
- M2 CLIP Embeddings & Garment Screening: `openai/clip-vit-base-patch32@3d74acf9...`
  normalized via `wardiq.representation.clip_embeddings.normalize_embeddings`
- M2 Category: manual confirmation by default; optional verified non-smoke ResNet-50
  via `WARDIQ_CATEGORY_CHECKPOINT`
- M3 Candidate Generation: `wardiq.compatibility.candidate_generator`
  (`configs/m3/candidate_generation_v1.json`)
- M3 Pairwise Features & Scoring: `wardiq.compatibility.pair_features.PairFeatureBuilder`
  (`configs/m3/pair_features_v1.json`, 1,214 features) -> provisional verified M3 Logistic
  Regression (`logistic_regression.joblib`) when present and verified, else
  `wardiq.compatibility.rule_baseline.score_pair_features`, else labeled LAB+category demo fallback
- M3 OCS Aggregation: `wardiq.compatibility.ocs.score_outfit`
- M4 Preferences: `wardiq.personalization.preferences.Preferences` (`wardiq.feedback.v2`)
- M4 Context: `wardiq.personalization.context.ContextScorer` (`configs/m4/context_scoring_v1.json`)
  preserving `None` (`null`) when no explicit garment evidence exists
- M4 Rerank: `wardiq.personalization.rerank.rerank` (`configs/m4/rerank_v1.json`)
- M4 Gap Analysis & WUS: `wardiq.personalization.gap_analysis.analyze_wardrobe_gaps`
  (`configs/m4/gap_analysis_v1.json`) +
  `wardiq.personalization.wus_integration.score_gap_candidates`
  (`configs/m4/wus.json`)
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
from PIL import Image

# Real WARDIQ modules from the team repository
import wardiq
from app.config import (
    CATEGORY_CHECKPOINT_ENV,
    OCCASIONS,
    REPO_ROOT,
    STORAGE_BACKEND,
    VALID_CATEGORY_IDS,
    WARDIQ_CATEGORIES,
    resolve_m3_lr_model_path,
)
from app.garment_detector import (
    PINNED_CLIP_MODEL_ID,
    PINNED_CLIP_REVISION,
    PINNED_CLIP_VERSION_TAG,
    GarmentDetectionResult,
    get_garment_detector,
)
from app.image_service import pick_primary_garment_swatch
from app.schemas import (
    CapabilityStatusItem,
    GarmentItem,
    OutfitPiece,
    PairwiseBreakdown,
    ProjectStatusResponse,
    RankedOutfitResponse,
    RecommendationResponse,
    ScoreBreakdown,
    TodayOutfitResponse,
    TripDayPlan,
    TripPlanResponse,
    WardrobeGapSuggestion,
)
from app.v2_candidate_coverage import (
    StudioScoreCache,
    build_fair_candidate_combinations,
    compute_feedback_fingerprint,
    compute_wardrobe_fingerprint,
    explain_item_outfit_ineligibility,
)
from wardiq.clothing.color_extraction import ColorConfig
from wardiq.compatibility.candidate_generator import (
    CandidateItem,
    generate_candidates,
    load_candidate_rules,
)
from wardiq.compatibility.ocs import CONTRACT_VERSION as OCS_CONTRACT_VERSION
from wardiq.compatibility.ocs import score_outfit
from wardiq.compatibility.pair_features import CATEGORIES as PAIR_FEATURE_CATEGORIES
from wardiq.compatibility.pair_features import PairFeatureBuilder
from wardiq.compatibility.rule_baseline import (
    ACCESSORY_CATEGORIES,
    CATEGORY_RULES,
    COMPLEMENTARY_PAIRS,
    score_pair_features,
)
from wardiq.contracts import PairwiseScore, RankedOutfit, RunIdentity
from wardiq.personalization.context import ContextScorer
from wardiq.personalization.gap_analysis import (
    analyze_wardrobe_gaps,
    load_gap_analysis_config,
)
from wardiq.personalization.preferences import FEEDBACK_VERSION, Preferences
from wardiq.personalization.product_matching import build_product_matching_records
from wardiq.personalization.rerank import (
    compare as compare_rerank,
)
from wardiq.personalization.rerank import (
    load_config as load_rerank_config,
)
from wardiq.personalization.rerank import (
    preferences_from_scores,
)
from wardiq.personalization.rerank import (
    rerank as wardiq_rerank,
)
from wardiq.personalization.wus_integration import score_gap_candidates
from wardiq.wardrobe.wus import load_config as load_wus_config

logger = logging.getLogger(__name__)

CATEGORY_LABELS = {str(c["id"]): str(c["label"]) for c in WARDIQ_CATEGORIES}
OCCASION_LABELS = {o["id"]: o["label"] for o in OCCASIONS}

TEMPLATE_LABELS = {
    "separates_core": "Top + Bottom + Footwear",
    "separates_outerwear": "Top + Bottom + Outerwear + Footwear",
    "separates_bag": "Top + Bottom + Footwear + Bag",
    "one_piece_core": "One-Piece + Footwear",
    "one_piece_outerwear": "One-Piece + Outerwear + Footwear",
    "one_piece_bag": "One-Piece + Footwear + Bag",
}

GAP_FRIENDLY_NAMES = {
    "top": "a versatile top (shirt, blouse, or knit)",
    "bottom": "a pair of tailored bottoms (trousers, jeans, or skirt)",
    "footwear": "an everyday pair of footwear (loafers, sneakers, or boots)",
    "outerwear": "a structured outerwear layer (blazer, jacket, or coat)",
    "one_piece": "a standalone dress or jumpsuit (one-piece)",
    "bag": "a structured everyday bag (tote or crossbody)",
}

# Mapping from Studio UI occasion selector to WARDIQ `wardiq.context-input.v1` request fields
STUDIO_OCCASION_TO_CONTEXT: dict[str, dict[str, str]] = {
    "casual": {"occasion": "casual", "formality": "casual"},
    "smart_casual": {"formality": "smart_casual"},
    "work_formal": {"occasion": "work", "formality": "business_formal"},
    "evening": {"occasion": "formal_event", "formality": "black_tie"},
}

# Explicit Studio style tags -> WARDIQ ContextScorer item evidence values.
# Items with NO style_tags produce NO evidence so ContextScorer returns explicit `None`.
STYLE_TAG_TO_CONTEXT_EVIDENCE: dict[str, dict[str, list[str]]] = {
    "casual": {"occasion": ["casual"], "formality": ["casual"]},
    "relaxed": {"occasion": ["casual"], "formality": ["casual"]},
    "smart_casual": {"formality": ["smart_casual"]},
    "minimalist": {"formality": ["smart_casual"]},
    "tailored": {"occasion": ["work"], "formality": ["business_formal", "smart_casual"]},
    "structured": {"occasion": ["work"], "formality": ["business_formal", "smart_casual"]},
    "evening": {"occasion": ["formal_event", "party"], "formality": ["black_tie"]},
}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class WardiqPipelineAdapter:
    """Adapter encapsulating all WARDIQ ML/rule calls and clearly labeled fallbacks."""

    PROVIDER_NAME = "wardiq-m3-m4-integrated-adapter-v3"

    def __init__(
        self,
        checkpoint_path: str | None = CATEGORY_CHECKPOINT_ENV,
        m3_lr_model_path: str | None = None,
    ) -> None:
        self.candidate_rules = load_candidate_rules()
        self.gap_config = load_gap_analysis_config()
        self.wus_config = load_wus_config()
        self.rerank_config = load_rerank_config()
        self.context_scorer = ContextScorer()
        self.context_config_ref = (
            f"configs/m4/context_scoring_v1.json@{self.context_scorer.config['config_version']}"
        )
        self.pair_feature_config_path = REPO_ROOT / "configs" / "m3" / "pair_features_v1.json"
        self.pair_feature_config: dict[str, Any] = json.loads(
            self.pair_feature_config_path.read_text(encoding="utf-8")
        )
        self.pair_feature_names: list[str] = list(self.pair_feature_config["feature_names"])

        self.relevant_pairs: frozenset[frozenset[str]] = frozenset(
            frozenset(pair) for pair in self.candidate_rules["relevant_category_pairs"]
        )
        # Match WARDIQ's default wardiq.color.v1 configuration exactly
        self.color_config = ColorConfig()
        self._category_model: tuple[Any, list[str], int] | None = None
        self._garment_detector = get_garment_detector()
        self.category_checkpoint_note = (
            "No production category checkpoint configured; manual confirmation required "
            "(smoke-test checkpoints in the repo are intentionally excluded)."
        )
        if checkpoint_path:
            self._try_load_category_checkpoint(checkpoint_path)

        # Optional verified M3 Logistic Regression compatibility model (provisional, gitignored)
        self._m3_lr_model: Any = None
        self.m3_lr_model_path: Path | None = None
        self.m3_lr_sha256: str | None = None
        self.m3_lr_note: str = (
            "Local M3 Logistic Regression artifact not found under "
            "artifacts/m3/development_experiments/"
            "hayat_logistic_regression_v1/logistic_regression.joblib; "
            "using WARDIQ rule_baseline (with CLIP) or LAB+category demo fallback."
        )
        resolved_lr = resolve_m3_lr_model_path(m3_lr_model_path)
        if resolved_lr is not None:
            self._try_load_m3_lr_model(resolved_lr)
        self._score_cache = StudioScoreCache()

    def invalidate_user_cache(self, user_id: str) -> int:
        return self._score_cache.invalidate_user(user_id)

    def _try_load_category_checkpoint(self, checkpoint_path: str) -> None:
        lower = checkpoint_path.lower()
        if "smoke" in lower or "synthetic" in lower:
            self.category_checkpoint_note = (
                f"Rejected '{checkpoint_path}': smoke-test or synthetic checkpoints are blocked "
                "from powering Studio."
            )
            logger.warning(self.category_checkpoint_note)
            return

        resolved = Path(checkpoint_path).expanduser().resolve()
        if not resolved.is_file():
            self.category_checkpoint_note = (
                f"Configured WARDIQ_CATEGORY_CHECKPOINT not found at '{resolved}'; falling back "
                "to manual categorization."
            )
            logger.warning(self.category_checkpoint_note)
            return

        try:
            from wardiq.clothing.resnet_category import load_for_inference

            net, classes, image_size = load_for_inference(str(resolved), device="cpu")
            self._category_model = (net, list(classes), int(image_size))
            self.category_checkpoint_note = (
                f"Loaded verified ResNet-50 checkpoint from '{resolved.name}' ({len(classes)} "
                "classes); manual override remains enabled."
            )
        except Exception as exc:  # pragma: no cover
            self._category_model = None
            self.category_checkpoint_note = (
                f"Failed to load checkpoint '{resolved.name}': {exc}. Falling back to manual "
                "categorization."
            )
            logger.exception("Failed loading WARDIQ category checkpoint")

    def _try_load_m3_lr_model(self, model_path: Path) -> None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                loaded = joblib.load(model_path)
            n_features = getattr(loaded, "n_features_in_", None)
            classes = list(getattr(loaded, "classes_", []))
            expected_dim = int(self.pair_feature_config["dimension"])
            if (
                n_features != expected_dim
                or classes != [0, 1]
                or not hasattr(loaded, "predict_proba")
            ):
                raise ValueError(
                    f"Unexpected M3 LR model interface (n_features_in_={n_features}, "
                    f"classes_={classes})."
                )
            sha = _file_sha256(model_path)
            self._m3_lr_model = loaded
            self.m3_lr_model_path = model_path
            self.m3_lr_sha256 = sha
            self.m3_lr_note = (
                f"Loaded provisional M3 Logistic Regression ({model_path.name}, "
                f"sha256={sha[:12]}…, "
                "1,214 features via configs/m3/pair_features_v1.json). Probabilities are "
                "provisional "
                "co-occurrence estimates pending calibration & team acceptance."
            )
            logger.info(
                "Loaded verified provisional M3 LR model from %s (sha256=%s)", model_path, sha[:12]
            )
        except Exception as exc:
            self._m3_lr_model = None
            self.m3_lr_model_path = None
            self.m3_lr_sha256 = None
            self.m3_lr_note = (
                f"Failed to verify M3 LR checkpoint '{model_path.name}': {exc}. "
                "Using WARDIQ rule_baseline / demo fallback."
            )
            logger.warning("Failed loading M3 LR model %s: %s", model_path, exc)

    @property
    def category_checkpoint_active(self) -> bool:
        return self._category_model is not None

    @property
    def m3_lr_active(self) -> bool:
        return self._m3_lr_model is not None

    def detect_garment(self, image: Image.Image) -> GarmentDetectionResult:
        """Verify whether an uploaded photo clearly contains a clothing garment."""
        return self._garment_detector.detect(image)

    def detect_garment_and_embed(
        self, image: Image.Image
    ) -> tuple[GarmentDetectionResult, list[float], str]:
        """Screen garment presence and return the verified 512-d L2-normalized CLIP embedding."""
        detection, embedding = self._garment_detector.detect_and_embed(image)
        return detection, embedding, PINNED_CLIP_VERSION_TAG

    def extract_clip_embedding(self, image: Image.Image) -> tuple[list[float] | None, str | None]:
        """Best-effort 512-d L2-normalized CLIP embedding extraction for seed/fixture photos."""
        embedding = self._garment_detector.extract_embedding(image)
        if embedding is None:
            return None, None
        return embedding, PINNED_CLIP_VERSION_TAG

    def extract_color_features(
        self,
        image: Image.Image,
        *,
        rgba_image: Image.Image | None = None,
        has_transparency: bool = False,
        selected_region_id: str | None = None,
        crop_box: list[float] | None = None,
        category_hint: str | None = None,
        use_ml_segmentation: bool | None = None,
    ) -> dict[str, Any]:
        """Run garment-focused colour extraction delegating LAB clustering to frozen core."""
        from app.ml_extensions.garment_color import extract_garment_focused_color

        source = rgba_image if rgba_image is not None else image.convert("RGBA")
        analysis = extract_garment_focused_color(
            source,
            color_config=self.color_config,
            has_transparency=has_transparency,
            selected_region_id=selected_region_id,
            crop_box=crop_box,
            category_hint=category_hint,
            use_ml_segmentation=use_ml_segmentation,
        )
        return {
            "color_palette": analysis.color_palette,
            "dominant_color_name": analysis.dominant_color_name,
            "dominant_color_hex": analysis.dominant_color_hex,
            "color_extractor_version": analysis.color_extractor_version,
            "color_region_method": analysis.region_method,
            "color_selection_mode": analysis.selection_mode,
            "color_warnings": analysis.warnings,
            "color_secondary": analysis.secondary_colors,
            "color_is_multicolour": analysis.is_multicolour,
            "color_crop_box": analysis.applied_bbox_norm,
            "color_analysis": analysis.to_dict(),
        }

    def suggest_upload_metadata(
        self,
        *,
        filename: str,
        dominant_color_name: str,
        suggested_category: str | None = None,
    ) -> dict[str, Any]:
        """Deterministic heuristic name & tag suggestions from filename and CIE LAB color."""
        import re

        stem = Path(filename or "garment").stem
        cleaned = re.sub(r"[_-]+", " ", stem)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned or re.fullmatch(
            r"(img|dsc|pxl|photo|image|screenshot|wa)\s*\d*", cleaned, re.IGNORECASE
        ):
            cat_label = CATEGORY_LABELS.get(suggested_category or "", "Garment")
            suggested_name = f"{dominant_color_name} {cat_label}".strip()[:60]
        else:
            titled = " ".join(w.capitalize() for w in cleaned.split())
            if dominant_color_name and dominant_color_name.lower() not in titled.lower():
                suggested_name = f"{dominant_color_name} {titled}"[:60]
            else:
                suggested_name = titled[:60]

        lower = f"{cleaned} {suggested_category or ''}".lower()
        style_tags: list[str] = []
        if any(
            k in lower
            for k in (
                "blazer",
                "trouser",
                "suit",
                "oxford",
                "blouse",
                "derby",
                "loafer",
                "tailored",
                "coat",
                "trench",
            )
        ):
            style_tags.extend(["smart_casual", "tailored"])
        if any(k in lower for k in ("dress", "satin", "silk", "heel", "gown", "evening", "wrap")):
            style_tags.append("evening")
        if any(
            k in lower
            for k in (
                "tee",
                "t-shirt",
                "jean",
                "denim",
                "sneaker",
                "hoodie",
                "polo",
                "chino",
                "casual",
            )
        ):
            style_tags.extend(["casual", "relaxed"])
        if not style_tags:
            style_tags = ["casual", "smart_casual"]
        style_tags = sorted(set(style_tags))

        season_tags: list[str] = []
        if any(k in lower for k in ("coat", "trench", "jacket", "sweater", "knit", "wool", "boot")):
            season_tags.extend(["mild", "cool"])
            if any(k in lower for k in ("trench", "boot", "jacket", "rain")):
                season_tags.append("rainy")
        elif any(k in lower for k in ("sandal", "short", "linen", "tee", "tank")):
            season_tags.extend(["warm", "mild"])
        else:
            season_tags.extend(["warm", "mild", "cool"])
        season_tags = sorted(set(season_tags))

        return {
            "suggested_name": suggested_name,
            "suggested_style_tags": style_tags,
            "suggested_season_tags": season_tags,
            "suggestion_note": (
                "Heuristic suggestion from filename and CIE LAB color — confirm or adjust tags "
                "before saving."
            ),
        }

    def suggest_category(self, image: Image.Image, item_id: str) -> dict[str, Any]:
        """Return optional category suggestion if a verified non-smoke checkpoint is active."""
        if self._category_model is None:
            return {
                "suggested_category": None,
                "prediction_confidence": None,
                "category_suggestion_source": "manual_only",
            }
        from wardiq.clothing.resnet_category import predict_item

        net, classes, size = self._category_model
        pred = predict_item(net, classes, image, size, item_id, device="cpu")["category"]
        label = str(pred["common_category"])
        confidence = round(float(pred["confidence"]), 4)
        return {
            "suggested_category": label if label in VALID_CATEGORY_IDS else None,
            "prediction_confidence": confidence,
            "category_suggestion_source": "wardiq.clothing.resnet_category",
        }

    def _category_pair_rule_score(self, cat_a: str, cat_b: str) -> float:
        pair = (cat_a, cat_b) if cat_a <= cat_b else (cat_b, cat_a)
        if cat_a in ACCESSORY_CATEGORIES or cat_b in ACCESSORY_CATEGORIES:
            return float(CATEGORY_RULES["accessory"])
        if pair in COMPLEMENTARY_PAIRS:
            return float(CATEGORY_RULES["complementary"])
        return float(CATEGORY_RULES["same_or_conflicting"])

    def _lab_color_harmony(
        self, palette_a: list[dict[str, Any]], palette_b: list[dict[str, Any]]
    ) -> float | None:
        if not palette_a or not palette_b:
            return None

        sw_a = pick_primary_garment_swatch(palette_a)
        sw_b = pick_primary_garment_swatch(palette_b)

        L1, a1, b1 = float(sw_a["L"]), float(sw_a["a"]), float(sw_a["b"])
        L2, a2, b2 = float(sw_b["L"]), float(sw_b["a"]), float(sw_b["b"])
        c1 = math.hypot(a1, b1)
        c2 = math.hypot(a2, b2)
        delta_e = math.sqrt((L1 - L2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)
        lightness_diff = abs(L1 - L2)

        neutral_a = c1 < 11.5
        neutral_b = c2 < 11.5

        if neutral_a and neutral_b:
            harmony = 0.84 + min(lightness_diff / 100.0, 0.12)
        elif neutral_a or neutral_b:
            harmony = 0.82 + min(lightness_diff / 120.0, 0.10)
        else:
            hue1 = math.degrees(math.atan2(b1, a1)) % 360.0
            hue2 = math.degrees(math.atan2(b2, a2)) % 360.0
            hue_diff = min(abs(hue1 - hue2), 360.0 - abs(hue1 - hue2))
            if hue_diff <= 32.0:
                harmony = 0.78 + min(lightness_diff / 140.0, 0.12)
            elif 145.0 <= hue_diff <= 215.0:
                harmony = 0.76 - max(0.0, (delta_e - 85.0) / 300.0)
            else:
                harmony = 0.62 + max(-0.14, (45.0 - abs(delta_e - 42.0)) / 260.0)

        return round(max(0.42, min(0.96, harmony)), 4)

    def _build_pair_feature_builder(self, items: list[dict[str, Any]]) -> PairFeatureBuilder:
        """Register all items that satisfy WARDIQ's verified 1,214-feature contract."""
        builder = PairFeatureBuilder(self.pair_feature_config, split="inference")
        for item in items:
            emb = item.get("clip_embedding")
            emb_ver = item.get("clip_model_version")
            cat = item.get("category")
            if (
                not isinstance(emb, list)
                or len(emb) != 512
                or emb_ver != PINNED_CLIP_VERSION_TAG
                or cat not in PAIR_FEATURE_CATEGORIES
            ):
                continue

            palette_raw = item.get("color_palette") or []
            palette_for_builder: list[dict[str, float]] | None = None
            if palette_raw and 1 <= len(palette_raw) <= 8:
                cleaned = [
                    {
                        "L": float(sw["L"]),
                        "a": float(sw["a"]),
                        "b": float(sw["b"]),
                        "proportion": float(sw["proportion"]),
                    }
                    for sw in palette_raw
                ]
                prop_sum = sum(sw["proportion"] for sw in cleaned)
                if math.isclose(prop_sum, 1.0, abs_tol=0.01):
                    palette_for_builder = cleaned

            raw_color_ver = str(item.get("color_extractor_version") or "wardiq.color.v1")
            # Studio garment-focused extraction delegates CIE LAB K-Means clustering directly to
            # untouched core `wardiq.clothing.color_extraction.extract_palette` (wardiq.color.v1),
            # so map its Studio provenance version to the core LAB_KMeans contract version.
            contract_color_ver = (
                "wardiq.color.v1"
                if (
                    raw_color_ver == "wardiq.color.v1"
                    or raw_color_ver.endswith("+wardiq.color.v1")
                    or raw_color_ver.startswith("studio.garment_color.")
                    or raw_color_ver.startswith("studio.color_manual.")
                )
                else raw_color_ver
            )
            record = {
                "schema_version": "wardiq.pair-feature-item.v1",
                "item_id": item["id"],
                "split": {"target_split": None},
                "category": {
                    "category_schema_version": "1.0.0",
                    "common_category": cat,
                    "mapping_status": "direct",
                },
                "embedding": {
                    "model": PINNED_CLIP_MODEL_ID,
                    "model_version": PINNED_CLIP_REVISION,
                    "dimension": 512,
                    "vector": emb,
                },
                "color": {
                    "model": "LAB_KMeans",
                    "model_version": contract_color_ver,
                    "palette": palette_for_builder,
                },
                "attributes": {
                    "scores": None,
                    "mask": None,
                },
            }
            try:
                builder.add_item(record)
            except ValueError as exc:
                logger.warning("Item %s excluded from 1,214-feature contract: %s", item["id"], exc)
        return builder

    def _build_context_input(self, user_id: str, occasion: str) -> dict[str, Any]:
        fields = STUDIO_OCCASION_TO_CONTEXT.get(occasion, STUDIO_OCCASION_TO_CONTEXT["casual"])
        return {
            "schema_version": "wardiq.context-input.v1",
            "context_id": f"studio_{occasion}_{user_id}",
            "source": "explicit_user",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            **fields,
        }

    def _build_item_context_evidence(
        self, items: list[dict[str, Any]]
    ) -> dict[str, dict[str, Any]]:
        """Map ONLY explicit item style_tags into WARDIQ ContextScorer evidence.

        Items with empty style_tags contribute NO evidence so `ContextScorer`
        returns `None` rather than fabricating context scores from categories.
        """
        evidence: dict[str, dict[str, Any]] = {}
        for item in items:
            tags = item.get("style_tags") or []
            if not tags:
                continue
            occ_vals: set[str] = set()
            form_vals: set[str] = set()
            for tag in tags:
                mapped = STYLE_TAG_TO_CONTEXT_EVIDENCE.get(str(tag))
                if not mapped:
                    continue
                occ_vals.update(mapped.get("occasion", []))
                form_vals.update(mapped.get("formality", []))

            source = (
                "synthetic"
                if item.get("category_source") in {"seeded_demo_copy", "fixture_prepared"}
                else "explicit_user"
            )
            item_ev: dict[str, Any] = {}
            if occ_vals:
                item_ev["occasion"] = {"source": source, "values": sorted(occ_vals)}
            if form_vals:
                item_ev["formality"] = {"source": source, "values": sorted(form_vals)}
            if item_ev:
                evidence[item["id"]] = item_ev
        return evidence

    def _renormalized_rerank_weights(
        self, preference: float | None, context: float | None
    ) -> dict[str, float]:
        raw = [("compatibility", float(self.rerank_config.alpha))]
        if preference is not None:
            raw.append(("preference", float(self.rerank_config.beta)))
        if context is not None:
            raw.append(("context", float(self.rerank_config.gamma)))
        total = sum(w for _, w in raw)
        return {name: round(w / total, 4) for name, w in raw}

    def _build_wardiq_preferences(
        self,
        user_id: str,
        items: list[dict[str, Any]],
        outfits_map: dict[str, list[str]],
        feedback_events: list[dict[str, Any]],
    ) -> tuple[Preferences, dict[str, Any]]:
        item_features: dict[str, list[str]] = {}
        for item in items:
            tokens = [
                f"category:{item['category']}",
                f"color:{item['dominant_color_name'].lower().replace(' ', '_')}",
            ]
            for tag in item.get("style_tags") or []:
                tokens.append(f"attribute:{tag}")
            item_features[item["id"]] = sorted(set(tokens))

        engine = Preferences(
            items=item_features,
            outfits=outfits_map,
            catalog_version="wardiq-studio.v3",
            feature_schema_version="wardiq.studio-features.v1",
        )

        valid_events: list[dict[str, Any]] = []
        for ev in feedback_events:
            target_type = ev["target_type"]
            target_id = ev["target_id"]
            if target_type == "outfit" and target_id not in outfits_map:
                continue
            if target_type == "item" and target_id not in item_features:
                continue
            valid_events.append(
                {
                    "event_id": ev["event_id"],
                    "user_id": user_id,
                    "target_type": target_type,
                    "target_id": target_id,
                    "action": ev["action"],
                    "occurred_at": ev["occurred_at"],
                    "source": ev.get("source", "explicit_user"),
                    "schema_version": FEEDBACK_VERSION,
                }
            )

        pref_profile, _report = engine.build(user_id, valid_events)
        return engine, pref_profile

    def _identify_missing_core_categories(
        self, items: list[dict[str, Any]]
    ) -> tuple[list[str], str]:
        present = {item["category"] for item in items}
        missing: list[str] = []
        if "footwear" not in present:
            missing.append("footwear")
        if "one_piece" not in present:
            if "top" not in present:
                missing.append("top")
            if "bottom" not in present:
                missing.append("bottom")

        if not items:
            return ["top", "bottom", "footwear"], (
                "Your wardrobe is empty. Upload Footwear plus either a Top & Bottom or a "
                "One-Piece / Dress "
                "to unlock your first ranked outfits."
            )

        missing_labels = [CATEGORY_LABELS.get(c, c) for c in missing]
        if "footwear" in missing and (
            "top" in present and "bottom" in present or "one_piece" in present
        ):
            reason = (
                "You have clothing ready to pair, but every WARDIQ outfit template requires "
                "Footwear. "
                "Upload a pair of shoes to generate outfits immediately."
            )
        elif (
            "footwear" in present
            and "top" in present
            and "bottom" not in present
            and "one_piece" not in present
        ):
            reason = (
                "Missing Bottom (or One-Piece / Dress): you already have Tops and Footwear, so "
                "uploading "
                "a Bottom will complete the Top + Bottom + Footwear template."
            )
        elif (
            "footwear" in present
            and "bottom" in present
            and "top" not in present
            and "one_piece" not in present
        ):
            reason = (
                "Missing Top (or One-Piece / Dress): you already have Bottoms and Footwear, so "
                "uploading "
                "a Top will complete the Top + Bottom + Footwear template."
            )
        else:
            joined = ", ".join(missing_labels) if missing_labels else "Footwear, Top, and Bottom"
            reason = (
                f"Cannot form a complete outfit yet. Missing required categories: {joined}. "
                "WARDIQ templates need Footwear + Top + Bottom, or Footwear + One-Piece / Dress."
            )
        return missing, reason

    def _build_outfit_explanation(
        self,
        occasion_label: str,
        compatibility: float,
        compatibility_mode: str,
        context: float | None,
        preference: float | None,
        preference_method: str,
        feedback_action: str | None,
    ) -> str:
        if compatibility_mode == "m3_lr":
            compat_part = f"M3 LR compatibility {round(compatibility * 100)}% (provisional)"
        elif compatibility_mode == "rule_baseline":
            compat_part = f"M3 rule baseline {round(compatibility * 100)}%"
        else:
            compat_part = f"Demo LAB & category pairing {round(compatibility * 100)}%"

        if context is not None:
            ctx_part = f"{occasion_label} context {round(context * 100)}%"
        else:
            ctx_part = f"{occasion_label} context: no explicit tag evidence"

        parts = [compat_part, ctx_part]
        if feedback_action == "like":
            parts.append("boosted by your Like")
        elif feedback_action == "dislike":
            parts.append("penalized by your Dislike")
        elif preference is not None:
            parts.append(f"preference {round(preference * 100)}% ({preference_method})")
        else:
            parts.append("no preference feedback yet")
        return " · ".join(parts)

    def recommend(
        self,
        user_id: str,
        items: list[dict[str, Any]],
        occasion: str,
        feedback_events: list[dict[str, Any]],
        *,
        saved_outfit_map: dict[str, str] | None = None,
        limit: int = 12,
        offset: int = 0,
        view_mode: str = "model_rank",
        anchor_item_id: str | None = None,
        locked_item_ids: list[str] | None = None,
        include_gap: bool = True,
    ) -> RecommendationResponse:
        """Generate ranked outfits and wardrobe gap+WUS suggestions via WARDIQ M3/M4 modules."""
        resolved_view_mode = "more_variety" if view_mode == "more_variety" else "model_rank"
        saved_map = saved_outfit_map or {}
        safe_offset = max(0, int(offset))
        safe_limit = max(1, int(limit))
        item_by_id = {item["id"]: item for item in items}
        occasion_label = OCCASION_LABELS.get(occasion, occasion)
        anchor_item = item_by_id.get(anchor_item_id) if anchor_item_id else None
        resolved_anchor_id = anchor_item["id"] if anchor_item else None
        resolved_anchor_name = anchor_item["name"] if anchor_item else None
        locked_tuple = tuple(sorted(set(locked_item_ids or [])))

        model_cache_ver = (
            f"lr:{(self.m3_lr_sha256 or 'none')[:12]}|"
            f"cand:{self.candidate_rules['config_version']}|"
            f"rerank:{self.rerank_config.config_ref}"
        )
        wardrobe_fp = compute_wardrobe_fingerprint(items)
        feedback_fp = compute_feedback_fingerprint(feedback_events)
        rec_cache_key = (
            user_id,
            wardrobe_fp,
            feedback_fp,
            occasion,
            model_cache_ver,
            resolved_view_mode,
            resolved_anchor_id or "",
            locked_tuple,
            bool(include_gap),
        )

        def _slice_cached_response(cached: dict[str, Any]) -> RecommendationResponse:
            full_list: list[RankedOutfitResponse] = cached["ordered_outfits"]
            page = full_list[safe_offset : safe_offset + safe_limit]
            hydrated_page: list[RankedOutfitResponse] = []
            seen_piece_ids: set[str] = set()
            for idx_in_page, o in enumerate(page, start=safe_offset + 1):
                saved_rec = saved_map.get(o.outfit_id)
                rep_names = [p.name for p in o.pieces if p.id in seen_piece_ids]
                for p in o.pieces:
                    seen_piece_ids.add(p.id)
                hydrated_page.append(
                    o.model_copy(
                        update={
                            "display_rank": idx_in_page,
                            "is_saved": saved_rec is not None,
                            "saved_outfit_record_id": saved_rec,
                            "repeated_garment_names": rep_names,
                        }
                    )
                )

            shown_sets = [{p.id for p in o.pieces} for o in hydrated_page]
            pair_shared: list[int] = []
            pair_jacc: list[float] = []
            for i in range(len(shown_sets)):
                for j in range(i + 1, len(shown_sets)):
                    inter = len(shown_sets[i] & shown_sets[j])
                    union = len(shown_sets[i] | shown_sets[j])
                    pair_shared.append(inter)
                    pair_jacc.append(inter / union if union else 0.0)
            variety_metrics = {
                "unique_outfit_ids": len({o.outfit_id for o in hydrated_page}),
                "unique_garments_shown": len(seen_piece_ids),
                "total_wardrobe_items": len(items),
                "avg_shared_garments_per_pair": round(sum(pair_shared) / len(pair_shared), 2)
                if pair_shared
                else 0.0,
                "avg_jaccard_overlap": round(sum(pair_jacc) / len(pair_jacc), 3)
                if pair_jacc
                else 0.0,
            }
            cov = dict(cached["coverage_meta"])
            eligible_core = max(1, int(cov.get("eligible_core_items", len(items))))
            cov["displayed_covered_items"] = len(seen_piece_ids)
            cov["displayed_coverage_ratio"] = round(len(seen_piece_ids) / eligible_core, 4)
            cov["cache_hit"] = bool(cached.get("_from_cache", False))

            return RecommendationResponse(
                user_id=user_id,
                occasion=occasion,
                occasion_label=occasion_label,
                scoring_label=cached["scoring_label"],
                total_valid_candidates=len(full_list),
                returned_count=len(hydrated_page),
                outfits=hydrated_page,
                gap=cached["gap"],
                empty_reason=cached["empty_reason"],
                missing_categories=cached["missing_categories"],
                pipeline_summary=cached["pipeline_summary"],
                rerank_summary=cached["rerank_summary"],
                display_mode=resolved_view_mode,
                display_mode_label=cached["display_mode_label"],
                display_mode_note=cached["display_mode_note"],
                variety_metrics=variety_metrics,
                anchor_item_id=resolved_anchor_id,
                anchor_item_name=resolved_anchor_name,
                offset=safe_offset,
                has_more=(safe_offset + len(hydrated_page)) < len(full_list),
                coverage_meta=cov,
            )

        cached_hit = self._score_cache.get_rec(rec_cache_key)
        if cached_hit is not None:
            return _slice_cached_response({**cached_hit, "_from_cache": True})

        candidate_items = [
            CandidateItem(
                item_id=item["id"],
                common_category=item["category"],
                mapping_status="direct",
                source_category_id=item["category"],
                source_label=item["name"],
                target_split="inference",
                source_dataset="wardiq_studio_local",
                image_sha256=None,
            )
            for item in items
        ]

        explicit_combos, coverage_meta = build_fair_candidate_combinations(
            items,
            self.candidate_rules,
            max_candidates=250,
            anchor_item_id=resolved_anchor_id,
            locked_item_ids=list(locked_tuple) if locked_tuple else None,
        )

        gen_result = generate_candidates(
            candidate_items,
            rules=self.candidate_rules,
            target_split="inference",
            seed=42,
            max_candidates=250,
            explicit_combinations=explicit_combos,
        )

        pair_builder = self._build_pair_feature_builder(items)
        if include_gap:
            gap_items = items
            if len(items) > 40:
                by_c: dict[str, list[dict[str, Any]]] = {}
                for it in items:
                    by_c.setdefault(it["category"], []).append(it)
                gap_items = [x for pool in by_c.values() for x in pool[:6]]
            gap_suggestion = self.analyze_gaps(user_id=user_id, items=gap_items)
        else:
            gap_suggestion = WardrobeGapSuggestion(
                has_gap=False,
                recommended_category=None,
                headline="Gap analysis deferred",
                plain_explanation="Skipped during controlled outfit scoring.",
                unlocked_combinations=0,
                baseline_combinations=0,
                projected_combinations=0,
                unlocked_templates=[],
                source_label="Deferred",
                source_module="studio.v2_outfit_controls",
            )

        if not gen_result.valid_candidates:
            missing_cats, empty_reason = self._identify_missing_core_categories(items)
            if anchor_item is not None:
                anchor_reason = explain_item_outfit_ineligibility(anchor_item, items)
                if anchor_reason:
                    empty_reason = anchor_reason
            pipeline_summary = self._build_pipeline_summary(
                dominant_pair_mode="m3_lr"
                if (self.m3_lr_active and pair_builder.items)
                else ("rule_baseline" if pair_builder.items else "demo_lab_category")
            )
            return RecommendationResponse(
                user_id=user_id,
                occasion=occasion,
                occasion_label=occasion_label,
                scoring_label=self._scoring_banner_label(
                    "m3_lr" if self.m3_lr_active else "rule_baseline"
                ),
                total_valid_candidates=0,
                returned_count=0,
                outfits=[],
                gap=gap_suggestion,
                empty_reason=empty_reason,
                missing_categories=missing_cats,
                pipeline_summary=pipeline_summary,
                rerank_summary=None,
                anchor_item_id=resolved_anchor_id,
                anchor_item_name=resolved_anchor_name,
                offset=safe_offset,
                has_more=False,
                coverage_meta={
                    **coverage_meta,
                    "displayed_covered_items": 0,
                    "displayed_coverage_ratio": 0.0,
                    "cache_hit": False,
                },
            )

        outfits_map = {cand.outfit_id: list(cand.item_ids) for cand in gen_result.valid_candidates}
        pref_engine, pref_profile = self._build_wardiq_preferences(
            user_id=user_id,
            items=items,
            outfits_map=outfits_map,
            feedback_events=feedback_events,
        )

        latest_outfit_action: dict[str, str] = {}
        for ev in pref_profile.get("latest_events", []):
            if ev["target_type"] == "outfit" and ev["action"] in ("like", "dislike"):
                latest_outfit_action[ev["target_id"]] = ev["action"]

        context_input = self._build_context_input(user_id, occasion)
        item_context_evidence = self._build_item_context_evidence(items)

        candidate_details: dict[str, dict[str, Any]] = {}
        m3_ranked_input: list[RankedOutfit] = []
        pref_score_records: list[dict[str, Any]] = []
        context_score_map: dict[str, float] = {}
        pair_modes_used: set[str] = set()

        for cand in gen_result.valid_candidates:
            pieces_raw = [item_by_id[iid] for iid in cand.item_ids if iid in item_by_id]
            pair_detail_cache: dict[str, PairwiseBreakdown] = {}
            outfit_pair_modes: set[str] = set()

            def prob_fn(left_id: str, right_id: str) -> float:
                left = item_by_id[left_id]
                right = item_by_id[right_id]
                a_id, b_id = (left_id, right_id) if left_id <= right_id else (right_id, left_id)
                a_it, b_it = item_by_id[a_id], item_by_id[b_id]
                pair_cache_key = (
                    a_id,
                    b_id,
                    str(a_it.get("updated_at") or ""),
                    str(b_it.get("updated_at") or ""),
                    str(a_it.get("category") or ""),
                    str(b_it.get("category") or ""),
                    str(a_it.get("dominant_color_hex") or ""),
                    str(b_it.get("dominant_color_hex") or ""),
                    bool(a_id in pair_builder.items and b_id in pair_builder.items),
                    model_cache_ver,
                )
                cached_pair = self._score_cache.get_pair(pair_cache_key)
                if cached_pair is not None:
                    prob, color_harm, cat_rule, mode_used = cached_pair
                    outfit_pair_modes.add(mode_used)
                else:
                    cat_rule = self._category_pair_rule_score(left["category"], right["category"])
                    color_harm = self._lab_color_harmony(
                        left.get("color_palette", []), right.get("color_palette", [])
                    )

                    both_verified_features = (
                        left_id in pair_builder.items and right_id in pair_builder.items
                    )
                    if both_verified_features and self.m3_lr_active:
                        vec = pair_builder.transform_pair(left_id, right_id)
                        prob = float(self._m3_lr_model.predict_proba(vec.reshape(1, -1))[0, 1])
                        mode_used = "m3_lr"
                    elif both_verified_features:
                        vec = pair_builder.transform_pair(left_id, right_id)
                        ps = score_pair_features(
                            feature_names=self.pair_feature_names,
                            feature_values=vec.tolist(),
                        )
                        if ps.score is not None:
                            prob = float(ps.score)
                            mode_used = "rule_baseline"
                        else:
                            prob = (
                                0.58 * color_harm + 0.42 * cat_rule
                                if color_harm is not None
                                else 0.5 * 0.72 + 0.5 * cat_rule
                            )
                            mode_used = "demo_lab_category"
                    else:
                        if color_harm is not None:
                            prob = 0.58 * color_harm + 0.42 * cat_rule
                        else:
                            prob = 0.50 * 0.72 + 0.50 * cat_rule
                        mode_used = "demo_lab_category"

                    prob = round(max(0.0, min(1.0, prob)), 4)
                    outfit_pair_modes.add(mode_used)
                    self._score_cache.set_pair(
                        pair_cache_key, (prob, color_harm, cat_rule, mode_used)
                    )

                pid = f"{left_id}|{right_id}"
                pair_detail_cache[pid] = PairwiseBreakdown(
                    pair_id=pid,
                    left_item_id=left_id,
                    right_item_id=right_id,
                    left_name=left["name"],
                    right_name=right["name"],
                    score=prob,
                    color_harmony=color_harm,
                    category_rule_score=cat_rule,
                )
                return prob

            if self.m3_lr_active and all(iid in pair_builder.items for iid in cand.item_ids):
                model_tag = f"hayat_logistic_regression_v1@{(self.m3_lr_sha256 or 'local')[:12]}"
            elif all(iid in pair_builder.items for iid in cand.item_ids):
                model_tag = "wardiq.compatibility.rule_baseline@v1"
            else:
                model_tag = "demo-lab-category-rules-v1"

            ocs_versions = {
                "model": model_tag,
                "cache": "wardiq-studio-sqlite-v3",
                "config": f"candidate_generation_v1@{self.candidate_rules['config_version']}",
            }

            ocs_items = [{"item_id": p["id"], "category": p["category"]} for p in pieces_raw]
            ocs_res = score_outfit(
                outfit_id=cand.outfit_id,
                items=ocs_items,
                prob_fn=prob_fn,
                relevant_pairs=self.relevant_pairs,
                versions=ocs_versions,
            )
            raw_ocs = ocs_res["ocs"]
            compatibility = round(float(raw_ocs), 4) if raw_ocs is not None else None
            pair_modes_used.update(outfit_pair_modes)

            if "m3_lr" in outfit_pair_modes and len(outfit_pair_modes) == 1:
                outfit_compat_mode = "m3_lr"
            elif (
                "rule_baseline" in outfit_pair_modes
                and "demo_lab_category" not in outfit_pair_modes
            ):
                outfit_compat_mode = "rule_baseline"
            else:
                outfit_compat_mode = "demo_lab_category"

            # Real WARDIQ M4 ContextScorer (preserves None when no explicit item evidence exists)
            ctx_res = self.context_scorer.score(
                outfit_id=cand.outfit_id,
                item_ids=list(cand.item_ids),
                context=context_input,
                item_evidence=item_context_evidence,
            )
            raw_ctx = ctx_res.get("context_score")
            context_val = round(float(raw_ctx), 4) if raw_ctx is not None else None
            if context_val is not None:
                context_score_map[cand.outfit_id] = context_val

            # Real WARDIQ M4 Preferences
            pref_res = pref_engine.score("outfit", cand.outfit_id, pref_profile)
            pref_score_records.append(pref_res)

            pairwise_scores_contract: list[PairwiseScore] = [
                {
                    "left_item_id": str(p["left_item_id"]),
                    "right_item_id": str(p["right_item_id"]),
                    "probability": float(p["probability"]),
                }
                for p in ocs_res["pairs"]
                if p.get("probability") is not None
            ]
            provenance: RunIdentity = {
                "code_revision": "studio-integration",
                "config_ref": (
                    "configs/m3/candidate_generation_v1.json@"
                    f"{self.candidate_rules['config_version']}"
                ),
                "model_version": model_tag,
                "cache_version": "wardiq-studio-sqlite-v3",
            }
            m3_record: RankedOutfit = {
                "schema_version": "wardiq.outfit.v1",
                "outfit_id": cand.outfit_id,
                "item_ids": list(cand.item_ids),
                "structurally_valid": True,
                "rejection_reasons": [],
                "pairwise_scores": pairwise_scores_contract,
                "ocs": compatibility,
                "rank": None,
                "provenance": provenance,
            }
            m3_ranked_input.append(m3_record)

            candidate_details[cand.outfit_id] = {
                "template_id": cand.template_id or "separates_core",
                "pieces_raw": pieces_raw,
                "ocs_res": ocs_res,
                "pair_detail_cache": pair_detail_cache,
                "compat_mode": outfit_compat_mode,
                "context_res": ctx_res,
                "context_val": context_val,
                "pref_res": pref_res,
            }

        # Assign deterministic M3 base ranks (highest OCS first, then outfit_id)
        m3_ranked_input.sort(
            key=lambda r: (
                -(r["ocs"] if r["ocs"] is not None else -1.0),
                r["outfit_id"],
            )
        )
        for m3_rank, record in enumerate(m3_ranked_input, start=1):
            if record["ocs"] is not None:
                record["rank"] = m3_rank

        # Real WARDIQ M4 Personalized Rerank (excludes missing preference/context and renormalizes)
        pref_score_map, profile_version = preferences_from_scores(pref_score_records)
        personalized = wardiq_rerank(
            m3_ranked_input,
            preferences=pref_score_map,
            context=context_score_map,
            profile_version=profile_version,
            context_ref=context_input["context_id"],
            config=self.rerank_config,
        )
        rerank_cmp = compare_rerank(personalized)

        if pair_modes_used == {"m3_lr"}:
            dominant_pair_mode = "m3_lr"
        elif pair_modes_used == {"rule_baseline"}:
            dominant_pair_mode = "rule_baseline"
        elif "m3_lr" in pair_modes_used:
            dominant_pair_mode = "m3_lr_mixed"
        else:
            dominant_pair_mode = "demo_lab_category"

        slot_order = {
            "outerwear": 0,
            "one_piece": 1,
            "top": 1,
            "bottom": 2,
            "footwear": 3,
            "bag": 4,
        }

        pool_cap = len(personalized)
        ranked_pool: list[RankedOutfitResponse] = []
        for entry in personalized:
            if entry["new_rank"] is None or entry["final_score"] is None:
                continue
            oid = entry["original"]["outfit_id"]
            det = candidate_details[oid]
            if resolved_anchor_id and resolved_anchor_id not in [
                p["id"] for p in det["pieces_raw"]
            ]:
                continue
            compatibility = round(float(entry["original"]["ocs"] or 0.0), 4)
            context_val = entry["context_score"]
            preference = (
                round(float(entry["preference_score"]), 4)
                if entry["preference_score"] is not None
                else None
            )
            final_score = round(float(entry["final_score"]), 4)
            pref_method = str(det["pref_res"]["method"])
            feedback_action = latest_outfit_action.get(oid)
            compat_mode = det["compat_mode"]

            if compat_mode == "m3_lr":
                compat_source = (
                    f"Connected (Provisional M3 LR): pair_features_v1 + logistic_regression.joblib "
                    f"via wardiq.compatibility.ocs v{OCS_CONTRACT_VERSION}"
                )
            elif compat_mode == "rule_baseline":
                compat_source = (
                    f"Connected: wardiq.compatibility.rule_baseline + pair_features_v1 "
                    f"via wardiq.compatibility.ocs v{OCS_CONTRACT_VERSION}"
                )
            else:
                compat_source = (
                    f"Demo fallback (LAB + rules; missing CLIP embedding) "
                    f"via wardiq.compatibility.ocs v{OCS_CONTRACT_VERSION}"
                )

            ctx_status = str(det["context_res"].get("status", "unavailable"))
            ctx_source = f"Connected: wardiq.personalization.context ({self.context_config_ref})"
            weights_used = self._renormalized_rerank_weights(preference, context_val)
            ordered_pieces = sorted(
                det["pieces_raw"],
                key=lambda p: (slot_order.get(p["category"], 9), p["id"]),
            )
            saved_record_id = saved_map.get(oid)
            model_rank_num = int(entry["new_rank"])

            ranked_pool.append(
                RankedOutfitResponse(
                    outfit_id=oid,
                    rank=model_rank_num,
                    model_rank=model_rank_num,
                    display_rank=model_rank_num,
                    template_id=det["template_id"],
                    pieces=[
                        OutfitPiece(
                            id=p["id"],
                            name=p["name"],
                            category=p["category"],
                            photo_url=p["photo_url"],
                            dominant_color_name=p["dominant_color_name"],
                            dominant_color_hex=p["dominant_color_hex"],
                            missing_from_wardrobe=False,
                        )
                        for p in ordered_pieces
                    ],
                    scores=ScoreBreakdown(
                        compatibility=compatibility,
                        compatibility_source=compat_source,
                        context=context_val,
                        context_source=ctx_source,
                        context_status=ctx_status,
                        preference=preference,
                        preference_method=pref_method,
                        preference_source="Connected: wardiq.personalization.preferences",
                        final=final_score,
                        final_source=(
                            "Connected: wardiq.personalization.rerank "
                            f"({self.rerank_config.config_ref})"
                        ),
                        weights_used=weights_used,
                    ),
                    feedback_action=feedback_action,
                    is_saved=saved_record_id is not None,
                    saved_outfit_record_id=saved_record_id,
                    pairwise=[
                        det["pair_detail_cache"][p["pair_id"]]
                        for p in det["ocs_res"]["pairs"]
                        if p["pair_id"] in det["pair_detail_cache"]
                    ],
                    explanation=self._build_outfit_explanation(
                        occasion_label=occasion_label,
                        compatibility=compatibility,
                        compatibility_mode=compat_mode,
                        context=context_val,
                        preference=preference,
                        preference_method=pref_method,
                        feedback_action=feedback_action,
                    ),
                )
            )
            if len(ranked_pool) >= pool_cap:
                break

        if resolved_view_mode == "more_variety" and len(ranked_pool) > 1:
            variety_budget = min(len(ranked_pool), max(safe_offset + safe_limit, 60))
            selected: list[RankedOutfitResponse] = [ranked_pool[0]]
            remaining: list[RankedOutfitResponse] = list(ranked_pool[1:])
            piece_counts: dict[str, int] = {}
            for p in ranked_pool[0].pieces:
                piece_counts[p.id] = piece_counts.get(p.id, 0) + 1
            selected_sets: list[set[str]] = [{p.id for p in ranked_pool[0].pieces}]

            while remaining and len(selected) < variety_budget:
                best_idx = 0
                best_key: tuple[float, int, str] | None = None
                for idx, cand_outfit in enumerate(remaining):
                    c_set = {p.id for p in cand_outfit.pieces}
                    max_jacc = max(
                        (len(c_set & s) / len(c_set | s)) if (c_set | s) else 0.0
                        for s in selected_sets
                    )
                    avg_repeat = (
                        sum(piece_counts.get(pid, 0) for pid in c_set) / len(c_set)
                        if c_set
                        else 0.0
                    )
                    # Studio-only display heuristic: balance untouched ML final score against
                    # garment repetition
                    display_obj = (
                        float(cand_outfit.scores.final) - (0.16 * max_jacc) - (0.05 * avg_repeat)
                    )
                    cand_key = (-display_obj, cand_outfit.rank, cand_outfit.outfit_id)
                    if best_key is None or cand_key < best_key:
                        best_key = cand_key
                        best_idx = idx
                picked = remaining.pop(best_idx)
                selected.append(picked)
                picked_set = {p.id for p in picked.pieces}
                selected_sets.append(picked_set)
                for pid in picked_set:
                    piece_counts[pid] = piece_counts.get(pid, 0) + 1
            ordered_outfits = selected + remaining
        else:
            ordered_outfits = ranked_pool

        if resolved_view_mode == "more_variety":
            display_mode_label = "More variety (Studio display order)"
            display_mode_note = (
                "Studio-only display heuristic selecting from valid WARDIQ M3/M4 candidates to "
                "reduce repeated "
                "garments across consecutive cards. Original ML model ranks and scores remain "
                "unchanged."
            )
        else:
            display_mode_label = "WARDIQ Model Rank (M3/M4)"
            display_mode_note = (
                "Exact WARDIQ M4 rerank order (0.6 compatibility / 0.3 preference / 0.1 context, "
                "renormalized "
                "when signals are null). High-scoring anchor garments may appear in multiple "
                "valid combinations."
            )

        pipeline_summary = self._build_pipeline_summary(dominant_pair_mode=dominant_pair_mode)
        rerank_summary = {
            "rerank_config_ref": self.rerank_config.config_ref,
            "profile_version": profile_version,
            "context_ref": context_input["context_id"],
            "pairwise_scorer": dominant_pair_mode,
            "m3_lr_sha256": self.m3_lr_sha256,
            "compared_candidates": len(personalized),
            "spearman_vs_m3": rerank_cmp.get("spearman"),
            "top_overlap_vs_m3": rerank_cmp.get("top_k_overlap"),
        }

        cache_payload = {
            "ordered_outfits": ordered_outfits,
            "scoring_label": self._scoring_banner_label(dominant_pair_mode),
            "gap": gap_suggestion,
            "empty_reason": None,
            "missing_categories": [],
            "pipeline_summary": pipeline_summary,
            "rerank_summary": rerank_summary,
            "display_mode_label": display_mode_label,
            "display_mode_note": display_mode_note,
            "coverage_meta": coverage_meta,
            "_from_cache": False,
        }
        self._score_cache.set_rec(user_id, rec_cache_key, cache_payload)
        return _slice_cached_response(cache_payload)

    def pick_today_outfit(
        self,
        *,
        user_id: str,
        items: list[dict[str, Any]],
        occasion: str,
        feedback_events: list[dict[str, Any]],
        saved_outfit_map: dict[str, str] | None = None,
        weather: str | None = None,
        recent_outfit_ids: list[str] | None = None,
        exclude_outfit_ids: list[str] | None = None,
        worn_today_outfit_id: str | None = None,
        avoided_colors: list[str] | None = None,
    ) -> TodayOutfitResponse:
        """Select a fresh daily outfit from valid WARDIQ M3/M4 candidates
        without mutating ML scores.
        """
        occasion_label = OCCASION_LABELS.get(occasion, occasion)
        rec = self.recommend(
            user_id=user_id,
            items=items,
            occasion=occasion,
            feedback_events=feedback_events,
            saved_outfit_map=saved_outfit_map,
            limit=60,
            view_mode="model_rank",
        )
        candidates = rec.outfits
        if not candidates:
            return TodayOutfitResponse(
                outfit=None,
                occasion=occasion,
                occasion_label=occasion_label,
                weather=weather,
                reason=rec.empty_reason
                or (
                    "Add Footwear plus either a Top & Bottom or a One-Piece / Dress "
                    "to generate today's outfit."
                ),
                weather_note=None,
                avoided_recent_count=0,
                total_candidates=0,
                pool_exhausted=False,
                already_worn_today=False,
            )

        item_by_id = {it["id"]: it for it in items}
        recent_set = set(recent_outfit_ids or [])
        exclude_set = set(exclude_outfit_ids or [])
        avoided_lower = {c.strip().lower() for c in (avoided_colors or []) if c.strip()}

        tagged_item_count = sum(1 for it in items if it.get("season_tags"))
        weather_note: str | None = None
        if weather:
            if tagged_item_count == 0:
                weather_note = (
                    f"Weather set to {weather.title()}, but none of your garments have season "
                    "tags yet — "
                    "add Warm/Mild/Cool/Rainy tags in Wardrobe to filter by weather."
                )
            else:
                weather_note = (
                    f"Prioritizing garments tagged for {weather.title()} weather "
                    f"({tagged_item_count}/{len(items)} items tagged)."
                )

        def _weather_match_ratio(outfit: RankedOutfitResponse) -> float | None:
            if not weather or tagged_item_count == 0:
                return None
            tagged_pieces = [
                item_by_id[p.id]
                for p in outfit.pieces
                if p.id in item_by_id and item_by_id[p.id].get("season_tags")
            ]
            if not tagged_pieces:
                return None
            matches = sum(1 for it in tagged_pieces if weather in (it.get("season_tags") or []))
            return matches / len(tagged_pieces)

        def _avoided_color_hits(outfit: RankedOutfitResponse) -> int:
            if not avoided_lower:
                return 0
            return sum(1 for p in outfit.pieces if p.dominant_color_name.lower() in avoided_lower)

        fresh = [
            o
            for o in candidates
            if o.outfit_id not in exclude_set and o.outfit_id not in recent_set
        ]
        pool_exhausted = False
        used_pool = fresh
        if not used_pool:
            not_excluded = [o for o in candidates if o.outfit_id not in exclude_set]
            if not_excluded:
                used_pool = not_excluded
                pool_exhausted = len(recent_set) > 0
            else:
                used_pool = candidates
                pool_exhausted = True

        def _daily_sort_key(o: RankedOutfitResponse) -> tuple[float, int, str]:
            w_ratio = _weather_match_ratio(o)
            w_bonus = (0.14 * w_ratio) if w_ratio is not None else 0.0
            c_penalty = 0.08 * _avoided_color_hits(o)
            score = float(o.scores.final) + w_bonus - c_penalty
            return (-score, o.rank, o.outfit_id)

        picked = min(used_pool, key=_daily_sort_key)
        picked_weather = _weather_match_ratio(picked)
        avoided_recent_count = sum(1 for o in candidates if o.outfit_id in recent_set)

        reason_parts = [
            f"Picked WARDIQ Model Rank #{picked.model_rank or picked.rank} "
            f"({round(picked.scores.final * 100)}%)"
        ]
        if avoided_recent_count > 0 and picked.outfit_id not in recent_set:
            reason_parts.append(
                f"skips {avoided_recent_count} recently worn "
                f"look{'s' if avoided_recent_count != 1 else ''}"
            )
        elif pool_exhausted:
            reason_parts.append("cycled through all fresh looks for this occasion")
        if weather and picked_weather is not None:
            reason_parts.append(f"{round(picked_weather * 100)}% {weather} weather tag match")
        if avoided_lower and _avoided_color_hits(picked) == 0:
            reason_parts.append("respects avoided-color preferences")

        return TodayOutfitResponse(
            outfit=picked,
            occasion=occasion,
            occasion_label=occasion_label,
            weather=weather,
            reason=" · ".join(reason_parts) + ".",
            weather_note=weather_note,
            avoided_recent_count=avoided_recent_count,
            total_candidates=len(candidates),
            pool_exhausted=pool_exhausted,
            already_worn_today=(worn_today_outfit_id == picked.outfit_id),
        )

    def plan_trip_capsule(
        self,
        *,
        user_id: str,
        items: list[dict[str, Any]],
        days: int,
        occasions: list[str],
        feedback_events: list[dict[str, Any]],
        saved_outfit_map: dict[str, str] | None = None,
        weather: str | None = None,
        avoided_colors: list[str] | None = None,
    ) -> TripPlanResponse:
        """Build a minimal mix-and-match packing capsule from valid WARDIQ M3/M4 outfits."""
        valid_occs = [o for o in occasions if o in OCCASION_LABELS] or ["smart_casual"]
        item_by_id = {it["id"]: it for it in items}
        avoided_lower = {c.strip().lower() for c in (avoided_colors or []) if c.strip()}

        pools: dict[str, list[RankedOutfitResponse]] = {}
        for occ in dict.fromkeys(valid_occs):
            rec = self.recommend(
                user_id=user_id,
                items=items,
                occasion=occ,
                feedback_events=feedback_events,
                saved_outfit_map=saved_outfit_map,
                limit=40,
                view_mode="model_rank",
            )
            pools[occ] = rec.outfits

        packed_ids: set[str] = set()
        used_outfit_ids: set[str] = set()
        daily_plan: list[TripDayPlan] = []
        missing_days = 0

        for day_idx in range(days):
            day_occ = valid_occs[day_idx % len(valid_occs)]
            pool = pools.get(day_occ) or []
            if not pool:
                missing_days += 1
                continue

            unused = [o for o in pool if o.outfit_id not in used_outfit_ids]
            candidates = unused if unused else pool

            def _capsule_key(o: RankedOutfitResponse) -> tuple[float, int, str]:
                piece_ids = {p.id for p in o.pieces}
                new_items = len(piece_ids - packed_ids)
                w_bonus = 0.0
                if weather:
                    tagged = [
                        item_by_id[pid]
                        for pid in piece_ids
                        if pid in item_by_id and item_by_id[pid].get("season_tags")
                    ]
                    if tagged:
                        w_bonus = 0.10 * (
                            sum(1 for it in tagged if weather in (it.get("season_tags") or []))
                            / len(tagged)
                        )
                c_pen = 0.06 * sum(
                    1 for p in o.pieces if p.dominant_color_name.lower() in avoided_lower
                )
                obj = float(o.scores.final) + w_bonus - (0.09 * new_items) - c_pen
                return (-obj, o.rank, o.outfit_id)

            chosen = min(candidates, key=_capsule_key)
            used_outfit_ids.add(chosen.outfit_id)
            for p in chosen.pieces:
                packed_ids.add(p.id)
            daily_plan.append(
                TripDayPlan(
                    day=day_idx + 1,
                    occasion=day_occ,
                    occasion_label=OCCASION_LABELS.get(day_occ, day_occ),
                    outfit=chosen,
                )
            )

        category_order = {
            "outerwear": 0,
            "one_piece": 1,
            "top": 2,
            "bottom": 3,
            "footwear": 4,
            "bag": 5,
        }
        packing_items = [GarmentItem(**item_by_id[pid]) for pid in packed_ids if pid in item_by_id]
        packing_items.sort(key=lambda it: (category_order.get(it.category, 9), it.name.lower()))

        total_piece_slots = sum(len(d.outfit.pieces) for d in daily_plan)
        reuse_ratio = round(total_piece_slots / len(packing_items), 2) if packing_items else 0.0
        unique_looks = len(used_outfit_ids)

        if not daily_plan:
            coverage_note = "Not enough compatible garments to assemble a trip capsule yet."
            missing_note = (
                "Upload Footwear plus either a Top & Bottom or a One-Piece / Dress first."
            )
        else:
            coverage_note = (
                f"Pack {len(packing_items)} versatile "
                f"piece{'s' if len(packing_items) != 1 else ''} "
                f"for {len(daily_plan)} day{'s' if len(daily_plan) != 1 else ''} "
                f"({unique_looks} distinct outfit{'s' if unique_looks != 1 else ''}, "
                f"{reuse_ratio}× average piece reuse)."
            )
            missing_note = (
                f"{missing_days} day(s) could not be planned due to missing outfit combinations."
                if missing_days > 0
                else (
                    "Some outfits repeat across days because your wardrobe has fewer distinct "
                    "valid looks than trip days."
                    if unique_looks < len(daily_plan)
                    else None
                )
            )

        return TripPlanResponse(
            days=days,
            weather=weather,
            packing_items=packing_items,
            daily_plan=daily_plan,
            total_packing_items=len(packing_items),
            total_outfits_planned=len(daily_plan),
            reuse_ratio=reuse_ratio,
            coverage_note=coverage_note,
            missing_note=missing_note,
        )

    def _scoring_banner_label(self, pair_mode: str) -> str:
        if pair_mode == "m3_lr":
            return (
                "Connected: WARDIQ M3 (Provisional LR + OCS) & "
                "M4 (Preferences, Context, Rerank, Gaps & WUS)"
            )
        if pair_mode == "rule_baseline":
            return (
                "Connected: WARDIQ M3 (Rule Baseline + OCS) & "
                "M4 (Preferences, Context, Rerank, Gaps & WUS)"
            )
        if pair_mode == "m3_lr_mixed":
            return (
                "Hybrid: WARDIQ M3/M4 Pipeline + Demo Pairwise Fallback "
                "for items without CLIP embeddings"
            )
        return (
            "Hybrid: WARDIQ M3/M4 Pipeline + Demo Pairwise Fallback (CLIP embeddings unavailable)"
        )

    def _build_pipeline_summary(self, *, dominant_pair_mode: str) -> dict[str, str]:
        if dominant_pair_mode == "m3_lr":
            pair_desc = (
                f"Connected (Provisional M3 LR): wardiq.compatibility.pair_features + "
                f"logistic_regression.joblib (sha256={(self.m3_lr_sha256 or '')[:12]})"
            )
        elif dominant_pair_mode == "rule_baseline":
            pair_desc = "Connected: wardiq.compatibility.rule_baseline (pair_features_v1)"
        elif dominant_pair_mode == "m3_lr_mixed":
            pair_desc = (
                "Mixed: Provisional M3 LR on CLIP-embedded items + Demo fallback on legacy items"
            )
        else:
            pair_desc = "Demo fallback (LAB color harmony + WARDIQ category rules)"

        return {
            "candidate_generation": "Connected: wardiq.compatibility.candidate_generator",
            "compatibility_aggregation": (
                f"Connected: wardiq.compatibility.ocs (v{OCS_CONTRACT_VERSION})"
            ),
            "pairwise_scoring": pair_desc,
            "context_scoring": (
                f"Connected: wardiq.personalization.context ({self.context_config_ref})"
            ),
            "preference_scoring": (
                f"Connected: wardiq.personalization.preferences ({FEEDBACK_VERSION})"
            ),
            "reranking": (
                f"Connected: wardiq.personalization.rerank ({self.rerank_config.config_ref})"
            ),
            "gap_analysis": "Connected: wardiq.personalization.gap_analysis",
            "wus_scoring": (
                "Connected: wardiq.personalization.wus_integration "
                f"(configs/m4/wus.json@{self.wus_config['config_version']})"
            ),
        }

    def analyze_gaps(self, user_id: str, items: list[dict[str, Any]]) -> WardrobeGapSuggestion:
        """Run real `wardiq.personalization.gap_analysis` and
        `wardiq.personalization.wus_integration`.
        """
        wardrobe_items = [
            CandidateItem(
                item_id=item["id"],
                common_category=item["category"],
                mapping_status="direct",
                source_category_id=item["category"],
                source_label=item["name"],
                target_split="inference",
                source_dataset="wardiq_studio_local",
                image_sha256=None,
            )
            for item in items
        ]

        wardrobe_embeddings = {
            item["id"]: item["clip_embedding"]
            for item in items
            if isinstance(item.get("clip_embedding"), list) and len(item["clip_embedding"]) == 512
        }

        gap_result = analyze_wardrobe_gaps(
            wardrobe_items,
            candidate_pool=None,  # Core creates and marks synthetic missing-category candidates.
            item_embeddings=wardrobe_embeddings or None,
            item_attributes=None,
            wardrobe_ref=f"user:{user_id}",
            gap_config=self.gap_config,
            m3_rules=self.candidate_rules,
            seed=42,
            max_candidates=250,
        )

        # Bridge gap analysis outputs into WARDIQ's WUS contract (missing evidence stays None)
        gap_payload = gap_result.to_dict()
        wus_bundle = score_gap_candidates(
            gap_payload,
            config=self.wus_config,
        )
        wus_by_candidate_id = {
            rec["candidate_item_id"]: rec for rec in wus_bundle.get("records", [])
        }
        product_records = build_product_matching_records(
            gap_payload, wus_records=wus_bundle["records"]
        )
        wus_config_ref = str(wus_bundle["config_ref"])

        baseline = gap_result.baseline_useful_combinations

        if gap_result.ranked_gaps:
            top_gap = gap_result.ranked_gaps[0]
            top_wus = wus_by_candidate_id.get(top_gap.candidate_item_id, {})
            cat = top_gap.candidate_category
            friendly = GAP_FRIENDLY_NAMES.get(cat, f"a new {cat}")
            unlocked = top_gap.evidence.incremental_useful_combinations
            templates = [TEMPLATE_LABELS.get(t, t) for t in top_gap.evidence.unlocked_templates]
            existing_count = top_gap.redundancy.existing_category_count

            if existing_count == 0:
                status_phrase = (
                    f"You currently have no {CATEGORY_LABELS.get(cat, cat).lower()} in this "
                    "wardrobe."
                )
            else:
                status_phrase = (
                    f"You currently have {existing_count} {CATEGORY_LABELS.get(cat, cat).lower()} "
                    "item(s), "
                    "below the redundancy limit."
                )

            template_phrase = f" across {', '.join(templates)}" if templates else ""
            wus_val = top_wus.get("wus")
            wus_phrase = (
                f" Provisional WUS score: {wus_val:.3f} ({top_wus.get('wus_status', 'partial')}, "
                "starting weights)."
                if isinstance(wus_val, (int, float))
                else ""
            )
            plain_explanation = (
                f"{status_phrase} Simulating {friendly} (synthetic category candidate, not a real "
                "retail product) "
                f"unlocks {unlocked} new valid outfit "
                f"combination{'s' if unlocked != 1 else ''}{template_phrase}, "
                f"growing your wardrobe from {baseline} to {baseline + unlocked} complete "
                f"outfits.{wus_phrase}"
            )

            alternatives = []
            for alt in gap_result.ranked_gaps[1:3]:
                alt_wus = wus_by_candidate_id.get(alt.candidate_item_id, {})
                alternatives.append(
                    {
                        "category": alt.candidate_category,
                        "label": CATEGORY_LABELS.get(
                            alt.candidate_category, alt.candidate_category
                        ),
                        "unlocked_combinations": alt.evidence.incremental_useful_combinations,
                        "gap_score": alt.gap_score,
                        "existing_count": alt.redundancy.existing_category_count,
                        "wus_score": round(float(alt_wus["wus"]), 4)
                        if isinstance(alt_wus.get("wus"), (int, float))
                        else None,
                    }
                )

            existing_colors = [
                str(it.get("dominant_color_name", "")).strip()
                for it in items
                if it.get("dominant_color_name")
            ]
            neutral_palette = ["Black", "Navy", "Charcoal", "Beige", "White", "Cream"]
            color_counts: dict[str, int] = {}
            for col in existing_colors:
                color_counts[col] = color_counts.get(col, 0) + 1
            underrepresented_neutrals = [c for c in neutral_palette if color_counts.get(c, 0) <= 1][
                :3
            ]
            recommended_colors = underrepresented_neutrals or ["Black", "Navy", "Beige"]
            pairing_insight = (
                f"Versatile tones ({', '.join(recommended_colors)}) complement your "
                f"{len(items)}-piece "
                f"wardrobe's CIE LAB palette and maximize reuse across the {unlocked} newly "
                "unlocked combinations "
                "(heuristic palette guidance, not a live retail product search)."
            )

            return WardrobeGapSuggestion(
                has_gap=True,
                recommended_category=cat,
                headline=f"Add {CATEGORY_LABELS.get(cat, cat)}",
                plain_explanation=plain_explanation,
                unlocked_combinations=unlocked,
                baseline_combinations=baseline,
                projected_combinations=baseline + unlocked,
                unlocked_templates=templates,
                gap_score=top_gap.gap_score,
                redundancy_score=top_gap.redundancy.redundancy_score,
                wus_score=round(float(wus_val), 4) if isinstance(wus_val, (int, float)) else None,
                wus_status=top_wus.get("wus_status"),
                wus_improves=top_wus.get("wus_improves"),
                wus_config_ref=top_wus.get("config_ref", wus_config_ref),
                wus_components={
                    k: round(float(v), 4) for k, v in (top_wus.get("wus_components") or {}).items()
                },
                wus_contributions={
                    k: round(float(v), 4)
                    for k, v in (top_wus.get("wus_contributions") or {}).items()
                },
                wus_missing=list(top_wus.get("wus_missing") or []),
                source_label="Connected: WARDIQ M4 Gap Analysis + WUS",
                source_module=(
                    "wardiq.personalization.gap_analysis + wardiq.personalization.wus_integration"
                ),
                alternative_gaps=alternatives,
                product_matching_records=product_records,
                recommended_colors=recommended_colors,
                pairing_insight=pairing_insight,
            )

        present = {item["category"] for item in items}
        if "footwear" not in present:
            headline = "Start by adding Footwear"
            explanation = (
                "Every WARDIQ outfit template requires footwear. Add shoes first, then pair them "
                "with "
                "a dress (one-piece) or a top and bottom."
            )
            rec_cat = "footwear"
        elif "top" not in present and "one_piece" not in present:
            headline = "Add a Top or One-Piece"
            explanation = (
                "Add a one-piece dress to unlock instant outfits with your footwear, or add a top "
                "and bottom."
            )
            rec_cat = "one_piece"
        elif "bottom" not in present and "one_piece" not in present:
            headline = "Add a Bottom"
            explanation = "Add trousers, jeans, or a skirt to pair with your tops and footwear."
            rec_cat = "bottom"
        else:
            headline = "Well-balanced core categories"
            explanation = (
                f"Your wardrobe already generates {baseline} valid outfit combinations and every "
                "core "
                "template category has reached the redundancy threshold (3+ items)."
            )
            rec_cat = None

        return WardrobeGapSuggestion(
            has_gap=rec_cat is not None,
            recommended_category=rec_cat,
            headline=headline,
            plain_explanation=explanation,
            unlocked_combinations=0,
            baseline_combinations=baseline,
            projected_combinations=baseline,
            unlocked_templates=[],
            gap_score=None,
            redundancy_score=None,
            wus_score=None,
            wus_status="unscorable",
            wus_improves=None,
            wus_config_ref=wus_config_ref,
            wus_components={},
            wus_contributions={},
            wus_missing=[],
            source_label="Connected: WARDIQ M4 Gap Analysis + WUS",
            source_module=(
                "wardiq.personalization.gap_analysis + wardiq.personalization.wus_integration"
            ),
            alternative_gaps=[],
        )

    def get_project_status(
        self,
        counts: dict[str, int],
        *,
        storage_backend: str = STORAGE_BACKEND,
        schema_version: int = 3,
    ) -> ProjectStatusResponse:
        capabilities: list[CapabilityStatusItem] = [
            CapabilityStatusItem(
                id="m2_color",
                milestone="M2",
                name="Garment-Focused CIE LAB Color Extraction",
                status="connected_wardiq",
                status_label="Rule-based + Studio localization",
                mode_tag="rule_based",
                module_or_provider=(
                    "wardiq.clothing.color_extraction.extract_palette + "
                    "studio.ml_extensions.garment_color"
                ),
                detail=(
                    "Isolates the target garment via optional CPU SegFormer garment parsing "
                    "(mattmdjaga/segformer_b2_clothes, non-commercial research weights, local "
                    "cache fallback to border_foreground_v1) or user region/crop before running "
                    "untouched WARDIQ CIE LAB D65/2° extraction."
                ),
            ),
            CapabilityStatusItem(
                id="m2_garment_clip",
                milestone="M2",
                name="Garment Screening & Pinned CLIP 512-d Embeddings",
                status="connected_wardiq"
                if self._garment_detector.is_available
                else "waiting_artifact",
                status_label=(
                    "Trained (zero-shot CLIP)"
                    if self._garment_detector.is_available
                    else "Unavailable (model missing)"
                ),
                mode_tag="trained_provisional"
                if self._garment_detector.is_available
                else "unavailable",
                module_or_provider=(
                    "wardiq.representation.clip_embeddings "
                    f"({self._garment_detector.source_description})"
                ),
                detail=(
                    "Screens uploads and extracts L2-normalized float32 512-d embeddings using "
                    "pinned "
                    f"{PINNED_CLIP_MODEL_ID}@{PINNED_CLIP_REVISION[:12]} for pair_features_v1. "
                    "Garment screening rejects < 35% confidence, marks 35%–72% as uncertain "
                    "(asking for a clearer photo), "
                    "and accepts >= 72% with manual category confirmation; cluttered backgrounds, "
                    "folded clothes, or dim lighting can still yield uncertain results."
                ),
            ),
            CapabilityStatusItem(
                id="m3_candidates",
                milestone="M3",
                name="Candidate Generation & Structural Rules",
                status="connected_wardiq",
                status_label="Rule-based",
                mode_tag="rule_based",
                module_or_provider=(
                    "wardiq.compatibility.candidate_generator + "
                    "configs/m3/candidate_generation_v1.json"
                ),
                detail=(
                    "Generates structurally valid outfit templates, enforces mutual exclusions, "
                    "and computes deterministic SHA-256 outfit IDs."
                ),
            ),
            CapabilityStatusItem(
                id="m3_pairwise",
                milestone="M3",
                name="Pairwise Compatibility Scoring C(i, j)",
                status="connected_wardiq"
                if self.m3_lr_active
                else ("connected_wardiq" if self._garment_detector.is_available else "demo_rules"),
                status_label=(
                    "Trained (provisional, uncalibrated)"
                    if self.m3_lr_active
                    else (
                        "Rule-based (WARDIQ baseline)"
                        if self._garment_detector.is_available
                        else "Demo fallback"
                    )
                ),
                mode_tag=(
                    "trained_provisional"
                    if self.m3_lr_active
                    else ("rule_based" if self._garment_detector.is_available else "demo_fallback")
                ),
                module_or_provider=(
                    "wardiq.compatibility.pair_features (1,214-d) + logistic_regression.joblib "
                    f"(sha256={(self.m3_lr_sha256 or '')[:12]})"
                    if self.m3_lr_active
                    else "wardiq.compatibility.pair_features + wardiq.compatibility.rule_baseline"
                ),
                detail=(
                    self.m3_lr_note
                    if self.m3_lr_active
                    else (
                        "Scores CLIP-embedded garments using WARDIQ pair_features_v1 + "
                        "rule_baseline; "
                        "falls back to LAB+category demo rules only for items missing CLIP "
                        "embeddings."
                    )
                ),
            ),
            CapabilityStatusItem(
                id="m3_ocs",
                milestone="M3",
                name="Outfit Compatibility Score (OCS) Aggregation",
                status="connected_wardiq",
                status_label="Rule-based",
                mode_tag="rule_based",
                module_or_provider=(
                    f"wardiq.compatibility.ocs.score_outfit (contract v{OCS_CONTRACT_VERSION})"
                ),
                detail=(
                    "Aggregates pairwise compatibility scores across relevant category pairs "
                    "without silently dropping failures."
                ),
            ),
            CapabilityStatusItem(
                id="m4_preferences",
                milestone="M4",
                name="Explicit Feedback & Preference Profile",
                status="connected_wardiq",
                status_label="Rule-based (explicit feedback)",
                mode_tag="rule_based",
                module_or_provider=(
                    f"wardiq.personalization.preferences.Preferences ({FEEDBACK_VERSION})"
                ),
                detail=(
                    "Rebuilds per-user preferences from persisted Like/Dislike/Clear events "
                    "and returns explicit null (None) when no evidence exists."
                ),
            ),
            CapabilityStatusItem(
                id="m4_context",
                milestone="M4",
                name="Evidence-Based Context / Occasion Scoring",
                status="connected_wardiq",
                status_label="Rule-based (explicit tags)",
                mode_tag="rule_based",
                module_or_provider=(
                    f"wardiq.personalization.context.ContextScorer ({self.context_config_ref})"
                ),
                detail=(
                    "Evaluates occasion and formality fit strictly from explicit garment style "
                    "tags; "
                    "returns explicit null (None) whenever no evidence exists."
                ),
            ),
            CapabilityStatusItem(
                id="m4_rerank",
                milestone="M4",
                name="Personalized Outfit Reranking",
                status="connected_wardiq",
                status_label="Rule-based (provisional weights)",
                mode_tag="rule_based",
                module_or_provider=(
                    f"wardiq.personalization.rerank.rerank ({self.rerank_config.config_ref})"
                ),
                detail=(
                    "Combines M3 OCS, Preferences, and Context using configs/m4/rerank_v1.json "
                    "(0.6/0.3/0.1), "
                    "excluding missing scores and renormalizing weights without imputation."
                ),
            ),
            CapabilityStatusItem(
                id="m4_gap_wus",
                milestone="M4",
                name="Wardrobe Gap Analysis & WUS Utility Scoring",
                status="connected_wardiq",
                status_label="Rule-based (provisional WUS, synthetic gaps)",
                mode_tag="rule_based",
                module_or_provider=(
                    f"wardiq.personalization.gap_analysis + wardiq.personalization.wus_integration "
                    f"(configs/m4/wus.json@{self.wus_config['config_version']})"
                ),
                detail=(
                    "Simulates synthetic category candidates (not real retail products), assesses "
                    "category/embedding redundancy, "
                    "computes unlocked outfit counts, and emits missing-evidence-safe WUS records "
                    "using provisional starting weights."
                ),
            ),
            CapabilityStatusItem(
                id="m3_legacy_fallback",
                milestone="M3",
                name="Legacy Unembedded-Item Pairwise Fallback",
                status="demo_rules",
                status_label="Demo fallback (when CLIP absent)",
                mode_tag="demo_fallback",
                module_or_provider=(
                    "studio/backend/app/pipeline_adapter.py (LAB harmony + WARDIQ category rules)"
                ),
                detail=(
                    "Used only for legacy or unembedded garments lacking a verified 512-d CLIP "
                    "vector; "
                    "newly uploaded and seeded garments with CLIP vectors use pair_features_v1."
                ),
            ),
            CapabilityStatusItem(
                id="m2_category_ckpt",
                milestone="M2",
                name="Garment Category Classifier (ResNet-50)",
                status="connected_wardiq"
                if self.category_checkpoint_active
                else "waiting_artifact",
                status_label=(
                    "Trained (ResNet-50 + manual confirm)"
                    if self.category_checkpoint_active
                    else "Manual confirmation (model unavailable)"
                ),
                mode_tag="trained_provisional" if self.category_checkpoint_active else "manual",
                module_or_provider=(
                    "wardiq.clothing.resnet_category (env: WARDIQ_CATEGORY_CHECKPOINT)"
                ),
                detail=self.category_checkpoint_note,
            ),
            CapabilityStatusItem(
                id="m2_attributes_ckpt",
                milestone="M2",
                name="Garment Attribute Predictor (Fashionpedia 35-attr)",
                status="waiting_artifact",
                status_label="Unavailable (awaiting artifact)",
                mode_tag="unavailable",
                module_or_provider=(
                    "configs/m2/attribute_vocabulary_v1.json (masked in pair_features_v1)"
                ),
                detail=(
                    "No trained attribute checkpoint exists yet; pair_features_v1 masks "
                    "unavailable attributes "
                    "as unobserved (both_observed=0), matching the Polyvore LR "
                    "training/validation distribution."
                ),
            ),
        ]

        waiting_list = [
            "Approved non-smoke M2 ResNet-50 category checkpoint (hooked via "
            "WARDIQ_CATEGORY_CHECKPOINT; manual confirmation remains active).",
            "Trained M2 Fashionpedia 35-attribute predictor checkpoint (currently masked as "
            "unobserved per pair_features_v1 contract).",
            "Calibrated, team-accepted M3 compatibility model checkpoint (current M3 LR is "
            "verified provisional with uncalibrated co-occurrence probabilities).",
            "Approved production WUS weights and unified M5 orchestrator sign-off.",
        ]

        return ProjectStatusResponse(
            app_name="WARDIQ Studio",
            adapter_path="studio/backend/app/pipeline_adapter.py",
            adapter_provider=self.PROVIDER_NAME,
            wardiq_package_installed=True,
            wardiq_package_path=str(Path(wardiq.__file__).resolve()),
            category_checkpoint_active=self.category_checkpoint_active,
            category_checkpoint_note=self.category_checkpoint_note,
            storage_backend=storage_backend,
            schema_version=schema_version,
            counts=counts,
            capabilities=capabilities,
            waiting_on_team=waiting_list,
            m5_swap_instructions=(
                "Studio routes all ML calls through WardiqPipelineAdapter in "
                "studio/backend/app/pipeline_adapter.py. "
                "Drop in finalized M2 checkpoints (WARDIQ_CATEGORY_CHECKPOINT) or team-accepted "
                "M3 models "
                "(WARDIQ_M3_LR_MODEL_PATH) without changing auth, SQLite ownership, or frontend "
                "API contracts."
            ),
        )
