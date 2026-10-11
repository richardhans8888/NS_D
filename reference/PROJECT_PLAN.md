# Disturbance-Robust Carbon Estimation — Full Project Plan

**Student:** Richard, BINUS University, Jakarta
**Partner:** NusaCarbon (Etzal Group) — digital MRV for Indonesian carbon markets
**Courses:** COMP6065001 Artificial Intelligence · COMP6705001 Distributed Systems · Research Methodology
**Duration:** 12 weeks
**Date:** 10 October 2026

---

## 1. WHAT WE ARE BUILDING, AND WHY

### 1.1 The gap

NusaCarbon already measures forest carbon. It does so with an expensive stack: orbital
satellite, DJI Matrice 350 RTK with Zenmuse L2 aerial LiDAR, macro weather stations,
micro environmental nodes, and under-canopy swarm agents.

That stack is accurate. It is also slow, costly, and physically impossible to deploy in
certain conditions — a 3 km volcanic exclusion zone, a peat-fire haze event, a flooded
mangrove at spring tide.

**This project builds a satellite-only machine learning substitute**: an estimator that
uses free, globally available remote sensing to produce a carbon figure when the full
stack cannot be used, and that states honestly how much to trust each figure.

It does not replace the hardware. It covers the gaps the hardware leaves.

### 1.2 The problem nobody has solved

Satellite carbon estimation leans on **optical** imagery — Sentinel-2, Landsat — which
reads vegetation greenness. Optical fails in exactly the conditions where Indonesia
needs it most:

- Volcanic ash coats leaves. Greenness collapses. The trees are fine.
- Peat-fire haze blankets Sumatra for weeks. The sensor sees nothing.
- Monsoon cloud blocks the view for months.
- Tidal water under a mangrove canopy changes the whole signal twice a day.

A model that reports carbon loss in these conditions is producing a **false alarm**.
In a carbon market, a false alarm is a financial error.

### 1.3 The idea that makes this testable

**There are no carbon labels for the disturbance periods.** GEDI biomass data ends
July 2025. ESA CCI Biomass ends 2024. Processing latency is roughly a year. The
Krakatau eruption was September 2026.

So we cannot ask "was the model right during the eruption?" That answer does not exist.

Instead we use physics as the label:

> **Biomass cannot change by 50% in three days. A forest does not lose half its carbon
> over a weekend.**

Apply a trained model to pre-event and during-event imagery. The forest is unchanged.
Only the input is corrupted. **Any change in the prediction is model error — and we know
that without needing a ground-truth label.**

This converts an unlabelled period into a self-validating stress test.

---

## 2. RESEARCH QUESTIONS

### RQ1 — Accuracy (the comparison)

> Which machine learning model estimates above-ground carbon most accurately from
> multi-sensor satellite features, and does the ranking hold across ecosystem types
> (mangrove, peatland, lowland rainforest, montane forest)?

Trained and tested against GEDI L4A footprint labels. Standard regression metrics.
This is the model comparison the supervisor asked for.

### RQ2 — Robustness (the novelty)

> Under input corruption that does not alter physical biomass — volcanic ash, smoke
> haze, cloud, tidal inundation, drought leaf-drop — how much does each model's
> prediction drift, and which architecture is most stable?

Measured as prediction drift with no labels required. Biomass is known constant.

### RQ3 — Sensor contribution (the mechanism)

> Does adding Synthetic Aperture Radar (Sentinel-1, ALOS-2 PALSAR-2), which penetrates
> ash and cloud, reduce drift under RQ2 — and at what cost to RQ1 accuracy in clear
> conditions?

Ablation: optical-only, SAR-only, fused. The expected finding is a trade-off, and
quantifying it is the contribution.

### RQ4 — Discrimination (the hard test)

> Can a model distinguish apparent carbon loss (ash, haze, flood) from genuine carbon
> loss (clear-cut, fire, landslide, tsunami), and what is its false-alarm rate against
> its miss rate?

This is the test that matters operationally. A model that never cries wolf but also
never notices a clear-cut is worthless.

### RQ5 — Compute carbon (optional, ties to the theme)

