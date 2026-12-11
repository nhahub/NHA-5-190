"""Studio v2 Independent Egyptian Online-Brand Catalog & Product Matching Service.

Implements Sections 8-10 and scoped text-only link-only mode:
- Candidate Egyptian independent online brands are seeded strictly with full-feed/image
  `status` in `pending_review` / `inactive` until written brand/feed permission is verified
  by an administrator.
- Scoped `link_only` capability (completely independent from full-feed/image permissions):
  permits reviewed minimal factual text + direct canonical HTTPS product links, strictly
  prohibits product photos/hotlinks/descriptions/logos (`image_url = None`), records
  Egyptian-origin & terms review provenance, and supports admin activation, deactivation,
  correction, and removal.
- SSRF-safe URL validation restricting destinations to HTTPS approved brand domains and
  rejecting private/loopback/link-local/metadata IPs, embedded credentials, or unsafe redirects.
- Variant-level price, currency (never silently assuming EGP), explicit `price_excludes_delivery`,
  explicit `in_stock` / `out_of_stock` / `unknown` stock states, and staleness tracking.
- Honest budget (EGP), separate top/bottom/footwear size labels, and shopping-preference
  (menswear/womenswear/mixed/no_preference + unisex) matching against reliable v2 gap analysis.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.error
import urllib.request
from datetime import timedelta
from typing import Any
from urllib.parse import urljoin, urlparse
from uuid import uuid4

from app.config import SUBCATEGORY_BY_ID, VALID_CATEGORY_IDS
from app.db import StudioDatabase
from app.security import parse_utc_iso, utc_now, utc_now_iso

STALE_AFTER_DAYS = 7
LINK_ONLY_STALE_AFTER_DAYS = 30
WEBSITE_CONFIRMATION_NOTICE = "Price, sizes and availability are confirmed on the brand's website."
LINK_ONLY_USER_AGENT = "Mozilla/5.0 (compatible; WARDIQ-Studio-LinkCheck/1.0)"
LINK_ONLY_MAX_RESPONSE_BYTES = 256 * 1024
LINK_ONLY_TIMEOUT_SECONDS = 8.0

# Revalidated candidate independent Egyptian online brands.
# Full-feed/image `status` stays strictly `pending_review` / `inactive` by default.
# Scoped `link_only_status` is tracked independently and only activated when minimal
# text-only linking and canonical product pages have been verified.
CANDIDATE_EGYPTIAN_BRANDS: list[dict[str, str]] = [
    {
        "id": "brand_nori_eg",
        "name": "NORI",
        "domain": "norieg.com",
        "website_url": "https://norieg.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "approved_link_only",
        "link_only_review_basis": (
            "Checked 2026-12-10: robots.txt (200, /products/ allowed), public product sitemap, "
            "and Terms of Service at https://norieg.com/policies/terms-of-service (prohibits "
            "copying photos/logos/descriptions; no anti-linking clause). Minimal factual text "
            "and direct canonical links only."
        ),
        "egypt_origin_basis": (
            "Online-first Egyptian streetwear label operating at norieg.com with EGP pricing "
            "(LE ... EGP) and Egyptian storefront."
        ),
        "terms_checked_at": "2026-12-10",
        "notes": (
            "Revalidated 2026-12-10: Egyptian streetwear (hoodies, sweatpants, zip-up jackets). "
            "Scoped text-only links verified; full feed/image permissions remain pending_review."
        ),
    },
    {
        "id": "brand_notfound_eg",
        "name": "NOTFOUND",
        "domain": "notfoundco.com",
        "website_url": "https://notfoundco.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "needs_review",
        "link_only_review_basis": (
            "robots.txt (200) and public sitemap verified 2026-12-10; live product and terms "
            "pages deferred pending explicit review."
        ),
        "egypt_origin_basis": "Online-first Cairo unisex streetwear brand (notfoundco.com).",
        "terms_checked_at": "",
        "notes": (
            "Revalidated 2026-12-10: Cairo unisex minimal streetwear (tees, denim, sets). "
            "Inactive for full feeds and link-only pending product/terms review."
        ),
    },
    {
        "id": "brand_shal_eg",
        "name": "Shal Egypt",
        "domain": "shalegypt.com",
        "website_url": "https://shalegypt.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "needs_review",
        "link_only_review_basis": (
            "robots.txt (200) and public sitemap verified 2026-12-10; live product and terms "
            "pages deferred pending explicit review."
        ),
        "egypt_origin_basis": "Egyptian contemporary modest womenswear label (shalegypt.com).",
        "terms_checked_at": "",
        "notes": (
            "Revalidated 2026-12-10: Egyptian contemporary modest womenswear (dresses, pants, "
            "skirts, tops). Inactive pending review."
        ),
    },
    {
        "id": "brand_saqhoute_eg",
        "name": "Saqhoute",
        "domain": "saqhoute.com",
        "website_url": "https://saqhoute.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "needs_review",
        "link_only_review_basis": (
            "robots.txt (200) and public sitemap verified 2026-12-10; live product and terms "
            "pages deferred pending explicit review."
        ),
        "egypt_origin_basis": "Egyptian independent contemporary streetwear brand (saqhoute.com).",
        "terms_checked_at": "",
        "notes": (
            "Revalidated 2026-12-10: Egyptian independent apparel brand. Inactive pending review."
        ),
    },
    {
        "id": "brand_masar_eg",
        "name": "Masar Store",
        "domain": "masarstore.com",
        "website_url": "https://masarstore.com/",
        "status": "pending_review",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "needs_review",
        "link_only_review_basis": "Pending explicit terms and local-origin line audit.",
        "egypt_origin_basis": (
            "Egyptian cotton basics storefront; caution: verify local line vs imported items."
        ),
        "terms_checked_at": "",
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
        "link_only_status": "needs_review",
        "link_only_review_basis": (
            "robots.txt sitemap reference pointed to unresolvable domain during 2026-12-10 check; "
            "kept inactive pending manual review."
        ),
        "egypt_origin_basis": "Cairo heavyweight streetwear drops (broos.store).",
        "terms_checked_at": "",
        "notes": (
            "Revalidated 2026-12-10: Cairo heavyweight streetwear drops (hoodies, tees). Inactive "
            "pending review and permission."
        ),
    },
    {
        "id": "brand_akhwat_eg",
        "name": "Akhwat Designs",
        "domain": "akhwatdesigns.myshopify.com",
        "website_url": "https://akhwatdesigns.myshopify.com/",
        "status": "inactive",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "inactive",
        "link_only_review_basis": "Kept inactive pending fresh review and permission.",
        "egypt_origin_basis": "Unverified Egyptian modest-wear storefront.",
        "terms_checked_at": "",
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
        "link_only_status": "inactive",
        "link_only_review_basis": "Kept inactive pending permission.",
        "egypt_origin_basis": "Egyptian women's label with limited inspected assortment.",
        "terms_checked_at": "",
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
        "link_only_status": "inactive",
        "link_only_review_basis": "Unreachable during revalidation; kept inactive.",
        "egypt_origin_basis": "Unverified (unreachable).",
        "terms_checked_at": "",
        "notes": "Caution: could not be opened reliably during follow-up. Kept inactive.",
    },
    {
        "id": "brand_zilal_eg",
        "name": "Zilal",
        "domain": "zilal.store",
        "website_url": "https://zilal.store/",
        "status": "inactive",
        "permission_basis": "unverified_pending_brand_permission",
        "link_only_status": "inactive",
        "link_only_review_basis": "Assortment differs from search summary; kept inactive.",
        "egypt_origin_basis": "Modestwear storefront (zilal.store).",
        "terms_checked_at": "",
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
        "link_only_status": "inactive",
        "link_only_review_basis": "Out of scope (loungewear/homewear).",
        "egypt_origin_basis": "Egyptian loungewear/homewear storefront.",
        "terms_checked_at": "",
        "notes": (
            "Revalidated 2026-12-09: loungewear/homewear emphasis (pajamas, robes). Kept inactive "
            "for daily outfit catalog."
        ),
    },
]

# Host-verified minimal text-only product links (ZERO images, ZERO copied descriptions/logos).
# Verified directly in browser on 2026-12-10 against canonical product URLs.
VERIFIED_LINK_ONLY_PRODUCTS: list[dict[str, Any]] = [
    {
        "id": "cprod_nori_black_zip_jacket",
        "brand_id": "brand_nori_eg",
        "external_id": "nori-black-zip-up-jacket",
        "source_url": "https://norieg.com/products/black-zip-up-jacket",
        "title": "Black Zip-Up Jacket",
        "source_category": "outerwear",
        "mapped_category": "outerwear",
        "mapped_subcategory": "jacket",
        "color_name": "Black",
        "retailer_classification": "unknown",
        "price_amount": 995.0,
        "currency": "EGP",
        "price_excludes_delivery": True,
        "stock_status": "unknown",
        "status": "active",
        "review_status": "verified",
        "review_basis": (
            "Canonical product page verified live on 2026-12-10; minimal factual text only "
            "(no photo, description, or logo copied). Size notes list both male/female models "
            "without explicit retailer gender label."
        ),
        "source_provenance": "verified_link_only_2026_12_10",
        "verified_at": "2026-12-10T14:19:00+00:00",
    },
    {
        "id": "cprod_nori_black_sweatpants",
        "brand_id": "brand_nori_eg",
        "external_id": "nori-black-sweatpants",
        "source_url": "https://norieg.com/products/black-sweatpants",
        "title": "Black Sweatpants",
        "source_category": "bottom",
        "mapped_category": "bottom",
        "mapped_subcategory": "sweatpants",
        "color_name": "Black",
        "retailer_classification": "unknown",
        "price_amount": 895.0,
        "currency": "EGP",
        "price_excludes_delivery": True,
        "stock_status": "unknown",
        "status": "active",
        "review_status": "verified",
        "review_basis": (
            "Canonical product page verified live on 2026-12-10; minimal factual text only "
            "(no photo, description, or logo copied)."
        ),
        "source_provenance": "verified_link_only_2026_12_10",
        "verified_at": "2026-12-10T14:19:00+00:00",
    },
    {
        "id": "cprod_nori_burgundy_sweatpants",
        "brand_id": "brand_nori_eg",
        "external_id": "nori-burgundy-sweatpants",
        "source_url": "https://norieg.com/products/burgundy-sweatpants",
        "title": "Burgundy Sweatpants",
        "source_category": "bottom",
        "mapped_category": "bottom",
        "mapped_subcategory": "sweatpants",
        "color_name": "Burgundy",
        "retailer_classification": "unknown",
        "price_amount": 895.0,
        "currency": "EGP",
        "price_excludes_delivery": True,
        "stock_status": "unknown",
        "status": "active",
        "review_status": "verified",
        "review_basis": (
            "Canonical product page verified live on 2026-12-10; minimal factual text only "
            "(no photo, description, or logo copied)."
        ),
        "source_provenance": "verified_link_only_2026_12_10",
        "verified_at": "2026-12-10T14:19:00+00:00",
    },
    {
        "id": "cprod_nori_black_hoodie",
        "brand_id": "brand_nori_eg",
        "external_id": "nori-black-hoodie",
        "source_url": "https://norieg.com/products/nori-black-hoodie",
        "title": "Black Hoodie",
        "source_category": "top",
        "mapped_category": "top",
        "mapped_subcategory": "hoodie",
        "color_name": "Black",
        "retailer_classification": "unknown",
        "price_amount": 950.0,
        "currency": "EGP",
        "price_excludes_delivery": True,
        "stock_status": "out_of_stock",
        "status": "inactive",
        "review_status": "verified",
        "review_basis": (
            "Canonical product page verified live on 2026-12-10 and marked Sold out on the "
            "brand storefront; kept inactive so sold-out items are never recommended."
        ),
        "source_provenance": "verified_link_only_2026_12_10",
        "verified_at": "2026-12-10T14:19:00+00:00",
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


class _NoAutoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable urllib automatic redirects so every hop is SSRF-validated explicitly."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def verify_catalog_url_live(
    url: str,
    *,
    allowed_domain: str | None = None,
    max_hops: int = 5,
    timeout: float = LINK_ONLY_TIMEOUT_SECONDS,
    max_bytes: int = LINK_ONLY_MAX_RESPONSE_BYTES,
) -> dict[str, Any]:
    """Safely verify a catalog HTTPS URL with request-time DNS validation, hop-by-hop redirect
    validation, bounded timeout, and bounded response size. Never exposed as an unrestricted proxy.
    """
    if max_hops < 0 or max_hops > 5:
        raise CatalogValidationError("max_hops must be between 0 and 5.")
    opener = urllib.request.build_opener(_NoAutoRedirectHandler())
    current = validate_catalog_url(url, allowed_domain=allowed_domain, check_dns=True)
    chain: list[str] = [current]

    for _ in range(max_hops + 1):
        req = urllib.request.Request(
            current,
            headers={"User-Agent": LINK_ONLY_USER_AGENT},
            method="GET",
        )
        try:
            with opener.open(req, timeout=timeout) as resp:
                status_code = int(getattr(resp, "status", 200))
                body_sample = resp.read(max_bytes + 1)
                truncated = len(body_sample) > max_bytes
                return {
                    "ok": 200 <= status_code < 300,
                    "status_code": status_code,
                    "final_url": current,
                    "redirect_chain": chain,
                    "bytes_read": min(len(body_sample), max_bytes),
                    "truncated": truncated,
                }
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            location = exc.headers.get("Location") if exc.headers else None
            if code in {301, 302, 303, 307, 308} and location:
                next_url = urljoin(current, location.strip())
                if len(chain) > max_hops:
                    raise CatalogValidationError(
                        f"Redirect chain exceeds maximum allowed hops ({max_hops})."
                    ) from exc
                current = validate_catalog_url(
                    next_url, allowed_domain=allowed_domain, check_dns=True
                )
                chain.append(current)
                continue
            return {
                "ok": False,
                "status_code": code,
                "final_url": current,
                "redirect_chain": chain,
                "bytes_read": 0,
                "truncated": False,
            }
        except urllib.error.URLError as exc:
            raise CatalogValidationError(f"Could not reach URL '{current}': {exc.reason}") from exc

    raise CatalogValidationError(f"Redirect chain exceeds maximum allowed hops ({max_hops}).")


def _canonicalize_url_key(url: str) -> str:
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/") or "/"
    return f"{parsed.scheme.lower()}://{(parsed.hostname or '').lower()}{path}"


def seed_candidate_brands(db: StudioDatabase) -> None:
    """Idempotently register the revalidated candidate Egyptian brands (keeping full-feed
    `status` strictly pending_review/inactive) and verified link-only records.
    """
    now = utc_now_iso()
    with db.connect() as conn:
        for b in CANDIDATE_EGYPTIAN_BRANDS:
            conn.execute(
                """
                INSERT OR IGNORE INTO catalog_brands (
                    id, name, domain, website_url, status,
                    permission_basis, link_only_status, link_only_review_basis,
                    egypt_origin_basis, terms_checked_at, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b["id"],
                    b["name"],
                    b["domain"],
                    b["website_url"],
                    b["status"],
                    b["permission_basis"],
                    b.get("link_only_status", "needs_review"),
                    b.get("link_only_review_basis", ""),
                    b.get("egypt_origin_basis", ""),
                    b.get("terms_checked_at") or None,
                    b["notes"],
                    now,
                    now,
                ),
            )
            # Backfill link-only provenance for pre-migration rows that still have empty basis
            conn.execute(
                """
                UPDATE catalog_brands
                SET link_only_status = ?,
                    link_only_review_basis = ?,
                    egypt_origin_basis = ?,
                    terms_checked_at = ?
                WHERE id = ? AND COALESCE(link_only_review_basis, '') = ''
                """,
                (
                    b.get("link_only_status", "needs_review"),
                    b.get("link_only_review_basis", ""),
                    b.get("egypt_origin_basis", ""),
                    b.get("terms_checked_at") or None,
                    b["id"],
                ),
            )

        for prod in VERIFIED_LINK_ONLY_PRODUCTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO catalog_products (
                    id, brand_id, external_id, source_url, title, source_category,
                    mapped_category, mapped_subcategory, color_name, retailer_classification,
                    size_guide_url, image_url, image_permitted, is_synthetic_fixture,
                    status, source_provenance, record_mode, review_status, review_basis,
                    price_amount, currency, price_excludes_delivery, stock_status,
                    verified_at, created_at, updated_at
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0, 0,
                    ?, ?, 'link_only', ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    prod["id"],
                    prod["brand_id"],
                    prod["external_id"],
                    prod["source_url"],
                    prod["title"],
                    prod["source_category"],
                    prod["mapped_category"],
                    prod["mapped_subcategory"],
                    prod["color_name"],
                    prod["retailer_classification"],
                    prod["status"],
                    prod["source_provenance"],
                    prod["review_status"],
                    prod["review_basis"],
                    prod.get("price_amount"),
                    prod.get("currency"),
                    1 if prod.get("price_excludes_delivery", True) else 0,
                    prod.get("stock_status", "unknown"),
                    prod["verified_at"],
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


def update_brand_link_only_review(
    db: StudioDatabase,
    *,
    brand_id: str,
    link_only_status: str,
    link_only_review_basis: str = "",
    egypt_origin_basis: str | None = None,
    terms_checked_at: str | None = None,
) -> dict[str, Any] | None:
    """Update scoped link-only review state independently of full-feed/image `status`."""
    if link_only_status not in {"approved_link_only", "needs_review", "inactive"}:
        raise CatalogValidationError(
            "link_only_status must be 'approved_link_only', 'needs_review', or 'inactive'."
        )
    if link_only_status == "approved_link_only" and len(link_only_review_basis.strip()) < 5:
        raise CatalogValidationError("Activating link-only mode requires a recorded review basis.")
    now = utc_now_iso()
    with db.connect() as conn:
        existing = conn.execute("SELECT * FROM catalog_brands WHERE id = ?", (brand_id,)).fetchone()
        if existing is None:
            return None
        origin_val = (
            egypt_origin_basis.strip()
            if egypt_origin_basis is not None
            else str(existing["egypt_origin_basis"] or "")
        )
        terms_val = (
            terms_checked_at.strip() or None
            if terms_checked_at is not None
            else existing["terms_checked_at"]
        )
        conn.execute(
            """
            UPDATE catalog_brands
            SET link_only_status = ?,
                link_only_review_basis = ?,
                egypt_origin_basis = ?,
                terms_checked_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                link_only_status,
                link_only_review_basis.strip(),
                origin_val,
                terms_val,
                now,
                brand_id,
            ),
        )
        row = conn.execute("SELECT * FROM catalog_brands WHERE id = ?", (brand_id,)).fetchone()
        return dict(row) if row else None


def import_link_only_products(
    db: StudioDatabase,
    *,
    brand_id: str,
    products: list[dict[str, Any]],
) -> dict[str, Any]:
    """Idempotently import or correct scoped text-only product links for a registered brand.

    Enforces strict link-only guarantees:
    - Rejects any non-empty `image_url` or `image_permitted=True` (no photo reuse/hotlinking).
    - Validates canonical HTTPS URLs against the brand's registered domain.
    - Deduplicates by `(brand_id, external_id)` AND canonicalized `source_url`.
    """
    with db.connect() as conn:
        brand = conn.execute("SELECT * FROM catalog_brands WHERE id = ?", (brand_id,)).fetchone()
        if brand is None:
            raise CatalogValidationError(f"Brand '{brand_id}' not found.")
        brand_dict = dict(brand)
        allowed_domain = str(brand_dict["domain"])

        inserted = 0
        updated = 0
        now = utc_now_iso()

        existing_url_map: dict[str, str] = {}
        for row in conn.execute(
            "SELECT id, source_url FROM catalog_products WHERE brand_id = ?", (brand_id,)
        ).fetchall():
            existing_url_map[_canonicalize_url_key(str(row["source_url"]))] = str(row["id"])

        for prod in products:
            if prod.get("image_url") or prod.get("image_permitted"):
                raise CatalogValidationError(
                    "Link-only catalog records strictly prohibit product image URLs."
                )

            ext_id = str(prod.get("external_id", "")).strip()
            title = str(prod.get("title", "")).strip()
            if not ext_id or not title:
                raise CatalogValidationError(
                    "Each link-only product requires non-empty external_id and title."
                )

            source_url = validate_catalog_url(
                str(prod.get("source_url", "")), allowed_domain=allowed_domain
            )
            url_key = _canonicalize_url_key(source_url)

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

            review_status = str(prod.get("review_status") or "verified").strip().lower()
            if review_status not in {"verified", "needs_review", "rejected"}:
                raise CatalogValidationError(f"Invalid review_status '{review_status}'.")

            stock_status = str(prod.get("stock_status") or "unknown").strip().lower()
            if stock_status not in {"unknown", "in_stock", "out_of_stock"}:
                raise CatalogValidationError(f"Invalid stock_status '{stock_status}'.")

            price_amount = prod.get("price_amount")
            if price_amount is not None:
                price_amount = float(price_amount)
                if price_amount < 0:
                    raise CatalogValidationError("price_amount cannot be negative.")
            currency = str(prod.get("currency")).strip().upper() if prod.get("currency") else None
            if price_amount is not None and not currency:
                raise CatalogValidationError(
                    "currency must be provided whenever price_amount is set."
                )

            excludes_del = 1 if prod.get("price_excludes_delivery", True) else 0
            verified_at = str(prod.get("verified_at") or now)
            review_basis = str(prod.get("review_basis") or "").strip()
            provenance = str(
                prod.get("source_provenance")
                or brand_dict.get("link_only_review_basis")
                or "admin_link_only_import"
            ).strip()
            is_synth = 1 if prod.get("is_synthetic_fixture") else 0

            existing = conn.execute(
                "SELECT id FROM catalog_products WHERE brand_id = ? AND external_id = ?",
                (brand_id, ext_id),
            ).fetchone()
            target_id = str(existing["id"]) if existing else existing_url_map.get(url_key)

            if target_id:
                conn.execute(
                    """
                    UPDATE catalog_products
                    SET external_id = ?, source_url = ?, title = ?, source_category = ?,
                        mapped_category = ?, mapped_subcategory = ?, color_name = ?,
                        retailer_classification = ?, size_guide_url = NULL,
                        image_url = NULL, image_permitted = 0, is_synthetic_fixture = ?,
                        status = ?, source_provenance = ?, record_mode = 'link_only',
                        review_status = ?, review_basis = ?, price_amount = ?, currency = ?,
                        price_excludes_delivery = ?, stock_status = ?, verified_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        ext_id,
                        source_url,
                        title,
                        str(prod.get("source_category") or mapped_cat),
                        mapped_cat,
                        mapped_sub,
                        str(prod.get("color_name") or "Unknown"),
                        ret_class,
                        is_synth,
                        prod_status,
                        provenance,
                        review_status,
                        review_basis,
                        price_amount,
                        currency,
                        excludes_del,
                        stock_status,
                        verified_at,
                        now,
                        target_id,
                    ),
                )
                existing_url_map[url_key] = target_id
                updated += 1
            else:
                product_id = f"cprod_{uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO catalog_products (
                        id, brand_id, external_id, source_url, title, source_category,
                        mapped_category, mapped_subcategory, color_name, retailer_classification,
                        size_guide_url, image_url, image_permitted, is_synthetic_fixture,
                        status, source_provenance, record_mode, review_status, review_basis,
                        price_amount, currency, price_excludes_delivery, stock_status,
                        verified_at, created_at, updated_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, 0, ?,
                        ?, ?, 'link_only', ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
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
                        is_synth,
                        prod_status,
                        provenance,
                        review_status,
                        review_basis,
                        price_amount,
                        currency,
                        excludes_del,
                        stock_status,
                        verified_at,
                        now,
                        now,
                    ),
                )
                existing_url_map[url_key] = product_id
                inserted += 1

    return {
        "brand_id": brand_id,
        "inserted": inserted,
        "updated": updated,
        "record_mode": "link_only",
    }


