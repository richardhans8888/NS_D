"""The single research data file and the helpers the fetch scripts share.

Everything (all 12 cases, every dataset) lives in ONE file:  research/nusacarbon_data.sqlite

  every dataset is one table with a case_id column (B01..B12; 'ALL' for national catalogues)
  maps and other nested data (ShakeMap contours, storm track, change summary, coastlines) are GeoJSON/JSON
  rows in the 'documents' table
  'sources'  : one row per (dataset, case): where it came from, when, how many rows, citation
  'ee_log'   : which Earth Engine steps ran per case, and any errors

Open it with pandas (pd.read_sql), DB Browser for SQLite, or the notebook research/nusacarbon_research.ipynb.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

RESEARCH = Path(__file__).resolve().parents[1]
ROOT = RESEARCH.parent
DB = Path(os.getenv("NC_DB") or RESEARCH / "nusacarbon_data.sqlite")   # NC_DB overrides (for a working copy)


def slug(name: str) -> str:
    s = name.lower().replace("—", " ").replace("–", " ")
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:40].rstrip("_")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS documents (case_id TEXT, name TEXT, content TEXT, PRIMARY KEY (case_id, name))")
    con.execute("CREATE TABLE IF NOT EXISTS sources (dataset TEXT, case_id TEXT, rows INTEGER, source TEXT, note TEXT, citation TEXT,"
                " retrieved TEXT, PRIMARY KEY (dataset, case_id))")
    con.execute("CREATE TABLE IF NOT EXISTS ee_log (case_id TEXT, step TEXT, ok INTEGER, rows INTEGER, seconds REAL, error TEXT,"
                " at TEXT, PRIMARY KEY (case_id, step))")
    return con


def _cell(v):
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v)
    return v


def _q(k: str) -> str:
    return '"' + k.replace('"', "") + '"'


def _source(con, dataset, case_id, rows, source, note, citation):
    con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?)", (dataset, case_id, rows, source, note, citation, now()))


def put_rows(table: str, case_id: str, rows: list[dict], source: str = "", note: str = "", citation: str = "") -> int:
    """Replace this case's rows in `table` (the table is created, or widened with new columns, as needed)."""
    keys = ["case_id"] + [k for k in dict.fromkeys(k for r in rows for k in r) if k != "case_id"]
    with connect() as con:
        have = [r[1] for r in con.execute(f"PRAGMA table_info({_q(table)})")]
        if not have:
            con.execute(f"CREATE TABLE {_q(table)} ({', '.join(_q(k) for k in keys)})")
            have = keys
        for k in keys:
            if k not in have:
                con.execute(f"ALTER TABLE {_q(table)} ADD COLUMN {_q(k)}")
        con.execute(f"DELETE FROM {_q(table)} WHERE case_id = ?", (case_id,))
        if rows:
            con.executemany(f"INSERT INTO {_q(table)} ({', '.join(_q(k) for k in keys)}) VALUES ({', '.join('?' * len(keys))})",
                            [[case_id] + [_cell(r.get(k)) for k in keys[1:]] for r in rows])
        _source(con, table, case_id, len(rows), source, note, citation)
    return len(rows)


def get_rows(table: str, case_id: str | None = None) -> list[dict]:
    with connect() as con:
        con.row_factory = sqlite3.Row
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return []
        q, a = (f"SELECT * FROM {_q(table)} WHERE case_id = ?", (case_id,)) if case_id else (f"SELECT * FROM {_q(table)}", ())
        return [dict(r) for r in con.execute(q, a)]


def put_doc(case_id: str, name: str, obj, source: str = "", note: str = "", citation: str = "", rows: int | None = None) -> None:
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO documents VALUES (?,?,?)", (case_id, name, json.dumps(obj, default=str)))
        _source(con, name, case_id, rows, source, note, citation)


def get_doc(case_id: str, name: str):
    with connect() as con:
        r = con.execute("SELECT content FROM documents WHERE case_id = ? AND name = ?", (case_id, name)).fetchone()
    return json.loads(r[0]) if r else None


def has(dataset: str, case_id: str) -> bool:
    with connect() as con:
        r = con.execute("SELECT rows FROM sources WHERE dataset = ? AND case_id = ?", (dataset, case_id)).fetchone()
    return r is not None and (r[0] is None or r[0] > 0)


def log_step(case_id: str, step: str, ok: bool, rows=None, seconds=None, error: str = "") -> None:
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO ee_log VALUES (?,?,?,?,?,?,?)", (case_id, step, int(ok), rows, seconds, error, now()))


def step_done(case_id: str, step: str) -> bool:
    with connect() as con:
        r = con.execute("SELECT ok FROM ee_log WHERE case_id = ? AND step = ?", (case_id, step)).fetchone()
    return bool(r and r[0])


def cases() -> list[dict]:
    return sorted(get_rows("cases"), key=lambda c: c["case_id"])
