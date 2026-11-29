import csv
import json
from pathlib import Path

from wardiq.personalization import ContextScorer, load_context_config


ROOT = Path(__file__).resolve().parents[1]

INVENTORY_PATH = (
    ROOT / "artifacts/m3/compatibility_data/v1/item_inventory.csv"
)
OUTFITS_PATH = (
    ROOT / "artifacts/m3/compatibility_data/v1/validation/outfits.json"
)
CONFIG_PATH = ROOT / "configs/m4/context_scoring_v1.json"


def load_inventory():
    inventory = {}

    with INVENTORY_PATH.open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if (
                row["source_split"] == "validation"
                and row["split_eligible"].lower() == "true"
            ):
                inventory[row["source_item_id"]] = row

    return inventory


def load_demo_outfit(inventory):
    outfits = json.loads(OUTFITS_PATH.read_text(encoding="utf-8"))

    for outfit in outfits:
        source_ids = [
            item["item_id"] for item in outfit["items"]
        ]

        if (
            len(source_ids) == len(set(source_ids))
            and all(item_id in inventory for item_id in source_ids)
        ):
            return outfit, [
                inventory[item_id] for item_id in source_ids
            ]

    raise RuntimeError("No eligible validation outfit found")


def create_synthetic_evidence(item_ids):
    evidence = {}

    for item_id in item_ids:
        evidence[item_id] = {
            "season": {
                "values": ["winter"],
                "source": "synthetic",
            },
            "occasion": {
                "values": ["casual"],
                "source": "synthetic",
            },
            "weather_condition": {
                "values": ["sunny"],
                "source": "synthetic",
            },
            "temperature_c": {
                "min": 15,
                "max": 25,
                "source": "synthetic",
            },
            "formality": {
                "values": ["casual"],
                "source": "synthetic",
            },
        }

    return evidence


def main():
    inventory = load_inventory()
    outfit, items = load_demo_outfit(inventory)

    item_ids = [item["item_id"] for item in items]

    context = {
    "schema_version": "wardiq.context-input.v1",
    "context_id": "demo-context-001",
    "source": "synthetic",
    "observed_at": "2026-11-29T12:00:00+02:00",
    "season": "winter",
    "occasion": "casual",
    "weather_condition": "sunny",
    "temperature_c": 20,
    "formality": "casual",
    }

    evidence = create_synthetic_evidence(item_ids)

    scorer = ContextScorer(load_context_config(CONFIG_PATH))

    context_result = scorer.score(
        outfit_id=str(outfit["set_id"]),
        item_ids=item_ids,
        context=context,
        item_evidence=evidence,
    )

    result = {
        "schema_version": "wardiq.m4.integration-demo.v1",
        "demo_status": "synthetic_demonstration",
        "pipeline": {
            "m3_source": str(OUTFITS_PATH.relative_to(ROOT)),
            "m3_split": "validation",
            "outfit_id": str(outfit["set_id"]),
            "items": [
                {
                    "item_id": item["item_id"],
                    "source_item_id": item["source_item_id"],
                    "category": item["common_category"],
                    "mapping_status": item["mapping_status"],
                }
                for item in items
            ],
        },
        "original_m3_scores": {
            "ocs": None,
            "rank": None,
            "note": "Not provided by the selected M3 dataset artifact.",
        },
        "m4_context_result": context_result,
        "final_score": None,
        "final_rank": None,
        "limitations": [
            "Context evidence is synthetic and for demonstration only.",
            "M2 and M3 item IDs belong to different source datasets.",
            "No real OCS or final ranking is calculated.",
        ],
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()