import csv
import json
from collections import Counter
from pathlib import Path

inventory_path = Path("artifacts/m2/clip_embeddings_prototype/clip_inventory.csv")
taxonomy_path = Path("configs/m1/taxonomy.json")
output_path = Path("artifacts/m3/fashionpedia_validation_items.json")


def find_fashionpedia_mapping(obj):
    if isinstance(obj, dict):
        if (
            obj.get("manifest_source_dataset") == "Fashionpedia"
            and isinstance(obj.get("category_map"), list)
        ):
            return obj["category_map"]

        for value in obj.values():
            result = find_fashionpedia_mapping(value)
            if result is not None:
                return result

    elif isinstance(obj, list):
        for value in obj:
            result = find_fashionpedia_mapping(value)
            if result is not None:
                return result

    return None


taxonomy = json.loads(taxonomy_path.read_text(encoding="utf-8"))
category_map = find_fashionpedia_mapping(taxonomy)

if category_map is None:
    raise ValueError("Fashionpedia category_map not found in taxonomy.json")

mapping_by_id = {
    str(entry["source_id"]): entry
    for entry in category_map
}

items = []
excluded = Counter()

with inventory_path.open(encoding="utf-8-sig", newline="") as file:
    for row in csv.DictReader(file):

        if row.get("source_dataset") != "Fashionpedia":
            continue

        if row.get("source_target_split") != "validation":
            excluded["wrong_split"] += 1
            continue

        if row.get("usable_derivative", "").lower() != "true":
            excluded["unusable_derivative"] += 1
            continue

        if row.get("needs_visual_review", "").lower() == "true":
            excluded["needs_visual_review"] += 1
            continue

        mapping = mapping_by_id.get(str(row.get("category_id", "")))

        if mapping is None:
            excluded["missing_taxonomy_mapping"] += 1
            continue

        if mapping.get("mapping_status") != "direct":
            excluded["non_direct_mapping"] += 1
            continue

        items.append({
            "item_id": row["item_id"],
            "common_category": mapping["common_category"],
            "mapping_status": mapping["mapping_status"],
            "source_category_id": str(mapping["source_id"]),
            "source_label": mapping["source_label"],
            "source_target_split": row["source_target_split"],
            "source_dataset": row["source_dataset"],
        })

items.sort(key=lambda item: item["item_id"])

output_path.parent.mkdir(parents=True, exist_ok=True)
output_path.write_text(
    json.dumps({"items": items}, indent=2),
    encoding="utf-8"
)

print("Fashionpedia adapter created.")
print("Included items:", len(items))
print("Categories:", dict(Counter(x["common_category"] for x in items)))
print("Excluded:", dict(excluded))
print("Output:", output_path)