def set_catalog_product_status(
    db: StudioDatabase,
    *,
    product_id: str,
    status: str,
    review_status: str | None = None,
) -> dict[str, Any] | None:
    if status not in {"active", "inactive", "stale"}:
        raise CatalogValidationError("Product status must be 'active', 'inactive', or 'stale'.")
    if review_status is not None and review_status not in {"verified", "needs_review", "rejected"}:
        raise CatalogValidationError(
            "review_status must be 'verified', 'needs_review', or 'rejected'."
        )
    now = utc_now_iso()
    with db.connect() as conn:
        if review_status is not None:
            cur = conn.execute(
                "UPDATE catalog_products SET status = ?, review_status = ?, updated_at = ? "
                "WHERE id = ?",
                (status, review_status, now, product_id),
            )
        else:
            cur = conn.execute(
                "UPDATE catalog_products SET status = ?, updated_at = ? WHERE id = ?",
                (status, now, product_id),
            )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM catalog_products WHERE id = ?", (product_id,)).fetchone()
        return dict(row) if row else None


def delete_catalog_product(db: StudioDatabase, *, product_id: str) -> bool:
    """Remove a catalog product and its variants (via ON DELETE CASCADE)."""
    with db.connect() as conn:
        cur = conn.execute("DELETE FROM catalog_products WHERE id = ?", (product_id,))
        return cur.rowcount > 0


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
    """Match active approved full-feed offers and verified link-only Egyptian brand records
    to a genuine wardrobe need.
    """
    seed_candidate_brands(db)

    if gap_analysis.get("outcome") == "no_useful_addition" or not gap_analysis.get("primary_need"):
        return {
            "status": "no_purchase_needed",
            "message": (
                "Your wardrobe already has balanced core coverage — WARDIQ will not recommend "
                "buying new items without a genuine wardrobe need."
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
    link_only_stale_cutoff = utc_now() - timedelta(days=LINK_ONLY_STALE_AFTER_DAYS)

    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT p.*, b.name AS brand_name, b.domain AS brand_domain, b.status AS brand_status,
                   b.permission_basis AS brand_permission,
                   b.link_only_status AS brand_link_only_status,
                   b.egypt_origin_basis AS brand_egypt_origin_basis
            FROM catalog_products p
            JOIN catalog_brands b ON b.id = p.brand_id
            WHERE p.mapped_category = ?
              AND p.status = 'active'
              AND (
                    (COALESCE(p.record_mode, 'full_feed') = 'full_feed' AND b.status = 'approved')
                 OR (
                        p.record_mode = 'link_only'
                    AND p.review_status = 'verified'
                    AND b.link_only_status = 'approved_link_only'
                 )
              )
              AND (? = 1 OR p.is_synthetic_fixture = 0)
            """,
            (target_cat, 1 if include_synthetic_fixtures else 0),
        ).fetchall()

        products = [dict(r) for r in rows]
        variants_by_prod: dict[str, list[dict[str, Any]]] = {}
        for p in products:
            if (p.get("record_mode") or "full_feed") == "full_feed":
                vrows = conn.execute(
                    "SELECT * FROM catalog_variants WHERE product_id = ? ORDER BY price_amount ASC",
                    (p["id"],),
                ).fetchall()
                variants_by_prod[p["id"]] = [dict(v) for v in vrows]

    available_items = [it for it in items if it.get("availability", "available") == "available"]
    existing_same_cat = [it for it in available_items if it["category"] == target_cat]
    same_cat_colors = {it["dominant_color_name"].lower() for it in existing_same_cat}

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

    matched: list[dict[str, Any]] = []
    filtered_reasons: list[str] = []

    for prod in products:
        record_mode = str(prod.get("record_mode") or "full_feed")
        col_lower = str(prod.get("color_name") or "Unknown").lower()

        if not _matches_shopping_preference(prod["retailer_classification"], shop_pref):
            filtered_reasons.append(
                f"{prod['title']}: retailer classification '{prod['retailer_classification']}' "
                f"filtered by preference '{shop_pref}'"
            )
            continue

        if record_mode == "link_only":
            # Strictly enforce link-only freshness, out-of-stock exclusion, and EGP budget honesty
            try:
                if parse_utc_iso(prod["verified_at"]) < link_only_stale_cutoff:
                    filtered_reasons.append(f"{prod['title']}: stale link-only verification date")
                    continue
            except Exception:
                continue

            if str(prod.get("stock_status") or "unknown") == "out_of_stock":
                filtered_reasons.append(f"{prod['title']}: marked out of stock at last check")
                continue

            if desired_size:
                filtered_reasons.append(
                    f"{prod['title']}: size '{desired_size}' availability is not verified in "
                    "link-only mode (sizes are confirmed on the brand's website)"
                )
                continue

            prod_price = prod.get("price_amount")
            prod_currency = prod.get("currency")
            if max_budget is not None:
                if (
                    prod_currency != "EGP"
                    or prod_price is None
                    or float(prod_price) > float(max_budget)
                ):
                    filtered_reasons.append(
                        f"{prod['title']}: missing verified EGP price or above EGP {max_budget} "
                        "budget"
                    )
                    continue

            color_bonus = 0.20 if col_lower in rec_colors else 0.0
            redundancy_pen = 0.15 if col_lower in same_cat_colors else 0.0
            score = round(0.75 + color_bonus - redundancy_pen, 4)
            checked_on = str(prod["verified_at"])[:10]
            sub_label = (
                str(prod["mapped_subcategory"]).replace("_", " ")
                if prod.get("mapped_subcategory")
                else primary_need["label"].lower()
            )
            if primary_need.get("existing_count", 0) == 0:
                why = (
                    f"Your wardrobe has no {primary_need['label']}. "
                    f"This verified listing is a {prod['color_name']} {sub_label}."
                )
            else:
                why = (
                    f"Your wardrobe gap prioritizes {primary_need['label']}. "
                    f"This verified listing is a {prod['color_name']} {sub_label}."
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
                    "size_guide_url": None,
                    "image_url": None,
                    "record_mode": "link_only",
                    "review_status": prod.get("review_status") or "verified",
                    "checked_on": checked_on,
                    "website_confirmation_notice": WEBSITE_CONFIRMATION_NOTICE,
                    "category_structural_gain": int(primary_need["exact_structural_gain"]),
                    "is_synthetic_fixture": bool(prod["is_synthetic_fixture"]),
                    "verified_at": prod["verified_at"],
                    "source_provenance": prod["source_provenance"],
                    "evaluation_mode": "link_only_category_and_attribute_match",
                    "evaluation_note": (
                        "Text-only direct link matched by verified category and colour attributes "
                        "only; no product photo analysis or visual compatibility scoring was run."
                    ),
                    "matched_variant": {
                        "size_label": "Check brand website",
                        "price_amount": float(prod_price) if prod_price is not None else None,
                        "currency": prod_currency,
                        "price_excludes_delivery": bool(prod.get("price_excludes_delivery", 1)),
                        "stock_status": "confirm_on_website",
                        "verified_at": prod["verified_at"],
                    },
                    "supporting_owned_pieces": [],
                    "match_score": score,
                    "why_this_addition": why,
                }
            )
            continue

        # Full-feed variant-level matching (existing approved-feed flow)
        try:
            if parse_utc_iso(prod["verified_at"]) < stale_cutoff:
                filtered_reasons.append(f"{prod['title']}: stale verification timestamp")
                continue
        except Exception:
            continue

        variants = variants_by_prod.get(prod["id"], [])
        eligible_variants: list[dict[str, Any]] = []
        for v in variants:
            if v["stock_status"] != "in_stock":
                continue
            try:
                if not v.get("verified_at") or parse_utc_iso(str(v["verified_at"])) < stale_cutoff:
                    continue
            except Exception:
                continue
            if max_budget is not None:
                if (
                    v["currency"] != "EGP"
                    or v["price_amount"] is None
                    or float(v["price_amount"]) > float(max_budget)
                ):
                    continue
            if desired_size and v["size_label"].strip().lower() != desired_size.lower():
                continue
            eligible_variants.append(v)

        if not eligible_variants:
            filtered_reasons.append(
                f"{prod['title']}: no fresh in-stock variant matching size/EGP budget"
            )
            continue

        best_var = eligible_variants[0]
        color_bonus = 0.20 if col_lower in rec_colors else 0.0
        redundancy_pen = 0.15 if col_lower in same_cat_colors else 0.0
        score = round(0.75 + color_bonus - redundancy_pen, 4)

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
                "record_mode": "full_feed",
                "review_status": prod.get("review_status") or "verified",
                "checked_on": str(best_var["verified_at"])[:10],
                "website_confirmation_notice": WEBSITE_CONFIRMATION_NOTICE,
                "category_structural_gain": int(primary_need["exact_structural_gain"]),
                "is_synthetic_fixture": bool(prod["is_synthetic_fixture"]),
                "verified_at": prod["verified_at"],
                "source_provenance": prod["source_provenance"],
                "evaluation_mode": "preliminary_category_and_color_filter",
                "evaluation_note": (
                    "Matched via preliminary category, neutral-color, budget, size, and freshness "
                    "filters only; no trained visual compatibility scoring has been run on "
                    "external product photos."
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
            if stats["approved_link_only_brands"] > 0:
                msg = (
                    f"No verified Egyptian local-brand links currently match your "
                    f"{primary_need['label']} need. Full brand feeds and product photos remain "
                    "pending_review until partner permissions are approved."
                )
            else:
                msg = (
                    "No independent Egyptian brand feeds are currently active — candidate brands "
                    "are registered as pending_review until feed and content permissions are "
                    "approved by an administrator."
                )
        else:
            msg = (
                f"No active in-stock {primary_need['label']} offers matched your budget, size, "
                "and shopping preferences."
            )
    else:
        has_link_only = any(m.get("record_mode") == "link_only" for m in matched[:limit])
        if has_link_only and stats["approved_brands"] == 0:
            msg = (
                f"Found {min(len(matched), limit)} verified text-only Egyptian local-brand "
                f"link(s) for your {primary_need['label']} need. Full brand feeds and product "
                "photos remain pending_review."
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
        approved_link_only = conn.execute(
            "SELECT COUNT(*) FROM catalog_brands WHERE link_only_status = 'approved_link_only'"
        ).fetchone()[0]
        active_prods = conn.execute(
            "SELECT COUNT(*) FROM catalog_products WHERE status = 'active' AND "
            "is_synthetic_fixture = 0"
        ).fetchone()[0]
        active_link_only_prods = conn.execute(
            "SELECT COUNT(*) FROM catalog_products "
            "WHERE status = 'active' AND record_mode = 'link_only' "
            "AND review_status = 'verified' AND is_synthetic_fixture = 0"
        ).fetchone()[0]
    return {
        "approved_brands": int(approved),
        "pending_review_brands": int(pending),
        "inactive_brands": int(inactive),
        "approved_link_only_brands": int(approved_link_only),
        "active_real_products": int(active_prods),
        "active_link_only_products": int(active_link_only_prods),
    }
