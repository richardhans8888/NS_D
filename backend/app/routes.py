"""Projects, analysis runs, detection, overview and export."""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from . import cache, config, db as dbm, ee_client, geo, jobs, models, sim
from . import cases as C
from .auth import current_user
from .db import Event, Project, Run, User, get_db, log, now

router = APIRouter(prefix="/api", tags=["projects"])
_layers = cache.TTLMemo(ttl_s=3 * 3600)

STANDARDS = [
    {"id": "VM0048", "label": "Verra VM0048 · REDD", "fits": ["Forest", "Peatland"]},
    {"id": "VM0047", "label": "Verra VM0047 · ARR", "fits": ["Agroforestry", "Savanna"]},
    {"id": "VM0033", "label": "Verra VM0033 · Tidal wetland & seagrass", "fits": ["Mangrove"]},
    {"id": "VM0007", "label": "Verra VM0007 · REDD+ framework", "fits": ["Peatland", "Forest"]},
    {"id": "VM0010", "label": "Verra VM0010 · IFM, logged to protected", "fits": []},
    {"id": "GS-AR", "label": "Gold Standard · A/R", "fits": ["Agroforestry"]},
    {"id": "PLANVIVO", "label": "Plan Vivo", "fits": ["Agroforestry", "Mangrove"]},
    {"id": "SRN-PPI", "label": "SRN-PPI · Indonesia national registry", "fits": ["Forest", "Mangrove", "Peatland"]},
]
ECOSYSTEMS = ["Forest", "Mangrove", "Peatland", "Agroforestry", "Savanna", "Urban green"]
CASE_ECOSYSTEM = {"tidal": "Mangrove", "haze": "Peatland", "fire": "Peatland", "drought": "Savanna"}


def _own(db: Session, pid: str, u: User) -> Project:
    p = db.get(Project, pid)
    if not p or p.user_id != u.id:
        raise HTTPException(404, "Project not found")
    return p


def project_dict(p: Project, full: bool = False) -> dict:
    d = {"id": p.id, "name": p.name, "description": p.description, "ecosystem": p.ecosystem,
         "standard": p.standard, "case_id": p.case_id, "area_ha": p.area_ha, "centroid": p.centroid,
         "status": p.status, "summary": p.summary or {}, "latest_run_id": p.latest_run_id,
         "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat(),
         "geometry": p.geometry}
    if full:
        d["settings"] = p.settings or {}
    return d


# ------------------------------------------------------------------ system

@router.get("/system")
def system(request: Request):
    s = ee_client.status() if not config.SIMULATE_EE else {"ok": True, "mode": "simulated", "project": config.EE_PROJECT}
    from .auth import google_enabled, redirect_uri
    return {"earth_engine": s, "database": dbm.describe(), "simulated": config.SIMULATE_EE,
            "google_sign_in": google_enabled(), "google_redirect_uri": redirect_uri(request),
            "version": "0.2.0", "standards": STANDARDS, "ecosystems": ECOSYSTEMS,
            "defaults": geo.default_params()}


@router.get("/overview")
def overview(u: User = Depends(current_user), db: Session = Depends(get_db)):
    ps = db.scalars(select(Project).where(Project.user_id == u.id)).all()
    analysed = [p for p in ps if p.summary]
    runs = db.scalar(select(func.count(Run.id)).where(Run.user_id == u.id)) or 0
    ev = db.scalars(select(Event).where(Event.user_id == u.id).order_by(desc(Event.created_at)).limit(8)).all()
    names = {p.id: p.name for p in ps}
    return {
        "projects": len(ps), "analysed": len(analysed), "runs": runs,
        "area_ha": round(sum(p.area_ha or 0 for p in analysed), 1),
        "co2e_t": round(sum((p.summary or {}).get("co2e_t", 0) for p in analysed), 1),
        "activity": [{"kind": e.kind, "project": names.get(e.project_id), "project_id": e.project_id,
                      "at": e.created_at.isoformat(), "detail": e.detail} for e in ev],
    }


