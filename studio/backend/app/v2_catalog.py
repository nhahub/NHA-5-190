"""Studio v2 Independent Egyptian Online-Brand Catalog & Product Matching Service.

Implements Sections 8-10:
- Candidate Egyptian independent online brands seeded strictly as `pending_review` (inactive)
  until written brand/feed permission is verified by an administrator.
- SSRF-safe URL validation restricting destinations to HTTPS approved brand domains and
  rejecting private/loopback/link-local/metadata IPs or unsafe redirects.
- Variant-level price, currency (never silently assuming EGP), explicit `price_excludes_delivery`,
  explicit `in_stock` / `out_of_stock` / `unknown` stock states, and staleness tracking.
- Admin-only idempotent import, review, and deactivation.
- Honest budget (EGP), separate top/bottom/footwear size labels, and shopping-preference
  (menswear/womenswear/mixed/no_preference + unisex) matching against reliable v2 gap analysis.
"""

from __future__ import annotations

import ipaddress
import socket
from datetime import timedelta
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from app.config import SUBCATEGORY_BY_ID, VALID_CATEGORY_IDS
from app.db import StudioDatabase
from app.security import parse_utc_iso, utc_now, utc_now_iso

STALE_AFTER_DAYS = 7

# Revalidated candidate independent Egyptian online brands (ALL inactive/pending_review by default!)
CANDIDATE_EGYPTIAN_BRANDS: list[dict[str, str]] = [
    {
        "id": "brand_nori_eg",
        "name": "NORI",
        "domain": "norieg.com",
        "website_url": "https://norieg.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Egyptian streetwear (hoodies, sweatpants, crewnecks, sets). "
            "Inactive pending partner feed/image permission."
        ),
    },
    {
        "id": "brand_notfound_eg",
        "name": "NOTFOUND",
        "domain": "notfoundco.com",
        "website_url": "https://notfoundco.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Cairo unisex minimal streetwear (tees, denim, sets). "
            "Inactive pending partner feed/image permission."
        ),
    },
    {
        "id": "brand_shal_eg",
        "name": "Shal Egypt",
        "domain": "shalegypt.com",
        "website_url": "https://shalegypt.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Egyptian contemporary modest womenswear (dresses, pants, "
            "skirts, tops). Inactive pending partner feed/image permission."
        ),
    },
    {
        "id": "brand_masar_eg",
        "name": "Masar Store",
        "domain": "masarstore.com",
        "website_url": "https://masarstore.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Egyptian cotton basics & oversized tees. Caution: exclude "
            "imported-brand section. Inactive pending permission."
        ),
    },
    {
        "id": "brand_broos_eg",
        "name": "BROOS",
        "domain": "broos.store",
        "website_url": "https://broos.store/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Cairo heavyweight streetwear drops (hoodies, tees). Inactive "
            "pending partner feed/image permission."
        ),
    },
    {
        "id": "brand_akhwat_eg",
        "name": "Akhwat Designs",
        "domain": "akhwatdesigns.myshopify.com",
        "website_url": "https://akhwatdesigns.myshopify.com/",
        "status": "inactive",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Caution: prior expired promotional text observed. Kept inactive pending fresh review "
            "and permission."
        ),
    },
    {
        "id": "brand_reved_eg",
        "name": "Réved",
        "domain": "revedeg.shop",
        "website_url": "https://revedeg.shop/",
        "status": "inactive",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: Egyptian women's label with limited inspected assortment. "
            "Kept inactive pending permission."
        ),
    },
    {
        "id": "brand_aevora_eg",
        "name": "AEVORA",
        "domain": "aevorawear.com",
        "website_url": "https://aevorawear.com/",
        "status": "inactive",
        "permission_basis": "unverified_unreachable",
        "notes": "Caution: could not be opened reliably during follow-up. Kept inactive.",
    },
    {
        "id": "brand_zilal_eg",
        "name": "Zilal",
        "domain": "zilal.store",
        "website_url": "https://zilal.store/",
        "status": "inactive",
        "permission_basis": "unverified_pending_brand_permission",
        "notes": (
            "Revalidated 2026-12-09: modest hijabs/abayas; search description and assortment "
            "differed. Kept inactive."
        ),
    },
    {
        "id": "brand_evermore_eg",
        "name": "Evermore Egypt",
        "domain": "evermoreegypt.com",
        "website_url": "https://evermoreegypt.com/",
        "status": "inactive",
        "permission_basis": "out_of_scope_homewear",
        "notes": (
            "Revalidated 2026-12-09: loungewear/homewear emphasis (pajamas, robes). Kept inactive "
            "for daily outfit catalog."
        ),
    },
]


