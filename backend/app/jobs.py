"""Runs an analysis in the background and reports progress step by step."""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import config, ee_client, geo, models, sim
from .db import Project, Run, SessionLocal, log, new_id, now

STEPS = [
    ("prepare", "Preparing project area"),
    ("landcover", "Finding the green areas (forest, mangrove, vegetation)"),
    ("biomass", "Sampling GEDI biomass footprints"),
    ("types", "Detecting plantation type (oil palm, rubber, natural forest)"),
    ("model", "Training a Random Forest on GEDI footprints"),
    ("series", "Building vegetation, radar and weather time series"),
    ("disturbance", "Checking for disturbance: optical vs radar"),
    ("change", "Comparing before vs after: which parts were affected"),
    ("trees", "Segmenting tree crowns on 1 m canopy height · crown → stem, height, roots, carbon"),
    ("cnn", "Running the U-Net CNN on every pixel (land cover + biomass)"),
    ("soil", "Reading soil and terrain"),
    ("carbon", "Calculating carbon and confidence"),
    ("save", "Saving to your project database"),
]

JOBS: dict[str, dict] = {}
_lock = threading.Lock()


def _step(job, key, status, **extra):
    for s in job["steps"]:
        if s["key"] == key:
            if status == "running":
                s["t0"] = time.time()
                s["worker"] = threading.current_thread().name
                s["start_s"] = round(s["t0"] - job["started_at"], 2)
            if status in ("done", "error") and s.get("t0"):
                s["seconds"] = round(time.time() - s["t0"], 1)
            s["status"] = status
            s.update(extra)
    _save(job)


def _save(job: dict) -> None:
    """Mirror the job to the database so any server instance can report its progress."""
    if config.SERVERLESS or config.DATABASE_URL:
        from .db import kv_set
        kv_set(f"job:{job['id']}", public(job) | ({"_input": job["_input"]} if job.get("_input") else {}))


def get(jid: str) -> dict | None:
    j = JOBS.get(jid)
    if j:
        return public(j)
    from .db import kv_get
    v, _ = kv_get(f"job:{jid}")
    if v:
        v.pop("_input", None)
    return v


def execute(jid: str, user_id: str) -> dict:
    """Serverless: run a queued job inside this request (the page polls get() meanwhile)."""
    from .db import kv_get
    j = JOBS.get(jid)
    if j is None:
        v, _ = kv_get(f"job:{jid}")
        if not v or v.get("status") != "queued" or not v.get("_input"):
            return v or {"id": jid, "status": "missing"}
        inp = v["_input"]
        j = {k: x for k, x in v.items() if k not in ("_input", "elapsed")}
        j["started_at"] = time.time()
        j["status"] = "running"
        j["_input"] = None
        JOBS[jid] = j
        _run(j, user_id, inp["geometry"], inp["params"])
    elif j.get("status") == "queued":
        inp = j.pop("_input")
        j["status"], j["started_at"] = "running", time.time()
        _run(j, user_id, inp["geometry"], inp["params"])
    return public(j)


def start(project_id: str, user_id: str, geometry: dict, params: dict) -> dict:
    job = {"id": new_id(), "project_id": project_id, "status": "running", "error": None, "hint": None,
           "run_id": None, "started_at": time.time(), "simulated": config.SIMULATE_EE,
           "steps": [{"key": k, "label": l, "status": "pending"} for k, l in STEPS]}
    if config.SERVERLESS:   # no background threads after the response: the page calls /jobs/{id}/execute
        job["status"] = "queued"
        job["_input"] = {"geometry": geometry, "params": params}
        _save(job)
        return public(job) | {"mode": "deferred"}
    with _lock:
        JOBS[job["id"]] = job
    threading.Thread(target=_run, args=(job, user_id, geometry, params), daemon=True).start()
    return public(job)


def public(job: dict) -> dict:
    j = {k: v for k, v in job.items() if k != "_input"}
    j["steps"] = [{k: v for k, v in s.items() if k != "t0"} for s in job["steps"]]
    j["elapsed"] = round(time.time() - job["started_at"], 1)
    return j


