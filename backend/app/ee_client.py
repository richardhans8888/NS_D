"""One place that owns the Earth Engine connection."""
from __future__ import annotations

import json
import os
import threading

import ee

from . import config

_lock = threading.Lock()
_state: dict = {"ok": False, "error": None, "mode": None, "project": config.EE_PROJECT}


class EENotReady(RuntimeError):
    pass


def init(force: bool = False) -> dict:
    with _lock:
        if _state["ok"] and not force:
            return dict(_state)
        try:
            key = config.EE_SERVICE_ACCOUNT_KEY
            key_json = os.getenv("EE_SERVICE_ACCOUNT_JSON", "").strip()   # the key's contents (Vercel setting)
            if key_json:
                email = json.loads(key_json)["client_email"]
                creds = ee.ServiceAccountCredentials(email, key_data=key_json)
                ee.Initialize(creds, project=config.EE_PROJECT)
                mode = f"service account ({email})"
            elif key:
                with open(key) as f:
                    email = json.load(f)["client_email"]
                creds = ee.ServiceAccountCredentials(email, key)
                ee.Initialize(creds, project=config.EE_PROJECT)
                mode = f"service account ({email})"
            elif config.ON_CLOUD_RUN or os.getenv("EE_USE_ADC") == "1":
                import google.auth
                creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/earthengine",
                                                       "https://www.googleapis.com/auth/cloud-platform"])
                ee.Initialize(creds, project=config.EE_PROJECT)
                mode = "Cloud Run service account (application default credentials)"
            else:
                ee.Initialize(project=config.EE_PROJECT)
                mode = "your Google login (earthengine authenticate)"
            ee.Number(1).getInfo()  # prove a real round-trip, not just local setup
            _state.update(ok=True, error=None, mode=mode)
        except Exception as e:  # noqa: BLE001
            _state.update(ok=False, error=str(e), mode=None)
        return dict(_state)


def require() -> None:
    s = init()
    if not s["ok"]:
        raise EENotReady(s["error"])


def status() -> dict:
    if config.SERVERLESS and not _state.get("ok") and not _state.get("error"):
        init()   # serverless: the start-up thread may never have run, so connect on first use
    s = dict(_state)
    s["hint"] = hint(s["error"]) if s["error"] else None
    return s


def hint(err: str | None) -> str | None:
    """Turn Earth Engine's error text into the one thing to do next."""
    if not err:
        return None
    e = err.lower()
    p = config.EE_PROJECT
    if any(s in e for s in ("authorize access", "credentials", "authenticate", "refresh token", "invalid_grant")):
        return "Not signed in. Run make login in Terminal, then click Retry (or re-run the command)."
    if "has not been used in project" in e or "service_disabled" in e or "api has not been" in e or "is disabled" in e:
        return f"Earth Engine API is off. Enable it: https://console.cloud.google.com/apis/library/earthengine.googleapis.com?project={p}"
    if "not registered" in e or "not signed up" in e or "register" in e:
        return "Project not registered for Earth Engine. Register it (Unpaid usage → Academia & Research): https://code.earthengine.google.com/register"
    if "permission" in e or "403" in e:
        return f"Your account lacks permission on project {p}. Check you are signed in with the account that owns it, or set EE_PROJECT in .env."
    if "no project found" in e or "project" in e and "not found" in e:
        return "Set EE_PROJECT in .env to your Cloud project ID."
    if any(s in e for s in ("connection", "timed out", "name resolution", "max retries")):
        return "Network problem reaching earthengine.googleapis.com. Check your internet / VPN."
    return None
