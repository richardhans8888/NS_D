# Grouping study: the data

```
grouping/
  data/                         <- you are here: every dataset of the grouping study
    grouping_data.sqlite        ALL tables in one file (open with pandas, DB Browser for SQLite, or the notebooks)
    01_sites/                   which sites, which carbon group, dates and windows, a coastline for maps
    02_cells/                   one row per 500 m forest cell: before/after satellite measurements + what really happened
    03_timeseries/              forest loss per year, daily weather
    04_hazard_records/          earthquakes, tsunamis, volcanoes, storm track (NOAA, USGS, NASA)
    05_references/             how people measured this before (with links) and what they recorded about our events
    06_previous_results/        scores of the earlier risk models (12 sites)
    build/                      the scripts that made all of the above
  research/                     the 3 notebooks
    01_flow_grouping_and_methods.ipynb   the questions, the flow, the groups, the older methods, the data inventory
    02_data_atlas.ipynb                  every site and every group as maps and charts
    03_detection_ml_and_benchmark.ipynb  16 machine-learning models: detect the loss, name the group, compare with what happened
```

## The 16 sites and their carbon groups (`01_sites/sites.csv`)

| Group | What happens to the trees | Sites |
|---|---|---|
| **Burn** | heat kills trees, part of the wood burns | B01 Semeru pyroclastic flow · B03 peat fire OKI · B04 peat fire C. Kalimantan |
| **Break** | snapped, flattened, buried or washed away | B02 Sunda Strait tsunami · B10 Palu landslides · B11 Cianjur landslides · B12 Cyclone Seroja |
| **Drown & dry** | standing in water for weeks | G15 Sintang flood 2021 · G16 South Kalimantan flood 2021 |
| **Hidden** | ash / haze changes the picture, not the trees | G13 Ruang eruption 2024 · G14 Lewotobi eruption 2024 |
| **Human clearing** | reference, not a disaster | B05, B06 oil palm · B07 mangrove aquaculture · B08 nickel mining · B09 Merauke |

No drought-only site yet: drought is in the group, measured through the weather data (`03_timeseries`).

## The main table: `02_cells/cells_all_sites.parquet` (and one CSV per site)

One row = one 500 m cell with forest, inside the 80 × 80 km box around the event.

| Column(s) | Meaning | Source |
|---|---|---|
| `case_id`, `name`, `carbon_group`, `event` | which site and group | `01_sites` |
| `row`, `col`, `lon`, `lat` | where the cell is (centre) | grid of 500 m (0.0045°) |
| **`lost`** | **1 = the cell lost ≥ 5 % of its forest in the event years (what actually happened)** | Hansen GFC v1.12 |
| `loss_frac`, `lost_ha`, `forest_ha` | share and area of forest lost; forest standing before | Hansen GFC v1.12 |
| `carbon_stock_t`, `carbon_lost_t` | carbon in the cell's trees + roots before; the part lost (t C) | ESA CCI biomass × 0.47 × 1.25 |
| `biomass_mg_ha`, `biomass_sd_mg_ha` | above-ground biomass before and its uncertainty | ESA CCI Biomass v5.01 |
| `tree_cover_2000`, `forest_frac`, `recent_clearing_frac`, `nbr_recent_clearing_frac`, `dist_old_clearing_km` | forest and clearing history | Hansen GFC |
| `elevation_m`, `slope_deg`, `slope_max_deg`, `dist_water_km`, `water_frac`, `dist_event_km`, `dist_epicentre_km` | place | Copernicus DEM, Hansen water mask, event point |
| `ndvi_b`, `ndvi_a`, `d_ndvi` | greenness before, after, change (after − before) | Sentinel-2 L2A |
| `nbr_b`, `nbr_a`, `d_nbr` | burn ratio (dNBR in the fire literature = −`d_nbr`) | Sentinel-2 L2A |
| `ndmi_b`, `ndmi_a`, `d_ndmi` | leaf water | Sentinel-2 L2A |
| `mndwi_b`, `mndwi_a`, `d_mndwi` | open water | Sentinel-2 L2A |
| `bright_b`, `bright_a`, `d_bright` | brightness (rises under ash) | Sentinel-2 L2A |
| `s2_scenes_b/a`, `s2_obs_b/a` | scenes used; clear observations per pixel | Sentinel-2 L2A |
| `vv_b`, `vv_a`, `d_vv`, `vh_b`, `vh_a`, `d_vh` | radar backscatter (dB) before, after, change | Sentinel-1 RTC |
| `water_b`, `water_a`, `d_water` | share of radar pixels that look like water (VV < −18 dB) | Sentinel-1 RTC |
| `s1_obs_b/a` | radar observations per pixel | Sentinel-1 RTC |
| `before_window`, `after_window` | the dates of the two composites | `01_sites` |

Before = about a year before the event; after = the months after it (conversion sites: 2020 vs 2024).
Optical values are cloud-free medians (scene classification mask); radar values are medians, so one storm image does
not decide a cell.

## Other files

| File | What | Source |
|---|---|---|
| `03_timeseries/hansen_loss_by_year.csv` | tree-cover loss per year 2001–2024 in each box | Hansen GFC v1.12 |
| `03_timeseries/weather_nasa_power_daily.csv` | daily rain, temperature, humidity, wind, root-zone soil wetness 2015–2024 at each site | NASA POWER |
| `03_timeseries/weather_era5_daily.csv` | daily ERA5 weather (12 original sites) | ERA5 via Open-Meteo |
| `04_hazard_records/*.csv` | NOAA NCEI earthquakes, tsunamis, volcanoes; USGS event and aftershocks; NASA EONET storm track | NOAA, USGS, NASA |
| `05_references/methods_and_references.csv` | 18 earlier ways of measuring forest damage and carbon (field, visual, satellite), with links | literature search, Oct 2026 |
| `05_references/recorded_benchmarks.csv` | numbers others recorded about our events (landslide counts, deaths, flood duration, carbon), with links | literature search, Oct 2026 |
| `06_previous_results/ml_benchmark_12_sites.csv` | scores of the earlier risk models | research notebooks B01–B12 |

## Rebuild

```
cd research/grouping/data/build
python add_sites.py                    # the 4 new sites + carbon groups
NC_DB=../grouping_data.sqlite python ../../../scripts/fetch_open.py G13 G14 G15 G16   # Hansen / biomass / DEM cells
python fetch_sentinel.py               # Sentinel-2 + Sentinel-1 before / after (about 25 min)
python fetch_weather.py                # NASA POWER
python make_reference_tables.py        # methods and recorded numbers
python make_data_files.py              # the CSV / Parquet files
python make_notebooks.py               # the 3 notebooks
```
