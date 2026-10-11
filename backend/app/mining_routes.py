"""HTTP API for disaster data mining. Every endpoint is also usable from scripts and notebooks
(log in once, reuse the session cookie) - see /docs."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from . import mining
from .auth import current_user
from .db import MiningDataset, User, get_db, log

router = APIRouter(prefix="/api/mining", tags=["data mining"])
PRESETS = {
    "indonesia": {"label": "Indonesia", "bbox": [94.0, -11.5, 141.5, 6.5]},
    "sumatra": {"label": "Sumatra", "bbox": [94.5, -6.5, 106.5, 6.0]},
    "java_bali": {"label": "Java · Bali · Nusa Tenggara", "bbox": [105.0, -11.0, 127.0, -5.5]},
    "kalimantan": {"label": "Kalimantan", "bbox": [108.5, -4.5, 119.5, 7.5]},
    "sulawesi_maluku": {"label": "Sulawesi · Maluku", "bbox": [118.5, -7.0, 131.0, 4.5]},
    "papua": {"label": "Papua", "bbox": [130.5, -9.5, 141.5, 0.5]},
}


class FetchIn(BaseModel):
    bbox: list[float] = Field(default_factory=lambda: PRESETS["indonesia"]["bbox"], min_length=4, max_length=4)
    start: str = Field(default_factory=lambda: (date.today() - timedelta(days=365 * 5)).isoformat())
    end: str = Field(default_factory=lambda: date.today().isoformat())
    min_mag: float = 4.5
    types: list[str] = ["earthquake"]
    fire_limit: int = 4000
    eps_km: float = 25
    min_pts: int = 8
    eps_days: float = 0
    refresh: bool = False


def _check(q: FetchIn):
    w, s, e, n = q.bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise HTTPException(422, "bbox must be [west, south, east, north].")
    if date.fromisoformat(q.end) < date.fromisoformat(q.start):
        raise HTTPException(422, "end is before start.")


@router.get("/presets")
def presets(u: User = Depends(current_user)):
    return {"presets": PRESETS, "types": ["earthquake", "fire", "fire_hotspots", "volcano", "flood", "storm", "landslide"]}


@router.post("/fetch")
def fetch(q: FetchIn, u: User = Depends(current_user)):
    """Fetch a catalogue for the area and window, then mine it (clusters, Gutenberg-Richter, distributions)."""
    _check(q)
    d = mining.fetch(q.model_dump())
    evs = [dict(e) for e in d["events"]]
    m = mining.mine(evs, q.eps_km, q.min_pts, q.eps_days)
    return d | {"events": evs, "mining": m}


class MineIn(BaseModel):
    events: list[dict]
    eps_km: float = 25
    min_pts: int = 8
    eps_days: float = 0


@router.post("/mine")
def mine(body: MineIn, u: User = Depends(current_user)):
    """Re-run the mining on a catalogue you already have (e.g. with other clustering parameters)."""
    evs = [dict(e) for e in body.events]
    return {"events": evs, "mining": mining.mine(evs, body.eps_km, body.min_pts, body.eps_days)}


class EnrichIn(BaseModel):
    events: list[dict]


@router.post("/enrich")
def enrich(body: EnrichIn, u: User = Depends(current_user)):
    """Carbon on green land inside each event's impact radius (up to 150 events per call)."""
    if not body.events:
        return {"items": []}
    try:
        return {"items": mining.enrich(body.events)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Carbon enrichment failed: {str(e)[:300]}") from e


def _csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=mining.FEATURE_COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


@router.get("/events")
def events(bbox: str = Query("94,-11.5,141.5,6.5", description="west,south,east,north"),
           start: str = Query((date.today() - timedelta(days=365)).isoformat()), end: str = Query(date.today().isoformat()),
           min_mag: float = 4.5, types: str = "earthquake", eps_km: float = 25, min_pts: int = 8, eps_days: float = 0,
           fmt: str = Query("json", pattern="^(json|csv|geojson)$"), u: User = Depends(current_user)):
    """Research endpoint: the mined catalogue as JSON, CSV (ML-ready features) or GeoJSON.

    Example: /api/mining/events?bbox=94,-11.5,141.5,6.5&start=2018-01-01&end=2026-01-01&min_mag=5&types=earthquake&fmt=csv"""
    q = FetchIn(bbox=[float(x) for x in bbox.split(",")], start=start, end=end, min_mag=min_mag, types=types.split(","),
                eps_km=eps_km, min_pts=min_pts, eps_days=eps_days)
    d = fetch(q, u)
    if fmt == "csv":
        return Response(_csv(d["events"]), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="nusacarbon-events-{start}-{end}.csv"'})
    if fmt == "geojson":
        fc = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [e["lon"], e["lat"]]},
             "properties": {k: v for k, v in e.items() if k not in ("lon", "lat")}} for e in d["events"]]}
        return fc
    return d


