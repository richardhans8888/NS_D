"""Content-addressed JSON cache on disk.

Each result is stored under a hash of (what was computed, with which inputs,
by which code version). Re-running costs nothing; changing an input or bumping
VERSION makes a new entry instead of silently reusing a stale one.
"""
from __future__ import annotations

import hashlib
import json
import time

from . import config

VERSION = "1"


def _path(kind: str, params: dict):
    blob = json.dumps({"kind": kind, "params": params, "v": VERSION}, sort_keys=True)
    h = hashlib.sha256(blob.encode()).hexdigest()[:16]
    return config.CACHE_DIR / f"{kind}-{h}.json"


def get(kind: str, params: dict) -> dict | None:
    p = _path(kind, params)
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return None
    return None


def put(kind: str, params: dict, value: dict) -> dict:
    p = _path(kind, params)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(p)  # atomic: a crash never leaves a half-written entry
    return value


def all_of(kind: str) -> list[dict]:
    out = []
    for p in sorted(config.CACHE_DIR.glob(f"{kind}-*.json")):
        try:
            out.append(json.loads(p.read_text()))
        except json.JSONDecodeError:
            pass
    return out


class TTLMemo:
    """Small in-memory cache for things that expire (map tile URLs)."""

    def __init__(self, ttl_s: float):
        self.ttl, self.d = ttl_s, {}

    def get(self, k):
        v = self.d.get(k)
        if v and time.time() - v[0] < self.ttl:
            return v[1]
        return None

    def put(self, k, val):
        self.d[k] = (time.time(), val)
        return val
