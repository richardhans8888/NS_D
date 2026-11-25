"""Analyze → Fire carbon and Analyze → Palm trees (see specialty.py for the methods)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import specialty as S
from .auth import current_user
from .db import User

router = APIRouter(prefix="/api/special", tags=["specialty"])


def _win(fn, start: str, end: str):
    try:
        return fn(start, end)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/fire/events")
def fire_events(start: str, end: str, u: User = Depends(current_user)):
    """Fires in Indonesia between two dates (one day or up to a year): where they were, how big, when."""
    return _win(S.fire_events, start, end)


@router.get("/fire/stats")
def fire_stats(start: str, end: str, u: User = Depends(current_user)):
    """For each fire in the window: forest inside it, trees lost (RADD), carbon in the burned forest."""
    return _win(S.fire_stats, start, end)


@router.get("/fire/series")
def fire_series(start: str, end: str, u: User = Depends(current_user)):
    """Hotspots per day (or week) across Indonesia."""
    return _win(S.fire_series, start, end)


@router.get("/fire/layer")
def fire_layer(start: str, end: str, u: User = Depends(current_user)):
    """Map tiles of the hotspots in the window."""
    return _win(S.fire_layer, start, end)


class FireIn(BaseModel):
    id: str = ""
    lon: float
    lat: float
    start: str
    end: str
    place: str = ""
    forest_ha: float | None = None
    size_ha: float | None = None
    geometry: dict | None = None


@router.post("/fire/analyze")
def fire_analyze(f: FireIn, u: User = Depends(current_user)):
    """One fire in depth: burn severity (Sentinel-2 dNBR), tree carbon killed and when it reaches the air, pictures."""
    try:
        return S.fire_analyze(f.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/fire/ml")
def fire_ml(f: FireIn, u: User = Depends(current_user)):
    """Machine-learning burned-area map of one fire (random forest) and the carbon before, burned and lost."""
    try:
        return S.fire_ml(f.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/palm/layers")
def palm_layers(u: User = Depends(current_user)):
    return S.palm_layers()


@router.get("/palm/points")
def palm_points(u: User = Depends(current_user)):
    """A random sample of real palm locations across Indonesia, for the particle field on the map."""
    return S.palm_points()


@router.get("/palm/national")
def palm_national(u: User = Depends(current_user)):
    """Where oil palm grows in Indonesia now, new since 2019, per province."""
    return S.palm_national()


class PalmIn(BaseModel):
    lon: float
    lat: float
    radius_km: float = 10


def _pt(p: PalmIn):
    if not (-90 <= p.lat <= 90 and -180 <= p.lon <= 180):
        raise HTTPException(400, "Point outside the map")


@router.post("/palm/detect")
def palm_detect(p: PalmIn, u: User = Depends(current_user)):
    """Palm trees inside a circle: area now, new since 2019, type."""
    _pt(p)
    return S.palm_detect(p.lon, p.lat, p.radius_km)


@router.post("/palm/signals")
def palm_signals(p: PalmIn, u: User = Depends(current_user)):
    """What the satellites see over the palms vs the other land in the centre of the circle, and the model's confidence."""
    _pt(p)
    return S.palm_signals(p.lon, p.lat, p.radius_km)


@router.post("/palm/analyze")
def palm_analyze(p: PalmIn, u: User = Depends(current_user)):
    """The carbon in the palms inside a circle, the carbon debt of the forest cleared for them, pictures."""
    _pt(p)
    return S.palm_analyze(p.lon, p.lat, p.radius_km)
