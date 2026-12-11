"""Studio v2 Fair Candidate Coverage & Versioned Score Cache.

Operates strictly at the Studio layer without modifying frozen core `src/wardiq/`.
Solves two verified failure modes in crowded wardrobes (>250 total combinations):
1. New-garment starvation & anchor drop: builds deterministic, bounded, per-item-fair
   `explicit_combinations` passed into frozen `generate_candidates(..., explicit_combinations=...)`
   so every eligible garment (newest uploads prioritized) enters candidate generation without
   combinatorial explosion or forced rank inflation.
2. Redundant pairwise scoring & 100-item latency: caches pairwise compatibility scores and
   full scored candidate pools keyed by `(user_id, wardrobe_fingerprint, feedback_fingerprint,
   occasion, model_version, constraints)` with explicit invalidation on wardrobe/feedback edits.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections import OrderedDict
from typing import Any, Mapping, Sequence

from wardiq.compatibility.candidate_generator import load_candidate_rules

TEMPLATE_ACTIVE_CATEGORIES: frozenset[str] = frozenset(
    {"top", "bottom", "one_piece", "footwear", "outerwear", "bag"}
)

_DEFAULT_TEMPLATES: tuple[dict[str, Any], ...] = tuple(
    load_candidate_rules().get("outfit_templates", [])
)


def exact_structural_combinations(
    counts: Mapping[str, int],
    *,
    templates: Sequence[Mapping[str, Any]] | None = None,
) -> int:
    """Exact mathematical count of valid WARDIQ outfits derived directly from frozen template
    definitions.
    """
    active_templates = templates if templates is not None else _DEFAULT_TEMPLATES
    total = 0
    for tpl in active_templates:
        req_cats = tpl.get("required_categories") or []
        if not req_cats:
            continue
        prod = 1
        for cat in req_cats:
            prod *= max(0, int(counts.get(str(cat), 0)))
        total += prod
    return int(total)


def compute_wardrobe_fingerprint(items: Sequence[Mapping[str, Any]]) -> str:
    """Deterministic content hash covering every item attribute that affects candidate generation or
    scoring.
    """
    rows = sorted(
        (
            str(it.get("id", "")),
            str(it.get("category", "")),
            str(it.get("availability", "available")),
            str(it.get("updated_at", "")),
            str(it.get("dominant_color_name", "")),
            str(it.get("dominant_color_hex", "")),
            tuple(
                (
                    round(float(sw.get("L", 0.0)), 1),
                    round(float(sw.get("a", 0.0)), 1),
                    round(float(sw.get("b", 0.0)), 1),
                    round(float(sw.get("proportion", 0.0)), 3),
                )
                for sw in (it.get("color_palette") or [])[:5]
            ),
            tuple(sorted(str(t) for t in (it.get("style_tags") or []))),
            tuple(sorted(str(t) for t in (it.get("season_tags") or []))),
            str(it.get("clip_model_version") or ""),
            bool(it.get("clip_embedding")),
        )
        for it in items
    )
    payload = json.dumps(rows, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:24]


def compute_feedback_fingerprint(feedback_events: Sequence[Mapping[str, Any]]) -> str:
    """Deterministic hash over a user's feedback events."""
    rows = [
        (
            str(ev.get("event_id", "")),
            str(ev.get("target_id", "")),
            str(ev.get("action", "")),
            str(ev.get("occurred_at", "")),
        )
        for ev in feedback_events
    ]
    payload = json.dumps(rows, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:20]


