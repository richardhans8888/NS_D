# Research: where does forest carbon go after a disaster?

12 real disasters in Indonesia (B01–B12). Two files hold everything:

| File | What |
|---|---|
| `nusacarbon_research.ipynb` | the notebook: **1** load the datasets → **2** show them (82 matplotlib figures) → **3** predict where the carbon goes |
| `nusacarbon_data.sqlite` | every dataset of every case in one file (tables with a `case_id` column) |

`ncviz.py` is the plotting and prediction code the notebook calls; `scripts/` fetch the data into the data file.

```
bash research-notebooks.sh --open   # from the AI folder: re-run the notebook and open it in JupyterLab
bash fetch-research.sh              # fetch / refresh all data (adds the Earth Engine datasets), then re-run the notebook
```

## The notebook

1. **Load the datasets**: what is in the data file (rows, cases, source), the 12 cases, the first rows of every table, which case has which dataset.
2. **Show the data**: the 12 cases on one map, then per case: key numbers, map, comparison windows, weather against the 1991–2020 normal, monthly rain anomaly, the event hour by hour, the hazard itself (eruption record, tsunami record, ShakeMap and aftershocks, fire weather, cyclone track) and, once fetched, the satellite data (GEDI biomass, satellite features, change detection, land cover, tree crowns, forest loss, fires and gas).
3. **Predict where the carbon goes**: per case,
   - **where the CO₂ drifts**: when trees burn (B01, B03, B04, B05, B06, B09), 48-hour trajectories of the smoke from the hourly ERA5 100 m wind at the event; when the wood rots instead, the month-by-month prevailing drift of the slowly released CO₂;
   - **which pool the carbon is in over 50 years**: burned at once, released by decay, moved into the soil, still dead wood (FORMIND carbon cycle with the site's climate), with the share in the air after 1, 10 and 30 years and its range;
   - once change detection has run, the tonnes of carbon killed and the CO₂ in the air by year 30;
   - then all 12 cases side by side.

## What is in `nusacarbon_data.sqlite`

| Dataset | What | Source | Cases |
|---|---|---|---|
| `cases` | point, 80 km study box, 20 km event core, before / during / after / control windows, GEDI flags | `backend/app/cases.py` | all |
| `weather_daily` | daily rain, max wind, gusts, wind direction, temperature, reference ET | ERA5 via Open-Meteo | all |
| `weather_hourly` | hourly wind 10 m / 100 m, gusts, rain, humidity, soil moisture, event −10…+10 days | ERA5 via Open-Meteo | dated events |
| `climate_normals` | monthly 1991–2020 rain (mean, SD, P10, P90) and temperature | ERA5 via Open-Meteo | all |
| `ncei_tsunamis`, `ncei_volcanoes`, `ncei_earthquakes` | every Indonesian record 2017–2025 | NOAA NCEI | national (`ALL`) |
| `ncei_records` | the NOAA records matching each case | NOAA NCEI | B01, B02, B10, B11 |
| `usgs_aftershocks`, `usgs_event`, `shakemap_mmi`, `shakemap_pga`, `shakemap_info` | earthquake, 30-day aftershocks, ShakeMap contours | USGS ComCat + ShakeMap | B10, B11 |
| `storm_track` | Cyclone Seroja positions with wind in knots | NASA EONET | B12 |
| `coastlines` | Indonesia and neighbours, for maps | Natural Earth 1:10m | `ALL` |
| `gedi_footprints` | GEDI L4A footprints (≤ 60,000 per case): lon, lat, month, biomass, SE, before/after | GEDI L4A v2.1 | after `fetch-research.sh` |
| `gedi_features` | ≤ 6,000 footprints + their year's Sentinel-2, Sentinel-1, terrain, 1 m canopy height, Dynamic World | Earth Engine | after `fetch-research.sh` |
| `change_summary`, `change_polygons` | burned / flooded / canopy loss / stress / recovering area and CO₂e | app change detection | after `fetch-research.sh` |
| `dynamic_world` | land-cover hectares per class, before vs after | Dynamic World V1 | after `fetch-research.sh` |
| `crowns`, `crown_plots` | every segmented crown: height, crown Ø → stem Ø, crown length, clear stem, biomass (3 methods), roots, carbon | 1 m canopy height + app allometry | after `fetch-research.sh` |
| `hansen_loss` | tree-cover loss per year 2001–2024 | Hansen GFC | after `fetch-research.sh` |
| `firms_daily`, `s5p_daily` | active-fire pixels and Sentinel-5P CO / SO₂ per day | NASA FIRMS, Sentinel-5P | fire / volcano cases, after `fetch-research.sh` |
| `sources` | every dataset × case: source, note, citation, rows, retrieval time | | |
| `ee_log` | which Earth Engine steps ran, and any errors | | |

Read it in Python with `ncviz.load()` or `pd.read_sql("SELECT * FROM weather_daily", sqlite3.connect("research/nusacarbon_data.sqlite"))`; tables also open in DB Browser for SQLite. Maps and nested records are GeoJSON / JSON in the `documents` table.

## The cases

| ID | Case | Event | What happens to the trees |
|---|---|---|---|
| B01 | Semeru pyroclastic flow | 2021-12-04 | burned and buried |
| B02 | Sunda Strait tsunami (Anak Krakatau) | 2018-12-22 | uprooted, left to rot |
| B03 | Peat fire, OKI, South Sumatra | 2019-09-20 | burned |
| B04 | Peat fire, Central Kalimantan | 2023-10-05 | burned |
| B05 | Oil palm conversion, Riau | ongoing | cleared, slash burned |
| B06 | Oil palm conversion, Central Kalimantan | ongoing | cleared, slash burned |
| B07 | Mangrove to aquaculture, Demak | ongoing | cut, left to rot |
| B08 | Nickel mining, Morowali | ongoing | stripped and buried |
| B09 | Forest conversion, Merauke | ongoing | cleared, slash burned |
| B10 | Palu earthquake landslides | 2018-09-28 | stripped and buried |
| B11 | Cianjur earthquake landslides | 2022-11-21 | stripped and buried |
| B12 | Cyclone Seroja windthrow, Lembata | 2021-04-04 | snapped and uprooted, left to rot |

## How the prediction works

- **Burned at once**: 0.32 of above-ground biomass where the trees burn (IPCC 2006 Vol. 4 Table 2.6, primary tropical forest); above-ground = 80 % of tree carbon (roots 0.25 × AGB, Huang et al. 2021). Pyroclastic flows and clearing fires are *assumed* to burn like a forest fire. Range shown: 0.20–0.45.
- **Decay**: dead wood decays at k = min(1, 10^(−1.4553 + 0.0014175·AET) / 12) per year (FORMIND, after Sato et al. 2007); 70 % of decayed carbon goes to the air, 30 % to the soil; soil pools release at 0.1 and 0.001 per year (assumed). AET ≈ yearly min(ERA5 reference ET, rain), range ±20 %.
- **Drift**: a trajectory moved hour by hour by the ERA5 100 m wind at the site, assuming the same wind everywhere along the path (a first approximation; HYSPLIT would use the full wind field).

## Known limits

- **Not modelled**: peat carbon in B03/B04 (often larger than the trees), mangrove soil carbon dug up in B07, timber taken off site, slower decay of buried wood (B01, B08, B10, B11).
- **ERA5 smooths cyclones**: use the storm track for Seroja's intensity, ERA5 for rain and background wind. The EONET track starts when the storm was named, after it passed Lembata.
- **The 1 m canopy height map is from 2017–2020 imagery**: crowns describe the pre-event canopy for most cases.
- **GEDI gaps**: no footprints before April 2019 (B02, B10 need ESA CCI Biomass before the event) or March 2023 – April 2024 (B04's fire falls inside).
- **Event dates are approximate** for the ongoing conversion cases; Hansen loss year gives the clearing year per pixel.

## Data you add by hand

| What | Why | Where |
|---|---|---|
| `Tallo.csv` | 498,838 measured trees: trains the crown → stem models (RQ2) | [Zenodo 6637599](https://zenodo.org/records/6637599) → `backend/ml/data/` or `~/Downloads`, then `bash train-allometry.sh` |
| ESA CCI Biomass (2017, 2018) | biomass before B02 and B10 | [CEDA archive](https://catalogue.ceda.ac.uk/), ESA Biomass CCI v5 |
| NusaCarbon field plots, drone lidar crowns | validation of RQ2 and of the crown segmentation | NusaCarbon field team |

## Citations

ERA5: Hersbach et al. 2020 · USGS ComCat and ShakeMap (Worden et al. 2020) · NOAA NCEI hazards (doi:10.7289/V5TD9V7K, 10.7289/V5PN93H7, 10.7289/V5JW8BSH) · NASA EONET v3 · GEDI L4A: Dubayah et al. 2022 · Sentinel-1/2/5P (Copernicus) · Cloud Score+: Pasquarella et al. 2023 · Dynamic World: Brown et al. 2022 · Meta/WRI canopy height: Tolan et al. 2024 · Hansen et al. 2013 · RADD: Reiche et al. 2021 · NASA FIRMS (Giglio et al. 2016) · Dalponte & Coomes 2016 · Jucker et al. 2017, 2022 · FORMIND (Fischer et al. 2016; Sato et al. 2007) · Chave et al. 2014 · Huang et al. 2021 · IPCC 2006 Guidelines Vol. 4 · Utsu 1961 · Aki 1965.
