"""Photo validation, normalization, JPEG encoding for pluggable storage, and color naming."""

from __future__ import annotations

import io
import math
import warnings
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import (
    ALLOWED_IMAGE_FORMATS,
    MAX_IMAGE_HEIGHT,
    MAX_IMAGE_PIXELS,
    MAX_IMAGE_WIDTH,
    MAX_UPLOAD_BYTES,
    MIN_IMAGE_HEIGHT,
    MIN_IMAGE_WIDTH,
    MIN_UPLOAD_BYTES,
    THUMBNAIL_MAX_DIM,
)


class PhotoValidationError(ValueError):
    """Raised when an uploaded photo fails type, size, dimension, or decoding checks."""


@dataclass(frozen=True)
class ValidatedPhoto:
    image: Image.Image
    width: int
    height: int
    original_format: str
    size_bytes: int
    rgba_image: Image.Image | None = None
    has_transparency: bool = False


def validate_and_decode_photo(raw_bytes: bytes) -> ValidatedPhoto:
    """Strictly validate raw photo bytes for format, size, and pixel dimensions."""
    size_bytes = len(raw_bytes)
    if size_bytes < MIN_UPLOAD_BYTES:
        raise PhotoValidationError("The uploaded file is empty or too small to be a valid photo.")
    if size_bytes > MAX_UPLOAD_BYTES:
        max_mb = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise PhotoValidationError(
            f"Photo is too large ({size_bytes / (1024 * 1024):.1f} MB). Maximum supported size is "
            f"{max_mb} MB."
        )

    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(io.BytesIO(raw_bytes)) as source:
                fmt = (source.format or "").upper()
                if fmt not in ALLOWED_IMAGE_FORMATS:
                    raise PhotoValidationError(
                        f"Unsupported image format '{fmt or 'unknown'}'. Please upload a JPEG, "
                        "PNG, or WebP garment photo."
                    )

                width, height = source.size
                if width < MIN_IMAGE_WIDTH or height < MIN_IMAGE_HEIGHT:
                    raise PhotoValidationError(
                        f"Photo dimensions ({width}×{height}px) are too small. Use at least "
                        f"{MIN_IMAGE_WIDTH}×{MIN_IMAGE_HEIGHT}px."
                    )
                if (
                    width > MAX_IMAGE_WIDTH
                    or height > MAX_IMAGE_HEIGHT
                    or width * height > MAX_IMAGE_PIXELS
                ):
                    raise PhotoValidationError(
                        f"Photo dimensions ({width}×{height}px) exceed the supported limit "
                        f"({MAX_IMAGE_WIDTH}×{MAX_IMAGE_HEIGHT}px, max 25 MP)."
                    )

                source.load()
                oriented = ImageOps.exif_transpose(source)
                has_alpha = oriented.mode in ("RGBA", "LA") or (
                    oriented.mode == "P" and "transparency" in oriented.info
                )
                if has_alpha:
                    rgba = oriented.convert("RGBA")
                    alpha_extrema = rgba.split()[-1].getextrema()
                    real_transparency = bool(alpha_extrema and alpha_extrema[0] < 250)
                    canvas = Image.new("RGBA", rgba.size, (246, 245, 240, 255))
                    canvas.alpha_composite(rgba)
                    rgb = canvas.convert("RGB")
                else:
                    rgba = oriented.convert("RGBA")
                    real_transparency = False
                    rgb = oriented.convert("RGB")

                out_w, out_h = rgb.size
                return ValidatedPhoto(
                    image=rgb,
                    width=out_w,
                    height=out_h,
                    original_format=fmt,
                    size_bytes=size_bytes,
                    rgba_image=rgba,
                    has_transparency=real_transparency,
                )
        except PhotoValidationError:
            raise
        except (
            UnidentifiedImageError,
            OSError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise PhotoValidationError(
                "Could not decode this file as a valid JPEG, PNG, or WebP image. Please choose a "
                "different garment photo."
            ) from exc


def encode_garment_jpeg(image: Image.Image) -> tuple[bytes, int, int]:
    """Normalize and encode a garment photo to JPEG bytes ready for PhotoStorage."""
    copy = image.copy()
    copy.thumbnail((THUMBNAIL_MAX_DIM, THUMBNAIL_MAX_DIM), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    copy.save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue(), copy.size[0], copy.size[1]


def rgb_to_hex(rgb: tuple[int, int, int] | list[int] | np.ndarray) -> str:
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    return f"#{r:02x}{g:02x}{b:02x}"


def name_lab_color(L: float, a: float, b: float) -> str:
    """Convert CIE LAB coordinates into a concise fashion color label."""
    chroma = math.hypot(a, b)
    hue = math.degrees(math.atan2(b, a)) % 360.0
    if chroma < 7.5:
        if L < 22:
            return "Black"
        if L < 38:
            return "Charcoal"
        if L < 58:
            return "Slate Grey"
        if L < 78:
            return "Stone"
        if L < 93:
            return "Ivory"
        return "White"

    # Warm near-neutral light colours (genuine cream/ivory/beige fabrics)
    if L >= 84 and chroma < 15.5 and 45 <= hue < 115:
        return "Ivory"
    if L >= 70 and chroma < 18.0 and 50 <= hue < 105:
        return "Beige"

    if hue < 22 or hue >= 342:
        if L < 35:
            return "Burgundy"
        if L > 72:
            return "Blush"
        return "Crimson"
    if hue < 50:
        if L < 45:
            return "Rust"
        if chroma < 24:
            return "Terracotta"
        return "Coral"
    if hue < 78:
        if L < 42:
            return "Espresso"
        if L < 68:
            return "Camel"
        return "Sand"
    if hue < 112:
        if L < 48:
            return "Olive"
        if chroma < 26:
            return "Khaki"
        return "Ochre"
    if hue < 168:
        if L < 42:
            return "Forest Green"
        if chroma < 25:
            return "Sage"
        return "Emerald"
    if hue < 215:
        if L < 45:
            return "Teal"
        return "Aqua"
    if hue < 292:
        if L < 34:
            return "Navy"
        if L < 58:
            return "Indigo"
        return "Sky Blue"
    if hue < 328:
        if L < 42:
            return "Plum"
        return "Lavender"
    return "Rose"


def pick_primary_garment_swatch(swatches: list[dict[str, Any]]) -> dict[str, Any]:
    """Select the primary garment swatch while avoiding studio-white background dominance."""
    if not swatches:
        return {
            "L": 50.0,
            "a": 0.0,
            "b": 0.0,
            "proportion": 1.0,
            "hex": "#777777",
            "name": "Neutral",
        }

    non_studio_bg = [
        sw for sw in swatches if not (sw["L"] >= 93.5 and math.hypot(sw["a"], sw["b"]) < 5.0)
    ]
    non_bg_mass = sum(sw["proportion"] for sw in non_studio_bg)
    if non_studio_bg and non_bg_mass >= 0.16:
        return max(non_studio_bg, key=lambda sw: sw["proportion"])
    return swatches[0]