def analyse(geometry: dict, params: dict, job: dict | None = None) -> tuple[dict, dict]:
    st = (lambda k, s, **e: _step(job, k, s, **e)) if job else (lambda *a, **k: None)
    t0 = time.time()
    simulate = config.SIMULATE_EE

    st("prepare", "running")
    geometry = geo.validate(geometry)
    ha = geo.area_ha(geometry)
    scale = geo.scale_for(ha)
    if not simulate:
        ee_client.require()
        g = geo.to_ee(geometry)
    st("prepare", "done", detail=f"{ha:,.1f} ha · {scale} m analysis grid")

    st("landcover", "running")
    lcw = params["landcover"]
    lc = (sim.landcover_stats(geometry, lcw["start"], lcw["end"]) if simulate
          else geo.landcover_stats(geometry, lcw["start"], lcw["end"]))
    gr = lc.get("green") or {}
    st("landcover", "done", detail=f"Green {gr.get('area_ha', 0):,.1f} ha ({gr.get('pct', 0)}%) in {gr.get('units', 0)} areas · rest excluded")

    results: dict = {}

    def biomass():
        st("biomass", "running")
        notes = []
        grid = None
        if simulate:
            inside, around, ch = sim.gedi_by_class(geometry, lc), None, sim.canopy(geometry)
        else:
            grp, _ = geo.landcover_image(g, lcw["start"], lcw["end"])
            try:
                inside = geo.gedi_by_class(g, grp, ha)
            except Exception as e:  # noqa: BLE001
                notes.append(f"L4A footprint pass failed ({str(e)[:160]}); using GEDI L4B 1 km grid")
                _log_error("biomass.l4a", e)
                inside = geo.empty_gedi()
            short = [i for i, c in enumerate(lc["classes"])
                     if c["key"] in geo.GREEN and c["area_ha"] > 0 and inside["by_class"][i][3] < geo.MIN_FOOTPRINTS]
            around = None
            if short and ha <= 20_000 and inside["source"] != "none":
                try:
                    around = geo.gedi_by_class(g.buffer(geo.NEIGHBOURHOOD_M), grp, ha * 4)
                except Exception as e:  # noqa: BLE001
                    notes.append(f"Neighbourhood pass skipped ({str(e)[:120]})")
                    _log_error("biomass.around", e)
            still = [i for i in short if not around or around["by_class"][i][3] < geo.MIN_FOOTPRINTS]
            if still:
                try:
                    grid = geo.l4b_by_class(g, grp, ha)
                except Exception as e:  # noqa: BLE001
                    notes.append(f"L4B fallback failed ({str(e)[:120]})")
                    _log_error("biomass.l4b", e)
            if inside["source"] == "none" and not grid:
                raise RuntimeError("; ".join(notes) or "No GEDI biomass could be read for this area")
            try:
                ch = geo.canopy_height(g, grp, scale)
            except Exception:  # noqa: BLE001
                ch = None
        results["gedi"] = (inside, around, grid)
        results["canopy"] = ch
        results["biomass_notes"] = notes
        n = sum(v[3] for v in inside["by_class"].values())
        extra = " · L4B grid used for some classes" if grid else ""
        st("biomass", "done", detail=f"{int(n):,} footprints in {inside.get('months') or 0} months{extra}")

    gmask = None if simulate else geo.green_mask(g)

    def series():
        st("series", "running")
        s = params["series"]
        results["series"] = sim.timeseries(geometry, s["start"], s["end"]) if simulate else geo.timeseries(g, s["start"], s["end"], scale, gmask)
        st("series", "done", detail=f"{results['series']['months']} months · {results['series']['clear_months']} clear")

    def disturbance():
        st("disturbance", "running")
        b, r = params["baseline"], params["recent"]
        results["disturbance"] = sim.disturbance(geometry, ha, b, r) if simulate else geo.disturbance(g, ha, scale, b, r, gmask)
        st("disturbance", "done", detail=results["disturbance"]["title"])

    def change_():
        st("change", "running")
        from . import change as chg
        ev = params.get("event")
        results["change"] = sim.change(geometry, ev) if simulate else chg.run(geometry, ev, tiles=False)
        st("change", "done", detail=results["change"]["headline"])

    def trees_():
        st("trees", "running")
        from . import trees as tr
        try:
            results["trees"] = sim.trees(geometry) if simulate else tr.count(geometry)
        except Exception as e:  # noqa: BLE001
            results["trees"] = {"ok": False, "reason": str(e)[:200]}
            raise
        t = results["trees"]
        st("trees", "done", detail=(f"{t['trees_per_ha']} trees/ha · crown {t.get('mean_crown_diameter_m')} m → stem {t.get('mean_stem_diameter_cm')} cm · {t['agb_chave_mg_ha']} Mg/ha" if t.get("ok") else t.get("reason")))

    def cnn_():
        st("cnn", "running")
        if simulate:
            results["cnn"] = sim.cnn_predict(geometry)
        else:
            from ml import info
            if not info.status()["trained"]:
                results["cnn"] = None
                st("cnn", "done", detail="Not trained yet: bash setup-ml.sh, then bash train-cnn.sh")
                return
            from ml import infer
            results["cnn"] = infer.predict(geometry)
        c = results["cnn"]
        if c:
            c = {k: v for k, v in c.items() if k != "overlays"} | {"overlays": []}   # keep the run record small
            try:
                from ml import info
                stt = sim.cnn_status() if simulate else info.status()
                c["quantization"] = (stt.get("quantization") or {}).get("rows")
                c["test_metrics"] = {k: v for k, v in ((stt.get("metrics") or {}).get("test") or {}).items() if k != "confusion"}
                c["architecture"] = {k: stt["architecture"][k] for k in ("params", "conv_layers")}
            except Exception:  # noqa: BLE001
                pass
            results["cnn"] = c
        st("cnn", "done", detail=f"{c['variant']} · agrees with Dynamic World on {c.get('agreement_dw_pct')}% · AGBD {c.get('agbd_mean')} Mg/ha")

    def soil():
        st("soil", "running")
        results["soil_terrain"] = sim.soil_terrain(geometry) if simulate else geo.soil_terrain(g, scale, gmask)
        st("soil", "done")

    green_units = [{"id": p["id"], "geometry": p["geometry"]} for p in lc.get("patches", []) if p.get("green")]

    def types():
        st("types", "running")
        results["plantation"] = (sim.plantation(geometry, lc) if simulate
                                 else models.plantation(geometry, lcw["start"], lcw["end"], green_units))
        d = results["plantation"].get("dominant")
        st("types", "done", detail=f"Mostly {d['label'].lower()} ({d['pct']}%)" if d else "No green land")

    def model():
        st("model", "running")
        cls_ha = {c["key"]: c["area_ha"] for c in lc["classes"] if c["key"] in geo.GREEN}
        results["ml"] = sim.random_forest(geometry, lc) if simulate else models.random_forest(geometry, lcw, cls_ha)
        m = results["ml"]
        st("model", "done", detail=(f"R² {m['metrics']['r2']} · RMSE {m['metrics']['rmse']} Mg/ha · {m['n_train']} training footprints"
                                    if m.get("ok") else m.get("reason", "skipped")))

    tasks = {"biomass": biomass, "types": types, "model": model, "series": series, "disturbance": disturbance, "change": change_, "trees": trees_, "cnn": cnn_, "soil": soil}
    with ThreadPoolExecutor(max_workers=9, thread_name_prefix="ee-worker") as pool:
        futs = {k: pool.submit(f) for k, f in tasks.items()}
        errors = {}
        for k, f in futs.items():
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                errors[k] = str(e)
                st(k, "error", detail=str(e)[:200])
                _log_error(k, e)
    if "biomass" in errors:
        raise RuntimeError(f"Biomass sampling failed: {errors['biomass']}")

    st("carbon", "running")
    inside, around, grid = results["gedi"]
    c = geo.carbon(lc, inside, around, grid)
    c["notes"] = results.get("biomass_notes") or []
    series_ = results.get("series") or {"rows": [], "months": 0, "clear_months": 0}
    conf = geo.confidence(c, series_, lc)
    soil_ = (results.get("soil_terrain") or {}).get("soil") or {}
    soil_co2e = (soil_.get("ocs_0_30_t_ha") or 0) * ha * geo.CO2_PER_C if soil_.get("ocs_0_30_t_ha") else None
    st("carbon", "done", detail=f"{c['co2e_t']:,.0f} tCO₂e ± {c['rel_ci90_pct']}%")

    out = {
        "simulated": simulate,
        "area_ha": round(ha, 2), "centroid": geo.centroid(geometry), "vertices": geo.n_vertices(geometry),
        "landcover": lc, "carbon": c, "confidence": conf, "green_units": geo.unit_carbon(lc, c), "canopy": results.get("canopy"),
        "series": series_, "disturbance": results.get("disturbance"), "change": results.get("change"), "trees": results.get("trees"), "cnn": results.get("cnn"),
        "soil": soil_, "terrain": (results.get("soil_terrain") or {}).get("terrain"),
        "soil_co2e_0_30_t": round(soil_co2e, 1) if soil_co2e else None,
        "plantation": results.get("plantation"), "ml": results.get("ml"),
        "execution": {"steps": [{k: v for k, v in x.items() if k != "t0"} for x in (job or {}).get("steps", [])],
                      "workers": 6, "engine": "Google Earth Engine (distributed tiles) + 6 local worker threads"},
        "partial_errors": errors,
    }
    prov = geo.provenance(params, scale) | {"seconds": round(time.time() - t0, 1), "simulated": simulate}
    return out, prov