# ------------------------------------------------------------------ projects

class ProjectIn(BaseModel):
    name: str = ""
    description: str = ""
    ecosystem: str = "Forest"
    standard: str = ""
    geometry: dict | None = None
    settings: dict | None = None


@router.get("/projects")
def list_projects(u: User = Depends(current_user), db: Session = Depends(get_db)):
    ps = db.scalars(select(Project).where(Project.user_id == u.id).order_by(desc(Project.updated_at))).all()
    return [project_dict(p) for p in ps]


@router.post("/projects")
def create_project(body: ProjectIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = Project(user_id=u.id, name=body.name.strip() or "Untitled project", description=body.description,
                ecosystem=body.ecosystem, standard=body.standard, settings=body.settings or {})
    if body.geometry:
        _set_geometry(p, body.geometry)
    db.add(p)
    db.flush()
    log(db, u.id, "project.created", p.id, name=p.name)
    db.commit()
    return project_dict(p, True)


def _set_geometry(p: Project, g: dict):
    try:
        g = geo.validate(g)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    p.geometry, p.area_ha, p.centroid = g, round(geo.area_ha(g), 2), geo.centroid(g)


@router.post("/projects/from-case/{case_id}")
def project_from_case(case_id: str, core_km: float = 5, u: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        c = C.get(case_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    w, s, e, n = C.bounds(c, core_km)
    geom = {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}
    params = geo.default_params()
    win = C.windows(c)
    if win.get("before") and win.get("during"):
        params["baseline"] = win["before"] | {"label": "Before event"}
        params["recent"] = win["during"] | {"label": "During event"}
        ev = c.event_date
        if ev:
            params["series"] = {"start": date(ev.year - 1, ev.month, 1).isoformat(),
                                "end": min(ev + timedelta(days=183), date.today()).isoformat(), "label": "Event ±"}
    elif win.get("before") and win.get("after"):
        params["baseline"] = win["before"] | {"label": "2019"}
        params["recent"] = win["after"] | {"label": "2024"}
    eco = "Mangrove" if c.id == "B07" else CASE_ECOSYSTEM.get(c.group, "Forest")
    std = next((s["label"] for s in STANDARDS if eco in s["fits"]), "")
    p = Project(user_id=u.id, name=f"{c.id} · {c.name}", ecosystem=eco, standard=std, case_id=c.id,
                description=f"Stress-test case, type {c.type}: {c.mechanism}. Event {c.event}.",
                settings={"params": params, "case": C.to_dict(c, core_km)})
    _set_geometry(p, geom)
    db.add(p)
    db.flush()
    log(db, u.id, "project.created", p.id, name=p.name, case=c.id)
    db.commit()
    return project_dict(p, True)


@router.get("/projects/{pid}")
def get_project(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    d = project_dict(p, True)
    runs = db.scalars(select(Run).where(Run.project_id == pid).order_by(desc(Run.created_at))).all()
    d["runs"] = [{"id": r.id, "created_at": r.created_at.isoformat(), "seconds": r.seconds,
                  "summary": jobs.summary(r.results)} for r in runs]
    latest = next((r for r in runs if r.id == p.latest_run_id), None)
    d["latest"] = {"id": latest.id, "results": latest.results, "provenance": latest.provenance,
                   "params": latest.params, "created_at": latest.created_at.isoformat()} if latest else None
    return d


@router.patch("/projects/{pid}")
def update_project(pid: str, body: ProjectIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    for k in ("name", "description", "ecosystem", "standard"):
        v = getattr(body, k)
        if v:
            setattr(p, k, v.strip() if isinstance(v, str) else v)
    if body.geometry:
        _set_geometry(p, body.geometry)
    if body.settings is not None:
        p.settings = (p.settings or {}) | body.settings
    p.updated_at = now()
    log(db, u.id, "project.saved", p.id, name=p.name)
    db.commit()
    return project_dict(p, True)


@router.delete("/projects/{pid}")
def delete_project(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    log(db, u.id, "project.deleted", p.id, name=p.name)
    for r in db.scalars(select(Run).where(Run.project_id == pid)).all():
        db.delete(r)
    db.delete(p)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ analysis

class RunIn(BaseModel):
    geometry: dict | None = None
    params: dict | None = None


@router.post("/projects/{pid}/runs")
def start_run(pid: str, body: RunIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    g = body.geometry or p.geometry
    if not g:
        raise HTTPException(422, "Draw, auto-detect or upload a project area first.")
    try:
        g = geo.validate(g)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not config.SIMULATE_EE:
        st = ee_client.init()
        if not st["ok"]:
            raise HTTPException(503, {"error": st["error"], "hint": ee_client.hint(st["error"])})
    params = geo.default_params() | ((p.settings or {}).get("params") or {}) | (body.params or {})
    if (p.settings or {}).get("event"):
        params["event"] = p.settings["event"]      # change detection compares before / after this event
    log(db, u.id, "analysis.started", p.id)
    db.commit()
    return jobs.start(p.id, u.id, g, params)


@router.get("/jobs/{jid}")
def job_status(jid: str, u: User = Depends(current_user)):
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404, "Job not found (the server may have restarted).")
    return j


@router.post("/jobs/{jid}/execute")
def job_execute(jid: str, u: User = Depends(current_user)):
    """Serverless hosting (Vercel): runs a queued analysis inside this request, up to the 5-minute limit."""
    return jobs.execute(jid, u.id)


@router.get("/projects/{pid}/runs/{rid}")
def get_run(pid: str, rid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    _own(db, pid, u)
    r = db.get(Run, rid)
    if not r or r.project_id != pid:
        raise HTTPException(404, "Run not found")
    return {"id": r.id, "results": r.results, "provenance": r.provenance, "params": r.params,
            "geometry": r.geometry, "created_at": r.created_at.isoformat()}


# ------------------------------------------------------------------ digital seal (tamper-evident report fingerprint)

@router.get("/projects/{pid}/seal")
def project_seal(pid: str, request: Request, rid: str | None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    from . import seal
    p = _own(db, pid, u)
    r = db.get(Run, rid or p.latest_run_id or "")
    if not r or r.project_id != pid:
        raise HTTPException(404, "Run not found")
    return seal.issue(r, config.PUBLIC_URL or str(request.base_url))


@router.get("/verify/{rid}/{given}")
def verify_seal(rid: str, given: str, db: Session = Depends(get_db)):
    """Public: anyone holding a report checks that its numbers are exactly those that were issued.
    Nothing about the project is returned unless the fingerprint matches."""
    from . import seal
    r = db.get(Run, rid)
    if not r or not seal.check(r, given):
        return {"ok": False, "status": "unknown" if not r else "mismatch", "given": given[:64]}
    p = db.get(Project, r.project_id)
    res, prov = r.results or {}, r.provenance or {}
    c, g = res.get("carbon") or {}, (res.get("landcover") or {}).get("green") or {}
    land = ((p.settings or {}).get("land") or {}) if p else {}
    place = ", ".join(x for x in (land.get("regency"), land.get("province")) if x)
    h = seal.fingerprint(r)
    return {"ok": True, "status": "authentic", "hash": h, "code": seal.code(h), "algorithm": "SHA-256",
            "issued": r.created_at.isoformat(timespec="seconds"), "project": p.name if p else "", "place": place,
            "standard": p.standard if p else "", "area_ha": res.get("area_ha"), "green_ha": g.get("area_ha"),
            "co2e_t": c.get("co2e_t"), "co2e_ci90_t": c.get("co2e_ci90_t"), "rel_ci90_pct": c.get("rel_ci90_pct"),
            "confidence": (res.get("confidence") or {}).get("score"), "footprints": c.get("footprints_inside"),
            "datasets": len(prov.get("datasets") or []), "code_version": prov.get("code_version"),
            "simulated": bool(res.get("simulated")), "centroid": res.get("centroid"), "geometry": r.geometry}


@router.get("/projects/{pid}/layers")
def project_layers(pid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    if not p.geometry:
        return {"layers": []}
    if config.SIMULATE_EE:
        return {"layers": [], "simulated": True}
    key = (pid, json.dumps(p.geometry, sort_keys=True)[:2000], p.updated_at.isoformat())
    if hit := _layers.get(key):
        return hit
    ee_client.require()
    params = geo.default_params() | ((p.settings or {}).get("params") or {})
    return _layers.put(key, {"layers": geo.layers(p.geometry, params)})


class DetectIn(BaseModel):
    geometry: dict
    start: str | None = None
    end: str | None = None


@router.post("/detect")
def detect(body: DetectIn, u: User = Depends(current_user)):
    try:
        g = geo.validate(body.geometry)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    d = geo.default_params()["landcover"]
    s, e = body.start or d["start"], body.end or d["end"]
    if config.SIMULATE_EE:
        return sim.landcover_stats(g, s, e)
    ee_client.require()
    return geo.landcover_stats(g, s, e)


class ChangeIn(BaseModel):
    geometry: dict
    event: dict | None = None
    before: dict | None = None
    after: dict | None = None


@router.post("/detect/change")
def detect_change(body: ChangeIn, u: User = Depends(current_user)):
    """Before / after comparison: which parts of the area were burned, flooded, lost canopy or are stressed."""
    from . import change
    try:
        g = geo.validate(body.geometry)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if config.SIMULATE_EE:
        return sim.change(g, body.event)
    ee_client.require()
    try:
        return change.run(g, body.event, body.before, body.after)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Change detection failed: {str(ex)[:300]}") from ex


@router.get("/cnn")
def cnn_status(u: User = Depends(current_user)):
    """The convolutional model: architecture, whether it is trained, held-out accuracy and the quantization study."""
    if config.SIMULATE_EE:
        return sim.cnn_status()
    from ml import info
    return info.status()


class CnnIn(BaseModel):
    geometry: dict
    variant: str | None = None


@router.post("/detect/cnn")
def detect_cnn(body: CnnIn, u: User = Depends(current_user)):
    """Run the trained U-Net (land cover + biomass) on the area."""
    try:
        g = geo.validate(body.geometry)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if config.SIMULATE_EE:
        return sim.cnn_predict(g)
    from ml import info
    st = info.status()
    if not st["trained"]:
        raise HTTPException(409, {"error": "The CNN is not trained yet", "hint": st.get("next_step")})
    ee_client.require()
    try:
        from ml import infer
        return infer.predict(g, body.variant)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"CNN failed: {str(ex)[:300]}") from ex


# ------------------------------------------------------------------ carbon flow: how much carbon is released, and where it goes

class FlowIn(BaseModel):
    geometry: dict
    change: dict
    event: dict | None = None
    scenario: dict | None = None


@router.post("/carbonflow")
def carbon_flow(body: FlowIn, u: User = Depends(current_user)):
    """Predict how much of the affected carbon leaves (now, 1, 10, 30 years) and where it travels (hour by hour, year by year)."""
    from . import carbonflow
    try:
        g = geo.validate(body.geometry)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if not any(p.get("affected") for p in body.change.get("patches") or []):
        return {"ok": False, "reason": "No affected land in the change map: nothing burned, cleared, flooded or stressed between the two windows."}
    return carbonflow.predict(g, body.change, body.event, body.scenario)


# ------------------------------------------------------------------ event footprints (where it is, where the carbon goes)

class EventIn(BaseModel):
    id: str
    type: str
    lon: float
    lat: float
    time: str | None = None
    title: str | None = ""
    place: str | None = ""
    magnitude: str | None = None
    severity: int | None = 1
    radius_km: float | None = None
    detail: str | None = ""


@router.post("/footprint")
def event_footprint(body: EventIn, u: User = Depends(current_user)):
    from . import footprint as F
    return F.footprint(body.model_dump())


# ------------------------------------------------------------------ tree allometry (crown -> whole tree)

class TreeIn(BaseModel):
    cd: float
    h: float | None = None
    ftype: str = "mixed"
    d_method: str = "auto"
    dnbr: float = 0.44
    tolerance: int = 3
    aet: float = 1300.0      # wet tropical lowland (constants.DEFAULT_AET_MM)


def _models_json(name: str):
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "ml" / "models" / name
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


@router.get("/allometry")
def allometry_info(u: User = Depends(current_user)):
    from . import allometry as A
    return {**A.reference(), "segmentation_bench": _models_json("segmentation_bench.json"),
            "model_comparison": _models_json("allometry_metrics.json")}


@router.post("/allometry/tree")
def allometry_tree(body: TreeIn, u: User = Depends(current_user)):
    from . import allometry as A
    if not (0.5 <= body.cd <= 60) or (body.h is not None and not (1.3 <= body.h <= 100)):
        raise HTTPException(400, "Crown diameter must be 0.5-60 m and height 1.3-100 m")
    t = A.tree(body.cd, body.h, body.ftype, body.d_method)
    h = t["inputs"]["height_m"]
    return {"tree": t, "uncertainty": A.uncertainty(body.cd, h, body.ftype),
            "fate": {k: A.disaster_fate(t, k, dnbr=body.dnbr, tolerance=body.tolerance, aet_mm=body.aet)
                     for k in ("fire", "windthrow", "ash")}}


@router.get("/projects/{pid}/status")
def project_status(pid: str, refresh: bool = False, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """What is happening in the project area right now: nearby disasters, weather, fire, rain, flood, greenness, forest alerts."""
    from . import status
    p = _own(db, pid, u)
    if not p.geometry:
        raise HTTPException(400, "Draw or upload a project area first.")
    try:
        return status.get(p.geometry, refresh)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Status check failed: {str(ex)[:300]}") from ex


class TypesIn(BaseModel):
    geometry: dict
    units: list[dict] = []
    start: str | None = None
    end: str | None = None


@router.post("/detect/types")
def detect_types(body: TypesIn, u: User = Depends(current_user)):
    """Plantation / vegetation type of the detected green areas (runs after /detect)."""
    try:
        g = geo.validate(body.geometry)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    d = geo.default_params()["landcover"]
    s, e = body.start or d["start"], body.end or d["end"]
    if config.SIMULATE_EE:
        return sim.plantation(g, {"patches": [x | {"green": True} for x in body.units]})
    ee_client.require()
    try:
        return models.plantation(g, s, e, body.units, with_biomass=False)
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Type detection failed: {str(ex)[:300]}") from ex


# ------------------------------------------------------------------ export

@router.get("/projects/{pid}/export")
def export(pid: str, fmt: str = "json", u: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own(db, pid, u)
    r = db.get(Run, p.latest_run_id) if p.latest_run_id else None
    if not r:
        raise HTTPException(404, "Run an analysis first.")
    slug = "".join(ch if ch.isalnum() else "-" for ch in p.name.lower()).strip("-")[:40] or "project"
    res = r.results
    if fmt == "geojson":
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": r.geometry,
             "properties": {"name": p.name, "ecosystem": p.ecosystem, "standard": p.standard} | jobs.summary(res)}]
            + [{"type": "Feature", "geometry": x["geometry"],
                "properties": {"class": x["class"], "area_ha": x["area_ha"]}} for x in res["landcover"].get("patches", [])]}
        body, mime, ext = json.dumps(fc), "application/geo+json", "geojson"
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["section", "key", "value"])
        for k, v in jobs.summary(res).items():
            w.writerow(["summary", k, v])
        for c in res["carbon"]["classes"]:
            for k in ("area_ha", "n", "agbd_mean", "agbd_ci90", "co2e_t", "co2e_ci90_t", "method"):
                w.writerow([f"class:{c['key']}", k, c[k]])
        for row in res["series"]["rows"]:
            for k, v in row.items():
                if k != "month":
                    w.writerow([f"series:{row['month']}", k, v])
        body, mime, ext = buf.getvalue(), "text/csv", "csv"
    else:
        body = json.dumps({"project": project_dict(p), "results": res, "provenance": r.provenance}, indent=2, default=str)
        mime, ext = "application/json", "json"
    log(db, u.id, "project.exported", p.id, format=ext)
    db.commit()
    return Response(body, media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="{slug}-{r.id}.{ext}"'})


@router.get("/stress-cases")
def stress_cases(u: User = Depends(current_user)):
    counts = {r["case"]: r for r in cache.all_of("footprints") if r.get("box_km") == config.BOX_KM_DEFAULT}
    out = []
    for c in C.CASES:
        d = C.to_dict(c)
        d["footprints"] = counts.get(c.id)
        out.append(d)
    return out


# ------------------------------------------------------------------ live disasters

@router.get("/live/history")
def live_history(start: str, end: str, region: str = "indonesia", u: User = Depends(current_user)):
    """Disasters in any window of up to one year (the calendar on the home page)."""
    from . import history
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
        return history.get(region, s, e)
    except ValueError as err:
        raise HTTPException(400, str(err) or "Dates must be YYYY-MM-DD")


@router.get("/live")
def live_feed(region: str = "indonesia", refresh: bool = False, complete: bool = False, u: User = Depends(current_user)):
    """Answers at once with the latest snapshot; "pending": true means a fresh one is being built.
    The page then asks again with complete=1, which waits for it."""
    from . import live
    return live.get(region, refresh, complete)


class EventProjectIn(BaseModel):
    id: str
    type: str
    title: str
    place: str = ""
    lon: float
    lat: float
    time: str
    radius_km: float = 10


@router.post("/projects/from-event")
def project_from_event(ev: EventProjectIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    import math
    r = min(max(ev.radius_km, 2), 30)
    dlat, dlon = r / 110.574, r / (111.320 * math.cos(math.radians(ev.lat)))
    w, s_, e, n = ev.lon - dlon, ev.lat - dlat, ev.lon + dlon, ev.lat + dlat
    geom = {"type": "Polygon", "coordinates": [[[w, s_], [e, s_], [e, n], [w, n], [w, s_]]]}
    params = geo.default_params()
    try:
        t = date.fromisoformat(ev.time[:10])
        start = t - timedelta(days=2)
        params["recent"] = {"start": start.isoformat(), "end": min(t + timedelta(days=30), date.today()).isoformat(), "label": "Since event"}
        params["baseline"] = {"start": (start - timedelta(days=365)).isoformat(),
                              "end": (min(t + timedelta(days=30), date.today()) - timedelta(days=365)).isoformat(), "label": "Same window, year before"}
    except ValueError:
        pass
    eco = "Mangrove" if ev.type == "flood" else "Forest"
    std = next((x["label"] for x in STANDARDS if eco in x["fits"]), "")
    name = f"{ev.title}{' · ' + ev.place if ev.place else ''}"[:120]
    p = Project(user_id=u.id, name=name, ecosystem=eco, standard=std,
                description=f"Opened from the live feed: {ev.type}, {ev.time[:10]}.",
                settings={"params": params, "event": ev.model_dump()})
    _set_geometry(p, geom)
    db.add(p)
    db.flush()
    log(db, u.id, "project.created", p.id, name=p.name, event=ev.id)
    db.commit()
    return project_dict(p, True)


@router.get("/weather")
def weather_grid(region: str = "indonesia", u: User = Depends(current_user)):
    from . import live
    return live.weather(region)