class CatalogValidationError(ValueError):
    """Raised when an imported URL, domain, or catalog payload violates safety or schema rules."""


def validate_catalog_url(
    url: str, *, allowed_domain: str | None = None, check_dns: bool = False
) -> str:
    """Validate an imported product/size-guide URL with SSRF protections."""
    raw = (url or "").strip()
    if not raw or len(raw) > 2048:
        raise CatalogValidationError("URL must be a non-empty HTTPS URL under 2048 characters.")
    parsed = urlparse(raw)
    if parsed.scheme != "https":
        raise CatalogValidationError("Only HTTPS URLs are permitted for catalog records.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise CatalogValidationError(
            "URL must contain a valid hostname without embedded credentials."
        )

    host = parsed.hostname.lower().rstrip(".").strip("[]")
    if (
        host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}
        or host.endswith(".local")
        or host.endswith(".internal")
    ):
        raise CatalogValidationError("Local, loopback, or internal hostnames are blocked.")

    # Reject raw IPv4/IPv6 literals (private, loopback, link-local, metadata 169.254.169.254, ULA
    # fd00::/8, etc.)
    is_ip_literal = False
    try:
        ipaddress.ip_address(host)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False
    if is_ip_literal:
        raise CatalogValidationError("Direct IP literal URLs are blocked for catalog records.")

    if allowed_domain:
        dom = allowed_domain.lower().rstrip(".")
        if host != dom and not host.endswith(f".{dom}"):
            raise CatalogValidationError(
                f"URL host '{host}' does not belong to approved brand domain '{dom}'."
            )

    if check_dns:
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            for _fam, _type, _proto, _canon, sockaddr in infos:
                ip_obj = ipaddress.ip_address(sockaddr[0])
                if (
                    ip_obj.is_private
                    or ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj.is_multicast
                    or ip_obj.is_reserved
                ):
                    raise CatalogValidationError(
                        f"Resolved IP for '{host}' is non-public and blocked."
                    )
        except socket.gaierror as exc:
            raise CatalogValidationError(f"Could not resolve hostname '{host}'.") from exc

    return raw


def validate_redirect_chain(
    urls: list[str], *, allowed_domain: str | None = None, check_dns: bool = False
) -> list[str]:
    """Validate every hop in an HTTP redirect chain (string checks alone are insufficient for live
    fetches).
    """
    if len(urls) > 5:
        raise CatalogValidationError("Redirect chain exceeds maximum allowed hops (5).")
    return [
        validate_catalog_url(u, allowed_domain=allowed_domain, check_dns=check_dns) for u in urls
    ]


