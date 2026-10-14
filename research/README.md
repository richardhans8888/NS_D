# Research: where does forest carbon go after a disaster?

12 real disasters in Indonesia (B01–B12). **One notebook per disaster, one data file for all of them.**

```
research/
  notebooks/
    B01_semeru_pyroclastic_flow.ipynb  …  B12_cyclone_seroja_windthrow_lembata.ipynb   one per disaster
    00_all_cases.ipynb                  every model on every disaster, side by side
  nusacarbon_data.sqlite                every dataset of every disaster (tables with a case_id column)
  ncviz.py, ncml.py                     the plotting / machine-learning code the notebooks call
  scripts/                              fetch the data into the data file, build the notebooks
```

```
make notebooks             # run every notebook (about 2 hours on 2 cores), from the AI folder
make notebooks CASE=B10    # run one disaster (5-12 min)
make notebooks-open        # open them in JupyterLab
make data                  # fetch / refresh the data (adds the Earth Engine datasets), then run the notebooks
```

## Each disaster notebook

1. **Load the datasets** from the data file, with the list of what this disaster has.
2. **The full datasets**: every row of every table (weather, climate normals, earthquake / storm / eruption records,
   forest loss per year, the 500 m machine-learning cells, …) as interactive tables you can search, sort and page.
3. **Show the data**: map, comparison windows, weather against the 1991–2020 normal, the event hour by hour, the hazard itself
   (ShakeMap and aftershocks, eruption and tsunami records, fire weather, storm track), maps of every model feature and of the
   forest and carbon actually lost.
4. **Machine learning 1: where is forest carbon lost?** Each 500 m cell of forest in the 80 km study box: did it lose ≥ 5 % of its
   forest in the event years?
5. **Machine learning 2: how much carbon is in the forest?** Each cell's above-ground biomass (ESA CCI, Mg/ha).
6. **Our model (NusaCarbon stack)**: what it scores on this disaster, an ablation of where its gain comes from, and the
   weights it gives its members, fold by fold.
7. **Predict where the carbon goes**: the tonnes lost (observed and machine-learning predicted) through the FORMIND carbon cycle
   (burned now / decaying / soil), and where the wind carries the CO₂.

### The models

| Task 1: where carbon is lost (classification) | Task 2: how much carbon (regression) |
|---|---|
| Logistic regression · Naive Bayes · k-nearest neighbours · Decision tree · Random forest · Gradient boosting · Neural network (MLP) · Support vector machine | Linear regression (ridge) · k-nearest neighbours · Decision tree · Random forest · Gradient boosting · Neural network (MLP) · Support vector machine |
| **Ours: NusaCarbon stack** | **Ours: NusaCarbon stack (regression)** |
| Baselines: base rate, "nearest earlier clearing" rule | Baseline: mean |

### Our model: NusaCarbon stack

A cell's own features miss what surrounds it: forest beside a fresh clearing, on a slope steeper than its neighbours, or in
a fragmented patch is at more risk than the same forest inside an intact block. The model has two parts.

