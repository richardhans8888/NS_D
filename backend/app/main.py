"""NusaCarbon MRV platform: API + web app.

    make run  →  http://localhost:8000          the app
                    http://localhost:8000/docs     every API endpoint
                    http://localhost:8000/check    Earth Engine data check (stress-test cases)
"""
from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import ee
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import analysis, auth, cache, config, db, ee_client, mining_routes, routes, special_routes
from . import cases as C

STATIC = Path(__file__).resolve().parents[1] / "static"
WEB = config.ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app):
    try:
        db.create_all()
    except Exception as e:  # noqa: BLE001  cloud database down: fall back to local SQLite unless DB_STRICT=1
        if os.getenv("DB_STRICT") == "1" or not config.DATABASE_URL:
            raise
        db.fall_back_to_local(e)
        db.create_all()
    if not config.SIMULATE_EE:
        threading.Thread(target=ee_client.init, daemon=True).start()
        from . import live
        if config.WARM_LIVE:
            threading.Thread(target=live.warm_forever, daemon=True).start()
            from . import specialty   # Fire carbon / Palm oil pages: the slow Indonesia-wide numbers, once
            threading.Thread(target=specialty.warm, daemon=True).start()
    yield


app = FastAPI(title="NusaCarbon Private Technologies · MRV API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8082", "http://127.0.0.1:8082"],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(routes.router)
app.include_router(mining_routes.router)
app.include_router(special_routes.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(ee_client.EENotReady)
async def _not_ready(_req, exc):
    return JSONResponse(status_code=503, content={"detail": {"error": str(exc), "hint": ee_client.hint(str(exc))}})


@app.exception_handler(ee.EEException)
async def _ee_error(_req, exc):
    return JSONResponse(status_code=502, content={"detail": {"error": str(exc), "hint": ee_client.hint(str(exc))}})


def _case(case_id: str) -> C.Case:
    try:
        return C.get(case_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


# ------------------------------------------------------------------ Earth Engine data check (stage 1)

@app.get("/check")
def check_page():
    return FileResponse(STATIC / "check.html")


@app.get("/api/ping")
def ping():
    """Instant liveness check for the hosting platform (no Earth Engine call)."""
    return {"ok": True}


@app.get("/api/health")
def health(retry: bool = False):
    if config.SIMULATE_EE:
        return {"ok": True, "mode": "simulated", "project": config.EE_PROJECT, "error": None, "hint": None}
    st = ee_client.init(force=True) if retry else ee_client.status()
    out = ee_client.status() | {"ok": st["ok"]}
    if st["ok"]:
        try:
            out["gedi_last_date"] = analysis.gedi_last_date()
        except Exception as e:  # noqa: BLE001
            out["gedi_last_date_error"] = str(e)
    return out


@app.get("/api/cases")
def list_cases(box_km: float = config.BOX_KM_DEFAULT):
    end = analysis.gedi_end_date() if ee_client.status()["ok"] else C.GEDI_END_DEFAULT
    counts = {r["case"]: r for r in cache.all_of("footprints") if r.get("box_km") == box_km}
    out = []
    for c in C.CASES:
        d = C.to_dict(c, box_km, end)
        d["footprints"] = counts.get(c.id)
        out.append(d)
    return {"box_km": box_km, "gedi_end": end.isoformat(), "cases": out}


@app.get("/api/cases/{case_id}")
def case_detail(case_id: str, box_km: float = config.BOX_KM_DEFAULT):
    c = _case(case_id)
    d = C.to_dict(c, box_km)
    d["footprints"] = cache.get("footprints", {"case": c.id, "box_km": box_km})
    return d


@app.get("/api/cases/{case_id}/footprints")
def case_footprints(case_id: str, box_km: float = Query(config.BOX_KM_DEFAULT, ge=5, le=150), refresh: bool = False):
    return analysis.footprint_stats(_case(case_id), box_km, refresh)


@app.get("/api/cases/{case_id}/layers")
def case_layers(case_id: str, box_km: float = Query(config.BOX_KM_DEFAULT, ge=5, le=150)):
    return analysis.layers(_case(case_id), box_km)


@app.get("/api/cases/{case_id}/timeseries")
def case_timeseries(case_id: str, core_km: float = Query(5, ge=1, le=40), refresh: bool = False):
    return analysis.timeseries(_case(case_id), core_km, refresh)


@app.get("/api/counts")
def counts(box_km: float = config.BOX_KM_DEFAULT):
    rows = [r for r in cache.all_of("footprints") if r.get("box_km") == box_km]
    return {"box_km": box_km, "rows": sorted(rows, key=lambda r: (r["type"], -r["footprints"]))}


# ------------------------------------------------------------------ web app (single-page)

if (WEB / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found")
    f = WEB / path
    if path and f.is_file() and f.name != "index.html":
        return FileResponse(f)
    index = WEB / "index.html"
    if index.exists():  # never cache the page shell, so a new build is picked up on the next load
        return FileResponse(index, headers={"Cache-Control": "no-store, max-age=0"})
    return JSONResponse({"error": "Web app not built. Run: make web"}, status_code=500)
