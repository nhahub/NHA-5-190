"""Core M2 metrics, kept deliberately small. Standard library only.

Each function takes plain lists, so it works on any model output once one exists.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any


def category_report(gold: Sequence[str], pred: Sequence[str]) -> dict[str, Any]:
    """Accuracy, macro-F1 and per-class precision/recall/F1."""
    if len(gold) != len(pred) or not gold:
        raise ValueError("gold and pred must be non-empty and the same length")
    per_class: dict[str, dict[str, float]] = {}
    for label in sorted(set(gold) | set(pred)):
        tp = sum(g == p == label for g, p in zip(gold, pred, strict=True))
        fp = sum(p == label and g != label for g, p in zip(gold, pred, strict=True))
        fn = sum(g == label and p != label for g, p in zip(gold, pred, strict=True))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}
    classes = [c for c, v in per_class.items() if v["support"] > 0]
    return {
        "n": len(gold),
        "accuracy": sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold),
        "macro_f1": sum(per_class[c]["f1"] for c in classes) / len(classes),
        "per_class": per_class,
    }


def attribute_report(
    gold: Sequence[set[str]], pred: Sequence[set[str]], annotated: Sequence[bool]
) -> dict[str, Any]:
    """Micro precision/recall/F1. Items without annotation are skipped, never scored as empty."""
    tp = fp = fn = used = 0
    for g, p, ok in zip(gold, pred, annotated, strict=True):
        if not ok:
            continue
        used += 1
        tp, fp, fn = tp + len(g & p), fp + len(p - g), fn + len(g - p)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "n_evaluated": used,
        "n_skipped_not_annotated": len(gold) - used,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def color_error(
    pred_palette: Sequence[Mapping[str, float]], ref_palette: Sequence[Mapping[str, float]]
) -> float:
    """CIE76 delta-E between the two dominant (largest proportion) colours. Lower is better."""
    p = max(pred_palette, key=lambda s: s["proportion"])
    r = max(ref_palette, key=lambda s: s["proportion"])
    return math.dist((p["L"], p["a"], p["b"]), (r["L"], r["a"], r["b"]))


def embedding_checks(vectors: Sequence[Sequence[float]], dim: int) -> dict[str, int]:
    """Count vectors with the wrong length, non-finite values, or norm not close to 1."""
    wrong_dim = sum(len(v) != dim for v in vectors)
    non_finite = sum(any(not math.isfinite(x) for x in v) for v in vectors)
    not_unit = sum(
        all(math.isfinite(x) for x in v) and abs(math.hypot(*v) - 1.0) > 1e-3 for v in vectors
    )
    return {
        "n": len(vectors),
        "wrong_dim": wrong_dim,
        "non_finite": non_finite,
        "not_normalized": not_unit,
    }


def retrieval_report(
    vectors: Sequence[Sequence[float]], labels: Sequence[str], groups: Sequence[str], k: int
) -> dict[str, Any]:
    """Nearest-neighbour check by cosine similarity (each item queries all the others).

    hit_rate: share of queries with at least one same-label item in the top k.
    cross_group_share: share of top-k neighbours that come from a different dataset/domain.
    """
    unit = [[x / (math.hypot(*v) or 1.0) for x in v] for v in vectors]
    hits: dict[str, list[int]] = defaultdict(list)
    cross = total = 0
    for i, q in enumerate(unit):
        sims = sorted(
            (
                (sum(a * b for a, b in zip(q, o, strict=True)), j)
                for j, o in enumerate(unit)
                if j != i
            ),
            key=lambda s: (-s[0], s[1]),
        )[:k]
        hits[groups[i]].append(int(any(labels[j] == labels[i] for _, j in sims)))
        cross += sum(groups[j] != groups[i] for _, j in sims)
        total += len(sims)
    all_hits = [h for group in hits.values() for h in group]
    return {
        "k": k,
        "hit_rate": sum(all_hits) / len(all_hits),
        "hit_rate_by_group": {g: sum(h) / len(h) for g, h in sorted(hits.items())},
        "cross_group_share": cross / total if total else 0.0,
    }


def pair_flip_rate(
    outfits: Sequence[Sequence[str]],
    relevant_pairs: frozenset[frozenset[str]],
    categories: Sequence[str],
) -> dict[str, float]:
    """Error propagation into M3, from gold categories (not a measured error rate).

    If one item's category were wrong (any other category, equally likely), how often does a
    pair that involves it enter or leave the OCS mean? Returned per gold category.
    """
    flipped: dict[str, int] = defaultdict(int)
    total: dict[str, int] = defaultdict(int)
    for cats in outfits:
        for i, gold in enumerate(cats):
            for other in (c for j, c in enumerate(cats) if j != i):
                was = frozenset((gold, other)) in relevant_pairs
                for wrong in (c for c in categories if c != gold):
                    total[gold] += 1
                    flipped[gold] += was != (frozenset((wrong, other)) in relevant_pairs)
    return {cat: flipped[cat] / total[cat] for cat in sorted(total)}