> How much CO₂e does training and running each model emit on Indonesia's 680 gCO₂e/kWh
> grid, and what is the accuracy gained per gram emitted?

Reuses the per-request energy measurement harness already built and validated
(powermetrics on Apple Silicon, 2.8 mW idle, ~17 Hz sampling, verified under load to
56.6 W). Gives an *accuracy per gram CO₂e* ranking alongside the plain accuracy ranking.

---

## 3. THE STRESS-TEST CASES

Cases are split by whether biomass actually changed.

### Type A — input corrupted, biomass UNCHANGED (false-alarm tests)

A good model gives the **same answer** before and during. Any change is error.

| # | Case | Location | Period | Mechanism |
|---|---|---|---|---|
| A1 | **Volcanic ashfall** | Sunda Strait: Banten + Lampung coast | 4–6 Sep 2026 | Ash coats leaves; NDVI collapses; trees unharmed |
| A2 | **Peat/forest fire haze** | Riau, South Sumatra, Central Kalimantan | Sep–Oct 2015, 2019, 2023 | Smoke blankets region for weeks; forest outside burn scars intact |
| A3 | **Tidal inundation** | Any Indonesian mangrove coast | Continuous — any month | Water under canopy alters optical and SAR; biomass identical twice daily |
| A4 | **Monsoon cloud** | Nationwide | Dec–Feb, any year | Optical blind for weeks |
| A5 | **Drought leaf-drop** | Java teak, Nusa Tenggara savanna | El Niño: 2015, 2019, 2023 | Leaves fall, wood remains |

**A3 is the most valuable and cheapest case.** Tides are predictable, repeat twice daily,
and biomass between high and low tide is unquestionably identical. This yields hundreds
of perfectly controlled pairs at zero acquisition cost. No published robustness study
uses tidal inundation this way.

### Type B — biomass GENUINELY changed (detection tests)

A good model **must** change its answer.

| # | Case | Location | Period | Mechanism |
|---|---|---|---|---|
| B1 | **Sunda Strait tsunami** | Same coast as A1 | 22 Dec 2018 | Krakatau flank collapse; coastal vegetation destroyed |
| B2 | **Oil palm conversion** | Riau, Central Kalimantan | Ongoing, Hansen-mapped | Clear-cut; abrupt and large |
| B3 | **Peat fire burn scar** | Inside A2 fire perimeters | Same dates as A2 | Genuine combustion loss |
| B4 | **Cyclone Seroja** | Nusa Tenggara Timur | Apr 2021 | Windthrow and flooding |
| B5 | **Earthquake landslides** | Palu (Sep 2018), Cianjur (Nov 2022) | — | Vegetation stripped to bare soil |

**A1 paired with B1 is the headline.** Same volcano, same coastline, eight years apart.
2018 destroyed the forest. 2026 only dirtied the leaves. A model that tells those apart
has demonstrated the thing that matters.

**A2 paired with B3 is the second pairing.** Identical smoke, identical dates — the only
difference is inside versus outside the burn perimeter. Perfectly matched confound.

### Scope decision

**Implement four cases properly: A1, A2, A3, B2.** Add B1 if time allows, for the pairing.

Ten cases done badly is worse than four done properly. Each case needs its own
before/during/after composites, its own cloud screening, and a matched control period
from a normal year.

---

## 4. DATA INVENTORY

All free. All accessible through Google Earth Engine with a `.ac.id` academic account,
except where noted.

### 4.1 Labels — the target variable

| # | Dataset | Resolution | Coverage | Role |
|---|---|---|---|---|
| 1 | **GEDI L4A v2.1** footprint AGBD | 25 m footprints | 2019-04-18 → 2025-07-09 | **Primary labels.** Mg/ha with per-footprint standard error |
| 2 | **GEDI L4B** gridded AGBD | 1 km | 2019–2023 | Aggregate cross-check |
| 3 | **GEDI L2A** relative height (RH50, RH98) | 25 m | Same | Structure features and label QA |
| 4 | **ESA CCI Biomass v7.0** | 100 m | 2005–2012, 2015–2024 | Secondary labels; the only option before GEDI (needed for B1, 2018) |
| 5 | **ESA CCI AGB change maps** | 100 m | Year pairs | Independent change reference |

