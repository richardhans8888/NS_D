"""Digital seal of an analysis run: a SHA-256 fingerprint of everything a report is built from.

The seal covers the project boundary, the analysis windows, every result and the provenance (datasets, code version)
of one run. Anyone holding a printed report can scan its QR code: the public verify page recomputes the fingerprint
from the stored run and says whether the numbers are exactly those that were issued. Nothing is added to the database:
runs are never edited after they are saved, so the fingerprint can always be recomputed.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from . import config

VERSION = 1
SHOW = 32            # hex characters printed and put in the link (128 bits); the full 64 are compared when given


def _iso(t) -> str:
    return t.isoformat(timespec="seconds") if isinstance(t, datetime) else str(t)


def fingerprint(run) -> str:
    body = {"v": VERSION, "run": run.id, "project": run.project_id, "issued": _iso(run.created_at),
            "geometry": run.geometry, "params": run.params, "results": run.results, "provenance": run.provenance}
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def code(h: str) -> str:
    """Human-readable form: NC-1A2B-3C4D-5E6F-7A8B."""
    s = h[:16].upper()
    return "NC-" + "-".join(s[i:i + 4] for i in range(0, 16, 4))


def link(run_id: str, h: str, base: str = "") -> str:
    root = (base or config.PUBLIC_URL or "").rstrip("/")
    return f"{root}/verify/{run_id}/{h[:SHOW]}"


def qr_svg(text: str) -> str | None:
    """QR code as inline SVG (segno, pure Python). None when the package is not installed."""
    try:
        import segno
    except ImportError:
        return None
    import io
    buf = io.BytesIO()
    segno.make(text, error="m", micro=False).save(buf, kind="svg", scale=1, border=0, dark="#0f2a20", light=None,
                                                    xmldecl=False, svgns=True, nl=False)
    return buf.getvalue().decode()


def issue(run, base: str = "") -> dict:
    h = fingerprint(run)
    url = link(run.id, h, base)
    return {"version": VERSION, "algorithm": "SHA-256", "hash": h, "code": code(h), "url": url, "qr_svg": qr_svg(url),
            "issued": _iso(run.created_at), "covers": ["project boundary", "analysis windows", "all results", "datasets and code version"]}


def check(run, given: str) -> bool:
    g = (given or "").lower().strip()
    return len(g) >= 16 and fingerprint(run).startswith(g)
