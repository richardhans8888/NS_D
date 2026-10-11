"""Move the app onto a cloud Postgres database.

    bash cloud-db.sh "postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"

1. tests the connection
2. creates the tables
3. copies every user, project, run and audit event from the local SQLite file
4. writes DATABASE_URL into .env so the app uses the cloud from the next start
"""
from __future__ import annotations

import re
import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import config, db


POOLER_REGIONS = ["ap-southeast-1", "ap-southeast-2", "ap-northeast-1", "ap-northeast-2", "ap-south-1", "us-east-1",
                  "us-east-2", "us-west-1", "us-west-2", "eu-central-1", "eu-west-1", "eu-west-2", "eu-west-3",
                  "eu-north-1", "ca-central-1", "sa-east-1", "eu-central-2"]


def pooler_candidates(url: str) -> list[str]:
    """For a Supabase direct URL (db.<ref>.supabase.co, IPv6-only on the free plan), the Session pooler URLs to try."""
    m = re.match(r"^(postgres(?:ql)?(?:\+\w+)?://)([^:@/]+):(.*)@db\.([a-z0-9]+)\.supabase\.co:\d+/(\w+)", url)
    if not m:
        return []
    scheme, user, pw, ref, dbname = m.groups()
    user = user if "." in user else f"{user}.{ref}"
    return [f"{scheme}{user}:{pw}@aws-{n}-{r}.pooler.supabase.com:5432/{dbname}" for r in POOLER_REGIONS for n in (0, 1)]


def try_connect(url: str):
    eng = db.make_engine(url)
    with eng.connect() as c:
        v = c.execute(text("select version()")).scalar()
    return eng, v


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    url = sys.argv[1].strip()
    info = db.describe(url)
    print(f"Connecting to {info['label']} at {info['host']} …")
    try:
        cloud, v = try_connect(url)
        print(" ✓ connected:", (v or "")[:60])
    except Exception as e:  # noqa: BLE001
        cloud, first_err = None, str(e)
        cands = pooler_candidates(url)
        if cands:
            print(" … direct address unreachable (it is IPv6-only); looking for your project's Session pooler …")
            for cand in cands:
                host = cand.split("@")[-1].split(":")[0]
                try:
                    cloud, v = try_connect(cand)
                except Exception as e2:  # noqa: BLE001
                    msg = str(e2).lower()
                    if "password authentication failed" in msg:
                        print(f" ✗ found the project at {host}, but the password was rejected.")
                        return 1
                    continue
                url = cand
                print(f" ✓ connected through {host}:", (v or "")[:50])
                break
    if cloud is None:
        print(" ✗ could not connect:", first_err[:300])
        print("   Check the password, and use the 'Session pooler' connection string from Supabase (Connect button).")
        print("   If the password has symbols like @ : / # ?, reset it to letters and numbers only, or URL-encode them.")
        return 1

    db.create_all(cloud)
    print(" ✓ tables ready")
    # Supabase also serves every table in the public schema through its web Data API. Turning on Row Level
    # Security with no policies closes that door; the app connects as the table owner, which RLS does not limit.
    if "supabase" in url:
        with cloud.begin() as c:
            names = [r[0] for r in c.execute(text("select tablename from pg_tables where schemaname = 'public'"))]
            for t in names:
                c.execute(text(f'alter table public."{t}" enable row level security'))
        print(f" ✓ Data API locked: row level security on {len(names)} tables")

    local = db.make_engine("")
    db.create_all(local)
    copied = {}
    with Session(local) as src, Session(cloud) as dst:
        models = [db.User, db.Project, db.Run, db.Event] + ([db.MiningDataset] if hasattr(db, "MiningDataset") else [])
        for model in models:
            n = 0
            for row in src.scalars(select(model)).all():
                data = {c.name: getattr(row, c.name) for c in model.__table__.columns}
                dst.merge(model(**data))
                n += 1
            copied[model.__tablename__] = n
        dst.commit()
    print(" ✓ copied from local database:", ", ".join(f"{v} {k}" for k, v in copied.items()))

    env = config.ROOT / ".env"
    body = env.read_text() if env.exists() else ""
    line = f"DATABASE_URL={url}"
    body = re.sub(r"^DATABASE_URL=.*$", line, body, flags=re.M) if re.search(r"^DATABASE_URL=", body, re.M) else body.rstrip() + "\n" + line + "\n"
    env.write_text(body)
    print(" ✓ .env updated. Restart the app (bash run.sh) and it will use the cloud database.")
    print("   Sign in again: sessions are not copied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
