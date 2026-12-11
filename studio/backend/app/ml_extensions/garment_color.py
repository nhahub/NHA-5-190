"""Garment-focused colour extraction Studio ML extension.

Separates garment localization from colour extraction and delegates all CIE LAB
palette computation to the untouched core `wardiq.clothing.color_extraction.extract_palette`
mask / bounding-box interface.

Supports two localization engines behind an explicit Studio feature flag:
1. `segformer_b2_clothes_v1`: Pretrained pixel-level garment segmentation
   (`mattmdjaga/segformer_b2_clothes`, SegFormer-B2 on ATR-18 human parsing)
   that explicitly excludes Background, Hair, Face, Arms, Legs, and Sunglasses
   and separates individual garments (Upper-clothes, Skirt, Pants, Dress, Belt,
   Shoes, Bag, Scarf, Hat). Non-commercial research base weights (`nvidia/mit-b2`);
   loaded strictly from local cache unless `WARDIQ_GARMENT_SEG_ALLOW_DOWNLOAD=true`.
2. `border_foreground_v1`: Lightweight non-ML fallback using alpha masks (when
   transparent PNG/WebP) or CIE LAB border-connected floodfill with contour-preserving
   tolerance and hole filling. Never globally removes white, ivory, beige, black,
   or skin-like colours.

Also supports user garment selection (`selected_region_id`) and adjustable manual
rectangular crop (`crop_box = [x, y, w, h]` normalized 0..1) with explicit disclosure
that rectangular crops may still include background.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage

from app.config import (
    FEATURE_ML_GARMENT_SEGMENTATION,
    GARMENT_SEG_ALLOW_DOWNLOAD,
    GARMENT_SEG_MODEL_ID,
    resolve_garment_seg_cache_dir,
)
from app.image_service import name_lab_color, rgb_to_hex
from wardiq.clothing.color_extraction import ColorConfig, extract_palette, lab_to_rgb, rgb_to_lab

logger = logging.getLogger(__name__)

GARMENT_COLOR_VERSION = "studio.garment_color.v2+wardiq.color.v1"

# ATR-18 label IDs for `mattmdjaga/segformer_b2_clothes`
_ATR_NON_GARMENT_IDS = frozenset({0, 2, 3, 11, 12, 13, 14, 15})  # bg, hair, sunglasses, face, limbs
_ATR_PERSON_PART_IDS = frozenset({2, 11, 12, 13, 14, 15})
_ATR_GARMENT_GROUPS: tuple[tuple[str, str, str, tuple[int, ...]], ...] = (
    ("seg_upper_clothes", "Upper garment (Top / Outerwear)", "top", (4,)),
    ("seg_dress", "Dress / One-Piece", "one_piece", (7,)),
    ("seg_pants", "Trousers / Pants", "bottom", (6,)),
    ("seg_skirt", "Skirt", "bottom", (5,)),
    ("seg_footwear", "Footwear", "footwear", (9, 10)),
    ("seg_bag", "Bag", "bag", (16,)),
    ("seg_scarf", "Scarf", "scarf", (17,)),
    ("seg_hat", "Hat", "hat", (1,)),
    ("seg_belt", "Belt", "belt", (8,)),
)

# Canonical editable colour presets (hex + LAB derived deterministically via rgb_to_lab)
MANUAL_COLOR_PRESETS: dict[str, str] = {
    "Black": "#181818",
    "Charcoal": "#3f4145",
    "Slate Grey": "#7c8087",
    "Stone": "#b5b2a8",
    "Ivory": "#f1ece1",
    "White": "#f8f8f7",
    "Beige": "#d6c5ad",
    "Sand": "#d4bc96",
    "Camel": "#b68854",
    "Espresso": "#4a3324",
    "Navy": "#1e2e4a",
    "Indigo": "#3c5482",
    "Sky Blue": "#8cb4d9",
    "Teal": "#256d72",
    "Forest Green": "#264e36",
    "Olive": "#5f683a",
    "Sage": "#93a38c",
    "Emerald": "#1e7a52",
    "Burgundy": "#6b1f2e",
    "Crimson": "#b3242b",
    "Rust": "#9d4628",
    "Terracotta": "#c36f52",
    "Blush": "#e4b8ba",
    "Rose": "#c76c84",
    "Plum": "#5d2e5c",
    "Lavender": "#a78ec4",
    "Ochre": "#c9972e",
    "Multicolour": "#7c6b8f",
}


@dataclass(frozen=True)
class DetectedGarmentRegion:
    id: str
    label: str
    category_hint: str
    bbox_norm: list[float]  # [x, y, w, h] in 0..1
    coverage_ratio: float
    mask_small: np.ndarray  # bool HxW in working resolution

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "category_hint": self.category_hint,
            "bbox_norm": [round(float(v), 4) for v in self.bbox_norm],
            "coverage_ratio": round(float(self.coverage_ratio), 4),
        }


@dataclass
class GarmentColorAnalysis:
    dominant_color_name: str
    dominant_color_hex: str
    base_color_name: str
    base_color_hex: str
    secondary_colors: list[dict[str, Any]]
    is_multicolour: bool
    color_uncertain: bool
    color_palette: list[dict[str, Any]]
    color_extractor_version: str
    region_method: str
    selection_mode: str
    applied_bbox_norm: list[float] | None
    mask_coverage_ratio: float
    background_contamination_possible: bool
    multiple_garments_detected: bool
    selected_region_id: str | None
    detected_regions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    segmentation_backend: str = "border_foreground_v1"
    latency_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "dominant_color_name": self.dominant_color_name,
            "dominant_color_hex": self.dominant_color_hex,
            "base_color_name": self.base_color_name,
            "base_color_hex": self.base_color_hex,
            "secondary_colors": self.secondary_colors,
            "is_multicolour": self.is_multicolour,
            "color_uncertain": self.color_uncertain,
            "color_palette": self.color_palette,
            "color_extractor_version": self.color_extractor_version,
            "region_method": self.region_method,
            "selection_mode": self.selection_mode,
            "applied_bbox_norm": (
                [round(float(v), 4) for v in self.applied_bbox_norm]
                if self.applied_bbox_norm is not None
                else None
            ),
            "mask_coverage_ratio": round(float(self.mask_coverage_ratio), 4),
            "background_contamination_possible": self.background_contamination_possible,
            "multiple_garments_detected": self.multiple_garments_detected,
            "selected_region_id": self.selected_region_id,
            "detected_regions": self.detected_regions,
            "warnings": self.warnings,
            "segmentation_backend": self.segmentation_backend,
            "latency_ms": round(float(self.latency_ms), 1),
        }


class _SegFormerGarmentParser:
    """Lazy CPU singleton for `mattmdjaga/segformer_b2_clothes` (strict local-cache default)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._available = False
        self._processor: Any = None
        self._model: Any = None
        self._status_note = "Not loaded yet"

    @property
    def status_note(self) -> str:
        return self._status_note

    def _ensure_loaded(self) -> bool:
        if self._loaded:
            return self._available
        with self._lock:
            if self._loaded:
                return self._available
            self._loaded = True
            try:
                from transformers import AutoImageProcessor, SegformerForSemanticSegmentation

                cache_dir = resolve_garment_seg_cache_dir()
                local_only = not GARMENT_SEG_ALLOW_DOWNLOAD or (
                    os.environ.get("HF_HUB_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
                )
                kwargs: dict[str, Any] = {"local_files_only": local_only}
                model_source: str = GARMENT_SEG_MODEL_ID
                if cache_dir is not None:
                    if (cache_dir / "config.json").is_file():
                        model_source = str(cache_dir)
                    else:
                        kwargs["cache_dir"] = str(cache_dir)

                proc = AutoImageProcessor.from_pretrained(model_source, **kwargs)
                model = SegformerForSemanticSegmentation.from_pretrained(model_source, **kwargs)
                model.eval()
                self._processor = proc
                self._model = model
                self._available = True
                self._status_note = (
                    f"Loaded {GARMENT_SEG_MODEL_ID} on CPU "
                    f"({'local_cache' if local_only else 'hub'})"
                )
                logger.info(self._status_note)
            except Exception as exc:
                self._available = False
                self._status_note = (
                    f"SegFormer garment parser unavailable ({type(exc).__name__}); "
                    "using border_foreground_v1 fallback."
                )
                logger.info(self._status_note)
            return self._available

    def parse(self, rgb_image: Image.Image) -> tuple[np.ndarray, bool] | None:
        """Return (label_map_HxW, person_detected) at working resolution (<=512px) or None."""
        if not self._ensure_loaded():
            return None
        import torch

        work = rgb_image.copy()
        work.thumbnail((512, 512), Image.Resampling.BILINEAR)
        w, h = work.size
        inputs = self._processor(images=work, return_tensors="pt")
        with torch.no_grad():
            logits = self._model(**inputs).logits
        up = torch.nn.functional.interpolate(
            logits, size=(h, w), mode="bilinear", align_corners=False
        )
        seg = up.argmax(dim=1)[0].cpu().numpy().astype(np.uint8)
        person_pixels = int(np.isin(seg, list(_ATR_PERSON_PART_IDS)).sum())
        person_detected = (person_pixels / max(1, seg.size)) >= 0.012
        return seg, person_detected


_SEGFORMER_SINGLETON = _SegFormerGarmentParser()


def _mask_bbox_norm(mask: np.ndarray) -> list[float] | None:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    h, w = mask.shape[:2]
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    return [x0 / w, y0 / h, (x1 - x0) / w, (y1 - y0) / h]


def _resize_mask(mask: np.ndarray, target_h: int, target_w: int) -> np.ndarray:
    if mask.shape == (target_h, target_w):
        return mask.astype(bool)
    pil_m = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    resized = pil_m.resize((target_w, target_h), Image.Resampling.NEAREST)
    return np.asarray(resized, dtype=np.uint8) >= 128


def normalize_crop_box(crop_box: list[float] | tuple[float, ...] | None) -> list[float] | None:
    """Validate and clamp a normalized [x, y, w, h] crop box in [0, 1]."""
    if crop_box is None:
        return None
    if len(crop_box) != 4 or not all(
        isinstance(v, (int, float)) and math.isfinite(float(v)) for v in crop_box
    ):
        raise ValueError("crop_box must contain 4 finite numbers [x, y, w, h] in 0..1.")
    x, y, w, h = (float(v) for v in crop_box)
    x = max(0.0, min(0.98, x))
    y = max(0.0, min(0.98, y))
    w = max(0.02, min(1.0 - x, w))
    h = max(0.02, min(1.0 - y, h))
    if w < 0.02 or h < 0.02:
        raise ValueError("crop_box width and height must each be at least 2% of the image.")
    return [round(x, 4), round(y, 4), round(w, 4), round(h, 4)]


def localize_garment_non_ml(
    rgba_image: Image.Image,
    *,
    has_transparency: bool = False,
) -> tuple[np.ndarray, str, bool, list[str]]:
    """Lightweight non-ML foreground garment localization (`border_foreground_v1`).

    Returns `(mask_bool_HxW, region_method, uncertain, warnings)` at original image resolution.
    Never globally removes white, ivory, beige, black, or skin-like colours: only border-connected
    background pixels within tight CIE LAB distance of the image border are excluded.
    """
    orig_w, orig_h = rgba_image.size
    rgba_np = np.asarray(rgba_image.convert("RGBA"), dtype=np.uint8)
    alpha = rgba_np[..., 3]

    # 1. Native alpha mask when transparent PNG/WebP has real transparency
    transparent_ratio = float((alpha < 128).mean())
    if has_transparency and transparent_ratio >= 0.04:
        alpha_mask = alpha >= 128
        fg_ratio = float(alpha_mask.mean())
        if fg_ratio >= 0.015:
            return alpha_mask, "alpha_mask", False, []

    # 2. Border-connected CIE LAB floodfill on a fast <=320px working grid
    work = rgba_image.convert("RGB")
    work.thumbnail((320, 320), Image.Resampling.BILINEAR)
    w, h = work.size
    rgb_work = np.asarray(work, dtype=np.uint8)
    lab_work = rgb_to_lab(rgb_work)

    # Sample thin outer border ring (2% or >=4px)
    bw = max(4, min(12, min(w, h) // 25))
    border_mask = np.zeros((h, w), dtype=bool)
    border_mask[:bw, :] = True
    border_mask[-bw:, :] = True
    border_mask[:, :bw] = True
    border_mask[:, -bw:] = True
    border_pixels = lab_work[border_mask]

    # Estimate up to 2 border background modes using lightweight percentile splitting on L
    l_vals = border_pixels[:, 0]
    med_bg = np.median(border_pixels, axis=0)
    bg_spread = float(np.median(np.linalg.norm(border_pixels - med_bg, axis=-1)))

    # Tighter threshold on uniform studio backdrops so genuine white/ivory garments survive!
    if bg_spread < 3.5:
        delta_e_thresh = 6.5
    elif bg_spread < 9.0:
        delta_e_thresh = 11.5
    else:
        delta_e_thresh = 15.0

    # Two-mode check if border has shadows/lighting gradient (e.g., bright wall + cast shadow)
    if float(np.percentile(l_vals, 90) - np.percentile(l_vals, 10)) > 16.0:
        med_l = float(np.median(l_vals))
        low_pix = border_pixels[l_vals <= med_l]
        high_pix = border_pixels[l_vals > med_l]
        if len(low_pix) > 0 and len(high_pix) > 0:
            low_mode = np.median(low_pix, axis=0)
            high_mode = np.median(high_pix, axis=0)
            d_low = np.linalg.norm(lab_work - low_mode, axis=-1)
            d_high = np.linalg.norm(lab_work - high_mode, axis=-1)
            dist_bg = np.minimum(d_low, d_high)
        else:
            dist_bg = np.linalg.norm(lab_work - med_bg, axis=-1)
    else:
        dist_bg = np.linalg.norm(lab_work - med_bg, axis=-1)

    # Also compute Sobel-like gradient magnitude on L so faint seams stop floodfill from leaking
    l_chan = lab_work[..., 0]
    gx = np.abs(np.diff(l_chan, axis=1, prepend=l_chan[:, :1]))
    gy = np.abs(np.diff(l_chan, axis=0, prepend=l_chan[:1, :]))
    grad = np.hypot(gx, gy)
    bg_candidate = (dist_bg <= delta_e_thresh) & (grad < 8.0)

    # Keep ONLY background components connected to the outer border!
    labeled, _ = ndimage.label(bg_candidate)
    border_labels = np.unique(labeled[border_mask])
    border_labels = border_labels[border_labels > 0]
    bg_connected = np.isin(labeled, border_labels)

    fg = ~bg_connected
    # Fill interior holes (e.g., white print/buttons inside a garment) and remove tiny border noise
    fg = ndimage.binary_fill_holes(fg)
    fg = ndimage.binary_opening(fg, structure=np.ones((3, 3), dtype=bool))

    # Keep largest central connected foreground component(s) to drop corner watermarks/tags
    fg_lbl, n_fg = ndimage.label(fg)
    if n_fg > 1:
        sizes = ndimage.sum(fg, fg_lbl, index=np.arange(1, n_fg + 1))
        max_sz = float(np.max(sizes)) if len(sizes) else 0.0
        keep_ids = [i + 1 for i, sz in enumerate(sizes) if sz >= max(max_sz * 0.12, h * w * 0.02)]
        fg = np.isin(fg_lbl, keep_ids)

    fg_ratio = float(fg.mean())
    warnings: list[str] = []
    uncertain = False

    # If border-floodfill failed (e.g., heavily cluttered outdoor photo or full-frame fabric)
    if fg_ratio < 0.04 or fg_ratio > 0.94:
        uncertain = True
        warnings.append(
            "Automatic background separation had low confidence on this photo; "
            "adjust the crop box or confirm the colour manually."
        )
        # Conservative central region fallback rather than leaving outer clutter untouched
        center = np.zeros((h, w), dtype=bool)
        y0, y1 = int(h * 0.15), int(h * 0.85)
        x0, x1 = int(w * 0.15), int(w * 0.85)
        center[y0:y1, x0:x1] = True
        full_mask = _resize_mask(center, orig_h, orig_w)
        return full_mask, "border_foreground_uncertain_center", True, warnings

    full_mask = _resize_mask(fg, orig_h, orig_w)
    if bg_spread >= 14.0:
        uncertain = True
        warnings.append(
            "Cluttered or uneven background detected; verify the extracted garment colour "
            "or adjust the crop box."
        )
    return full_mask, "border_foreground_v1", uncertain, warnings


def _rank_detected_regions(
    regions: list[DetectedGarmentRegion],
    *,
    category_hint: str | None = None,
) -> list[DetectedGarmentRegion]:
    """Order detected garment regions with category_hint first, else central prominent garments."""
    hint = (category_hint or "").strip().lower()
    hint_map = {
        "outerwear": "top",
        "top": "top",
        "bottom": "bottom",
        "one_piece": "one_piece",
        "footwear": "footwear",
        "bag": "bag",
        "scarf": "scarf",
        "hat": "hat",
        "belt": "belt",
    }
    target_hint = hint_map.get(hint)

    def _score(r: DetectedGarmentRegion) -> tuple[int, float]:
        hint_match = 1 if (target_hint and r.category_hint == target_hint) else 0
        cx = r.bbox_norm[0] + r.bbox_norm[2] / 2.0
        cy = r.bbox_norm[1] + r.bbox_norm[3] / 2.0
        center_dist = math.hypot(cx - 0.5, cy - 0.5)
        prominence = r.coverage_ratio * (1.25 - min(0.75, center_dist))
        return (hint_match, prominence)

    return sorted(regions, key=_score, reverse=True)


def localize_garment_segformer(
    rgba_image: Image.Image,
    *,
    has_transparency: bool = False,
    category_hint: str | None = None,
) -> tuple[list[DetectedGarmentRegion], bool] | None:
    """Run pretrained SegFormer garment parsing; return `(regions, person_detected)` or None."""
    rgb_img = rgba_image.convert("RGB")
    parsed = _SEGFORMER_SINGLETON.parse(rgb_img)
    if parsed is None:
        return None
    seg, person_detected = parsed
    h, w = seg.shape[:2]

    # Intersect with alpha mask if image is transparent PNG/WebP
    alpha_small: np.ndarray | None = None
    if has_transparency:
        a_pil = rgba_image.split()[-1].resize((w, h), Image.Resampling.NEAREST)
        a_np = np.asarray(a_pil, dtype=np.uint8)
        if float((a_np < 128).mean()) >= 0.04:
            alpha_small = a_np >= 128

    regions: list[DetectedGarmentRegion] = []
    for reg_id, label, cat_hint, label_ids in _ATR_GARMENT_GROUPS:
        mask = np.isin(seg, list(label_ids))
        if alpha_small is not None:
            mask &= alpha_small
        ratio = float(mask.mean())
        if ratio < 0.015:
            continue
        bbox = _mask_bbox_norm(mask)
        if bbox is None:
            continue
        regions.append(
            DetectedGarmentRegion(
                id=reg_id,
                label=label,
                category_hint=cat_hint,
                bbox_norm=bbox,
                coverage_ratio=ratio,
                mask_small=mask,
            )
        )

    ranked = _rank_detected_regions(regions, category_hint=category_hint)
    return ranked, person_detected


def _analyze_palette_composition(
    swatches: list[dict[str, Any]],
) -> tuple[str, str, str, str, list[dict[str, Any]], bool]:
    """Derive base colour, secondary/print colours, and multicolour status from masked swatches.

    Never globally discards white, ivory, beige, black, or skin-like colours.
    Groups perceptually close LAB clusters (same colour name or CIE76 Delta-E < 14) so a
    garment's primary body shade (e.g., shaded black folds + deep black) aggregates cleanly
    against smaller prints/graphics, while genuine stripes/prints become Multicolour.
    """
    if not swatches:
        return "Neutral", "#777777", "Neutral", "#777777", [], False

    groups: list[dict[str, Any]] = []
    for sw in swatches:
        placed = False
        for grp in groups:
            de = math.sqrt(
                (sw["L"] - grp["L"]) ** 2 + (sw["a"] - grp["a"]) ** 2 + (sw["b"] - grp["b"]) ** 2
            )
            if sw["name"] == grp["name"] or de < 13.5:
                total_p = grp["proportion"] + sw["proportion"]
                # Keep representative swatch as the largest contributor in the group
                if sw["proportion"] > grp["rep_prop"]:
                    grp["name"] = sw["name"]
                    grp["hex"] = sw["hex"]
                    grp["L"] = sw["L"]
                    grp["a"] = sw["a"]
                    grp["b"] = sw["b"]
                    grp["rep_prop"] = sw["proportion"]
                grp["proportion"] = total_p
                placed = True
                break
        if not placed:
            groups.append(
                {
                    "name": sw["name"],
                    "hex": sw["hex"],
                    "L": sw["L"],
                    "a": sw["a"],
                    "b": sw["b"],
                    "proportion": sw["proportion"],
                    "rep_prop": sw["proportion"],
                }
            )

    groups.sort(key=lambda g: -g["proportion"])
    base = groups[0]
    secondary = [
        {
            "name": g["name"],
            "hex": g["hex"],
            "proportion": round(float(g["proportion"]), 4),
        }
        for g in groups[1:]
        if g["proportion"] >= 0.08
    ]

    # Multicolour detection: no single colour family dominates (>= 52%) AND at least two
    # meaningfully contrasting colour families (Delta-E >= 22) each hold >= 22% share.
    is_multicolour = False
    if base["proportion"] < 0.52 and len(groups) >= 2:
        contrasting = []
        for g in groups:
            if g["proportion"] < 0.22:
                continue
            if all(
                math.sqrt((g["L"] - c["L"]) ** 2 + (g["a"] - c["a"]) ** 2 + (g["b"] - c["b"]) ** 2)
                >= 22.0
                for c in contrasting
            ):
                contrasting.append(g)
        if len(contrasting) >= 2:
            is_multicolour = True

    dominant_name = "Multicolour" if is_multicolour else str(base["name"])
    dominant_hex = str(base["hex"])
    return (
        dominant_name,
        dominant_hex,
        str(base["name"]),
        str(base["hex"]),
        secondary[:4],
        is_multicolour,
    )


def extract_garment_focused_color(
    rgba_image: Image.Image,
    *,
    color_config: ColorConfig | None = None,
    has_transparency: bool = False,
    selected_region_id: str | None = None,
    crop_box: list[float] | None = None,
    category_hint: str | None = None,
    use_ml_segmentation: bool | None = None,
) -> GarmentColorAnalysis:
    """Isolate the target garment and extract its CIE LAB palette via frozen core
    `extract_palette`.
    """
    t0 = time.perf_counter()
    cfg = color_config or ColorConfig()
    ml_enabled = (
        FEATURE_ML_GARMENT_SEGMENTATION
        if use_ml_segmentation is None
        else bool(use_ml_segmentation)
    )

    rgba_clean = rgba_image.convert("RGBA")
    orig_w, orig_h = rgba_clean.size
    pixel_arr = np.asarray(
        rgba_clean if has_transparency else rgba_clean.convert("RGB"), dtype=np.uint8
    )

    norm_crop = normalize_crop_box(crop_box)
    warnings: list[str] = []
    detected_regions_objs: list[DetectedGarmentRegion] = []
    person_detected = False
    seg_backend = "border_foreground_v1"

    # Run SegFormer when enabled (even if manual crop is active, so region chips stay available)
    if ml_enabled:
        seg_out = localize_garment_segformer(
            rgba_clean, has_transparency=has_transparency, category_hint=category_hint
        )
        if seg_out is not None:
            detected_regions_objs, person_detected = seg_out
            seg_backend = "segformer_b2_clothes_v1"

    multiple_garments = len(detected_regions_objs) >= 2
    applied_mask: np.ndarray | None = None
    applied_bbox_px: list[float] | None = None
    applied_bbox_norm: list[float] | None = None
    chosen_region_id: str | None = None
    region_method = "full_image"
    selection_mode = "auto_border_foreground"
    bg_contam_possible = False
    color_uncertain = False

    # Priority 1: User-adjusted rectangular crop box
    if norm_crop is not None:
        x, y, w, h = norm_crop
        applied_bbox_px = [x * orig_w, y * orig_h, w * orig_w, h * orig_h]
        applied_bbox_norm = norm_crop
        region_method = "manual_bbox_crop"
        selection_mode = "manual_crop"
        bg_contam_possible = True
        warnings.append(
            "Manual rectangular crop applied — corners or edges inside the box can still "
            "contain background pixels."
        )
    # Priority 2: User-selected detected garment region
    elif selected_region_id and detected_regions_objs:
        match = next((r for r in detected_regions_objs if r.id == selected_region_id), None)
        if match is not None:
            applied_mask = _resize_mask(match.mask_small, orig_h, orig_w)
            applied_bbox_norm = match.bbox_norm
            chosen_region_id = match.id
            region_method = "segformer_garment_mask"
            selection_mode = "user_region_select"
            bg_contam_possible = False
        else:
            warnings.append(
                f"Requested garment region '{selected_region_id}' was not found; "
                "using automatic garment selection."
            )

    # Priority 3: Automatic garment mask (SegFormer if found, else border_foreground_v1)
    if applied_mask is None and applied_bbox_px is None:
        if detected_regions_objs:
            top_reg = detected_regions_objs[0]
            applied_mask = _resize_mask(top_reg.mask_small, orig_h, orig_w)
            applied_bbox_norm = top_reg.bbox_norm
            chosen_region_id = top_reg.id
            region_method = "segformer_garment_mask"
            selection_mode = "auto_segmentation"
            bg_contam_possible = False
            if multiple_garments:
                warnings.append(
                    f"Multiple garments detected ({len(detected_regions_objs)} regions). "
                    f"Extracted colour from '{top_reg.label}'; pick another region below if needed."
                )
        else:
            fg_mask, non_ml_method, non_ml_uncertain, non_ml_warnings = localize_garment_non_ml(
                rgba_clean, has_transparency=has_transparency
            )
            applied_mask = fg_mask
            applied_bbox_norm = _mask_bbox_norm(fg_mask)
            region_method = non_ml_method
            selection_mode = (
                "auto_alpha_mask" if non_ml_method == "alpha_mask" else "auto_border_foreground"
            )
            bg_contam_possible = non_ml_uncertain
            color_uncertain = non_ml_uncertain
            warnings.extend(non_ml_warnings)
            if ml_enabled and seg_backend == "segformer_b2_clothes_v1":
                warnings.append(
                    "Pretrained garment parser found no person-worn region; "
                    f"fell back to {non_ml_method}."
                )
            elif person_detected:
                warnings.append(
                    "Person detected without confident garment mask; verify colour or adjust crop."
                )

    # Call FROZEN core `wardiq.clothing.color_extraction.extract_palette`
    if applied_mask is not None:
        core_raw = extract_palette(
            pixel_arr,
            config=cfg,
            mask=applied_mask,
            region_method="full_image",
        )
        mask_coverage = float(applied_mask.mean())
    elif applied_bbox_px is not None:
        core_raw = extract_palette(
            pixel_arr,
            config=cfg,
            bbox_xywh=applied_bbox_px,
            region_method="bbox_crop",
        )
        mask_coverage = float(norm_crop[2] * norm_crop[3]) if norm_crop else 1.0
    else:
        core_raw = extract_palette(pixel_arr, config=cfg, region_method="full_image_fallback")
        mask_coverage = 1.0
        region_method = "full_image_fallback"
        selection_mode = "fallback_full_image"
        bg_contam_possible = True
        color_uncertain = True

    if core_raw.get("status") != "ok" or not core_raw.get("palette"):
        # Safe full-image fallback if chosen region was empty (e.g., crop over transparent margin)
        warnings.append(
            f"Selected region could not be sampled ({core_raw.get('failure_reason')}); "
            "fell back to full-image extraction."
        )
        core_raw = extract_palette(pixel_arr, config=cfg, region_method="full_image_fallback")
        region_method = "full_image_fallback"
        selection_mode = "fallback_full_image"
        bg_contam_possible = True
        color_uncertain = True
        if core_raw.get("status") != "ok" or not core_raw.get("palette"):
            raise ValueError(f"WARDIQ color extraction failed: {core_raw.get('failure_reason')}")

    swatches: list[dict[str, Any]] = []
    for entry in core_raw["palette"]:
        lab_arr = np.array([entry["L"], entry["a"], entry["b"]], dtype=np.float64)
        rgb_vals = lab_to_rgb(lab_arr)
        swatches.append(
            {
                "L": round(float(entry["L"]), 2),
                "a": round(float(entry["a"]), 2),
                "b": round(float(entry["b"]), 2),
                "proportion": round(float(entry["proportion"]), 4),
                "hex": rgb_to_hex(rgb_vals),
                "name": name_lab_color(float(entry["L"]), float(entry["a"]), float(entry["b"])),
            }
        )

    dom_name, dom_hex, base_name, base_hex, secondary, is_multi = _analyze_palette_composition(
        swatches
    )
    if is_multi:
        sec_names = ", ".join(s["name"] for s in secondary[:2])
        warnings.append(
            f"Multiple prominent colours detected ({base_name} + {sec_names}); "
            "labelled Multicolour (editable)."
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return GarmentColorAnalysis(
        dominant_color_name=dom_name,
        dominant_color_hex=dom_hex,
        base_color_name=base_name,
        base_color_hex=base_hex,
        secondary_colors=secondary,
        is_multicolour=is_multi,
        color_uncertain=color_uncertain,
        color_palette=swatches,
        color_extractor_version=GARMENT_COLOR_VERSION,
        region_method=region_method,
        selection_mode=selection_mode,
        applied_bbox_norm=applied_bbox_norm,
        mask_coverage_ratio=mask_coverage,
        background_contamination_possible=bg_contam_possible
        or bool(core_raw.get("background_contamination_possible", False)),
        multiple_garments_detected=multiple_garments,
        selected_region_id=chosen_region_id,
        detected_regions=[r.to_public_dict() for r in detected_regions_objs],
        warnings=warnings,
        segmentation_backend=seg_backend,
        latency_ms=elapsed_ms,
    )


def build_manual_color_swatch(
    color_name: str, color_hex: str | None = None
) -> tuple[str, str, dict[str, Any]]:
    """Build a valid CIE LAB swatch entry for a user-supplied manual colour correction."""
    clean_name = color_name.strip()[:40] or "Neutral"
    resolved_hex = (color_hex or "").strip().lower()
    if not resolved_hex or not resolved_hex.startswith("#") or len(resolved_hex) != 7:
        resolved_hex = MANUAL_COLOR_PRESETS.get(clean_name, "#777777")
    try:
        r = int(resolved_hex[1:3], 16)
        g = int(resolved_hex[3:5], 16)
        b = int(resolved_hex[5:7], 16)
    except ValueError:
        resolved_hex = MANUAL_COLOR_PRESETS.get(clean_name, "#777777")
        r, g, b = int(resolved_hex[1:3], 16), int(resolved_hex[3:5], 16), int(resolved_hex[5:7], 16)
    lab = rgb_to_lab(np.array([[r, g, b]], dtype=np.uint8))[0]
    return (
        clean_name,
        resolved_hex,
        {
            "L": round(float(lab[0]), 2),
            "a": round(float(lab[1]), 2),
            "b": round(float(lab[2]), 2),
            "proportion": 1.0,
            "hex": resolved_hex,
            "name": clean_name,
        },
    )


def garment_segmentation_status() -> dict[str, Any]:
    """Return honest status metadata for Project Status & health diagnostics."""
    cache_dir = resolve_garment_seg_cache_dir()
    return {
        "feature_enabled": FEATURE_ML_GARMENT_SEGMENTATION,
        "model_id": GARMENT_SEG_MODEL_ID,
        "license_note": (
            "mattmdjaga/segformer_b2_clothes inherits NVIDIA SegFormer (mit-b2) "
            "non-commercial research license + ATR dataset terms; CPU-compatible."
        ),
        "cache_dir": str(cache_dir) if cache_dir else None,
        "loaded_status": _SEGFORMER_SINGLETON.status_note,
        "fallback_method": "border_foreground_v1 (alpha mask + CIE LAB border-connected floodfill)",
    }
