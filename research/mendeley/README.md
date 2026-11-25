# Bitemporal Sentinel-1/2, forest-loss and forest-carbon cells for 16 disaster and clearing sites in Indonesia

Version 1.0 · October 2026 · Licence CC BY 4.0 (see `LICENSE.txt`)

Repository: Mendeley Data (open access). DOI: https://doi.org/10.17632/yvdj48v58j.1 Data article: Data in Brief, in preparation.

Authors: Richard Hans, Evelyn Jane Sutjiadi, Riki Awal Syahputra, Kenny Tang, Yenny Chen, Jude Joseph Lamug Martinez
Computer Science Department, Bina Nusantara University, Jakarta, Indonesia

Related research article: R. Hans et al., "Mechanism-Stratified Detection and Quantification of Disaster-Induced Forest
Carbon Loss in Indonesia Using Bitemporal Sentinel-1 SAR and Sentinel-2 Multispectral Observations" (manuscript, 2026).

## How to cite

Hans, R., Sutjiadi, E. J., Syahputra, R. A., Tang, K., Chen, Y., & Lamug Martinez, J. J. (2026). *Bitemporal Sentinel-1/2,
forest-loss and forest-carbon cells for 16 disaster and clearing sites in Indonesia* (Version 1) [Data set]. Mendeley Data.
https://doi.org/10.17632/yvdj48v58j.1

## What is in it

One row per 500 m forest cell (0.0045°, at least 5% standing forest) inside an 80 × 80 km box around each of 16 Indonesian
sites: 11 natural disasters in four carbon groups and five human-clearing reference sites. Each cell has Sentinel-2
optical indices and Sentinel-1 radar backscatter before and after the event, the Hansen forest-loss label of the event
years, terrain, ESA CCI above-ground biomass and the carbon stock and carbon lost. Independent event footprints, the
out-of-fold model predictions, the attribution results and the code that reproduces every number of the related article
are included.

| Group | Sites |
|---|---|
| Burn | B01 Semeru pyroclastic flow 2021 · B03 peat fire OKI 2019 · B04 peat fire Central Kalimantan 2023 · (G13 Ruang eruption 2024, see note) |
| Break | B02 Sunda Strait tsunami 2018 · B10 Palu landslides 2018 · B11 Cianjur landslides 2022 · B12 Cyclone Seroja 2021 |
| Drown & dry | G15 Sintang flood 2021 · G16 South Kalimantan flood 2021 |
| Hidden | G13 Ruang eruption 2024 · G14 Lewotobi eruption 2024 |
| Human clearing (reference) | B05, B06 oil palm · B07 mangrove to aquaculture · B08 nickel mining · B09 Merauke |

Note: G13 is stored as Hidden in the cell files; the related article reassigns it to Burn because real loss was found there.

## Folders

```
01_sites/              sites.csv (dates, windows, boxes, footprint rule, cell counts), carbon_groups.csv
02_cells/              one CSV per site, 268,217 cells in total, 60 columns
03_event_footprints/   cell_footprints.csv: MODIS burned flag, Sentinel-1 flood signal, in_footprint, row order of the article run
04_model_outputs/      cell_predictions.csv.gz: out-of-fold and leave-one-site-out XGBoost probabilities, thresholds, carbon estimates
05_results/            attribution test, 12-classifier benchmark, leave-one-site-out, sensitivity runs, mechanism classifier, transport scenario
06_timeseries/         Hansen loss per year 2001-2024 per box; daily NASA POWER and ERA5 weather
07_hazard_records/     NOAA NCEI earthquakes, tsunamis, volcanoes; USGS aftershocks
08_reference_values/   numbers others recorded about the events; earlier measurement methods (with links)
09_supplement/         supplementary tables S1-S6 cited in the related article (sites and versions, settings, LOSO, footprint, block/label, fate and transport sensitivity)
code/                  reproduce_paper_results.ipynb (204 checks against the article), acquisition scripts as used
data_dictionary.csv    every column: description, unit, source
```

Join any files on `case_id, row, col`. Keep `cell_index` order (03_event_footprints) to reproduce the fold assignment exactly.

## Key definitions

- Forest: Hansen tree cover 2000 ≥ 30% on land. Standing forest: forest not lost before the event year.
- Label `lost` = 1 if ≥ 5% of the cell's standing forest was lost in the event years (event year and the next; 2020-2024 for clearing sites).
- Carbon stock = ESA CCI AGB (year before the event) × 0.47 × 1.25 (roots) × area; carbon lost = the same on lost pixels.
- `d_*` = after − before. dNBR in the usual fire sense = −`d_nbr`.
- Missing optical values (about 8% of cells) mean no clear Sentinel-2 observation in a window. They are left empty, not filled.

## Reproduce the article

```
cd code
pip install -r requirements.txt
jupyter notebook reproduce_paper_results.ipynb     # Run All
```
`RETRAIN = False` uses the saved predictions (a few minutes); `RETRAIN = True` retrains every model (10-25 minutes).

## Sources and their terms

Contains modified Copernicus Sentinel data (2017-2025), processed from Sentinel-2 L2A (Element84 Earth Search) and
Sentinel-1 RTC (Microsoft Planetary Computer). Hansen/UMD/Google/USGS/NASA Global Forest Change v1.12 (CC BY 4.0).
ESA Climate Change Initiative Biomass v5.01 (Santoro & Cartus). Copernicus DEM GLO-30, produced using Copernicus
WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the
European Union and ESA. MODIS MCD64A1 v6.1 (NASA LP DAAC). NASA POWER. ERA5 (Copernicus Climate Change Service) via
Open-Meteo. NOAA NCEI Global Historical Hazards Database. USGS Earthquake Catalog.

## Limitations

Labels come from Hansen loss, not field plots. Footprints are proxies (MODIS burned area, a Sentinel-1 flood signal,
hazard-zone rules). Biomass is the ESA CCI map, not a field inventory. Clearing reference sites compare 2020 with 2024.
