#!/usr/bin/env bash
# Fetch every research dataset for the 12 disasters (B01-B12) into research/nusacarbon_data.sqlite, then rebuild
# the notebooks. 30-90 minutes the first time (GEDI is the slow part); safe to stop and re-run, it resumes.
#   fetch-data.sh              everything
#   fetch-data.sh B03 B10      only these disasters
#   fetch-data.sh --force      fetch again what is already there
. "$(dirname "$0")/../lib.sh"
need_venv
cd "$ROOT"
need_pkg numpy "numpy>=1.26"
step "1/5 Case catalogue (study boxes, time windows, GEDI flags)"
"$PY" research/scripts/build_cases.py
step "2/5 Public data: ERA5 weather, USGS ShakeMaps, NOAA hazard records, NASA EONET"
"$PY" research/scripts/fetch_public.py "$@" || echo "   (public step had errors; see above)"
step "3/5 Open forest data: Hansen forest change, ESA CCI biomass, Copernicus DEM (500 m cells)"
need_pkg rasterio rasterio scipy
"$PY" -W ignore research/scripts/fetch_open.py "$@" || echo "   (open-data step had errors; see above)"
step "4/5 Earth Engine: GEDI, change detection, Dynamic World, tree crowns, Hansen, FIRMS, Sentinel-5P"
caffeinate -i "$PY" -W ignore research/scripts/fetch_ee.py "$@" 2>/dev/null || "$PY" -W ignore research/scripts/fetch_ee.py "$@"
step "5/5 Notebooks (one per disaster + all-cases benchmark)"
bash "$ROOT/scripts/research/notebooks.sh" || echo "   (notebook step had errors; run make notebooks to see them)"
done_msg "Done. Everything is in research/nusacarbon_data.sqlite ('sources' lists each dataset, 'ee_log' any Earth Engine errors)."