def summary(res: dict) -> dict:
    c, conf, d = res["carbon"], res["confidence"], res.get("disturbance") or {}
    return {"co2e_t": c["co2e_t"], "co2e_ci90_t": c["co2e_ci90_t"], "rel_ci90_pct": c["rel_ci90_pct"],
            "co2e_per_ha": c["co2e_per_ha"], "agbd_mean": c["agbd_mean"], "area_ha": res["area_ha"],
            "confidence": conf["score"], "tier": conf["tier"], "verdict": d.get("verdict"),
            "verdict_title": d.get("title"), "forest_pct": next(x["pct"] for x in res["landcover"]["classes"] if x["key"] == "forest"),
            "green_ha": (res["landcover"].get("green") or {}).get("area_ha"), "green_units": (res["landcover"].get("green") or {}).get("units"),
            "simulated": res.get("simulated", False)}


def _log_error(where: str, e: Exception, job: dict | None = None) -> None:
    """Keep the last failure on disk (outputs/last-run-error.json) so it can be inspected later."""
    try:
        import json
        rec = {"where": where, "error": str(e), "trace": traceback.format_exc()[-4000:], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        if job:
            rec["steps"] = public(job)["steps"]
        (config.OUTPUT_DIR / "last-run-error.json").write_text(json.dumps(rec, indent=2, default=str))
    except Exception:  # noqa: BLE001
        pass


def _run(job: dict, user_id: str, geometry: dict, params: dict):
    try:
        res, prov = analyse(geometry, params, job)
        _step(job, "save", "running")
        with SessionLocal() as db:
            run = Run(project_id=job["project_id"], user_id=user_id, geometry=geometry, params=params,
                      results=res, provenance=prov, seconds=prov["seconds"])
            db.add(run)
            db.flush()
            p = db.get(Project, job["project_id"])
            p.geometry, p.area_ha, p.centroid = geometry, res["area_ha"], res["centroid"]
            p.status, p.latest_run_id, p.summary = "analysed", run.id, summary(res)
            p.settings = (p.settings or {}) | {"params": params}
            p.updated_at = now()
            log(db, user_id, "analysis.completed", p.id, run_id=run.id, co2e_t=res["carbon"]["co2e_t"],
                seconds=prov["seconds"], simulated=res["simulated"])
            db.commit()
            job["run_id"] = run.id
        _step(job, "save", "done")
        job["status"] = "done"
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        for s in job["steps"]:
            if s["status"] == "running":
                s["status"] = "error"
        job["status"], job["error"] = "error", str(e)
        job["hint"] = ee_client.hint(str(e))
        _log_error("run", e, job)
    finally:
        job["finished_at"] = time.time()
        _save(job)