1. **Spatial-context features (28).** Neighbourhood means of the cell features at 1.5 and 3.5 km, the cell minus its
   3.5 km surroundings, terrain roughness, the share of forest cells around (2.5 and 6.5 km) and clearing pressure at 6.5 km.
   They are computed from the *input* features of the neighbours, never from their target, so they exist for any cell at
   prediction time and cannot leak the answer across folds. (For biomass, the neighbours' biomass is left out: it is the target.)
2. **A tuned stacked ensemble.** Inside each training fold, the training blocks are split again into 3 groups of whole blocks
   (inner spatial cross-validation). That inner split picks the gradient-boosting setting (4 candidates) and produces
   out-of-fold predictions of tuned boosting, extra trees, random forest and logistic regression; a logistic meta-learner
   on their log-odds learns how much to trust each one and calibrates the probabilities. For biomass the members are
   boosting, extra trees, random forest and kNN with a non-negative linear blend. The test blocks are never touched.

Each notebook also runs an **ablation**: random forest on the cell features, random forest + context, and the full model,
so the gain from the context features and from the stacking can be read separately.

Features of each cell: tree cover in 2000, standing forest share, clearing in the 3 years before (in the cell and within 1.5 km),
distance to earlier clearing, to water / coast, to the event (and to the epicentre for earthquakes), elevation, slope, and (task 1)
biomass before the event.

### How accuracy is measured (the benchmark)

- **Spatial 5-fold cross-validation.** The study box is cut into 4 × 4 km blocks; each block is held out once. Every score is
  computed on cells the model never saw, and neighbouring cells (which look alike) never sit in both training and test, so the
  scores are not inflated by spatial autocorrelation.
- **Task 1 scores:** ROC-AUC (0.5 = guessing), PR-AUC (precision–recall; compare it with the base rate, the share of cells that
  lost forest), best F1 with its precision and recall, accuracy, Brier score and a calibration curve (are the probabilities
  honest?), a confusion matrix, permutation feature importance, a predicted-vs-actual map, and the **total carbon lost**
  predicted by each model against the observed total.
- **Task 2 scores:** R², RMSE (Mg/ha and % of the mean), MAE and bias, with a predicted-vs-observed plot.
- The carbon fed into section 6 comes from the **best-calibrated** classifier (lowest Brier score): a model can rank cells well
  and still over-count tonnes if its probabilities are too high.
- `00_all_cases.ipynb` collects every score into one table and heatmap (the case notebooks write them to the `ml_benchmark` table).

## What is in `nusacarbon_data.sqlite`

| Dataset | What | Source |
|---|---|---|
| `cases` | point, 80 km study box, 20 km event core, before / during / after / control windows | `backend/app/cases.py` |
| `ml_cells` | one row per 500 m forest cell: the features above, and forest lost (`loss_frac`, `lost_ha`) and carbon lost (`carbon_lost_t`) in the event years | Hansen GFC v1.12, ESA CCI Biomass v5.01, Copernicus DEM GLO-30 (`scripts/fetch_open.py`) |
| `hansen_loss` | tree-cover loss per year 2001–2024 in the study box | Hansen GFC v1.12 |
| `weather_daily`, `weather_hourly`, `climate_normals` | ERA5 weather at the case point; 1991–2020 monthly normals | ERA5 via Open-Meteo |
| `ncei_tsunamis`, `ncei_volcanoes`, `ncei_earthquakes`, `ncei_records` | Indonesian hazard records 2017–2025, and those matching each case | NOAA NCEI |
| `usgs_aftershocks`, `usgs_event`, `shakemap_mmi`, `shakemap_pga`, `shakemap_info` | earthquake, aftershocks, ShakeMap contours (B10, B11) | USGS |
| `storm_track` | Cyclone Seroja positions and winds (B12) | NASA EONET |
| `coastlines` | maps | Natural Earth |
| `gedi_footprints`, `gedi_features`, `change_summary`, `dynamic_world`, `crowns`, `firms_daily`, `s5p_daily` | Earth Engine datasets, after `make data` | GEDI, Sentinel-1/2/5P, Dynamic World, 1 m canopy height, FIRMS |
| `ml_benchmark` | every model's scores on every disaster (written by the notebooks) | `ncml.py` |
| `sources` | every dataset × case: source, note, citation, rows, retrieval time | |

Open it with `ncviz.load()`, `pd.read_sql(...)`, or DB Browser for SQLite.

## Known limits

- **Hansen loss in the event years is not all caused by the disaster**: ordinary clearing in the same years is counted too. The
  "distance to the event / epicentre" features let the models learn how much is tied to the hazard.
- **ESA CCI biomass has large per-pixel uncertainty** (its own SD is in `biomass_sd_mg_ha`); task 2 scores are against CCI, not field plots.
- **Rare targets are hard**: where few cells lost forest (Semeru, Seroja), PR-AUC is low in absolute terms; compare it with the base rate.
- **Not modelled**: peat carbon (B03, B04), mangrove soil carbon (B07), timber taken away, slower decay of buried wood.
- **ERA5 smooths cyclones**; **GEDI** has no footprints before April 2019 or during March 2023 – April 2024.

## Citations

Hansen et al. 2013 (Science 342:850) · Santoro & Cartus, ESA Biomass CCI v5.01 · Copernicus DEM GLO-30 · ERA5 (Hersbach et al. 2020) ·
USGS ComCat and ShakeMap (Worden et al. 2020) · NOAA NCEI hazards · NASA EONET · GEDI L4A (Dubayah et al. 2022) · Dynamic World
(Brown et al. 2022) · Tolan et al. 2024 · FORMIND (Fischer et al. 2016; Sato et al. 2007) · IPCC 2006 Vol. 4 · Huang et al. 2021 ·
scikit-learn (Pedregosa et al. 2011) · Roberts et al. 2017 (spatial cross-validation, Ecography 40:913).
