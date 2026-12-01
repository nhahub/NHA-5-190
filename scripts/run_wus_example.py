"""Score the sample wardrobe additions and show how the ranking reacts to weight changes.

Run: python scripts/run_wus_example.py
The candidates are hand-made examples; Omar's gap-analysis output is not in the repo yet.
"""

import json
from pathlib import Path

from wardiq.wardrobe.wus import load_config, rank_candidates, sensitivity

config = load_config("configs/m4/wus.json")
candidates = json.loads(Path("docs/m4/sample/candidates.json").read_text(encoding="utf-8"))

output = rank_candidates(candidates, config)
output["sensitivity"] = sensitivity(candidates, config)
Path("docs/m4/example_output.json").write_text(json.dumps(output, indent=2), encoding="utf-8")

for row in output["ranked"]:
    print(
        f"#{row['rank']} {row['candidate_id']:24} wus={row['wus']:+.3f} {row['status']:9}"
        f" improves={row['improves']}"
    )
for row in output["unscorable"]:
    print(f"   {row['candidate_id']:24} unscorable (missing: {len(row['missing'])} signals)")
print()
for row in output["sensitivity"]:
    flag = (
        "TOP-1 CHANGED"
        if row["top1_changed"]
        else ("order changed" if row["order_changed"] else "same")
    )
    print(f"{row['weight']:11} x{row['factor']}: {flag}")
