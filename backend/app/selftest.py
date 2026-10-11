"""Runs one real analysis end to end on Earth Engine and reports every step.

    bash selftest.sh

Area: a 3 x 3 km block of lowland forest at Harapan Rainforest, Jambi.
Writes outputs/selftest.json (each step, its time, and any error).
"""
from __future__ import annotations

import json
import time
import traceback

from . import config, ee_client, geo, jobs, models

LON, LAT, KM = 103.33, -2.15, 1.5
AREA = {"type": "Polygon", "coordinates": [[[LON - KM / 111, LAT - KM / 111], [LON + KM / 111, LAT - KM / 111],
                                             [LON + KM / 111, LAT + KM / 111], [LON - KM / 111, LAT + KM / 111],
                                             [LON - KM / 111, LAT - KM / 111]]]}
report: dict = {"area": AREA, "steps": []}


def step(name, fn):
    t0 = time.time()
    print(f" … {name}", end="", flush=True)
    try:
        out = fn()
        report["steps"].append({"step": name, "ok": True, "seconds": round(time.time() - t0, 1)})
        print(f"\r ✓ {name} ({time.time() - t0:.0f}s)")
        return out
    except Exception as e:  # noqa: BLE001
        report["steps"].append({"step": name, "ok": False, "seconds": round(time.time() - t0, 1),
                                "error": str(e)[:600], "trace": traceback.format_exc()[-2500:]})
        print(f"\r ✗ {name}: {str(e)[:200]}")
        return None


def main():
    print("\nNusaCarbon self-test · real Earth Engine analysis\n" + "-" * 48)
    st = ee_client.init()
    if not st["ok"]:
        print("Earth Engine not connected:", st["error"], "\n→", ee_client.hint(st["error"]))
        return 1
    p = geo.default_params()
    g = geo.to_ee(AREA)
    lc = step("Land cover + patches (Dynamic World)", lambda: geo.landcover_stats(AREA, p["landcover"]["start"], p["landcover"]["end"]))
    grp = step("Land-cover image", lambda: geo.landcover_image(g, p["landcover"]["start"], p["landcover"]["end"])[0])
    if grp is not None:
        inside = step("GEDI biomass by class", lambda: geo.gedi_by_class(g, grp, 900))
        cpa = step("GEDI composite pass (fast)", lambda: geo.gedi_by_class_composite(g, grp))
        mon = step("GEDI per-month pass", lambda: geo.gedi_by_class_monthly(g, grp))
        if cpa and mon:
            report["gedi_passes"] = {"composite_n": int(sum(v[3] for v in cpa["by_class"].values())),
                                     "monthly_n": int(sum(v[3] for v in mon["by_class"].values()))}
            print(f"     footprints: composite {report['gedi_passes']['composite_n']} · per-month {report['gedi_passes']['monthly_n']}")
        step("Canopy height (ETH)", lambda: geo.canopy_height(g, grp, 10))
        pt = step("Plantation type (oil palm / rubber / natural forest models)",
                  lambda: models.plantation(AREA, p["landcover"]["start"], p["landcover"]["end"], None))
        if pt:
            report["plantation"] = {"types": [(t["label"], t["pct"]) for t in pt["types"]], "used": pt["models_used"], "missing": pt["models_missing"]}
            print(f"     types: {report['plantation']['types']}\n     models used: {pt['models_used']} · missing: {pt['models_missing']}")
        if lc:
            rf = step("Random Forest trained live on GEDI", lambda: models.random_forest(
                AREA, p["landcover"], {c["key"]: c["area_ha"] for c in lc["classes"] if c["key"] in geo.GREEN}))
            if rf:
                report["random_forest"] = {k: rf.get(k) for k in ("ok", "reason", "n_train", "n_test", "metrics")}
                print(f"     RF: {report['random_forest']}")
        if lc and inside:
            c = step("Carbon", lambda: geo.carbon(lc, inside, None))
            report["carbon"] = c and {k: c[k] for k in ("co2e_t", "co2e_ci90_t", "rel_ci90_pct", "agbd_mean", "footprints_inside")}
    # big area: the case that used to fail (Riau peat, ~10,000 ha) and a 60,000 ha block
    for label, km in (("10,000 ha (Riau)", 5.0), ("60,000 ha (Riau)", 12.25)):
        big = {"type": "Polygon", "coordinates": [[[101.5 - km / 111, 0.5 - km / 111], [101.5 + km / 111, 0.5 - km / 111],
                                                   [101.5 + km / 111, 0.5 + km / 111], [101.5 - km / 111, 0.5 + km / 111],
                                                   [101.5 - km / 111, 0.5 - km / 111]]]}
        gb = geo.to_ee(big)
        gg = geo.landcover_image(gb, p["landcover"]["start"], p["landcover"]["end"])[0]
        r = step(f"GEDI biomass, {label}", lambda: geo.gedi_by_class(gb, gg, geo.area_ha(big)))
        if r:
            report[f"footprints_{label}"] = {geo.KEYS[i]: int(v[3]) for i, v in r["by_class"].items()}
            print(f"     footprints by class: {report[f'footprints_{label}']}")
        rb = step(f"GEDI L4B grid fallback, {label}", lambda: geo.l4b_by_class(gb, gg, geo.area_ha(big)))
        if rb:
            report[f"l4b_{label}"] = {geo.KEYS[i]: round(v["mu"], 1) for i, v in rb.items()}
            print(f"     L4B mean AGBD by class (Mg/ha): {report[f'l4b_{label}']}")
    ts = step("Time series (S2, S1, CHIRPS, ERA5)", lambda: geo.timeseries(g, p["series"]["start"], p["series"]["end"], 10))
    d = step("Disturbance check", lambda: geo.disturbance(g, 900, 10, p["baseline"], p["recent"]))
    step("Soil + terrain", lambda: geo.soil_terrain(g, 10))
    lay = step("Map layers", lambda: geo.layers(AREA, p))
    if lay:
        report["layer_errors"] = [x for x in lay if x["error"]]
    full = step("Full pipeline (as the app runs it)", lambda: jobs.analyse(AREA, p))
    if full:
        res = full[0]
        report["summary"] = jobs.summary(res)
        report["partial_errors"] = res.get("partial_errors")
    report["landcover"] = lc and lc["classes"]
    report["disturbance"] = d and {k: d[k] for k in ("verdict", "title", "delta_ndvi_raw", "delta_vh_db")}
    report["series_months"] = ts and (ts["months"], ts["clear_months"])
    report["ok"] = all(s["ok"] for s in report["steps"])
    out = config.OUTPUT_DIR / "selftest.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(f"\n{'All steps passed.' if report['ok'] else 'Some steps failed.'} Report → {out}")
    if report.get("summary"):
        s = report["summary"]
        print(f"Harapan 900 ha: {s['co2e_t']:,.0f} tCO₂e ± {s['rel_ci90_pct']}% · confidence {s['confidence']}% {s['tier']} · {s['verdict_title']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
