"""Separately versioned Studio v2 garment identity recognition service.

Strictly separated from garment-presence screening (`garment_detector.py`) and from
the frozen core (`src/wardiq/`). Uses the pinned zero-shot CLIP backbone when available
to suggest a fine-grained subcategory mapped into WARDIQ's core taxonomy, without
claiming uncalibrated cosine similarities as calibrated probabilities and without
inferring user gender, material composition, waterproofing, or thermal warmth.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

from PIL import Image

from app.config import FEATURE_V2_RECOGNITION, SUBCATEGORY_BY_ID
from app.garment_detector import ClipGarmentDetector, get_garment_detector

logger = logging.getLogger(__name__)

RECOGNITION_MODEL_VERSION = "wardiq-studio-clip-id-v2.0"

# Each subcategory has clear, non-gendered visual prompts mapped to a valid WARDIQ core category.
SUBCATEGORY_PROMPTS: list[tuple[str, str, str]] = [
    ("t_shirt", "top", "a studio product photo of a plain or graphic short-sleeve t-shirt"),
    ("shirt", "top", "a studio product photo of a collared button-down dress shirt"),
    ("blouse", "top", "a studio product photo of a lightweight draped blouse top"),
    ("hoodie", "top", "a studio product photo of a hooded sweatshirt hoodie"),
    ("sweater", "top", "a studio product photo of a knitted crewneck or turtleneck sweater"),
    ("polo", "top", "a studio product photo of a collared polo shirt"),
    ("tank_top", "top", "a studio product photo of a sleeveless tank top"),
    ("jeans", "bottom", "a studio product photo of denim jeans pants"),
    ("trousers", "bottom", "a studio product photo of tailored dress trousers pants"),
    ("chinos", "bottom", "a studio product photo of casual cotton chino pants"),
    ("sweatpants", "bottom", "a studio product photo of fleece joggers sweatpants"),
    ("shorts", "bottom", "a studio product photo of casual or tailored shorts"),
    ("skirt", "bottom", "a studio product photo of a skirt"),
    ("sneakers", "footwear", "a studio product photo of a pair of athletic or canvas sneakers"),
    (
        "loafers",
        "footwear",
        "a studio product photo of a pair of leather loafers or oxford dress shoes",
    ),
    ("boots", "footwear", "a studio product photo of a pair of ankle boots or leather boots"),
    ("heels", "footwear", "a studio product photo of a pair of high heel shoes or pumps"),
    ("sandals", "footwear", "a studio product photo of a pair of open-toe sandals or slides"),
    ("blazer", "outerwear", "a studio product photo of a tailored suit blazer jacket"),
    ("coat", "outerwear", "a studio product photo of a long wool overcoat or trench coat"),
    ("jacket", "outerwear", "a studio product photo of a casual bomber, denim, or utility jacket"),
    ("cardigan", "outerwear", "a studio product photo of an open-front knit cardigan or overshirt"),
    ("dress", "one_piece", "a studio product photo of a single-piece dress"),
    ("jumpsuit", "one_piece", "a studio product photo of a full-length jumpsuit or romper"),
    ("tote", "bag", "a studio product photo of a structured tote handbag"),
    ("crossbody", "bag", "a studio product photo of a shoulder or crossbody handbag"),
    ("backpack", "bag", "a studio product photo of a backpack bag"),
    ("clutch", "bag", "a studio product photo of a small clutch evening bag"),
    ("hat_cap", "headwear", "a studio product photo of a baseball cap, beanie, or hat"),
    ("sunglasses", "eyewear", "a studio product photo of sunglasses or eyeglasses"),
    ("scarf_wrap", "scarf", "a studio product photo of a folded neck scarf or wrap"),
    (
        "jewellery_piece",
        "jewellery",
        "a studio product photo of jewellery, necklace, bracelet, or watch",
    ),
    (
        "belt_accessory",
        "accessory_other",
        "a studio product photo of a leather belt or fashion accessory",
    ),
]

MULTI_GARMENT_PROMPTS: tuple[str, ...] = (
    "a flat-lay photo showing a complete multi-piece outfit with multiple separate clothing items",
    "a collage of several different garments, shoes, and accessories together",
)
SINGLE_GARMENT_PROMPTS: tuple[str, ...] = (
    "a single isolated clothing garment or pair of shoes on a plain background",
    "one standalone fashion item photographed by itself",
)


@dataclass(frozen=True)
class RecognitionAlternative:
    category: str
    subcategory: str
    subcategory_label: str
    similarity_score: float
    relative_score: float


@dataclass(frozen=True)
class GarmentIdentityResult:
    enabled: bool
    status: str  # "suggested" | "low_confidence" | "multi_garment_warning" | "manual_fallback"
    model_version: str
    suggested_category: str | None
    suggested_subcategory: str | None
    suggested_subcategory_label: str | None
    confidence_band: str  # "high" | "medium" | "low" | "unavailable"
    top_similarity: float | None
    margin_vs_second: float | None
    multi_garment_warning: bool
    alternatives: list[RecognitionAlternative]
    note: str
    requires_manual_confirmation: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "status": self.status,
            "model_version": self.model_version,
            "suggested_category": self.suggested_category,
            "suggested_subcategory": self.suggested_subcategory,
            "suggested_subcategory_label": self.suggested_subcategory_label,
            "confidence_band": self.confidence_band,
            "top_similarity": self.top_similarity,
            "margin_vs_second": self.margin_vs_second,
            "multi_garment_warning": self.multi_garment_warning,
            "alternatives": [
                {
                    "category": a.category,
                    "subcategory": a.subcategory,
                    "subcategory_label": a.subcategory_label,
                    "similarity_score": a.similarity_score,
                    "relative_score": a.relative_score,
                }
                for a in self.alternatives
            ],
            "note": self.note,
            "requires_manual_confirmation": self.requires_manual_confirmation,
        }


class StudioGarmentIdentityRecognizer:
    """Zero-shot CLIP subcategory & core-category recognizer with honest uncertainty bands."""

    def __init__(self, detector: ClipGarmentDetector | None = None) -> None:
        self._detector = detector or get_garment_detector()
        self._subcat_text_features: Any = None
        self._framing_text_features: Any = None

    def _ensure_text_features(self) -> tuple[Any, Any, Any]:
        """Lazily encode subcategory and single-vs-multi framing prompts once."""
        self._detector._ensure_loaded()
        model = self._detector._model
        processor = self._detector._processor
        if model is None or processor is None:
            raise RuntimeError("CLIP backbone is unavailable.")

        if self._subcat_text_features is None or self._framing_text_features is None:
            import torch

            subcat_texts = [p[2] for p in SUBCATEGORY_PROMPTS]
            framing_texts = list(SINGLE_GARMENT_PROMPTS) + list(MULTI_GARMENT_PROMPTS)
            with torch.no_grad():
                sub_inputs = processor(
                    text=subcat_texts, return_tensors="pt", padding=True, truncation=True
                )
                sub_feats = model.get_text_features(**sub_inputs)
                if not hasattr(sub_feats, "norm"):
                    sub_feats = sub_feats.pooler_output
                self._subcat_text_features = sub_feats / sub_feats.norm(p=2, dim=-1, keepdim=True)

                fr_inputs = processor(
                    text=framing_texts, return_tensors="pt", padding=True, truncation=True
                )
                fr_feats = model.get_text_features(**fr_inputs)
                if not hasattr(fr_feats, "norm"):
                    fr_feats = fr_feats.pooler_output
                self._framing_text_features = fr_feats / fr_feats.norm(p=2, dim=-1, keepdim=True)

        return model, processor, self._subcat_text_features

    def identify(self, image: Image.Image) -> GarmentIdentityResult:
        """Suggest a core category + subcategory with top-3 alternatives and honest uncertainty."""
        if not FEATURE_V2_RECOGNITION:
            return GarmentIdentityResult(
                enabled=False,
                status="manual_fallback",
                model_version=RECOGNITION_MODEL_VERSION,
                suggested_category=None,
                suggested_subcategory=None,
                suggested_subcategory_label=None,
                confidence_band="unavailable",
                top_similarity=None,
                margin_vs_second=None,
                multi_garment_warning=False,
                alternatives=[],
                note=(
                    "Automatic garment identity suggestions are disabled by feature flag; "
                    "confirm manually."
                ),
            )

        try:
            import torch

            model, processor, sub_text_feats = self._ensure_text_features()
            rgb = image.convert("RGB")
            with torch.no_grad():
                img_inputs = processor(images=rgb, return_tensors="pt")
                img_feats = model.get_image_features(**img_inputs)
                if not hasattr(img_feats, "norm"):
                    img_feats = img_feats.pooler_output
                img_feats = img_feats / img_feats.norm(p=2, dim=-1, keepdim=True)

                # Raw cosine similarities (uncalibrated — never presented as calibrated
                # probabilities)
                sims = (img_feats @ sub_text_feats.T).squeeze(0).tolist()
                fr_sims = (img_feats @ self._framing_text_features.T).squeeze(0).tolist()

            n_single = len(SINGLE_GARMENT_PROMPTS)
            best_single = max(fr_sims[:n_single])
            best_multi = max(fr_sims[n_single:])
            multi_warning = (best_multi - best_single) > 0.025

            # Relative softmax strictly for ranking alternatives (temperature-scaled display weight,
            # NOT probability)
            temp = 0.07
            max_sim = max(sims)
            exps = [math.exp((s - max_sim) / temp) for s in sims]
            exp_sum = sum(exps) or 1.0
            rel_scores = [e / exp_sum for e in exps]

            ranked = sorted(
                range(len(SUBCATEGORY_PROMPTS)),
                key=lambda i: (-sims[i], SUBCATEGORY_PROMPTS[i][0]),
            )

            top_idx = ranked[0]
            second_idx = ranked[1]
            top_sim = round(float(sims[top_idx]), 4)
            margin = round(float(sims[top_idx] - sims[second_idx]), 4)

            alternatives: list[RecognitionAlternative] = []
            for idx in ranked[:3]:
                sub_id, core_cat, _prompt = SUBCATEGORY_PROMPTS[idx]
                sub_label = SUBCATEGORY_BY_ID.get(sub_id, {}).get("label", sub_id)
                alternatives.append(
                    RecognitionAlternative(
                        category=core_cat,
                        subcategory=sub_id,
                        subcategory_label=sub_label,
                        similarity_score=round(float(sims[idx]), 4),
                        relative_score=round(float(rel_scores[idx]), 4),
                    )
                )

            top_alt = alternatives[0]
            # Honest uncalibrated margin bands (not claimed as calibrated probabilities)
            if top_sim >= 0.25 and margin >= 0.025 and not multi_warning:
                band = "high"
                status = "suggested"
                note = (
                    f"Zero-shot CLIP prototype suggests {top_alt.subcategory_label} "
                    f"({top_alt.category}); "
                    "uncalibrated similarity margin — please confirm or correct before saving."
                )
            elif top_sim >= 0.20 and margin >= 0.010 and not multi_warning:
                band = "medium"
                status = "suggested"
                note = (
                    f"Moderate match for {top_alt.subcategory_label} — review top alternatives "
                    "below "
                    "and confirm or correct before saving."
                )
            elif multi_warning:
                band = "low"
                status = "multi_garment_warning"
                note = (
                    "This image may contain multiple garments or an outfit flat-lay. "
                    "Upload a single garment photo or confirm the exact category manually."
                )
            else:
                band = "low"
                status = "low_confidence"
                note = (
                    "Low recognition certainty across categories (uncalibrated CLIP similarity). "
                    "Choose from the alternatives or select the category manually."
                )

            return GarmentIdentityResult(
                enabled=True,
                status=status,
                model_version=RECOGNITION_MODEL_VERSION,
                suggested_category=top_alt.category if band != "low" else None,
                suggested_subcategory=top_alt.subcategory if band != "low" else None,
                suggested_subcategory_label=top_alt.subcategory_label if band != "low" else None,
                confidence_band=band,
                top_similarity=top_sim,
                margin_vs_second=margin,
                multi_garment_warning=multi_warning,
                alternatives=alternatives,
                note=note,
            )
        except Exception as exc:
            logger.warning(
                "Studio v2 garment identity recognizer unavailable; preserving manual path: %s", exc
            )
            return GarmentIdentityResult(
                enabled=True,
                status="manual_fallback",
                model_version=RECOGNITION_MODEL_VERSION,
                suggested_category=None,
                suggested_subcategory=None,
                suggested_subcategory_label=None,
                confidence_band="unavailable",
                top_similarity=None,
                margin_vs_second=None,
                multi_garment_warning=False,
                alternatives=[],
                note=(
                    "Automatic garment identification is currently unavailable; "
                    "please select the category manually."
                ),
            )


_SINGLETON_RECOGNIZER: StudioGarmentIdentityRecognizer | None = None


def get_garment_identity_recognizer() -> StudioGarmentIdentityRecognizer:
    global _SINGLETON_RECOGNIZER
    if _SINGLETON_RECOGNIZER is None:
        _SINGLETON_RECOGNIZER = StudioGarmentIdentityRecognizer()
    return _SINGLETON_RECOGNIZER
