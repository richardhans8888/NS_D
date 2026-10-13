"""Writes the 12 real-disaster cases and the coastlines into research/nusacarbon_data.sqlite.

Cases come from the app (backend/app/cases.py) so the paper and the app agree.

    python research/scripts/build_cases.py          (from the AI folder; no Earth Engine needed)
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, put_doc, put_rows, slug  # noqa: E402

sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("NC_SIMULATE_EE", "1")
from app import cases as C, config  # noqa: E402

CORE_KM = 10.0


def main():
    box = float(os.getenv("BOX_KM", config.BOX_KM_DEFAULT))
    rows = []
    for c in C.CASES:
        if c.type != "B":
            continue
        w, fl, b = C.windows(c), C.flags(c), C.bounds(c, box)
        cb = C.bounds(c, CORE_KM)
        row = {"case_id": c.id, "slug": slug(c.name), "group": c.group, "name": c.name, "lon": c.lon, "lat": c.lat,
               "event": c.event, "mechanism": c.mechanism, "box_half_km": box, "west": b[0], "south": b[1], "east": b[2], "north": b[3],
               "core_half_km": CORE_KM, "core_west": cb[0], "core_south": cb[1], "core_east": cb[2], "core_north": cb[3]}
        for k in ("before", "during", "after", "control"):
            v = w.get(k)
            row[f"{k}_start"], row[f"{k}_end"] = (v["start"], v["end"]) if v else ("", "")
        row.update({"label_source": fl["label_source"], "pre_gedi": int(fl["pre_gedi"]), "in_gedi_gap": int(fl["in_storage_gap"]),
                    "warnings": " | ".join(fl["warnings"]), "window_note": w.get("note", "")})
        rows.append(row)
    # one 'cases' table holding all 12 rows (case_id is the key)
    from common import connect
    with connect() as con:
        con.execute('DROP TABLE IF EXISTS "cases"')
    for r in rows:
        put_rows("cases", r["case_id"], [{k: v for k, v in r.items() if k != "case_id"}], "backend/app/cases.py",
                 "point, 80 km study box, 20 km event core, comparison windows, GEDI flags")
    land = ROOT / "backend" / "app" / "data" / "region_indonesia.json"
    if land.exists():
        put_doc("ALL", "coastlines", json.loads(land.read_text()), "Natural Earth 1:10m admin-0 (via backend/app/data/region_indonesia.json)",
                "Indonesia + neighbours, for maps", "Natural Earth, public domain")
    print(f"{len(rows)} cases, study box half-width {box:g} km, core {CORE_KM:g} km -> research/nusacarbon_data.sqlite")


if __name__ == "__main__":
    main()