def seed_candidate_brands(db: StudioDatabase) -> None:
    """Idempotently register the 10 revalidated candidate Egyptian brands
    as pending_review/inactive.
    """
    now = utc_now_iso()
    with db.connect() as conn:
        for b in CANDIDATE_EGYPTIAN_BRANDS:
            conn.execute(
                """
                INSERT OR IGNORE INTO catalog_brands (
                    id, name, domain, website_url, status,
                    permission_basis, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b["id"],
                    b["name"],
                    b["domain"],
                    b["website_url"],
                    b["status"],
                    b["permission_basis"],
                    b["notes"],
                    now,
                    now,
                ),
            )


def list_catalog_brands(db: StudioDatabase) -> list[dict[str, Any]]:
    seed_candidate_brands(db)
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT b.*,
                   (
                       SELECT COUNT(*) FROM catalog_products p
                       WHERE p.brand_id = b.id AND p.status = 'active'
                   ) AS active_product_count
            FROM catalog_brands b
            ORDER BY CASE b.status
                WHEN 'approved' THEN 0
                WHEN 'pending_review' THEN 1
                ELSE 2
            END, b.name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_catalog_brand(
    db: StudioDatabase,
    *,
    name: str,
    domain: str,
    website_url: str,
    status: str = "pending_review",
    permission_basis: str = "unverified_pending_brand_permission",
    notes: str = "",
) -> dict[str, Any]:
    if status not in {"pending_review", "approved", "inactive"}:
        raise CatalogValidationError(
            "Brand status must be 'pending_review', 'approved', or 'inactive'."
        )
    clean_domain = domain.strip().lower().rstrip("/")
    validate_catalog_url(website_url, allowed_domain=clean_domain)
    now = utc_now_iso()
    with db.connect() as conn:
        existing = conn.execute(
            "SELECT id FROM catalog_brands WHERE domain = ?", (clean_domain,)
        ).fetchone()
        if existing:
            brand_id = str(existing["id"])
            conn.execute(
                """
                UPDATE catalog_brands
                SET name = ?, website_url = ?, status = ?,
                    permission_basis = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    name.strip(),
                    website_url.strip(),
                    status,
                    permission_basis.strip(),
                    notes.strip(),
                    now,
                    brand_id,
                ),
            )
        else:
            brand_id = f"brand_{uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO catalog_brands (
                    id, name, domain, website_url, status,
                    permission_basis, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    brand_id,
                    name.strip(),
                    clean_domain,
                    website_url.strip(),
                    status,
                    permission_basis.strip(),
                    notes.strip(),
                    now,
                    now,
                ),
            )
        row = conn.execute("SELECT * FROM catalog_brands WHERE id = ?", (brand_id,)).fetchone()
        assert row is not None
        return dict(row)


