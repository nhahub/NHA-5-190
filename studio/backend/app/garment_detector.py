"""CLIP zero-shot garment presence detector and 512-d embedding extractor.

Uses WARDIQ's pinned `openai/clip-vit-base-patch32` revision
(`3d74acf9a28c67741b2f4f2ea7635f0aaf6f0268`) to:
1. Distinguish real clothing/footwear/fashion-bag photos from non-clothing images
   (sky, pets, screenshots, landscapes, food, furniture, documents) for both upload
   preview (`/api/uploads/inspect`) and final save (`POST /api/wardrobe/items`).
2. Extract L2-normalized float32 512-d image embeddings matching
   `wardiq.representation.clip_embeddings` for `wardiq.compatibility.pair_features`.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from PIL import Image

from app.config import REPO_ROOT
from wardiq.representation.clip_embeddings import (
    CLIP_MODEL_ID,
    CLIP_MODEL_REVISION,
    normalize_embeddings,
)

logger = logging.getLogger(__name__)

PINNED_CLIP_MODEL_ID = CLIP_MODEL_ID
PINNED_CLIP_REVISION = CLIP_MODEL_REVISION
PINNED_CLIP_VERSION_TAG = f"{PINNED_CLIP_MODEL_ID}@{PINNED_CLIP_REVISION}"

GARMENT_PROMPTS: tuple[str, ...] = (
    "a photo of a single clothing garment such as a shirt, hoodie, sweater, or jacket",
    "a photo of trousers, jeans, shorts, or a skirt",
    "a photo of a dress, jumpsuit, or coat",
    "a photo of shoes, sneakers, boots, loafers, or sandals",
    "a photo of a fashion handbag, tote bag, or wearable fashion accessory",
    "a fashion product photograph of apparel or footwear",
)

NON_GARMENT_PROMPTS: tuple[str, ...] = (
    "a photo of the sky, clouds, sunset, or nature landscape",
    "a photo of a pet, cat, dog, bird, or animal",
    "a computer screen, web page, mobile app interface, or software screenshot",
    "a photo of food, a meal, a drink, or kitchen items",
    "a photo of a car, vehicle, street, building, or room furniture",
    "a photo of a document, text page, chart, or abstract wallpaper",
    "a close-up selfie face portrait without a clothing item focus",
)

REJECTED_MESSAGE = "No garment detected. Upload a clear photo of one clothing item."
UNCERTAIN_MESSAGE = (
    "We could not clearly confirm a single garment in this photo. "
    "Please upload a clearer photo of one clothing item."
)


@dataclass(frozen=True)
class GarmentDetectionResult:
    decision: Literal["accepted", "uncertain", "rejected"]
    garment_confidence: float
    top_label: str
    message: str | None
    model_id: str
    mode: str


def _discover_git_common_repo_root(repo_root: Path) -> Path | None:
    """When running inside a git worktree, also resolve the main checkout root."""
    git_marker = repo_root / ".git"
    if git_marker.is_file():
        try:
            text = git_marker.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                gitdir = Path(text.split(":", 1)[1].strip())
                if not gitdir.is_absolute():
                    gitdir = (repo_root / gitdir).resolve()
                # <main>/.git/worktrees/<name> -> <main>
                if gitdir.parent.name == "worktrees" and gitdir.parent.parent.name == ".git":
                    return gitdir.parent.parent.parent.resolve()
        except OSError:
            return None
    return None


def _discover_local_clip_snapshot() -> Path | None:
    """Locate an already-cached local snapshot of the pinned WARDIQ CLIP model."""
    explicit = os.environ.get("WARDIQ_CLIP_MODEL_PATH", "").strip()
    if explicit:
        p = Path(explicit).expanduser().resolve()
        if p.is_dir() and (p / "config.json").is_file():
            return p

    candidate_roots: list[Path] = []
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        candidate_roots.append(Path(hf_home) / "hub")
    candidate_roots.append(Path.home() / ".cache" / "huggingface" / "hub")
    candidate_roots.append(REPO_ROOT / "artifacts" / "tester-model-cache" / "hub")

    common_root = _discover_git_common_repo_root(REPO_ROOT)
    if common_root is not None:
        candidate_roots.append(common_root / "artifacts" / "tester-model-cache" / "hub")

    try:
        import wardiq

        pkg_root = Path(wardiq.__file__).resolve().parents[2]
        candidate_roots.append(pkg_root / "artifacts" / "tester-model-cache" / "hub")
    except Exception:
        pass

    for hub_dir in candidate_roots:
        snaps_dir = hub_dir / "models--openai--clip-vit-base-patch32" / "snapshots"
        if not snaps_dir.is_dir():
            continue
        pinned = snaps_dir / PINNED_CLIP_REVISION
        if pinned.is_dir() and (pinned / "config.json").is_file():
            return pinned
        for child in sorted(snaps_dir.iterdir()):
            if child.is_dir() and (child / "config.json").is_file():
                return child
    return None


class ClipGarmentDetector:
    """Thread-safe lazy CLIP zero-shot garment detector and embedding extractor."""

    ACCEPT_THRESHOLD = 0.72
    UNCERTAIN_THRESHOLD = 0.35

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loaded = False
        self._load_error: str | None = None
        self._processor: Any = None
        self._model: Any = None
        self._text_features: Any = None
        self._source_description: str = "uninitialized"

    @property
    def is_available(self) -> bool:
        if self._loaded:
            return self._model is not None
        return _discover_local_clip_snapshot() is not None or (
            os.environ.get("WARDIQ_CLIP_ALLOW_DOWNLOAD", "true").strip().lower()
            in {"1", "true", "yes"}
        )

    @property
    def source_description(self) -> str:
        if self._loaded:
            return self._source_description
        snap = _discover_local_clip_snapshot()
        if snap is not None:
            return f"local_cache:{snap.name[:12]}"
        return f"huggingface:{PINNED_CLIP_MODEL_ID}@{PINNED_CLIP_REVISION[:12]}"

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            try:
                import torch
                from transformers import CLIPModel, CLIPProcessor

                local_snap = _discover_local_clip_snapshot()
                if local_snap is not None:
                    processor = CLIPProcessor.from_pretrained(
                        str(local_snap), local_files_only=True
                    )
                    model = CLIPModel.from_pretrained(str(local_snap), local_files_only=True)
                    self._source_description = f"local_cache:{local_snap.name[:12]}"
                else:
                    allow_dl = os.environ.get(
                        "WARDIQ_CLIP_ALLOW_DOWNLOAD", "true"
                    ).strip().lower() in {
                        "1",
                        "true",
                        "yes",
                    }
                    if not allow_dl:
                        raise RuntimeError("CLIP model not cached locally and download disabled.")
                    processor = CLIPProcessor.from_pretrained(
                        PINNED_CLIP_MODEL_ID, revision=PINNED_CLIP_REVISION
                    )
                    model = CLIPModel.from_pretrained(
                        PINNED_CLIP_MODEL_ID, revision=PINNED_CLIP_REVISION
                    )
                    self._source_description = (
                        f"hf:{PINNED_CLIP_MODEL_ID}@{PINNED_CLIP_REVISION[:12]}"
                    )

                model.eval()
                all_prompts = list(GARMENT_PROMPTS) + list(NON_GARMENT_PROMPTS)
                with torch.inference_mode():
                    text_inputs = processor(text=all_prompts, return_tensors="pt", padding=True)
                    text_feats = model.get_text_features(**text_inputs)
                    if hasattr(text_feats, "image_embeds"):
                        text_feats = text_feats.image_embeds
                    elif hasattr(text_feats, "pooler_output"):
                        text_feats = text_feats.pooler_output
                    text_feats = text_feats / text_feats.norm(dim=-1, keepdim=True)

                self._processor = processor
                self._model = model
                self._text_features = text_feats
                self._load_error = None
                logger.info("Loaded CLIP garment presence detector (%s)", self._source_description)
            except Exception as exc:
                self._load_error = str(exc)
                self._model = None
                logger.warning("CLIP garment detector unavailable: %s", exc)
            finally:
                self._loaded = True

    def _compute_image_embedding_tensor(self, image: Image.Image) -> tuple[Any, list[float]]:
        self._ensure_loaded()
        if self._model is None or self._processor is None or self._text_features is None:
            raise RuntimeError(
                f"Garment detector model is unavailable: {self._load_error or 'not loaded'}"
            )
        import torch

        with torch.inference_mode():
            img_inputs = self._processor(images=image.convert("RGB"), return_tensors="pt")
            img_feats = self._model.get_image_features(**img_inputs)
            if hasattr(img_feats, "image_embeds"):
                img_feats = img_feats.image_embeds
            elif hasattr(img_feats, "pooler_output"):
                img_feats = img_feats.pooler_output
            raw_np = img_feats.detach().cpu().numpy().astype(np.float32)
            norm_np = normalize_embeddings(raw_np)
            norm_tensor = torch.from_numpy(norm_np).to(self._text_features.device)
        return norm_tensor, [float(v) for v in norm_np[0].tolist()]

    def detect_and_embed(self, image: Image.Image) -> tuple[GarmentDetectionResult, list[float]]:
        """Run garment screening and extract the L2-normalized 512-d CLIP embedding in one pass."""
        import torch

        norm_tensor, embedding_list = self._compute_image_embedding_tensor(image)

        all_prompts = list(GARMENT_PROMPTS) + list(NON_GARMENT_PROMPTS)
        n_garment = len(GARMENT_PROMPTS)

        with torch.inference_mode():
            logits = (norm_tensor @ self._text_features.T) * self._model.logit_scale.exp()
            probs = torch.softmax(logits, dim=-1)[0]

            garment_prob = float(probs[:n_garment].sum().item())
            best_idx = int(probs.argmax().item())
            top_is_garment = best_idx < n_garment
            top_label = all_prompts[best_idx]

        rounded = round(garment_prob, 4)

        if garment_prob >= self.ACCEPT_THRESHOLD and top_is_garment:
            result = GarmentDetectionResult(
                decision="accepted",
                garment_confidence=rounded,
                top_label=top_label,
                message=None,
                model_id=PINNED_CLIP_MODEL_ID,
                mode="clip_zero_shot",
            )
        elif garment_prob >= self.UNCERTAIN_THRESHOLD:
            result = GarmentDetectionResult(
                decision="uncertain",
                garment_confidence=rounded,
                top_label=top_label,
                message=UNCERTAIN_MESSAGE,
                model_id=PINNED_CLIP_MODEL_ID,
                mode="clip_zero_shot",
            )
        else:
            result = GarmentDetectionResult(
                decision="rejected",
                garment_confidence=rounded,
                top_label=top_label,
                message=REJECTED_MESSAGE,
                model_id=PINNED_CLIP_MODEL_ID,
                mode="clip_zero_shot",
            )
        return result, embedding_list

    def detect(self, image: Image.Image) -> GarmentDetectionResult:
        """Classify whether an RGB garment photo clearly shows a clothing item."""
        result, _embedding = self.detect_and_embed(image)
        return result

    def extract_embedding(self, image: Image.Image) -> list[float] | None:
        """Best-effort extraction of an L2-normalized 512-d CLIP embedding."""
        try:
            _tensor, embedding_list = self._compute_image_embedding_tensor(image)
            return embedding_list
        except Exception as exc:
            logger.warning("Could not extract CLIP embedding: %s", exc)
            return None


_SHARED_DETECTOR = ClipGarmentDetector()


def get_garment_detector() -> ClipGarmentDetector:
    return _SHARED_DETECTOR
