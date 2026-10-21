"""Email + password accounts with server-side sessions (HttpOnly cookie)."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import timedelta, timezone

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .db import AuthSession, User, get_db, log, now

COOKIE = "nc_session"
ITER = 390_000
router = APIRouter(prefix="/api/auth", tags=["auth"])


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITER)
    return f"pbkdf2_sha256${ITER}${salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, it, salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(calc.hex(), h)
    except ValueError:
        return False


def _token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _start_session(db: Session, user: User, resp: Response):
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id,
                       expires_at=now() + timedelta(days=config.SESSION_DAYS)))
    db.commit()
    resp.set_cookie(COOKIE, token, max_age=config.SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=config.COOKIE_SECURE)


def public(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "organization": u.organization,
            "role": u.role, "created_at": u.created_at.isoformat(), "avatar_url": u.avatar_url,
            "sign_in": [m for m, on in (("google", bool(u.google_sub)), ("password", bool(u.password_hash))) if on]}


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not signed in")
    s = db.get(AuthSession, _token_hash(token))
    exp = s.expires_at if s else None
    if exp is not None and exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if not s or exp < now():
        raise HTTPException(401, "Session expired")
    u = db.get(User, s.user_id)
    if not u:
        raise HTTPException(401, "Account not found")
    # Hand the database connection back now. Without this, every request kept its connection until it finished,
    # so a few slow Earth Engine requests (live feed, history, detection) used up the whole pool and the app froze.
    db.commit()   # expire_on_commit=False: `u` stays loaded
    return u


class SignUp(BaseModel):
    name: str
    email: str
    password: str
    organization: str = ""


class SignIn(BaseModel):
    email: str
    password: str


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.post("/signup")
def signup(body: SignUp, resp: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not EMAIL.match(email):
        raise HTTPException(422, "Enter a valid email address.")
    if len(body.password) < 8:
        raise HTTPException(422, "Use at least 8 characters for the password.")
    if not body.name.strip():
        raise HTTPException(422, "Enter your name.")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    first = db.scalar(select(User).limit(1)) is None
    u = User(email=email, name=body.name.strip(), organization=body.organization.strip(),
             password_hash=hash_password(body.password), role="admin" if first else "analyst")
    db.add(u)
    db.flush()
    log(db, u.id, "account.created")
    _start_session(db, u, resp)
    return public(u)


@router.post("/login")
def login(body: SignIn, resp: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if u and not u.password_hash and u.google_sub:
        raise HTTPException(401, "This account uses Google sign-in. Click Continue with Google.")
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    log(db, u.id, "account.signed_in")
    _start_session(db, u, resp)
    return public(u)


@router.post("/logout")
def logout(request: Request, resp: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE)
    if token and (s := db.get(AuthSession, _token_hash(token))):
        db.delete(s)
        db.commit()
    resp.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(u: User = Depends(current_user)):
    return public(u)


# ------------------------------------------------------------------ Google sign-in (OpenID Connect)

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
STATE_COOKIE = "nc_oauth_state"


def google_enabled() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET)


def _fail(msg: str) -> RedirectResponse:
    r = RedirectResponse("/login?" + urlencode({"error": msg}), status_code=303)
    r.delete_cookie(STATE_COOKIE)
    return r


def redirect_uri(request: Request | None = None) -> str:
    """The callback address Google must send the user back to.

    GOOGLE_REDIRECT_URI wins when set. Otherwise it is built from the address the browser actually used
    (behind Vercel/Render/Cloud Run the proxy passes it in X-Forwarded-Host/Proto), so every domain of the
    deployment works as long as that exact address is listed in the Google OAuth client.
    """
    if config.GOOGLE_REDIRECT_URI_SET or request is None:
        return config.GOOGLE_REDIRECT_URI
    h = request.headers
    host = (h.get("x-forwarded-host") or h.get("host") or "").split(",")[0].strip()
    if not host:
        return config.GOOGLE_REDIRECT_URI
    proto = (h.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    if not host.startswith(("localhost", "127.0.0.1")):
        proto = "https" if config.COOKIE_SECURE else proto
    return f"{proto}://{host}/api/auth/google/callback"


@router.get("/google/start")
def google_start(request: Request):
    if not google_enabled():
        return _fail("Google sign-in is not set up yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env.")
    state = secrets.token_urlsafe(24)
    q = {"client_id": config.GOOGLE_CLIENT_ID, "redirect_uri": redirect_uri(request),
         "response_type": "code", "scope": "openid email profile", "state": state, "prompt": "select_account"}
    r = RedirectResponse(GOOGLE_AUTH + "?" + urlencode(q), status_code=303)
    r.set_cookie(STATE_COOKIE, state, max_age=600, httponly=True, samesite="lax", secure=config.COOKIE_SECURE)
    return r


def _exchange(code: str, request: Request | None = None) -> dict:
    """Swap the authorization code for tokens and return the verified ID-token claims."""
    import requests
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token
    t = requests.post(GOOGLE_TOKEN, timeout=20, data={
        "code": code, "client_id": config.GOOGLE_CLIENT_ID, "client_secret": config.GOOGLE_CLIENT_SECRET,
        "redirect_uri": redirect_uri(request), "grant_type": "authorization_code"})
    if t.status_code != 200:
        raise ValueError(t.json().get("error_description") or t.text[:200])
    return id_token.verify_oauth2_token(t.json()["id_token"], g_requests.Request(), config.GOOGLE_CLIENT_ID)


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    if error:
        return _fail("Google sign-in was cancelled." if error == "access_denied" else f"Google sign-in failed: {error}")
    if not state or state != request.cookies.get(STATE_COOKIE):
        return _fail("The sign-in link expired. Please try again.")
    try:
        claims = _exchange(code, request)
    except Exception as e:  # noqa: BLE001
        return _fail(f"Could not verify the Google account: {str(e)[:160]}")
    email = (claims.get("email") or "").lower()
    if not email or not claims.get("email_verified"):
        return _fail("Your Google account has no verified email address.")
    domain = email.split("@")[-1]
    if config.GOOGLE_ALLOWED_DOMAINS and domain not in config.GOOGLE_ALLOWED_DOMAINS:
        return _fail(f"Accounts from {domain} are not allowed on this platform.")

    u = db.scalar(select(User).where(User.google_sub == claims["sub"])) or db.scalar(select(User).where(User.email == email))
    if u:
        linked = not u.google_sub
        u.google_sub = claims["sub"]
        u.avatar_url = claims.get("picture") or u.avatar_url
        if not u.name:
            u.name = claims.get("name") or email.split("@")[0]
        log(db, u.id, "account.google_linked" if linked else "account.signed_in", method="google")
    else:
        first = db.scalar(select(User).limit(1)) is None
        u = User(email=email, name=claims.get("name") or email.split("@")[0], organization="",
                 password_hash="", google_sub=claims["sub"], avatar_url=claims.get("picture"),
                 role="admin" if first else "analyst")
        db.add(u)
        db.flush()
        log(db, u.id, "account.created", method="google")
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(STATE_COOKIE)
    _start_session(db, u, resp)
    return resp