def explain_item_outfit_ineligibility(
    item: Mapping[str, Any], all_items: Sequence[Mapping[str, Any]]
) -> str | None:
    """Return an honest plain-language reason if an item cannot currently form any valid outfit."""
    if item.get("availability", "available") != "available":
        return (
            f"'{item['name']}' is marked as {item.get('availability')} and excluded from outfits "
            "until marked Available in your Wardrobe."
        )
    cat = str(item.get("category", ""))
    if cat not in TEMPLATE_ACTIVE_CATEGORIES:
        return (
            f"'{item['name']}' is in category '{cat}', which is an accessory category outside "
            "WARDIQ's six core outfit templates (Top, Bottom, One-Piece, Footwear, Outerwear, Bag)."
        )

    avail_cats = {
        str(it.get("category", ""))
        for it in all_items
        if it.get("availability", "available") == "available"
    }
    if "footwear" not in avail_cats:
        return (
            "Add at least one Available Footwear item so outfits can be assembled "
            "with this garment."
        )
    if cat == "top" and "bottom" not in avail_cats:
        return "Add at least one Available Bottom to pair with this Top."
    if cat == "bottom" and "top" not in avail_cats:
        return "Add at least one Available Top to pair with this Bottom."
    if cat in {"outerwear", "bag", "footwear"}:
        has_body = ("top" in avail_cats and "bottom" in avail_cats) or ("one_piece" in avail_cats)
        if not has_body:
            return (
                "Add a Top + Bottom (or a One-Piece / Dress) so this garment can form "
                "complete outfits."
            )
    return None


