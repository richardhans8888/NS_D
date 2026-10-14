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
