# NusaCarbon Private Technologies · Digital MRV Platform

A web platform that screens carbon and ecosystem data for any area in Indonesia,
from public satellite data on Google Earth Engine, with an honest uncertainty on
every number and a full audit trail.

Users sign in, see their past research, start a new project (draw, auto-detect,
upload, or one of the 28 stress-test cases), get land / forest / vegetation /
water regions, run the full analysis and export a printable report.

## Run it (Mac Terminal)

```bash
cd ~/Documents/Binus/Semester\ 5/AI
make setup     # once: Python environment + libraries
make login     # once: sign in to Earth Engine in the browser tab that opens
make check     # tests the Earth Engine connection end to end
make run       # opens http://localhost:8000
```

`make` on its own lists every command (app, research, checks, deployment). The first account you
create becomes the admin. Before `make login`, the Cloud project must have the Earth Engine API
enabled and be registered for Earth Engine.

### Run with Docker

Two containers, each on its own port: the API (FastAPI + Earth Engine) on **8081** and the web app (nginx) on **8082**.
The web container forwards `/api` to the API, so you only open the web address.

```bash
cp .env.example .env                       # fill in EE_PROJECT (+ Google sign-in keys if you use them)
cp <your-earth-engine-key>.json secrets/ee-key.json   # secrets/ is ignored by git
make docker                                # = docker compose up -d --build
open http://localhost:8082                 # API alone: http://localhost:8081/docs
```

`docker compose logs -f api` follows the API; `make docker-stop` stops both. `docker-compose.server.yml` adds the settings
for the campus server (tunnel network, TCP DNS, no published ports). The root `Dockerfile` still builds the old
all-in-one image for single-service hosts such as Cloud Run and Render.

GitHub Actions (`.github/workflows/ci.yml`) builds the web app, smoke-tests the API in simulated mode and builds both
images on every push; on `main` it also publishes them to `ghcr.io`. `deploy.yml` rebuilds the containers on the campus
server through a self-hosted runner (started by hand from the Actions tab; see the file for the runner setup).

### Secrets: where they live, and what never leaves this computer

| Secret | Lives in | Never in |
|---|---|---|
| Earth Engine service-account key (`*.json`) | `secrets/ee-key.json` locally; `~/nusacarbon/secrets/` on the server; Secret Manager on Cloud Run | git, Docker images, deploy uploads |
| Google sign-in client ID + secret, database URL | `.env` locally (`.env.example` has the names only); `app.env` on the server | git, Docker images, deploy uploads |
| User accounts, password hashes, sessions | `backend/data/nusacarbon.db` or the cloud Postgres | git, Docker images |

How that is enforced:
- `.gitignore`, `.dockerignore`, `.gcloudignore` and `.vercelignore` all exclude `.env*` (except `.env.example`), `secrets/`,
  every key file pattern (`*ee-key*.json`, `lyrical-respect-*.json`, `*service-account*.json`, `*.pem`, `*.key`, ...),
  `backend/data` and `backend/.cache`. The images only ever receive `backend/`, `frontend/` and `requirements.txt`.
- Secrets reach a running container at start, not at build: `env_file: .env` and the key mounted read-only at
  `/secrets/ee-key.json` (docker-compose.yml). Nothing is baked into an image, so images can be pushed to a registry.
- `make hooks` installs a git pre-commit guard (`scripts/git-hooks/pre-commit`) that refuses a commit containing an
  `.env` file, a key file, a database, or a line that looks like a private key, OAuth secret, API key or a database URL
  with its password.
- CI runs gitleaks over the whole history on every push (`.gitleaks.toml` lists the documented placeholders).
- On a shared server anyone in the `docker` group can read a container's environment with `docker inspect`. For that case
  every secret can be given as a file instead: set `GOOGLE_CLIENT_SECRET_FILE=/run/secrets/google_secret` (likewise
  `GOOGLE_CLIENT_ID_FILE`, `DATABASE_URL_FILE`) and mount the file; the environment then holds only the path.

