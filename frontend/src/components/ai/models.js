// What runs inside an analysis, in the order data flows. Steps map to job step keys.
export const SOURCES = [
  { id: 's2', label: 'Sentinel-2', sub: 'optical · 10 m · 5-day', steps: ['landcover', 'types', 'model', 'series', 'disturbance'] },
  { id: 's1', label: 'Sentinel-1', sub: 'C-band radar · 10 m', steps: ['model', 'series', 'disturbance'] },
  { id: 'gedi', label: 'GEDI lidar', sub: 'ISS · 25 m footprints', steps: ['biomass', 'model', 'types'] },
  { id: 'landsat', label: 'Landsat / Hansen', sub: 'forest change · 30 m', steps: ['disturbance', 'types'] },
  { id: 'dem', label: 'DEM + SoilGrids', sub: 'terrain · soil · 30–250 m', steps: ['soil', 'model'] },
  { id: 'firms', label: 'FIRMS + CHIRPS', sub: 'fire · rain', steps: ['series', 'disturbance'] },
]

export const MODELS = [
  { id: 'cs', short: 'clear-sky scoring network', label: 'Cloud Score+', kind: 'DL', steps: ['series', 'disturbance', 'model'],
    arch: 'Deep neural network scoring how clear each Sentinel-2 pixel is (cs, cs_cdf)', input: 'Sentinel-2 time series', output: 'Clear-sky score 0–1 per pixel',
    use: 'Drops cloudy, hazy pixels before any index or median is computed (threshold 0.6).', cite: 'Pasquarella et al. 2023, CVPR Workshops' },
  { id: 'dw', short: 'segmentation CNN · 9 classes', label: 'Dynamic World', kind: 'DL', steps: ['landcover', 'types', 'model'],
    arch: 'Fully convolutional neural network (semantic segmentation), 9 classes', input: 'Sentinel-2 L1C, 10 m, every scene', output: 'Per-pixel softmax probabilities + label',
    use: 'Finds the green areas: the temporal mode of labels is grouped into forest / vegetated / water / land.', cite: 'Brown et al. 2022, Scientific Data 9:251' },
  { id: 'palm', short: 'CNN on Sentinel-1 + 2', label: 'Oil palm CNN', kind: 'DL', steps: ['types'],
    arch: 'Convolutional neural network on Sentinel-1 + Sentinel-2 half-year composites', input: 'S1 + S2, 10 m (2019)', output: 'Industrial / smallholder / other',
    use: 'Labels green units that are oil palm plantations.', cite: 'Descals et al. 2021, Earth System Science Data 13:1211' },
  { id: 'nat', short: 'vision transformer', label: 'Natural forest ViT', kind: 'DL', steps: ['types'],
    arch: 'Multi-modal temporal-spatial vision transformer', input: 'Seasonal Sentinel-2 + Copernicus DEM', output: 'Probability a pixel is natural forest (2020)',
    use: 'Separates natural forest from planted or secondary tree cover (threshold 0.52).', cite: 'Google DeepMind & WRI, Natural Forests of the World 2020' },
  { id: 'fdp', short: 'rubber · cocoa · palm', label: 'Commodity models', kind: 'ML', steps: ['types'],
    arch: 'Forest Data Partnership machine-learning models, one per commodity', input: 'Satellite time series, 10 m', output: 'Probability of rubber / cocoa / palm',
    use: 'Labels rubber and cocoa plantations (threshold 0.6).', cite: 'Forest Data Partnership (Google, WRI, Unilever, USAID)' },
  { id: 'eth', short: 'CNN ensemble on GEDI', label: 'Canopy height CNN', kind: 'DL', steps: ['biomass', 'model'],
    arch: 'Ensemble of deep CNNs trained on GEDI heights', input: 'Sentinel-2, 10 m', output: 'Canopy top height (m) + uncertainty',
    use: 'Structure feature for the Random Forest; canopy statistics in results.', cite: 'Lang et al. 2023, Nature Ecology & Evolution 7:1778' },
  { id: 'l4a', short: 'lidar height → biomass', label: 'GEDI L4A model', kind: 'Stat', steps: ['biomass'],
    arch: 'Parametric regression from lidar height metrics to biomass, per plant type and region', input: 'GEDI waveform relative heights', output: 'Footprint biomass AGBD ± SE (Mg/ha)',
    use: 'The biomass labels: sampled per land-cover class with a design effect of 4.', cite: 'Kellner et al. 2023; Dubayah et al. 2022' },
  { id: 'rf', short: '120 trees · trained live', label: 'Random Forest (ours)', kind: 'Live', steps: ['model'],
    arch: '120-tree regression forest, trained live in Earth Engine for each project', input: '16 features: S2 bands + indices, S1 VV/VH, terrain, canopy, DW tree probability', output: 'Biomass on every green pixel',
    use: 'Wall-to-wall biomass prediction and a cross-check on the GEDI estimate, with held-out accuracy.', cite: 'Breiman 2001 · this platform' },
]

export const OUTPUTS = [
  { id: 'green', label: 'Green units', steps: ['landcover'], from: ['dw'] },
  { id: 'types', label: 'Plantation type', steps: ['types'], from: ['dw', 'palm', 'nat', 'fdp'] },
  { id: 'agb', label: 'Biomass map', steps: ['biomass', 'model'], from: ['l4a', 'eth', 'rf'] },
  { id: 'dist', label: 'Disturbance verdict', steps: ['disturbance', 'series'], from: ['cs'] },
  { id: 'carbon', label: 'Carbon ± 90% CI', steps: ['carbon'], from: ['l4a', 'rf'] },
]

export const KIND = { DL: 'Deep learning', ML: 'Machine learning', Stat: 'Statistical model', Live: 'Trained live' }

export function stateOf(steps, job, run) {
  if (job?.steps) {
    const ss = job.steps.filter((s) => steps.includes(s.key))
    if (ss.some((s) => s.status === 'running')) return 'run'
    if (ss.some((s) => s.status === 'error')) return 'err'
    if (ss.length && ss.every((s) => s.status === 'done')) return 'done'
    return 'idle'
  }
  return run ? 'done' : 'demo'
}