Note: GEDI was in storage on the ISS March 2023 – April 2024. That gap must be handled
explicitly in any temporal split.

### 4.2 Optical features

| # | Dataset | Resolution | Revisit |
|---|---|---|---|
| 6 | **Sentinel-2 L2A** (13 bands) | 10–20 m | 5 days |
| 7 | Derived indices: NDVI, EVI, SAVI, NDWI, NBR, NDMI | 10–20 m | — |
| 8 | **Landsat 8/9 Collection 2 L2** | 30 m | 16 days |
| 9 | **MODIS MCD43A4** BRDF-corrected reflectance | 500 m | Daily |
| 10 | **MODIS MOD13Q1** NDVI/EVI | 250 m | 16 days |

### 4.3 Radar features — these see through ash and cloud

| # | Dataset | Resolution | Band | Why it matters |
|---|---|---|---|---|
| 11 | **Sentinel-1 GRD** VV/VH | 10 m | C-band | Penetrates ash, smoke, cloud |
| 12 | **ALOS-2 PALSAR-2 yearly mosaic** | 25 m | L-band | Longer wavelength, better biomass sensitivity |
| 13 | Derived: VH/VV ratio, texture (GLCM), temporal coherence | — | — | Structure proxies |

### 4.4 Structure and terrain

| # | Dataset | Resolution |
|---|---|---|
| 14 | **Copernicus DEM GLO-30** | 30 m |
| 15 | **SRTM** elevation, slope, aspect | 30 m |
| 16 | **Global canopy height** (Lang et al. 2022 / Meta-WRI) | 10 m / 1 m |

### 4.5 Environment and context

| # | Dataset | Role |
|---|---|---|
| 17 | **SoilGrids 2.0** — organic carbon, clay, sand, pH, bulk density | Below-ground context; peat identification |
| 18 | **CHIRPS** daily rainfall | Drought and monsoon state |
| 19 | **ERA5-Land** temperature, soil moisture | Climate covariates |
| 20 | **Global Mangrove Watch** extent | Ecosystem stratification |
| 21 | **ESA WorldCover** 10 m land cover | Ecosystem stratification |
| 22 | **Hansen Global Forest Change** tree cover, loss year | Type B ground truth for B2 |
| 23 | **Global Forest Watch** integrated alerts | Disturbance timing |

### 4.6 Disturbance-event data

| # | Dataset | Role |
|---|---|---|
| 24 | **Sentinel-5P TROPOMI** — SO₂, UV aerosol index | Ash plume extent and timing (A1) |
| 25 | **Himawari-9 AHI** — 10-minute full disk | Plume tracking (A1) |
| 26 | **MODIS/VIIRS AOD** aerosol optical depth | Haze intensity (A2) |
| 27 | **VIIRS/MODIS active fire** (FIRMS) | Fire perimeters (A2, B3) |
| 28 | **PVMBG / MAGMA Indonesia** | Eruption chronology, alert level (A1) |
| 29 | **Darwin VAAC** advisories | Ash cloud extent and altitude (A1) |
| 30 | **Smithsonian Global Volcanism Program** | Eruption catalogue |
| 31 | **Tide model** (FES2014 or local BIG tide tables) | Tidal state at acquisition time (A3) |

### 4.7 Indonesian national data

| # | Dataset | Role |
|---|---|---|
| 32 | **KLHK forest cover / One Map Indonesia** | National reference |
| 33 | **BMKG** weather records | Ground meteorology |
| 34 | **NusaCarbon internal** — drone LiDAR, ground stations, polygons | **Independent validation, if access is granted** |

**31–34 datasets total.** More than enough to satisfy "tons of datasets."

---

## 5. MODELS TO COMPARE

The AI course rubric awards 25 marks for "understanding and application of AI
principles, techniques, and mathematics." A broad, fair comparison is exactly what that
rewards. Every family below is named in the course brief.

### Tier 1 — classical baselines (must include, they are often competitive)

| Model | Why include |
|---|---|
| Linear regression / Ridge / Lasso | The honest floor. If a tree model cannot beat this, say so |
| k-Nearest Neighbours | Non-parametric baseline |
| Support Vector Regression (RBF) | Named in the course brief |

