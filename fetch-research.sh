#!/usr/bin/env bash
# Fetches every dataset for the research (12 real-disaster cases, B01-B12) into ONE file, research/nusacarbon_data.sqlite,
# then re-runs the notebook research/nusacarbon_research.ipynb.
#   bash fetch-research.sh             everything (public data + Earth Engine); resumes where it stopped
#   bash fetch-research.sh B03 B10     only these cases
#   bash fetch-research.sh --force     recompute the Earth Engine steps
# Takes roughly 30-90 minutes the first time (GEDI footprints are the slow part). Safe to stop and re-run.
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || { echo "Run bash setup.sh first."; exit 1; }
PY=.venv/bin/python
$PY -c "import numpy" 2>/dev/null || .venv/bin/pip install --quiet "numpy>=1.26"
echo "== 1/4 Case catalogue (study boxes, time windows, GEDI flags)"
$PY research/scripts/build_cases.py
echo "== 2/4 Public data: ERA5 weather, USGS ShakeMaps, NOAA hazard records, NASA EONET"
$PY research/scripts/fetch_public.py "$@" || echo "   (public step had errors; see above)"
echo "== 3/4 Earth Engine: GEDI footprints + features, change detection, Dynamic World, tree crowns, Hansen, FIRMS, Sentinel-5P"
caffeinate -i $PY -W ignore research/scripts/fetch_ee.py "$@" 2>/dev/null || $PY -W ignore research/scripts/fetch_ee.py "$@"
echo "== 4/4 Notebook (load -> show -> predict where the carbon goes)"
bash research-notebooks.sh || echo "   (notebook step had errors; run bash research-notebooks.sh to see them)"
echo
echo "Done. Everything is in research/nusacarbon_data.sqlite (table 'sources' lists each dataset; table 'ee_log' any Earth Engine errors)"