If a secret was ever exposed, rotate it (new OAuth client secret in Google Cloud Console, a new Earth Engine key, a new
database password) rather than only deleting the copy: the old value stays valid until it is revoked.

## Cloud database

Out of the box, accounts and projects live in `backend/data/nusacarbon.db` on this Mac.
To put them in the cloud:

1. Create a free project at **supabase.com** (region: Southeast Asia / Singapore). Save the database password.
2. In the project, click **Connect** → **Session pooler** and copy the URI.
3. Run, with your password filled in:
   ```bash
   make cloud-db URL="postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
   ```
   It tests the connection, creates the tables, copies every user, project and run, and writes `DATABASE_URL` to `.env`.
4. Restart `make run`. Settings → Database now shows "Supabase cloud database".

Any Postgres works the same way (Neon, Google Cloud SQL).

## What an analysis does

| Step | Data | Output |
|---|---|---|
| Land cover regions | Dynamic World (last 6 months) + ESA WorldCover mangroves + Sentinel-2 NDVI/NDWI | Forest, mangrove, vegetated land, water, land: hectares and outlined patches |
| Biomass | GEDI L4A footprints, quality-filtered | Mean AGB per class with a 90% interval |
| Carbon | AGB × area × 0.47 × 44/12 | tCO₂e per class and total, ± 90% CI (effective n = n/4) |
| Disturbance check | Sentinel-2 raw vs cloud-masked NDVI, Sentinel-1 VH, Hansen loss, FIRMS fire | Verdict: stable / apparent loss (optical only) / possible real loss |
| Time series | Sentinel-2, Sentinel-1, CHIRPS, ERA5-Land | Monthly NDVI, radar, rain, temperature |
| Soil, terrain, structure | SoilGrids 2.0, Copernicus DEM, ETH canopy height | SOC profile, stock 0–30 cm, elevation, slope, canopy height |
| Confidence | Precision, GEDI sampling, clear imagery | Score 0–100 with the breakdown shown |

Every run is stored with its provenance (datasets, windows, constants, code
version) and an append-only audit log. Results are labelled **screening
estimates**: above-ground live biomass only, not verified credits.

## Research

```bash
make data                  # fetch every dataset for the 12 disasters into research/nusacarbon_data.sqlite
make notebooks             # run the 12 disaster notebooks + the all-cases benchmark (about 25 min)
make notebooks-open        # open them in JupyterLab
make gedi-count            # GEDI go/no-go count for the 28 stress-test cases
make web                   # rebuild the web app after editing frontend/src (needs Node.js)
```

See `research/README.md` for the datasets, models and how accuracy is measured.

- `http://localhost:8000/docs` lists every API endpoint.
- `http://localhost:8000/check` is the original Earth Engine data-check map.

## Development mode

`NC_SIMULATE_EE=1 make run` serves generated numbers instead of calling Earth
Engine, for UI work offline. Every screen then shows an amber "Simulated data"
banner. Never demo in this mode.

## Layout

```
AI/
├── Makefile                 every command: make help
├── scripts/                 what the commands run: setup/ app/ research/ tests/
├── .env                     project ID, database URL, settings
├── backend/app/
│   ├── main.py              FastAPI app, serves the web app
│   ├── auth.py              accounts and sessions
│   ├── db.py                tables (SQLite or Postgres)
│   ├── routes.py            projects, runs, detection, export
│   ├── jobs.py              background analysis with step progress
│   ├── geo.py               Earth Engine analysis of any area
│   ├── analysis.py cases.py the 28 stress-test cases and GEDI counts
│   ├── clouddb.py           move to a cloud database
│   └── sim.py               development-only stand-in
├── frontend/
│   ├── src/                 React app (pages, workspace, components)
│   └── dist/                built app, served by the backend
├── research/                the 12-disaster study: notebooks, data file, models
└── reference/               00_count_gedi.js, PROJECT_PLAN.md
```