### Tier 2 — tree ensembles (expected winners on tabular remote sensing)

| Model | Why include |
|---|---|
| Decision Tree | Interpretable reference |
| **Random Forest** | The standard in biomass literature |
| Extra Trees | Lower variance variant |
| **XGBoost** | Strong tabular baseline |
| **LightGBM** | Fast, handles large feature sets |
| CatBoost | Handles categorical ecosystem labels natively |
| **Quantile Regression Forest** | **Gives prediction intervals — directly feeds the uncertainty story NusaCarbon already sells** |

### Tier 3 — deep learning

| Model | Input shape | Why include |
|---|---|---|
| MLP | Flat feature vector | Simplest neural baseline |
| 1D CNN | Spectral profile | Learns band relationships |
| **2D CNN** | Image patch (e.g. 64×64) | Learns spatial texture — a real advantage over tabular |
| LSTM / GRU | Time series of composites | Learns phenology; should resist drought leaf-drop (A5) |
| **Temporal Transformer** | Time series | Current state of the art for satellite time series |
| U-Net | Image patch → dense map | Wall-to-wall prediction rather than point estimates |

### Tier 4 — uncertainty-aware (optional stretch)

| Model | Why |
|---|---|
| Gaussian Process Regression | Principled uncertainty, but scales poorly |
| Deep ensemble (5× MLP) | Cheap, well-calibrated uncertainty |
| Monte Carlo Dropout | Uncertainty from one network |

**Minimum viable set:** Ridge, Random Forest, XGBoost, LightGBM, MLP, 2D CNN, and a
Temporal Transformer. Seven models spanning three families. Add Quantile RF for
uncertainty.

---

## 6. METHOD

### 6.1 Building the dataset

1. Define study regions: Sunda Strait (A1, B1), Riau/S. Sumatra (A2, B3), a mangrove
   coast (A3), Central Kalimantan (B2).
2. Pull GEDI L4A footprints inside those regions, 2019–2025. Filter on quality flags
   (`l4_quality_flag`, `degrade_flag`), drop footprints with standard error above a
   stated threshold.
3. For each footprint, extract a co-located feature stack from every source in §4,
   using a composite window centred on the footprint acquisition date.
4. Output: one table, one row per footprint, ~100–200 feature columns, label in Mg/ha.

### 6.2 Splitting — this is where most remote sensing papers go wrong

**Do not use a random split.** Satellite features are spatially autocorrelated.
Neighbouring footprints are near-duplicates, so a random split leaks the test set into
training and inflates R² dramatically.

Use **spatial block cross-validation**: partition into blocks of roughly 10 × 10 km,
hold out whole blocks. Report both random-split and spatial-split scores — the gap
between them is itself a finding, and one the literature routinely hides.

Also run a **temporal split** (train on earlier years, test on later) to check the model
is not just memorising a year.

### 6.3 The robustness protocol (RQ2 — the novel part)

For each Type A case:

1. Build a **before** composite (clean conditions, 30–60 days prior).
2. Build a **during** composite (the corrupted window).
3. Build a **control** composite — the same calendar window in a normal year. *Without
   this, a reviewer cannot distinguish ash from ordinary monsoon cloud, and the whole
   result collapses.*
4. Predict carbon on all three with every model.
5. Compute **drift** = mean absolute difference between before and during predictions.
6. Compare against **control drift** = before versus control.

**Drift above control drift is model error.** No label needed.

Report drift per model, per case, per ecosystem.

### 6.4 The discrimination protocol (RQ4)

Pool Type A and Type B cases. For each polygon and each model, ask: did the model report
a significant carbon change?

| | Model: no change | Model: carbon lost |
|---|---|---|
| **Type A** (nothing happened) | true negative | **false positive** |
| **Type B** (real loss) | **false negative** | true positive |

Report the full confusion matrix, plus precision, recall and the ROC curve obtained by
sweeping the change threshold.

### 6.5 Metrics

