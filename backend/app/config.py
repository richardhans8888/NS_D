import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]          # the AI/ folder
load_dotenv(ROOT / ".env")


def secret(name: str, default: str = "") -> str:
    """A secret from the environment, or from the file named in <NAME>_FILE.
    The file form is for Docker secrets on a shared server: a value given as a file never shows up in
    `docker inspect` or `docker exec ... env`, which any user in the docker group can run."""
    path = os.getenv(name + "_FILE", "").strip()
    if path and Path(path).is_file():
        return Path(path).read_text().strip()
    return os.getenv(name, default).strip()


EE_PROJECT = os.getenv("EE_PROJECT", "lyrical-respect-510101-d5")
# Optional: path to a service-account JSON key. Empty = use your own login
# (the one `make login` saves to ~/.config/earthengine/credentials).
EE_SERVICE_ACCOUNT_KEY = os.getenv("EE_SERVICE_ACCOUNT_KEY", "").strip()

BOX_KM_DEFAULT = float(os.getenv("BOX_KM", "40"))
CS_PLUS_THRESHOLD = float(os.getenv("CS_PLUS_THRESHOLD", "0.6"))   # Cloud Score+ clear threshold

# Database. Empty = local SQLite file. For the cloud, a Postgres URL
# (Supabase / Neon / Cloud SQL), e.g. postgresql://user:pass@host:5432/postgres
DATABASE_URL = secret("DATABASE_URL")
ON_CLOUD_RUN = bool(os.getenv("K_SERVICE"))          # set by Google Cloud Run
ON_RENDER = bool(os.getenv("RENDER"))                # set by Render
SERVERLESS = bool(os.getenv("VERCEL"))               # Vercel: no always-on process, read-only disk except /tmp
PUBLIC_URL = (os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL")
              or (f"https://{os.getenv('VERCEL_PROJECT_PRODUCTION_URL')}" if os.getenv("VERCEL_PROJECT_PRODUCTION_URL") else "")).rstrip("/")
COOKIE_SECURE = os.getenv("NC_COOKIE_SECURE", "1" if (ON_CLOUD_RUN or ON_RENDER or SERVERLESS) else "") == "1"   # HTTPS-only session cookie
WARM_LIVE = os.getenv("NC_WARM", "0" if SERVERLESS else "1") == "1"         # background refresh of the live feed
DATA_DIR = ROOT / "backend" / "data"

# Development only: serve generated sample results instead of calling Earth
# Engine, so the UI can be built and tested offline. The UI shows a
# "Simulated data" banner whenever this is on. Never enable for a demo.
SIMULATE_EE = os.getenv("NC_SIMULATE_EE", "") == "1"

SESSION_DAYS = 30

# Google sign-in (OAuth 2.0 / OpenID Connect). Empty = button hidden.
GOOGLE_CLIENT_ID = secret("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = secret("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI_SET = bool(os.getenv("GOOGLE_REDIRECT_URI", "").strip())   # explicit value wins; otherwise built from the request host
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", (PUBLIC_URL or "http://localhost:8000") + "/api/auth/google/callback").strip()
# Optional: only these email domains may sign in with Google, e.g. "nusacarbon.id,binus.ac.id"
GOOGLE_ALLOWED_DOMAINS = [d.strip().lower() for d in os.getenv("GOOGLE_ALLOWED_DOMAINS", "").split(",") if d.strip()]
MAX_AREA_HA = float(os.getenv("MAX_AREA_HA", "300000"))

CACHE_DIR = Path("/tmp/nusacarbon/cache") if SERVERLESS else ROOT / "backend" / ".cache"
OUTPUT_DIR = Path("/tmp/nusacarbon/outputs") if SERVERLESS else ROOT / "outputs"
for _d in (CACHE_DIR, DATA_DIR, OUTPUT_DIR):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:      # read-only filesystem (serverless): only /tmp is writable
        pass
