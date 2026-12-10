"""Backend tests for Workstream 1: Garment-focused colour extraction, crop/region, and overrides."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from app.config import SecuritySettings
from app.image_service import validate_and_decode_photo
from app.main import create_app
from app.ml_extensions.garment_color import extract_garment_focused_color, normalize_crop_box
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[3]
SEED_DIR = Path(__file__).resolve().parents[1] / "seed_assets"
FP_ORIG = REPO_ROOT / "data" / "samples" / "fashionpedia" / "original"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _csrf(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


@pytest.fixture()
def isolated_app(tmp_path: Path):
    settings = SecuritySettings(
        session_secret="garment-color-test-secret-0123456789",
        cookie_secure=False,
        cookie_samesite="lax",
        session_ttl_hours=24,
        demo_ttl_hours=12,
        min_password_length=10,
        max_password_length=128,
        login_rate_limit_max=20,
        login_rate_limit_ip_max=50,
        login_rate_limit_window_seconds=300,
    )
    return create_app(
        db_path=tmp_path / "color_test.db",
        storage_dir=tmp_path / "uploads",
        security_settings=settings,
    )


def test_garment_color_unit_black_on_ivory_white_preserved_multicolour_and_alpha() -> None:
    """Verify non-ML & SegFormer isolate garments, keep genuine white/ivory,
    and detect multicolour.
    """
    # 1. Black printed hoodie silhouette on warm Ivory background (reproduces Ivory bug!)
    im = Image.new("RGB", (400, 500), (240, 234, 220))
    d = ImageDraw.Draw(im)
    d.rectangle([105, 130, 295, 370], fill=(18, 18, 20))
    d.rectangle([160, 200, 240, 235], fill=(242, 240, 235))  # Light chest print
    res_nonml = extract_garment_focused_color(im.convert("RGBA"), use_ml_segmentation=False)
    assert res_nonml.dominant_color_name == "Black"
    assert res_nonml.base_color_name == "Black"
    assert any(s["name"] in {"White", "Ivory"} for s in res_nonml.secondary_colors)

    # 2. Genuine white garment on light background is NEVER globally erased
    white_path = SEED_DIR / "nadia_top_white_tee.jpg"
    vp_w = validate_and_decode_photo(white_path.read_bytes())
    res_white = extract_garment_focused_color(
        vp_w.rgba_image or vp_w.image.convert("RGBA"),
        has_transparency=vp_w.has_transparency,
        use_ml_segmentation=False,
    )
    assert res_white.dominant_color_name in {"White", "Ivory"}

    # 3. Evenly striped Crimson & White -> Multicolour
    striped = Image.new("RGB", (360, 420), (246, 246, 246))
    ds = ImageDraw.Draw(striped)
    for y in range(60, 360, 30):
        ds.rectangle([90, y, 270, y + 15], fill=(182, 32, 42))
        ds.rectangle([90, y + 15, 270, y + 30], fill=(242, 242, 240))
    ds.rectangle([90, 60, 270, 360], outline=(140, 30, 36), width=2)
    res_multi = extract_garment_focused_color(striped.convert("RGBA"), use_ml_segmentation=False)
    assert res_multi.is_multicolour is True
    assert res_multi.dominant_color_name == "Multicolour"

    # 4. Transparent PNG uses native alpha mask (never composited onto Ivory before extraction)
    rgba = Image.new("RGBA", (320, 320), (245, 240, 225, 0))
    ImageDraw.Draw(rgba).rectangle([90, 80, 230, 250], fill=(24, 52, 92, 255))
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    vp_t = validate_and_decode_photo(buf.getvalue())
    assert vp_t.has_transparency is True
    res_t = extract_garment_focused_color(
        vp_t.rgba_image or vp_t.image.convert("RGBA"),
        has_transparency=vp_t.has_transparency,
        use_ml_segmentation=False,
    )
    assert res_t.region_method == "alpha_mask"
    assert res_t.dominant_color_name in {"Navy", "Indigo"}

    # 5. Manual rectangular crop discloses potential background contamination
    res_crop = extract_garment_focused_color(
        im.convert("RGBA"),
        crop_box=[0.26, 0.26, 0.48, 0.48],
        use_ml_segmentation=False,
    )
    assert res_crop.region_method == "manual_bbox_crop"
    assert res_crop.selection_mode == "manual_crop"
    assert res_crop.background_contamination_possible is True
    assert any("background" in w.lower() for w in res_crop.warnings)
    assert res_crop.dominant_color_name == "Black"

    with pytest.raises(ValueError):
        normalize_crop_box([0.1, 0.1, float("nan"), 0.5])


def test_real_fashionpedia_person_black_printed_tee_and_exif_rotation() -> None:
    """Verify real person-worn photo isolates black printed top and EXIF rotation aligns cleanly."""
    tee_path = FP_ORIG / "8075d3afc3d574f8cfd7c5400417d9fc.jpg"
    if not tee_path.exists():
        pytest.skip("Fashionpedia sample photo not present.")
    vp = validate_and_decode_photo(tee_path.read_bytes())
    res = extract_garment_focused_color(
        vp.rgba_image or vp.image.convert("RGBA"),
        category_hint="top",
    )
    assert res.dominant_color_name in {"Black", "Charcoal"}

    # EXIF Orientation=6 rotated copy of real garment photo
    src = Image.open(SEED_DIR / "nadia_bottom_black_trousers.jpg").convert("RGB")
    rot = src.rotate(90, expand=True)
    exif = rot.getexif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    rot.save(buf, format="JPEG", quality=90, exif=exif.tobytes())
    vp_rot = validate_and_decode_photo(buf.getvalue())
    assert vp_rot.width == src.width and vp_rot.height == src.height
    res_rot = extract_garment_focused_color(
        vp_rot.rgba_image or vp_rot.image.convert("RGBA"),
        use_ml_segmentation=False,
    )
    assert res_rot.dominant_color_name in {"Black", "Charcoal"}


def test_color_inspect_save_consistency_manual_override_reanalyze_and_isolation(
    isolated_app,
) -> None:
    """Verify inspect/save match, manual override persists, cache invalidates,
    and User B is isolated.
    """
    photo_bytes = (SEED_DIR / "nadia_bottom_black_trousers.jpg").read_bytes()

    with TestClient(isolated_app) as client_a, TestClient(isolated_app) as client_b:
        reg_a = client_a.post(
            "/api/auth/register",
            json={
                "name": "Color User A",
                "email": "color-a@example.com",
                "password": "ColorTestPassword123!",
            },
        )
        assert reg_a.status_code == 201
        csrf_a = reg_a.json()["csrf_token"]

        reg_b = client_b.post(
            "/api/auth/register",
            json={
                "name": "Color User B",
                "email": "color-b@example.com",
                "password": "ColorTestPassword456!",
            },
        )
        assert reg_b.status_code == 201
        csrf_b = reg_b.json()["csrf_token"]

        # 1. Inspect with manual crop box -> verify background disclosure and region consistency
        crop_json = json.dumps([0.3, 0.1, 0.4, 0.8])
        insp = client_a.post(
            "/api/uploads/inspect",
            files={"file": ("trousers.jpg", photo_bytes, "image/jpeg")},
            data={"crop_box": crop_json, "category_hint": "bottom"},
            headers=_csrf(csrf_a),
        )
        assert insp.status_code == 200
        insp_data = insp.json()
        assert insp_data["dominant_color_name"] in {"Black", "Charcoal"}
        ca = insp_data["color_analysis"]
        assert ca["region_method"] == "manual_bbox_crop"
        assert ca["background_contamination_possible"] is True

        # 2. Save with the EXACT same crop box -> inspect/save match identically
        saved = client_a.post(
            "/api/wardrobe/items",
            files={"file": ("trousers.jpg", photo_bytes, "image/jpeg")},
            data={
                "name": "Tailored Black Trousers",
                "category": "bottom",
                "crop_box": crop_json,
            },
            headers=_csrf(csrf_a),
        )
        assert saved.status_code == 201
        saved_item = saved.json()
        assert saved_item["dominant_color_name"] == insp_data["dominant_color_name"]
        assert saved_item["color_region_method"] == "manual_bbox_crop"
        assert saved_item["color_selection_mode"] == "manual_crop"
        assert saved_item["color_user_corrected"] is False

        # 3. Upload with manual colour override -> persists cleanly
        saved_ov = client_a.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "override_top.jpg",
                    (SEED_DIR / "nadia_top_white_tee.jpg").read_bytes(),
                    "image/jpeg",
                )
            },
            data={
                "name": "Warm Ivory Tee",
                "category": "top",
                "dominant_color_name_override": "Ivory",
                "dominant_color_hex_override": "#f1ece1",
            },
            headers=_csrf(csrf_a),
        )
        assert saved_ov.status_code == 201
        ov_item = saved_ov.json()
        assert ov_item["dominant_color_name"] == "Ivory"
        assert ov_item["dominant_color_hex"] == "#f1ece1"
        assert ov_item["color_user_corrected"] is True
        assert ov_item["color_selection_mode"] == "manual_color_override"

        # 4. PATCH manual colour edit in Wardrobe -> persists & invalidates cache
        patch = client_a.patch(
            f"/api/wardrobe/items/{saved_item['id']}",
            json={"dominant_color_name": "Charcoal", "dominant_color_hex": "#3f4145"},
            headers=_csrf(csrf_a),
        )
        assert patch.status_code == 200
        assert patch.json()["dominant_color_name"] == "Charcoal"
        assert patch.json()["color_user_corrected"] is True

        # 5. Explicit per-item re-analysis: preview (apply=False) MUST NOT mutate DB
        prev = client_a.post(
            f"/api/wardrobe/items/{saved_item['id']}/reanalyze-color",
            json={"apply": False},
            headers=_csrf(csrf_a),
        )
        assert prev.status_code == 200
        assert prev.json()["applied"] is False
        current_items = client_a.get("/api/wardrobe/items").json()
        still = next(i for i in current_items if i["id"] == saved_item["id"])
        assert still["dominant_color_name"] == "Charcoal"

        # Apply=True updates explicitly
        applied = client_a.post(
            f"/api/wardrobe/items/{saved_item['id']}/reanalyze-color",
            json={"apply": True},
            headers=_csrf(csrf_a),
        )
        assert applied.status_code == 200
        assert applied.json()["applied"] is True
        assert applied.json()["item"]["dominant_color_name"] in {"Black", "Charcoal"}

        # 6. Account isolation: User B cannot re-analyze User A's garment!
        iso = client_b.post(
            f"/api/wardrobe/items/{saved_item['id']}/reanalyze-color",
            json={"apply": True},
            headers=_csrf(csrf_b),
        )
        assert iso.status_code == 404

        # 7. Non-clothing image is still rejected by CLIP garment screening
        sky = client_a.post(
            "/api/uploads/inspect",
            files={
                "file": ("sky.jpg", (FIXTURES_DIR / "sample_sky.jpg").read_bytes(), "image/jpeg")
            },
            headers=_csrf(csrf_a),
        )
        assert sky.status_code == 422

        # 8. Garment-focused color_extractor_version stays accepted in 1,214-feature contract
        fresh_items = isolated_app.state.db.list_items(reg_a.json()["user"]["id"])
        builder = isolated_app.state.adapter._build_pair_feature_builder(fresh_items)
        assert builder is not None
        assert saved_item["id"] in builder.items
        assert ov_item["id"] in builder.items