class SaveIn(BaseModel):
    name: str
    notes: str = ""
    query: dict = {}
    params: dict = {}
    summary: dict = {}
    events: list[dict]
    carbon: dict = {}


@router.post("/datasets")
def save(body: SaveIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ds = MiningDataset(user_id=u.id, name=body.name.strip() or "Untitled dataset", notes=body.notes, query=body.query,
                       params=body.params, summary=body.summary, events=body.events, carbon=body.carbon, n_events=len(body.events))
    db.add(ds)
    db.flush()
    log(db, u.id, "mining.saved", None, dataset_id=ds.id, n=len(body.events))
    db.commit()
    return {"id": ds.id, "name": ds.name}


@router.get("/datasets")
def list_datasets(u: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(MiningDataset).where(MiningDataset.user_id == u.id).order_by(desc(MiningDataset.created_at))).all()
    return [{"id": r.id, "name": r.name, "notes": r.notes, "query": r.query, "params": r.params, "summary": r.summary,
             "n_events": int(r.n_events), "n_carbon": len(r.carbon or {}), "created_at": r.created_at.isoformat()} for r in rows]


def _own(db, did, u):
    r = db.get(MiningDataset, did)
    if not r or r.user_id != u.id:
        raise HTTPException(404, "Dataset not found")
    return r


@router.get("/datasets/{did}")
def get_dataset(did: str, fmt: str = Query("json", pattern="^(json|csv)$"), u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _own(db, did, u)
    if fmt == "csv":
        rows = [e | ({k: (r.carbon.get(e["id"]) or {}).get(k2) for k, k2 in (("co2e_t", "co2e_t"), ("green_ha", "green_ha"),
                     ("trees_ha", "trees_ha"), ("agbd_mg_ha", "agbd_mg_ha"), ("soc_t_ha", "soc_t_ha"))}) for e in r.events]
        return Response(_csv(rows), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{r.name}.csv"'})
    return {"id": r.id, "name": r.name, "notes": r.notes, "query": r.query, "params": r.params, "summary": r.summary,
            "events": r.events, "carbon": r.carbon, "created_at": r.created_at.isoformat()}


@router.delete("/datasets/{did}")
def delete_dataset(did: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _own(db, did, u)
    db.delete(r)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ area data (research extraction)

class AreaIn(BaseModel):
    bbox: list[float] = Field(min_length=4, max_length=4)
    grid_n: int = 12
    start_year: int = 2001
    end_year: int | None = None


def _area(body: AreaIn) -> dict:
    from . import areadata
    w, s, e, n = body.bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise HTTPException(422, "bbox must be [west, south, east, north].")
    if areadata.area_ha(body.bbox) > 300_000_000:
        raise HTTPException(422, "Selection is too large (over 3,000,000 km²). Draw a smaller box.")
    try:
        return areadata.extract(body.bbox, body.grid_n, (body.start_year, body.end_year or date.today().year - 1))
    except HTTPException:
        raise
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Area extraction failed: {str(ex)[:300]}") from ex


@router.post("/area")
def area(body: AreaIn, u: User = Depends(current_user)):
    """Everything measurable inside a box: summary variables, soil profile, annual series and a grid of cells."""
    return _area(body)


@router.get("/area")
def area_csv(bbox: str = Query(..., description="west,south,east,north"), part: str = Query("summary", pattern="^(summary|profile|series|grid|json)$"),
             grid_n: int = 12, start_year: int = 2001, end_year: int | None = None, u: User = Depends(current_user)):
    """Research endpoint. part=summary|profile|series|grid returns CSV; part=json returns everything.

    Example: /api/mining/area?bbox=101.2,0.2,101.8,0.8&part=grid&grid_n=20"""
    d = _area(AreaIn(bbox=[float(x) for x in bbox.split(",")], grid_n=grid_n, start_year=start_year, end_year=end_year))
    if part == "json":
        return d
    rows = d[part]
    if not rows:
        raise HTTPException(404, f"No {part} data ({d['errors'].get(part, 'empty')})")
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="nusacarbon-area-{part}.csv"'})