| Metric | Answers |
|---|---|
| RMSE, MAE (Mg/ha) | RQ1 accuracy |
| R², bias | RQ1 fit and systematic error |
| Per-ecosystem RMSE | Does the ranking hold everywhere? |
| Spatial-CV minus random-CV gap | How much leakage the usual protocol hides |
| **Drift (Mg/ha)** | RQ2 robustness |
| Drift reduction from SAR | RQ3 |
| False positive / false negative rate | RQ4 |
| Prediction interval coverage | Uncertainty calibration |
| gCO₂e to train and infer | RQ5 |

### 6.6 Carbon conversion — state this explicitly

```
AGB (Mg/ha)  ×  0.47   =  carbon (Mg C/ha)       [IPCC default carbon fraction]
carbon       ×  44/12  =  CO₂ equivalent (Mg/ha)
```

Use the IPCC default of 0.47 unless a species-specific fraction is available, and say so.
Mangrove and peat soil carbon are **not** captured by above-ground biomass and must be
excluded from any claim, or sourced separately from SoilGrids.

---

## 7. THE SYSTEM — SATISFYING DISTRIBUTED SYSTEMS

The DS rubric awards 20 marks for "implementation efficiency, scalability, and fault
tolerance." These must be real, not decorative. They are.

### 7.1 Why this is genuinely distributed

Processing Indonesia at 10 m resolution is not a single-machine job. The region spans
roughly 5,000 km. A single Sentinel-2 composite over one province is tens of gigabytes.
Google Earth Engine does the heavy raster work, but orchestration, model inference,
caching and serving are yours.

### 7.2 Architecture

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│ Earth Engine │     │   Ingest     │     │  Tile Queue  │
│  (raster)    │────▶│  + cache     │────▶│ (sharded by  │
└──────────────┘     └──────────────┘     │  grid tile)  │
                                           └──────┬───────┘
                            ┌─────────────────────┼─────────────────┐
                            ▼                     ▼                 ▼
                     ┌───────────┐         ┌───────────┐     ┌───────────┐
                     │ Worker 1  │         │ Worker 2  │ ... │ Worker N  │
                     │ inference │         │ inference │     │ inference │
                     └─────┬─────┘         └─────┬─────┘     └─────┬─────┘
                           └─────────────────────┼─────────────────┘
                                                 ▼
                                   ┌─────────────────────────┐
                                   │  Results store + audit  │
                                   │  log (append-only)      │
                                   └───────────┬─────────────┘
                                               ▼
                                   ┌─────────────────────────┐
                                   │  Web app (map + charts) │
                                   └─────────────────────────┘
