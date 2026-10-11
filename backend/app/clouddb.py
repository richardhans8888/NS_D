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


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    url = sys.argv[1].strip()
    info = db.describe(url)
    print(f"Connecting to {info['label']} at {info['host']} …")
    try:
        cloud = db.make_engine(url)
        with cloud.connect() as c:
            v = c.execute(text("select version()")).scalar()
        print(" ✓ connected:", (v or "")[:60])
    except Exception as e:  # noqa: BLE001
        print(" ✗ could not connect:", str(e)[:300])
        print("   Check the password, and use the 'Session pooler' connection string from Supabase.")
        return 1

    db.create_all(cloud)
    print(" ✓ tables ready")

    local = db.make_engine("")
    db.create_all(local)
    copied = {}
    with Session(local) as src, Session(cloud) as dst:
        for model in (db.User, db.Project, db.Run, db.Event):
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
