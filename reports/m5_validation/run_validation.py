"""Run WUS scoring and sensitivity against the repository's documented synthetic sample.

Copy this file to the repository root and run: python run_validation.py
Requires the repository's src package and its existing WUS implementation.
"""
import json
from pathlib import Path
from wardiq.wardrobe.wus import load_config, rank_candidates, sensitivity

ROOT = Path(__file__).resolve().parent
config = load_config("configs/m4/wus.json")
candidates = json.loads(Path("docs/m4/sample/candidates.json").read_text(encoding="utf-8"))
base = rank_candidates(candidates, config)
rows = sensitivity(candidates, config, factors=(0.5, 1.5))
result = {
    "scope": "synthetic formula-behavior validation only",
    "config_version": config["config_version"],
    "config_status": config["status"],
    "base_ranking": base,
    "sensitivity": rows,
    "limitations": [
        "WUS weights are proposed defaults, not approved or tuned.",
        "delta_n_cap=20 is provisional.",
        "Candidates are hand-made examples, not real wardrobes.",
        "Preference and season values in the example are synthetic.",
    ],
}
out = ROOT / "wus_validation_results.json"
out.write_text(json.dumps(result, indent=2), encoding="utf-8")
print(f"Wrote {out}")
print("Base order:", [r["candidate_id"] for r in base["ranked"]])
print("Unscorable:", [r["candidate_id"] for r in base["unscorable"]])
print("Sensitivity scenarios:", len(rows))
print("Order changes:", sum(r["order_changed"] for r in rows))
print("Top-1 changes:", sum(r["top1_changed"] for r in rows))