def import_catalog_products(
    db: StudioDatabase,
    *,
    brand_id: str,
    products: list[dict[str, Any]],
    import_mode: str = "authoritative_snapshot",
) -> dict[str, Any]:
    """Idempotently import/update reviewed products & variants for a registered brand.

    `import_mode`:
      - `authoritative_snapshot` (default): Incoming variant list for a product is authoritative;
        previously stored variants omitted from the snapshot are retired (`stock_status =
        'retired'`).
      - `incremental`: Updates/inserts only supplied variants; untouched variants remain subject to
        per-variant freshness checks during matching.
    """
    if import_mode not in {"authoritative_snapshot", "incremental"}:
        raise CatalogValidationError(
            "import_mode must be 'authoritative_snapshot' or 'incremental'."
        )
    with db.connect() as conn:
        brand = conn.execute("SELECT * FROM catalog_brands WHERE id = ?", (brand_id,)).fetchone()
        if brand is None:
            raise CatalogValidationError(f"Brand '{brand_id}' not found.")
        brand_dict = dict(brand)
        allowed_domain = brand_dict["domain"]

        inserted = 0
        updated = 0
        now = utc_now_iso()

        for prod in products:
            ext_id = str(prod.get("external_id", "")).strip()
            title = str(prod.get("title", "")).strip()
            if not ext_id or not title:
                raise CatalogValidationError(
                    "Each product requires non-empty external_id and title."
                )

            source_url = validate_catalog_url(
                str(prod.get("source_url", "")), allowed_domain=allowed_domain
            )
            size_guide_url = prod.get("size_guide_url")
            if size_guide_url:
                size_guide_url = validate_catalog_url(
                    str(size_guide_url), allowed_domain=allowed_domain
                )
            image_url = prod.get("image_url")
            if image_url:
                image_url = validate_catalog_url(str(image_url), allowed_domain=allowed_domain)

            mapped_cat = str(prod.get("mapped_category", "")).strip()
            if mapped_cat not in VALID_CATEGORY_IDS:
                raise CatalogValidationError(f"Unsupported mapped_category '{mapped_cat}'.")
            mapped_sub = prod.get("mapped_subcategory")
            if mapped_sub:
                if (
                    mapped_sub not in SUBCATEGORY_BY_ID
                    or SUBCATEGORY_BY_ID[mapped_sub]["category"] != mapped_cat
                ):
                    raise CatalogValidationError(
                        f"Subcategory '{mapped_sub}' does not belong to category '{mapped_cat}'."
                    )

            ret_class = str(prod.get("retailer_classification") or "unknown").strip().lower()
            if ret_class not in {"menswear", "womenswear", "unisex", "unknown"}:
                raise CatalogValidationError(f"Invalid retailer_classification '{ret_class}'.")

            prod_status = str(prod.get("status") or "active").strip().lower()
            if prod_status not in {"active", "inactive", "stale"}:
                raise CatalogValidationError(f"Invalid product status '{prod_status}'.")

            verified_at = str(prod.get("verified_at") or now)
            provenance = str(
                prod.get("source_provenance") or brand_dict["permission_basis"]
            ).strip()
            is_synth = 1 if prod.get("is_synthetic_fixture") else 0
            img_perm = 1 if prod.get("image_permitted") else 0

            existing = conn.execute(
                "SELECT id FROM catalog_products WHERE brand_id = ? AND external_id = ?",
                (brand_id, ext_id),
            ).fetchone()
            if existing:
                product_id = str(existing["id"])
                conn.execute(
                    """
                    UPDATE catalog_products
                    SET source_url = ?, title = ?, source_category = ?, mapped_category = ?,
                        mapped_subcategory = ?, color_name = ?, retailer_classification = ?,
                        size_guide_url = ?, image_url = ?,
                        image_permitted = ?, is_synthetic_fixture = ?,
                        status = ?, source_provenance = ?, verified_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        source_url,
                        title,
                        str(prod.get("source_category") or mapped_cat),
                        mapped_cat,
                        mapped_sub,
                        str(prod.get("color_name") or "Unknown"),
                        ret_class,
                        size_guide_url,
                        image_url,
                        img_perm,
                        is_synth,
                        prod_status,
                        provenance,
                        verified_at,
                        now,
                        product_id,
                    ),
                )
                updated += 1
            else:
                product_id = f"cprod_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO catalog_products (
                        id, brand_id, external_id, source_url, title, source_category,
                        mapped_category, mapped_subcategory, color_name, retailer_classification,
                        size_guide_url, image_url, image_permitted, is_synthetic_fixture,
                        status, source_provenance, verified_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        product_id,
                        brand_id,
                        ext_id,
                        source_url,
                        title,
                        str(prod.get("source_category") or mapped_cat),
                        mapped_cat,
                        mapped_sub,
                        str(prod.get("color_name") or "Unknown"),
                        ret_class,
                        size_guide_url,
                        image_url,
                        img_perm,
                        is_synth,
                        prod_status,
                        provenance,
                        verified_at,
                        now,
                        now,
                    ),
                )
                inserted += 1

            seen_variant_ext_ids: set[str] = set()
            for var in prod.get("variants") or []:
                ext_vid = str(
                    var.get("external_variant_id") or var.get("size_label") or "default"
                ).strip()
                seen_variant_ext_ids.add(ext_vid)
                size_label = str(var.get("size_label") or "Unknown").strip()
                stock = str(var.get("stock_status") or "unknown").strip().lower()
                if stock not in {"in_stock", "out_of_stock", "unknown"}:
                    raise CatalogValidationError(f"Invalid variant stock_status '{stock}'.")
                price_amount = var.get("price_amount")
                if price_amount is not None:
                    price_amount = float(price_amount)
                    if price_amount < 0:
                        raise CatalogValidationError("Variant price_amount cannot be negative.")
                currency = str(var.get("currency")).strip().upper() if var.get("currency") else None
                excludes_del = 1 if var.get("price_excludes_delivery", True) else 0
                var_verified = str(var.get("verified_at") or verified_at)

                ex_var = conn.execute(
                    "SELECT id FROM catalog_variants WHERE product_id = ? AND external_variant_id "
                    "= ?",
                    (product_id, ext_vid),
                ).fetchone()
                if ex_var:
                    conn.execute(
                        """
                        UPDATE catalog_variants
                        SET size_label = ?, price_amount = ?, currency = ?,
                            price_excludes_delivery = ?, stock_status = ?, verified_at = ?
                        WHERE id = ?
                        """,
                        (
                            size_label,
                            price_amount,
                            currency,
                            excludes_del,
                            stock,
                            var_verified,
                            ex_var["id"],
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO catalog_variants (
                            id, product_id, external_variant_id, size_label,
                            price_amount, currency, price_excludes_delivery,
                            stock_status, verified_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            f"cvar_{uuid4().hex[:12]}",
                            product_id,
                            ext_vid,
                            size_label,
                            price_amount,
                            currency,
                            excludes_del,
                            stock,
                            var_verified,
                        ),
                    )

            if import_mode == "authoritative_snapshot":
                existing_vars = conn.execute(
                    "SELECT id, external_variant_id FROM catalog_variants WHERE product_id = ?",
                    (product_id,),
                ).fetchall()
                for ev in existing_vars:
                    if str(ev["external_variant_id"]) not in seen_variant_ext_ids:
                        conn.execute(
                            "UPDATE catalog_variants SET stock_status = 'out_of_stock', "
                            "verified_at = ? WHERE id = ?",
                            (now, ev["id"]),
                        )

    return {
        "brand_id": brand_id,
        "inserted": inserted,
        "updated": updated,
        "import_mode": import_mode,
    }


def set_catalog_product_status(
    db: StudioDatabase, *, product_id: str, status: str
) -> dict[str, Any] | None:
    if status not in {"active", "inactive", "stale"}:
        raise CatalogValidationError("Product status must be 'active', 'inactive', or 'stale'.")
    now = utc_now_iso()
    with db.connect() as conn:
        cur = conn.execute(
            "UPDATE catalog_products SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, product_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM catalog_products WHERE id = ?", (product_id,)).fetchone()
        return dict(row) if row else None


def _size_for_category(user: dict[str, Any], category: str) -> str | None:
    if category in {"top", "outerwear", "one_piece"}:
        return (user.get("size_top") or "").strip() or None
    if category == "bottom":
        return (user.get("size_bottom") or "").strip() or None
    if category == "footwear":
        return (user.get("size_footwear") or "").strip() or None
    return None


def _matches_shopping_preference(retailer_classification: str, user_pref: str) -> bool:
    if user_pref in {"no_preference", "mixed", ""}:
        return True
    if retailer_classification == "unisex":
        return True
    return retailer_classification == user_pref


def match_catalog_products_to_gap(
    db: StudioDatabase,
    *,
    user: dict[str, Any],
    items: list[dict[str, Any]],
    gap_analysis: dict[str, Any],
    include_synthetic_fixtures: bool = False,
    limit: int = 3,
) -> dict[str, Any]:
    """Match active, approved, non-stale, in-stock catalog products to a real wardrobe need."""
    seed_candidate_brands(db)

    if gap_analysis.get("outcome") == "no_useful_addition" or not gap_analysis.get("primary_need"):
        return {
            "status": "no_purchase_needed",
            "message": (
                "Your wardrobe already has balanced core coverage — WARDIQ will not recommend "
                "buying "
                "new items without a genuine wardrobe need."
            ),
            "target_category": None,
            "matches": [],
            "catalog_stats": _catalog_stats(db),
        }

    primary_need = gap_analysis["primary_need"]
    target_cat = primary_need["category"]
    rec_colors = {c.lower() for c in primary_need.get("recommended_colors", [])}
    max_budget = user.get("max_budget_egp")
    desired_size = _size_for_category(user, target_cat)
    shop_pref = user.get("shopping_preference") or "no_preference"
    stale_cutoff = utc_now() - timedelta(days=STALE_AFTER_DAYS)

    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT p.*, b.name AS brand_name, b.domain AS brand_domain, b.status AS brand_status,
                   b.permission_basis AS brand_permission
            FROM catalog_products p
            JOIN catalog_brands b ON b.id = p.brand_id
            WHERE p.mapped_category = ?
              AND p.status = 'active'
              AND b.status = 'approved'
              AND (? = 1 OR p.is_synthetic_fixture = 0)
            """,
            (target_cat, 1 if include_synthetic_fixtures else 0),
        ).fetchall()

        products = [dict(r) for r in rows]
        variants_by_prod: dict[str, list[dict[str, Any]]] = {}
        for p in products:
            vrows = conn.execute(
                "SELECT * FROM catalog_variants WHERE product_id = ? ORDER BY price_amount ASC",
                (p["id"],),
            ).fetchall()
            variants_by_prod[p["id"]] = [dict(v) for v in vrows]

    available_items = [it for it in items if it.get("availability", "available") == "available"]
    existing_same_cat = [it for it in available_items if it["category"] == target_cat]

    matched: list[dict[str, Any]] = []
    filtered_reasons: list[str] = []

    for prod in products:
        # Enforce freshness (stale offers hidden from purchasable recommendations)
        try:
            if parse_utc_iso(prod["verified_at"]) < stale_cutoff:
                filtered_reasons.append(f"{prod['title']}: stale verification timestamp")
                continue
        except Exception:
            continue

        if not _matches_shopping_preference(prod["retailer_classification"], shop_pref):
            filtered_reasons.append(
                f"{prod['title']}: retailer classification '{prod['retailer_classification']}' "
                f"filtered by preference '{shop_pref}'"
            )
            continue

        variants = variants_by_prod.get(prod["id"], [])
        eligible_variants: list[dict[str, Any]] = []
        for v in variants:
            # Never infer in_stock from size labels alone — require explicit stock_status ==
            # 'in_stock'
            if v["stock_status"] != "in_stock":
                continue
            # Enforce variant-level freshness (not just parent product timestamp!)
            try:
                if not v.get("verified_at") or parse_utc_iso(str(v["verified_at"])) < stale_cutoff:
                    continue
            except Exception:
                continue
            # If user set an EGP budget, strictly require known EGP currency and price <= budget
            if max_budget is not None:
                if (
                    v["currency"] != "EGP"
                    or v["price_amount"] is None
                    or float(v["price_amount"]) > float(max_budget)
                ):
                    continue
            # Size filter if user specified size for this category
            if desired_size and v["size_label"].strip().lower() != desired_size.lower():
                continue
            eligible_variants.append(v)

        if not eligible_variants:
            filtered_reasons.append(
                f"{prod['title']}: no fresh in-stock variant matching size/EGP budget"
            )
            continue

        best_var = eligible_variants[0]
        # Preliminary category-pair and declared-color filter (NOT trained visual compatibility!)
        same_cat_colors = {it["dominant_color_name"].lower() for it in existing_same_cat}
        col_lower = prod["color_name"].lower()
        color_bonus = 0.20 if col_lower in rec_colors else 0.0
        redundancy_pen = 0.15 if col_lower in same_cat_colors else 0.0
        score = round(0.75 + color_bonus - redundancy_pen, 4)

        # Only cite owned items that belong to a structurally valid complementary category for
        # `target_cat`,
        # and explicitly disclose that this is preliminary category/color filtering (never
        # fabricated ML pairing).
        from wardiq.compatibility.candidate_generator import load_candidate_rules

        valid_partner_cats = {
            (p[1] if p[0] == target_cat else p[0])
            for p in load_candidate_rules().get("relevant_category_pairs", [])
            if len(p) == 2 and target_cat in p
        }
        neutral_colors = {
            "black",
            "white",
            "gray",
            "grey",
            "navy",
            "beige",
            "cream",
            "charcoal",
            "off-white",
        }
        partner_candidates = [
            it
            for it in available_items
            if it["category"] in valid_partner_cats
            and (
                col_lower in neutral_colors
                or str(it.get("dominant_color_name", "")).lower() in neutral_colors
            )
        ]
        supporting = (
            [
                {
                    "id": it["id"],
                    "name": it["name"],
                    "category": it["category"],
                    "color": it["dominant_color_name"],
                }
                for it in partner_candidates[:3]
            ]
            if col_lower != "unknown"
            else []
        )
        price_str = (
            f"{best_var['price_amount']:.0f} {best_var['currency']}"
            + (" (excludes delivery)" if best_var["price_excludes_delivery"] else "")
            if best_var["price_amount"] is not None and best_var["currency"]
            else "Price unavailable"
        )
        why = (
            f"Preliminary category & color match for your {primary_need['label']} need "
            f"(+{primary_need['exact_structural_gain']:,} exact structural combinations) in "
            f"{prod['color_name']} · "
            f"{price_str} · Size {best_var['size_label']} in stock (verified "
            f"{str(best_var['verified_at'])[:10]})."
        )

        matched.append(
            {
                "product_id": prod["id"],
                "brand_name": prod["brand_name"],
                "brand_domain": prod["brand_domain"],
                "title": prod["title"],
                "source_url": prod["source_url"],
                "mapped_category": prod["mapped_category"],
                "mapped_subcategory": prod["mapped_subcategory"],
                "color_name": prod["color_name"],
                "retailer_classification": prod["retailer_classification"],
                "size_guide_url": prod["size_guide_url"],
                "image_url": prod["image_url"] if prod["image_permitted"] else None,
                "is_synthetic_fixture": bool(prod["is_synthetic_fixture"]),
                "verified_at": prod["verified_at"],
                "source_provenance": prod["source_provenance"],
                "evaluation_mode": "preliminary_category_and_color_filter",
                "evaluation_note": (
                    "Matched via preliminary category, neutral-color, budget, size, and freshness "
                    "filters only; "
                    "no trained visual compatibility scoring has been run on external product "
                    "photos."
                ),
                "matched_variant": {
                    "size_label": best_var["size_label"],
                    "price_amount": best_var["price_amount"],
                    "currency": best_var["currency"],
                    "price_excludes_delivery": bool(best_var["price_excludes_delivery"]),
                    "stock_status": best_var["stock_status"],
                    "verified_at": best_var["verified_at"],
                },
                "supporting_owned_pieces": supporting,
                "match_score": score,
                "why_this_addition": why,
            }
        )

    matched.sort(key=lambda m: (-m["match_score"], m["matched_variant"]["price_amount"] or 1e9))
    stats = _catalog_stats(db)
    if not matched:
        if stats["approved_brands"] == 0:
            msg = (
                "No independent Egyptian brand feeds are currently active — candidate brands are "
                "registered "
                "as pending_review until feed and content permissions are approved by an "
                "administrator."
            )
        else:
            msg = (
                f"No active in-stock {primary_need['label']} offers matched your budget, size, "
                "and shopping preferences."
            )
    else:
        msg = (
            f"Found {min(len(matched), limit)} verified catalog match(es) for your "
            f"{primary_need['label']} need."
        )

    return {
        "status": "matched"
        if matched
        else ("catalog_inactive" if stats["approved_brands"] == 0 else "no_matching_offers"),
        "message": msg,
        "target_category": target_cat,
        "matches": matched[:limit],
        "filtered_count": len(filtered_reasons),
        "catalog_stats": stats,
    }


def _catalog_stats(db: StudioDatabase) -> dict[str, int]:
    with db.connect() as conn:
        approved = conn.execute(
            "SELECT COUNT(*) FROM catalog_brands WHERE status = 'approved'"
        ).fetchone()[0]
        pending = conn.execute(
            "SELECT COUNT(*) FROM catalog_brands WHERE status = 'pending_review'"
        ).fetchone()[0]
        inactive = conn.execute(
            "SELECT COUNT(*) FROM catalog_brands WHERE status = 'inactive'"
        ).fetchone()[0]
        active_prods = conn.execute(
            "SELECT COUNT(*) FROM catalog_products WHERE status = 'active' AND "
            "is_synthetic_fixture = 0"
        ).fetchone()[0]
    return {
        "approved_brands": int(approved),
        "pending_review_brands": int(pending),
        "inactive_brands": int(inactive),
        "active_real_products": int(active_prods),
    }