def build_fair_candidate_combinations(
    items: Sequence[Mapping[str, Any]],
    rules: Mapping[str, Any],
    *,
    max_candidates: int = 250,
    anchor_item_id: str | None = None,
    locked_item_ids: Sequence[str] | None = None,
) -> tuple[list[tuple[str, ...]] | None, dict[str, Any]]:
    """Construct bounded, per-item-fair explicit combinations for frozen `generate_candidates`.

    Returns `(explicit_combinations, coverage_meta)`.
    When `explicit_combinations` is `None`, the wardrobe is small enough (`exact_total <=
    max_candidates`)
    and unconstrained, so frozen `generate_candidates` runs exact complete enumeration directly.
    """
    templates = list(rules.get("outfit_templates", []))
    avail_items = [it for it in items if it.get("availability", "available") == "available"]
    item_by_id = {str(it["id"]): it for it in avail_items}

    # Sort each category pool newest-first so freshly uploaded garments always get fair early
    # coverage
    by_cat: dict[str, list[Mapping[str, Any]]] = {}
    for it in avail_items:
        cat = str(it.get("category", ""))
        if cat in TEMPLATE_ACTIVE_CATEGORIES:
            by_cat.setdefault(cat, []).append(it)
    for cat in by_cat:
        by_cat[cat].sort(
            key=lambda x: (str(x.get("created_at") or ""), str(x.get("id") or "")),
            reverse=True,
        )

    counts = {c: len(by_cat.get(c, [])) for c in TEMPLATE_ACTIVE_CATEGORIES}
    exact_total = exact_structural_combinations(counts, templates=templates)
    eligible_core_items = [it for pool in by_cat.values() for it in pool]

    pinned_ids: list[str] = []
    if anchor_item_id:
        pinned_ids.append(anchor_item_id)
    if locked_item_ids:
        for lid in locked_item_ids:
            if lid not in pinned_ids:
                pinned_ids.append(lid)

    # Path 1: Anchored or locked subset -> focus 100% of candidate budget strictly around pinned
    # items!
    if pinned_ids:
        pinned_by_cat: dict[str, str] = {}
        for pid in pinned_ids:
            p_item = item_by_id.get(pid)
            if p_item is None:
                return [], {
                    "strategy": "anchored_focused",
                    "exact_structural_total": exact_total,
                    "is_truncated": False,
                    "eligible_core_items": len(eligible_core_items),
                    "candidate_covered_items": 0,
                    "candidate_coverage_ratio": 0.0,
                }
            p_cat = str(p_item["category"])
            if p_cat in pinned_by_cat and pinned_by_cat[p_cat] != pid:
                return [], {
                    "strategy": "anchored_focused",
                    "exact_structural_total": exact_total,
                    "is_truncated": False,
                    "eligible_core_items": len(eligible_core_items),
                    "candidate_covered_items": 0,
                    "candidate_coverage_ratio": 0.0,
                }
            pinned_by_cat[p_cat] = pid

        pinned_cats = set(pinned_by_cat.keys())
        matching_templates = [
            tpl
            for tpl in templates
            if pinned_cats.issubset(set(tpl.get("required_categories") or []))
            and all(len(by_cat.get(c, [])) > 0 for c in (tpl.get("required_categories") or []))
        ]
        combos: list[tuple[str, ...]] = []
        seen: set[tuple[str, ...]] = set()
        if matching_templates:
            # Round-robin across matching templates so anchored items get diverse templates without
            # blowing up
            tpl_iters = []
            for tpl in matching_templates:
                req = list(tpl.get("required_categories") or [])
                pools = [
                    [pinned_by_cat[c]] if c in pinned_by_cat else [str(x["id"]) for x in by_cat[c]]
                    for c in req
                ]
                tpl_iters.append(itertools.product(*pools))

            active = list(tpl_iters)
            while active and len(combos) < max_candidates:
                next_active = []
                for it_prod in active:
                    if len(combos) >= max_candidates:
                        break
                    try:
                        raw = next(it_prod)
                    except StopIteration:
                        continue
                    key = tuple(sorted(raw))
                    if key not in seen:
                        seen.add(key)
                        combos.append(key)
                    next_active.append(it_prod)
                active = next_active

        covered_ids = {iid for c in combos for iid in c}
        return combos, {
            "strategy": "anchored_focused",
            "exact_structural_total": exact_total,
            "is_truncated": len(combos) >= max_candidates,
            "eligible_core_items": len(eligible_core_items),
            "candidate_covered_items": len(
                covered_ids & {str(x["id"]) for x in eligible_core_items}
            ),
            "candidate_coverage_ratio": round(
                len(covered_ids & {str(x["id"]) for x in eligible_core_items})
                / max(1, len(eligible_core_items)),
                4,
            ),
        }

    # Path 2: Unconstrained wardrobe that fits completely inside max_candidates -> exact complete
    # enumeration!
    if exact_total <= max_candidates:
        return None, {
            "strategy": "exact_unbounded",
            "exact_structural_total": exact_total,
            "is_truncated": False,
            "eligible_core_items": len(eligible_core_items),
            "candidate_covered_items": len(eligible_core_items) if exact_total > 0 else 0,
            "candidate_coverage_ratio": 1.0 if (exact_total > 0 and eligible_core_items) else 0.0,
        }

    # Path 3: Crowded wardrobe (exact_total > max_candidates) -> bounded fair coverage guaranteeing
    # every eligible garment (especially newly uploaded items) enters candidate generation without
    # explosion!
    active_templates = [
        tpl
        for tpl in templates
        if (tpl.get("required_categories") or [])
        and all(len(by_cat.get(c, [])) > 0 for c in (tpl.get("required_categories") or []))
    ]
    if not active_templates:
        return [], {
            "strategy": "studio_v2_fair_coverage",
            "exact_structural_total": 0,
            "is_truncated": False,
            "eligible_core_items": len(eligible_core_items),
            "candidate_covered_items": 0,
            "candidate_coverage_ratio": 0.0,
        }

    combos = []
    seen = set()

    # Stage 1: Guarantee every eligible core garment (sorted newest-first globally!) enters
    # candidates
    ordered_core = sorted(
        eligible_core_items,
        key=lambda x: (str(x.get("created_at") or ""), str(x.get("id") or "")),
        reverse=True,
    )
    per_item_quota = max(1, min(3, max_candidates // max(1, len(ordered_core))))
    cat_cursor: dict[str, int] = {c: 0 for c in by_cat}

    for item in ordered_core:
        if len(combos) >= max_candidates:
            break
        iid = str(item["id"])
        icat = str(item["category"])
        item_templates = [
            t for t in active_templates if icat in (t.get("required_categories") or [])
        ]
        if not item_templates:
            continue
        added_for_item = 0
        attempts = 0
        max_attempts = per_item_quota * 6
        while (
            added_for_item < per_item_quota
            and attempts < max_attempts
            and len(combos) < max_candidates
        ):
            tpl = item_templates[attempts % len(item_templates)]
            attempts += 1
            chosen: list[str] = []
            for req_cat in tpl["required_categories"]:
                if req_cat == icat:
                    chosen.append(iid)
                else:
                    pool = by_cat[req_cat]
                    idx = cat_cursor[req_cat] % len(pool)
                    cat_cursor[req_cat] += 1
                    chosen.append(str(pool[idx]["id"]))
            key = tuple(sorted(chosen))
            if key not in seen:
                seen.add(key)
                combos.append(key)
                added_for_item += 1

    # Stage 2: Fill remaining budget round-robin across active templates (balancing separates &
    # one_piece)
    tpl_idx = 0
    stalls = 0
    while len(combos) < max_candidates and stalls < len(active_templates) * 12:
        tpl = active_templates[tpl_idx % len(active_templates)]
        tpl_idx += 1
        chosen = []
        for req_cat in tpl["required_categories"]:
            pool = by_cat[req_cat]
            idx = cat_cursor[req_cat] % len(pool)
            cat_cursor[req_cat] += 1
            chosen.append(str(pool[idx]["id"]))
        key = tuple(sorted(chosen))
        if key not in seen:
            seen.add(key)
            combos.append(key)
            stalls = 0
        else:
            stalls += 1

    covered_ids = {iid for c in combos for iid in c}
    core_id_set = {str(x["id"]) for x in eligible_core_items}
    covered_core_count = len(covered_ids & core_id_set)

    return combos, {
        "strategy": "studio_v2_fair_coverage",
        "exact_structural_total": exact_total,
        "is_truncated": True,
        "eligible_core_items": len(core_id_set),
        "candidate_covered_items": covered_core_count,
        "candidate_coverage_ratio": round(covered_core_count / max(1, len(core_id_set)), 4),
    }


class StudioScoreCache:
    """Bounded LRU cache for pairwise compatibility scores and full recommendation responses."""

    def __init__(self, *, max_pair_entries: int = 50_000, max_rec_entries: int = 128) -> None:
        self._max_pair_entries = max_pair_entries
        self._max_rec_entries = max_rec_entries
        self._pair_cache: OrderedDict[tuple[Any, ...], tuple[float, float | None, float, str]] = (
            OrderedDict()
        )
        self._rec_cache: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._user_rec_keys: dict[str, set[tuple[Any, ...]]] = {}
        self.pair_hits = 0
        self.pair_misses = 0
        self.rec_hits = 0
        self.rec_misses = 0

    def get_pair(self, key: tuple[Any, ...]) -> tuple[float, float | None, float, str] | None:
        val = self._pair_cache.get(key)
        if val is not None:
            self._pair_cache.move_to_end(key)
            self.pair_hits += 1
            return val
        self.pair_misses += 1
        return None

    def set_pair(self, key: tuple[Any, ...], val: tuple[float, float | None, float, str]) -> None:
        self._pair_cache[key] = val
        self._pair_cache.move_to_end(key)
        while len(self._pair_cache) > self._max_pair_entries:
            self._pair_cache.popitem(last=False)

    def get_rec(self, key: tuple[Any, ...]) -> Any | None:
        val = self._rec_cache.get(key)
        if val is not None:
            self._rec_cache.move_to_end(key)
            self.rec_hits += 1
            return val
        self.rec_misses += 1
        return None

    def set_rec(self, user_id: str, key: tuple[Any, ...], val: Any) -> None:
        self._rec_cache[key] = val
        self._rec_cache.move_to_end(key)
        self._user_rec_keys.setdefault(user_id, set()).add(key)
        while len(self._rec_cache) > self._max_rec_entries:
            evicted_key, _ = self._rec_cache.popitem(last=False)
            evicted_uid = str(evicted_key[0]) if evicted_key else ""
            if evicted_uid in self._user_rec_keys:
                self._user_rec_keys[evicted_uid].discard(evicted_key)

    def invalidate_user(self, user_id: str) -> int:
        keys = self._user_rec_keys.pop(user_id, set())
        for k in keys:
            self._rec_cache.pop(k, None)
        return len(keys)
