"""Connection check. Run with make check

Walks through every link in the chain (library → login → project → datasets →
a real GEDI count → a real map tile) and stops at the first broken one with
the fix. Writes outputs/ee_check.json so the result can be read back later.
"""
from __future__ import annotations

import json
import platform
import sys
import time
from datetime import date
from pathlib import Path

from . import config

report: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": []}


def step(name: str, ok: bool, detail="", fix: str | None = None):
    report["steps"].append({"step": name, "ok": ok, "detail": detail, "fix": fix})
    mark = "✓" if ok else "✗"
    print(f" {mark} {name}" + (f" — {detail}" if detail else ""))
    if fix:
        print(f"     → {fix}")


def save():
    report["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    report["ok"] = all(s["ok"] for s in report["steps"])
    p = config.OUTPUT_DIR / "ee_check.json"
    p.write_text(json.dumps(report, indent=2, default=str))
    print(f"\nReport saved → {p}")


def main() -> int:
    print("\nEarth Engine connection check\n" + "-" * 40)
    try:
        import ee
        step("Python + earthengine-api", True, f"Python {platform.python_version()}, earthengine-api {ee.__version__}")
    except ImportError as e:
        step("Python + earthengine-api", False, str(e), "Run make setup first.")
        save()
        return 1

    from . import analysis, datasets as D, ee_client
    from . import cases as C

    cred = Path.home() / ".config" / "earthengine" / "credentials"
    if config.EE_SERVICE_ACCOUNT_KEY:
        k = Path(config.EE_SERVICE_ACCOUNT_KEY)
        step("Service-account key", k.exists(), str(k), None if k.exists() else "Fix EE_SERVICE_ACCOUNT_KEY in .env")
    else:
        step("Saved Google login", cred.exists(), str(cred), None if cred.exists() else "Run make login")

    st = ee_client.init()
    step(f"Initialise project {config.EE_PROJECT}", st["ok"], st["mode"] or (st["error"] or "")[:300],
         None if st["ok"] else ee_client.hint(st["error"]) or "See the error above.")
    if not st["ok"]:
        save()
        return 1

    print("\nDatasets")
    found = {}
    for name, ids in D.PROBES.items():
        hit = None
        for i in ids:
            if hit := D.exists(i):
                break
        found[name] = hit["id"] if hit else None
        if hit:
            step(name, True, hit["id"])
        elif name == "ESA CCI Biomass":  # fallback labels only; optional
            step(name + " (optional)", True, "not found at " + ", ".join(ids),
                 "Search the GEE Community Catalog for the current path; needed only for B02 / B10.")
        else:
            step(name, False, "not found: " + ", ".join(ids), "Asset ID may have changed; see datasets.py")
    report["datasets"] = found

    print("\nGEDI coverage")
    try:
        t0 = time.time()
        last = analysis.gedi_last_date()
        indo = ee.Geometry.Rectangle([94, -11.5, 141.5, 6.5])
        ts = (ee.ImageCollection(D.GEDI_L4A).filterBounds(indo)
              .aggregate_array("system:time_start").getInfo())
        months = sorted({time.strftime("%Y-%m", time.gmtime(t / 1000)) for t in ts})
        y, m = 2019, 4
        expected = []
        while f"{y:04d}-{m:02d}" <= months[-1]:
            expected.append(f"{y:04d}-{m:02d}")
            m = m + 1 if m < 12 else 1
            y = y + (1 if m == 1 else 0)
        missing = [x for x in expected if x not in months]
        report["gedi"] = {"last_date": last, "months_with_data": len(months), "missing_months": missing}
        step("Last GEDI L4A date", True, last)
        step("Months missing over Indonesia", True,
             (f"{len(missing)}: {missing[0]} → {missing[-1]}" if missing else "none") + f" ({time.time() - t0:.0f}s)")
    except Exception as e:  # noqa: BLE001
        step("GEDI coverage", False, str(e)[:300])

    print("\nReal computation: A01 footprint count (40 km box, may take ~1 min)")
    try:
        r = analysis.footprint_stats(C.get("A01"), 40)
        report["a01"] = r
        step("A01 Anak Krakatau footprints", True,
             f"{r['footprints']:,} footprints, mean {r['mean_agbd_mg_ha']} Mg/ha, tier {r['tier']} ({r['seconds']}s)")
    except Exception as e:  # noqa: BLE001
        step("A01 footprint count", False, str(e)[:300])

    print("\nMap tiles")
    try:
        img = analysis.gedi(analysis.geom(C.get("A01"), 40)).mean()
        url = analysis._tile_url(img, {"min": 0, "max": 400, "palette": analysis.GEDI_PALETTE})
        report["tile_url_example"] = url
        step("Tile URL from getMapId", url.startswith("https://"), url[:90] + "…")
    except Exception as e:  # noqa: BLE001
        step("Tile URL", False, str(e)[:300])

    save()
    ok = all(s["ok"] for s in report["steps"])
    print("\nAll good — run make run and open http://localhost:8000" if ok else "\nSome steps failed — see above.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
