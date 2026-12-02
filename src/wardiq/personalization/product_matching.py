"""Assemble and validate the versioned M4 product-matching handoff.

This module joins Omar's gap-analysis records with separately produced WUS
records and optional M2 candidate attributes. It does not search a product
catalog or invent missing attributes, context, preference, or utility values.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

DEFAULT_SPEC_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "m4" / "product_match_spec_v1.json"
)
DEFAULT_GAP_CONFIG_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "m4" / "gap_analysis_v1.json"
)


def _unique_by_candidate(
    records: Sequence[Mapping[str, Any]], *, source_name: str
) -> dict[str, Mapping[str, Any]]:
    indexed: dict[str, Mapping[str, Any]] = {}
    for record in records:
        candidate_id = record.get("candidate_item_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError(f"{source_name} record has no candidate_item_id")
        if candidate_id in indexed:
            raise ValueError(f"Duplicate {source_name} candidate_item_id: {candidate_id}")
        indexed[candidate_id] = record
    return indexed


def validate_product_matching_record(
    record: Mapping[str, Any], spec_path: str | Path = DEFAULT_SPEC_PATH
) -> None:
    """Validate one output against the repository's Draft 2020-12 JSON Schema."""
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - exercised in minimal installs
        raise RuntimeError(
            "Product-matching validation requires the data extra: pip install -e '.[data]'"
        ) from exc

    schema = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema).iter_errors(dict(record)),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        details = "; ".join(
            f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"Invalid product-matching record: {details}")


def build_product_matching_records(
    gap_analysis: Mapping[str, Any],
    *,
    wus_records: Sequence[Mapping[str, Any]] | None = None,
    candidate_attributes: Mapping[str, Mapping[str, Any]] | None = None,
    gap_config_path: str | Path = DEFAULT_GAP_CONFIG_PATH,
    spec_path: str | Path = DEFAULT_SPEC_PATH,
) -> list[dict[str, Any]]:
    """Join gap, WUS and optional M2 attributes into validated output records.

    WUS records are matched by candidate ID and retained as a separate handoff
    by the gap-analysis producer. This function nests the matching record in
    ``wus_evidence`` for downstream consumers while preserving all nulls.
    """
    base_records = gap_analysis.get("product_matching_records")
    if not isinstance(base_records, list):
        raise ValueError("gap_analysis must contain product_matching_records as a list")

    gap_wus = gap_analysis.get("wus_handoff", [])
    if wus_records is None:
        wus_records = gap_wus if isinstance(gap_wus, list) else []
    wus_by_id = _unique_by_candidate(wus_records, source_name="WUS")
    attrs_by_id = dict(candidate_attributes or {})

    gap_config = json.loads(Path(gap_config_path).read_text(encoding="utf-8"))
    usefulness = gap_config["usefulness_policy"]
    redundancy = gap_config["redundancy_policy"]
    constraints = [
        f"usefulness_policy.min_useful_ocs={usefulness['min_useful_ocs']}",
        f"redundancy_policy.embedding_similarity_threshold={redundancy['embedding_similarity_threshold']}",
        f"redundancy_policy.attribute_overlap_threshold={redundancy['attribute_overlap_threshold']}",
        f"redundancy_policy.max_category_saturation={redundancy['max_category_saturation']}",
        f"redundancy_policy.flag_exact_item_id_match={str(redundancy['flag_exact_item_id_match']).lower()}",
    ]

    outputs: list[dict[str, Any]] = []
    for base in base_records:
        record = dict(base)
        candidate_id = record["candidate_item_id"]
        record["applicable_constraints"] = constraints

        attributes = attrs_by_id.get(candidate_id)
        if attributes is not None:
            record["candidate_attributes"] = dict(attributes)

        wus = wus_by_id.get(candidate_id)
        if wus is not None:
            if wus.get("wardrobe_ref") != record.get("wardrobe_ref"):
                raise ValueError(f"WUS wardrobe_ref mismatch for candidate {candidate_id}")
            # Gap-analysis and WUS use independent versioned configurations.
            # Their config_ref values must not be forced to match; each is retained
            # in its own record for reproducibility.
            if wus.get("candidate_item_id") != candidate_id:
                raise ValueError(f"WUS candidate_id mismatch for candidate {candidate_id}")
            # Keep the public v1 WardrobeUtility shape exact. WUS diagnostics
            # (status, components, contributions, missing) remain available in
            # the WUS scorer result and are not silently added to this schema.
            contract_fields = (
                "schema_version",
                "wardrobe_ref",
                "candidate_item_id",
                "gain",
                "avg_ocs",
                "preference",
                "context",
                "redundancy",
                "wus",
                "config_ref",
            )
            record["wus_evidence"] = {key: wus.get(key) for key in contract_fields}

        validate_product_matching_record(record, spec_path)
        outputs.append(record)

    unmatched_wus = set(wus_by_id) - {record["candidate_item_id"] for record in base_records}
    if unmatched_wus:
        raise ValueError(f"WUS records have no matching gap candidate: {sorted(unmatched_wus)}")
    unmatched_attrs = set(attrs_by_id) - {record["candidate_item_id"] for record in base_records}
    if unmatched_attrs:
        raise ValueError(f"M2 attributes have no matching gap candidate: {sorted(unmatched_attrs)}")

    return outputs
