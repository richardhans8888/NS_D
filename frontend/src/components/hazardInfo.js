// How each hazard disturbs carbon, and how it disturbs the measurement of carbon.
// Text adapted from the sources listed with each entry.
export const HAZARD_INFO = {
  storm: {
    title: 'Severe windstorms', sub: 'Hurricanes, typhoons, tropical cyclones and tornadoes',
    carbon: 'Major storms cause massive windthrow, uprooting and snapping trees. A single intense hurricane can instantly convert up to 10% of the total annual carbon sequestered by U.S. forests into dead and downed biomass.',
    measure: 'Creates an immediate accounting problem: offset projects and inventories must move biomass from the live above-ground pool to dead organic matter. Downed trees also make field plots inaccessible to measurement crews.',
    detect: 'GDACS tropical-cyclone alerts and NASA EONET severe storms; NOAA GFS wind on the map; RADD radar alerts show the resulting canopy loss.',
    sources: [['WSL: disturbances and carbon in forest soils', 'https://www.wsl.ch/en/news/how-disturbances-influence-carbon-sequestration-in-forest-soils/'], ['USDA Forest Service TreeSearch 3090', 'https://research.fs.usda.gov/treesearch/3090'],
      ['Environmental Research Letters (IOP)', 'https://iopscience.iop.org/article/10.1088/1748-9326/ae988e'], ['PMC11468384', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC11468384/']],
  },
  flood: {
    title: 'Extreme flooding and storm surges', sub: 'River floods, flash floods, coastal surge',
    carbon: 'Prolonged flooding creates anaerobic (oxygen-depleted) soil, halting normal soil respiration and plant photosynthesis. It also mobilises dissolved organic carbon (DOC), leaching carbon out of the soil and washing it downstream.',
    measure: 'Wet or submerged soil changes gas diffusion, so flux-chamber soil-respiration measurements become unreliable. For satellites, standing water distorts radar and optical backscatter and masks true biomass.',
    detect: 'GDACS and NASA EONET flood alerts; in Analyze, Sentinel-1 radar water outside the permanent-water mask.',
    sources: [['UWA: extreme weather and carbon', 'https://research-repository.uwa.edu.au/en/publications/impacts-of-climate-change-induced-extreme-weather-events-on-carbo/'], ['Video explainer (7:33)', 'https://www.youtube.com/watch?v=uL_afEKhynk&t=453']],
  },
  drought: {
    title: 'Severe and prolonged droughts', sub: 'Rainfall deficit, heat, El Niño dry seasons',
    carbon: 'Drought triggers hydraulic failure and carbon starvation, causing large-scale canopy dieback and tree mortality without burning a leaf. Plants shift carbon allocation down into roots rather than visible above-ground biomass.',
    measure: 'Droughts skew baseline models. NDVI can record a large drop in greenness that looks like lost carbon stock even when the wood structure is intact.',
    detect: 'CHIRPS rainfall as % of the 2001–2020 normal (zones under 50% are mapped); GDACS drought alerts; in Analyze, MODIS greenness against its usual level.',
    sources: [['HAL hal-01805239', 'https://hal.science/hal-01805239/document'], ['UWA: extreme weather and carbon', 'https://research-repository.uwa.edu.au/en/publications/impacts-of-climate-change-induced-extreme-weather-events-on-carbo/'], ['PMC11468384', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC11468384/']],
  },
  disturbance: {
    title: 'Insect and pathogen outbreaks', sub: 'Biotic disasters, and other unexplained canopy loss',
    carbon: 'Mega-infestations, such as the mountain pine beetle or emerald ash borer epidemics, act as slow-motion disasters that can kill millions of acres of forest.',
    measure: 'Unlike fire, insect damage is diffuse. Standard satellite imagery struggles to separate live green trees, dying red-stage and dead grey-stage trees in a mixed canopy.',
    detect: 'No live outbreak feed exists for Indonesia. RADD radar alerts (Sentinel-1) flag new canopy loss within weeks; the cause (windthrow, insects, pathogens, logging) must be checked on the ground or in high-resolution imagery.',
    sources: [['PMC11468384', 'https://pmc.ncbi.nlm.nih.gov/articles/PMC11468384/'], ['WSL: disturbances and carbon in forest soils', 'https://www.wsl.ch/en/news/how-disturbances-influence-carbon-sequestration-in-forest-soils/'], ['RADD alerts (Wageningen)', 'https://radd-alert.wur.nl']],
  },
  volcano: {
    title: 'Volcanic eruptions', sub: 'Ash fall, pyroclastic flows, lava',
    carbon: 'Eruptions bury vegetation under ash and lava, locking that carbon away, while venting large amounts of CO₂ directly into the atmosphere.',
    measure: 'Ash plumes and particulates create satellite blind spots, so optical sensors cannot see ground-level change. Volcanic SO₂ and CO₂ temporarily corrupt nearby eddy-covariance flux-tower data.',
    detect: 'Smithsonian GVP, GDACS and NASA EONET volcano reports; radar (Sentinel-1) sees through ash where optical fails.',
    sources: [['PBS Peril & Promise', 'https://www.pbs.org/wnet/peril-and-promise/2022/09/how-climate-change-impacts-each-type-of-natural-disaster/'], ['Sciencing: disasters and ecosystems', 'https://www.sciencing.com/natural-disasters-that-affect-ecosystems-12364793/']],
  },
  fire: {
    title: 'Wildfires', sub: 'Forest and peat fires',
    carbon: 'Combustion releases above-ground carbon directly; peat fires also burn soil carbon that took centuries to accumulate.',
    measure: 'Smoke haze blocks optical sensors for weeks, and burn scars change the spectral signal long after the fire.',
    detect: 'NASA FIRMS active-fire hotspots (72 h clusters), shown on the map.', sources: [],
  },
  earthquake: {
    title: 'Earthquakes and tsunamis', sub: 'Ground shaking, landslides, coastal inundation',
    carbon: 'Shaking itself rarely kills trees, but the landslides and tsunamis it triggers strip vegetation and soil carbon.',
    measure: 'Landslide scars and debris need fresh imagery; tsunami inundation salinises coastal soil and mangroves.',
    detect: 'BMKG and USGS earthquake feeds.', sources: [],
  },
}
export const GUIDE_ORDER = ['storm', 'flood', 'drought', 'disturbance', 'volcano', 'fire', 'earthquake']
