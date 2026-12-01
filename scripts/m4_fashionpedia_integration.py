import json
from pathlib import Path
from datetime import datetime, timezone

from wardiq.personalization import ContextScorer, load_context_config

ROOT = Path(__file__).resolve().parents[1]

CANDIDATES_PATH = ROOT / "artifacts/m3/fashionpedia_candidates.json"
ITEMS_PATH = ROOT / "artifacts/m3/fashionpedia_validation_items.json"
CONFIG_PATH = ROOT / "configs/m4/context_scoring_v1.json"
OUTPUT_PATH = ROOT / "artifacts/m4/fashionpedia_context_report.json"


def main():
    candidates_data = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))
    items_data = json.loads(ITEMS_PATH.read_text(encoding="utf-8"))

    candidates = candidates_data["valid_candidates"]
    items = {item["item_id"]: item for item in items_data["items"]}

    scorer = ContextScorer(load_context_config(CONFIG_PATH))

    # Explicitly synthetic demonstration context.
    context = {
        "schema_version": "wardiq.context-input.v1",
        "context_id": "fashionpedia-demo-context",
        "source": "synthetic",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "season": "winter",
        "occasion": "casual",
        "weather_condition": "sunny",
        "temperature_c": 20,
        "formality": "casual",
    }

    results = []

    for candidate in candidates:
        item_ids = candidate["item_ids"]

        if not all(item_id in items for item_id in item_ids):
            raise ValueError(
                f"Candidate {candidate['outfit_id']} contains unknown item IDs"
            )

        # Synthetic evidence is used ONLY to demonstrate the M4 interface.
        evidence = {
            item_id: {
                "season": {"values": ["winter"], "source": "synthetic"},
                "occasion": {"values": ["casual"], "source": "synthetic"},
                "weather_condition": {"values": ["sunny"], "source": "synthetic"},
                "temperature_c": {
                    "min": 15,
                    "max": 25,
                    "source": "synthetic",
                },
                "formality": {"values": ["casual"], "source": "synthetic"},
            }
            for item_id in item_ids
        }

        context_result = scorer.score(
            outfit_id=candidate["outfit_id"],
            item_ids=item_ids,
            context=context,
            item_evidence=evidence,
        )

        results.append({
            "outfit_id": candidate["outfit_id"],
            "item_ids": item_ids,
            "categories": candidate["categories"],
            "template_id": candidate["template_id"],
            "structurally_valid": candidate["structurally_valid"],
            "ocs": None,
            "rank": None,
            "context_result": context_result,
            "final_score": None,
            "final_rank": None,
        })

    report = {
        "schema_version": "wardiq.m4.integration-report.v1",
        "status": "synthetic_demonstration",
        "input_candidate_count": len(candidates),
        "scored_candidate_count": len(results),
        "context": context,
        "results": results,
        "limitations": [
            "Context and item evidence are synthetic.",
            "CLIP embeddings are not used for compatibility scoring.",
            "No real OCS is calculated.",
            "No final recommendation ranking is calculated.",
            "Context weights remain provisional pending review.",
        ],
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("M3 -> M4 integration completed.")
    print("Candidates processed:", len(results))
    print("Context scores available:", sum(
        r["context_result"]["status"] == "available" for r in results
    ))
    print("Synthetic evidence:", all(
        r["context_result"]["contains_synthetic"] for r in results
    ))
    print("Report:", OUTPUT_PATH)


if __name__ == "__main__":
    main()