```

### 7.3 The four distributed-systems contributions

**1. Sharding and parallelism.** Partition the region into grid tiles. Workers pull
tiles from a queue and process independently. Demonstrate throughput scaling from 1 to
N workers and report the speed-up curve. That is a measurable scalability result.

**2. Fault tolerance through sensor fallback — and this *is* the research.**
When optical data is unavailable or corrupted (ash, haze, cloud), the system degrades to
a SAR-only model rather than failing or, worse, returning a confident wrong number. Each
output carries a `confidence_tier` field: `full` (optical + SAR), `degraded` (SAR only),
or `unavailable`.

This is graceful degradation under partial input failure. It is a textbook distributed
systems property *and* the answer to RQ3. The two courses share one mechanism rather
than two bolted-together projects.

**3. Checkpointing and idempotency.** Tiles are processed exactly once. A worker crash
mid-tile resumes without duplicate or lost work. Expensive Earth Engine exports are
cached and content-addressed so a re-run costs nothing.

**4. Verifiable provenance.** An append-only audit log records which model version,
which input scenes, and which confidence tier produced every number. A carbon auditor
must be able to reconstruct any figure. NusaCarbon already promises this; you would be
implementing it.

### 7.4 The web app

| Layer | Choice | Note |
|---|---|---|
| Frontend | React + Leaflet or MapLibre | Map of predicted carbon, tiles coloured by confidence tier |
| API | FastAPI | Serves predictions and model metadata |
| Queue | Redis or RabbitMQ | Tile distribution |
| Workers | Python containers | Model inference |
| Store | PostGIS | Spatial results |
| Raster | Google Earth Engine | Feature extraction |

**Key screens:**
1. **Map** — predicted carbon per tile, with a confidence-tier overlay
2. **Event view** — before / during / after for a chosen case, all models side by side
3. **Model comparison** — the RQ1 leaderboard, filterable by ecosystem
4. **Drift dashboard** — RQ2 results, which model panicked and by how much
5. **Audit trail** — click a tile, see exactly how its number was produced

**Keep the app thin.** The research is the models and the stress tests. The app
demonstrates them. Do not spend week 10 on CSS.

---

## 8. TWELVE-WEEK TIMELINE

| Week | Work | Output |
|---|---|---|
| **1** | GEE academic signup. Pull GEDI footprints for one region. **Count them.** | Go / no-go decision |
| **2** | Feature extraction pipeline: one footprint → full feature stack | Working extractor |
| **3** | Scale to all regions. Build the master table | Training dataset, documented |
| **4** | Tier 1 + Tier 2 models. Spatial block CV | RQ1 preliminary |
| **5** | Tier 3 deep models. Energy logging per model | RQ1 complete, RQ5 data |
| **6** | Case A1 (ash) + A3 (tidal). Build before/during/control composites | RQ2 first results |
| **7** | Cases A2 (haze) + B2 (clear-cut) | RQ2 complete |
| **8** | SAR ablation: optical-only vs SAR-only vs fused | RQ3 complete |
| **9** | Discrimination matrix across all cases | RQ4 complete |
| **10** | Distributed system: queue, workers, fallback, scaling test | DS deliverable |
| **11** | Web app, wired to real results | Demo |
| **12** | LaTeX report, IEEE manuscript, presentation | Submission |

**Weeks 1–3 are the risk.** If the data pipeline is not working by end of week 3, cut
cases rather than extending — go down to A1 and B2 only.

---

## 9. HOW EACH COURSE IS SERVED

| Course | Primary contribution | Marks target |
|---|---|---|
| **Artificial Intelligence** | RQ1 model comparison across three families; RQ2 robustness; RQ4 discrimination. Novel combination: disturbance-stress evaluation applied to carbon regression, which has not been done | Principles 25, techniques 25 |
| **Distributed Systems** | Tile sharding with measured scaling; graceful degradation via sensor fallback; checkpointed idempotent workers; append-only audit log | Principles 25, design 25, implementation/scalability/FT 20 |
| **Research Methodology** | Spatial block CV versus random split; control periods; label-free validation by physical constraint; full confusion-matrix evaluation | Reporting 15 |

**Confirm in writing with all three lecturers that one project may serve three courses.**
Some departments forbid it. Others require separable contributions — which this has, but
only if stated clearly up front. Do this in week 1.

---

## 10. RISKS

| Risk | Severity | Mitigation |
|---|---|---|
| **Too few GEDI footprints in the study regions** | **Fatal** | Count in week 1 before anything else. Under ~5,000 usable footprints, expand the region or fall back to ESA CCI at 100 m |
| Cloud confounds the ash finding | High | Control composites from the same calendar window in normal years. Non-negotiable |
| Spatial autocorrelation inflates R² | High | Spatial block CV. Report both splits |
| GEDI storage gap (Mar 2023 – Apr 2024) breaks temporal splits | Medium | Handle explicitly; document in methods |
| Deep models underperform tree ensembles | Low | That is a legitimate finding, widely reported for tabular remote sensing. Report it honestly |
| NusaCarbon data access not granted | Medium | The project is fully self-contained on public data. Internal data is a bonus validation, not a dependency |
| Scope creep across ten cases | High | Four cases. Hard limit |

---

## 11. WHAT TO DO FIRST

**This week, in order:**

1. Register for Google Earth Engine with the BINUS `.ac.id` email, noncommercial/academic.
2. Email all three lecturers about the one-project-three-courses question.
3. Run the GEDI footprint count for the Sunda Strait region. **This number decides
   whether the project is viable**, exactly as the power-sensor check did for the
   previous project.
4. Ask NusaCarbon whether any validated field polygons can be shared.

Step 3 is the one that can kill the project. It takes twenty minutes. Do it first.
