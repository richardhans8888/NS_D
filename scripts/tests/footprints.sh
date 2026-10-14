#!/usr/bin/env bash
# Real-data test of the disaster footprints: one live event of each kind -> its map layers and carbon split.
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT/backend"
"$PY" - <<'PYCODE'
import time
from app import ee_client, live, footprint as F
ee_client.status()
evs = live.get("indonesia", complete=True).get("events", [])
for typ in ("fire", "volcano", "earthquake", "flood", "drought", "disturbance", "storm"):
    e = next((x for x in evs if x["type"] == typ), None)
    if not e:
        print(f"-- {typ}: no live event right now"); continue
    t0 = time.time()
    r = F.footprint(e)
    print(f"-- {typ}: {e['title']} · {e.get('place', '')}  ({time.time() - t0:.0f} s)")
    print("   layers:", [(l["id"], len((l.get("data") or {}).get("features", [])) if l.get("data") else "tiles") for l in r["layers"]])
    print("   zones :", [(z["name"][:40], z["area_ha"], z["co2e_stock_t"]) for z in r["zones"]])
    print("   fate  :", {k: r["fate"][k] for k in ("now_t", "later_t", "at_risk_t", "apparent")} if r.get("fate") else None)
    print("   drift :", r.get("drift"))
    if r["errors"]:
        print("   ERRORS:", r["errors"])
PYCODE
