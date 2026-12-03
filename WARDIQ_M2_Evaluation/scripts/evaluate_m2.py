"""M2 evaluation on what exists today: taxonomy mapping and error exposure into M3.

Model-based metrics (category, attributes, color, embeddings, retrieval) need predictions that
are not in the repo yet; their functions are in wardiq.evaluation.m2_metrics.

Run: python scripts/evaluate_m2.py --manifest data/manifests/clean_manifest.csv \\
       --taxonomy configs/m1/taxonomy.json --m3-config configs/m3/ocs.json
"""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from wardiq.evaluation.m2_metrics import pair_flip_rate

parser = argparse.ArgumentParser()
parser.add_argument("--manifest", default="data/manifests/clean_manifest.csv")
parser.add_argument("--taxonomy", default="configs/m1/taxonomy.json")
parser.add_argument("--m3-config", default="configs/m3/ocs.json")
parser.add_argument("--out", default="docs/m2/evaluation_results.json")
args = parser.parse_args()

taxonomy = json.loads(Path(args.taxonomy).read_text(encoding="utf-8"))
with open(args.manifest, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))

# Look up every category by source id (Polyvore by its group label), never by list position.
lookup: dict[str, dict] = {}
for key, name in (
    ("fashion_mnist", "Fashion-MNIST"),
    ("fashionpedia", "Fashionpedia"),
    ("polyvore_outfits", "Polyvore Outfits"),
):
    entries = taxonomy["sources"][key]["category_map"]
    field = "source_label" if key == "polyvore_outfits" else "source_id"
    lookup[name] = {e[field]: e for e in entries}


def entry(dataset: str, row: dict, cid: str) -> dict:
    return lookup[dataset][row["category_labels"] if dataset == "Polyvore Outfits" else int(cid)]


# 1. Taxonomy mapping: share of category occurrences by mapping status, per dataset.
mapping: dict[str, Counter] = defaultdict(Counter)
for row in rows:
    for cid in row["category_ids"].split(";"):
        mapping[row["source_dataset"]][
            entry(row["source_dataset"], row, cid)["mapping_status"]
        ] += 1
mapping_report = {
    d: {
        "occurrences": sum(c.values()),
        "share_by_status": {s: round(n / sum(c.values()), 4) for s, n in sorted(c.items())},
    }
    for d, c in sorted(mapping.items())
}

# 2. Attribute availability (Fashionpedia, image level).
fp = [r for r in rows if r["source_dataset"] == "Fashionpedia"]
with_attrs = sum(bool(r["attribute_ids"]) for r in fp)

# 3. Error exposure into M3, from gold Polyvore categories and the proposed OCS pairs.
m3 = json.loads(Path(args.m3_config).read_text(encoding="utf-8"))
relevant = frozenset(frozenset(p) for p in m3["relevant_category_pairs"])
outfits: dict[str, list[str]] = defaultdict(list)
for row in rows:
    if row["source_dataset"] == "Polyvore Outfits":
        cat = entry("Polyvore Outfits", row, row["category_ids"])["common_category"]
        outfits[row["outfit_ids"].split(":")[0]].append(cat)
no_pair = sum(
    not any(frozenset((a, b)) in relevant for i, a in enumerate(c) for b in c[i + 1 :])
    for c in outfits.values()
)
flip = pair_flip_rate(list(outfits.values()), relevant, taxonomy["common_categories"])

results = {
    "manifest_rows": len(rows),
    "taxonomy_version": taxonomy["taxonomy_version"],
    "mapping": mapping_report,
    "fashionpedia_images": len(fp),
    "fashionpedia_images_with_attributes": with_attrs,
    "polyvore_outfits": len(outfits),
    "polyvore_outfits_without_relevant_pair": no_pair,
    "pair_flip_rate_by_gold_category": {k: round(v, 3) for k, v in flip.items()},
}
Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
print(json.dumps(results, indent=2))
