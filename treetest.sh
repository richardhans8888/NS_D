#!/usr/bin/env bash
# Real Earth Engine test of the crown -> whole-tree pipeline on a 1 x 1 km patch of Central Kalimantan forest.
set -euo pipefail
cd "$(dirname "$0")/backend"
../.venv/bin/python -c "import numpy" 2>/dev/null || ../.venv/bin/pip install --quiet "numpy>=1.26"
../.venv/bin/python - <<'PY'
import json, time
from app import ee_client, trees
ee_client.status()
g = {"type": "Polygon", "coordinates": [[[113.90, -2.30], [113.91, -2.30], [113.91, -2.29], [113.90, -2.29], [113.90, -2.30]]]}
t0 = time.time()
r = trees.count(g)
keep = ("ok", "reason", "plots", "trees_per_ha", "mean_top_height_m", "mean_crown_diameter_m", "mean_stem_diameter_cm",
        "mean_crown_length_m", "mean_bole_height_m", "agb_methods_mg_ha", "bgb_mg_ha", "carbon_mg_ha", "co2e_t_ha")
print(json.dumps({k: r.get(k) for k in keep}, indent=1))
print("largest trees:", r.get("sample_trees", [])[:3])
print(f"{time.time() - t0:.1f} s")
PY
