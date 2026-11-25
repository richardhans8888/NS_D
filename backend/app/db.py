"""Database: local SQLite by default, Postgres (Supabase, Neon, Cloud SQL) when
DATABASE_URL is set. Same tables, same code."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import JSON, Float, ForeignKey, Index, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from . import config


def normalise_url(url: str) -> str:
    if not url:
        return f"sqlite:///{config.DATA_DIR / 'nusacarbon.db'}"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str):
    url = normalise_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # connect_timeout: fail in 10 s with a clear error instead of hanging when the database is full or unreachable.
    # Supabase transaction pooler (port 6543) shares a few server connections between many clients, but it cannot
    # keep prepared statements, so psycopg must not create them there.
    args = {"connect_timeout": 10}
    if ":6543/" in url:
        args["prepare_threshold"] = None
    if config.SERVERLESS:   # many short-lived instances: keep few connections each
        return create_engine(url, pool_pre_ping=True, pool_size=1, max_overflow=2, pool_recycle=300, connect_args=args)
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=5, pool_timeout=20, pool_recycle=1800,
                         connect_args=args)


engine = make_engine(config.DATABASE_URL)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    organization: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(32), default="analyst")
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    google_sub: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    avatar_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AuthSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    expires_at: Mapped[datetime] = mapped_column()


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text, default="")
    ecosystem: Mapped[str] = mapped_column(String(64), default="Forest")
    standard: Mapped[str] = mapped_column(String(128), default="")
    case_id: Mapped[str | None] = mapped_column(String(8), nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    area_ha: Mapped[float | None] = mapped_column(Float, nullable=True)
    centroid: Mapped[list | None] = mapped_column(JSON, nullable=True)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="draft")   # draft | analysed
    summary: Mapped[dict] = mapped_column(JSON, default=dict)          # KPIs of the latest run
    latest_run_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    geometry: Mapped[dict] = mapped_column(JSON)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    seconds: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)


class MiningDataset(Base):
    """A saved disaster catalogue + its mining results, for research."""
    __tablename__ = "mining_datasets"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    notes: Mapped[str] = mapped_column(Text, default="")
    query: Mapped[dict] = mapped_column(JSON, default=dict)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    events: Mapped[list] = mapped_column(JSON, default=list)
    carbon: Mapped[dict] = mapped_column(JSON, default=dict)
    n_events: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Event(Base):
    """Append-only audit log: who did what to which project, when."""
    __tablename__ = "events"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(16), index=True)
    project_id: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)


Index("ix_projects_user_updated", Project.user_id, Project.updated_at)


class KV(Base):
    """Small shared key-value store: live-map snapshot and analysis progress, so every server instance
    (including short-lived serverless ones) sees the same state."""
    __tablename__ = "kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=now)


def kv_get(key: str) -> tuple[dict | None, float | None]:
    """(value, age in seconds) or (None, None)."""
    try:
        with SessionLocal() as s:
            row = s.get(KV, key)
            if not row:
                return None, None
            t = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
            return row.value, (now() - t).total_seconds()
    except Exception:  # noqa: BLE001
        return None, None


def kv_set(key: str, value: dict) -> None:
    try:
        with SessionLocal() as s:
            row = s.get(KV, key)
            if row:
                row.value, row.updated_at = value, now()
            else:
                s.add(KV(key=key, value=value, updated_at=now()))
            s.commit()
    except Exception:  # noqa: BLE001
        pass


def fall_back_to_local(reason: Exception) -> None:
    """The configured database is unreachable: switch this process to the local SQLite file so the app still
    starts (demo laptop, no internet, paused cloud database). Set DB_STRICT=1 to crash instead."""
    global engine
    host = urlparse(normalise_url(config.DATABASE_URL)).hostname or "?"
    print(f"\n!! Database at {host} is unreachable ({type(reason).__name__}). "
          f"Using the local SQLite file {config.DATA_DIR / 'nusacarbon.db'} instead.\n"
          "!! Accounts and projects saved now stay on this computer. Fix DATABASE_URL in .env and restart to go back.\n",
          flush=True)
    engine = make_engine("")
    SessionLocal.configure(bind=engine)


def create_all(e=None):
    e = e or engine
    Base.metadata.create_all(e)
    migrate(e)
    if "supabase" in str(e.url):   # keep Supabase's public Data API closed on every table, including new ones
        from sqlalchemy import text
        try:
            with e.begin() as c:
                for (t,) in c.execute(text("select tablename from pg_tables where schemaname = 'public' and not rowsecurity")):
                    c.execute(text(f'alter table public."{t}" enable row level security'))
        except Exception:  # noqa: BLE001
            pass


def migrate(e):
    """Add columns introduced after a database was first created."""
    from sqlalchemy import inspect, text
    have = {c["name"] for c in inspect(e).get_columns("users")}
    adds = {"google_sub": "VARCHAR(64)", "avatar_url": "VARCHAR(512)"}
    with e.begin() as c:
        for col, typ in adds.items():
            if col not in have:
                c.execute(text(f"ALTER TABLE users ADD COLUMN {col} {typ}"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def log(db, user_id: str, kind: str, project_id: str | None = None, **detail):
    db.add(Event(user_id=user_id, project_id=project_id, kind=kind, detail=detail))


def describe(url: str | None = None) -> dict:
    u = normalise_url(config.DATABASE_URL if url is None else url)
    if u.startswith("sqlite"):
        return {"kind": "sqlite", "label": "Local database (this computer)", "host": "local file", "cloud": False}
    p = urlparse(u)
    host = p.hostname or ""
    provider = ("Supabase" if "supabase" in host else "Neon" if "neon.tech" in host
                else "Google Cloud SQL" if "cloudsql" in host or host.endswith(".gcp") else "PostgreSQL")
    return {"kind": "postgres", "label": f"{provider} cloud database", "host": host, "cloud": True}
