// ============================================================
// STEP 1 — THE GO / NO-GO CHECK, 28 CASES
// Google Earth Engine Code Editor: code.earthengine.google.com
//
// Counts usable GEDI biomass footprints at every candidate site.
// This number decides which cases are viable. Run it first.
//
// IMPORTANT: 28 regions is a lot for one run. Use the BATCH setting
// below and run 1 batch at a time, or Earth Engine will time out.
// ============================================================

var BATCH = 1;          // run 1, then 2, then 3. Each does ~10 cases.
var BOX_KM = 40;        // half-width of each study box, in km

// ============================================================
// THE CASES
//
// type A = input corrupted, biomass UNCHANGED  -> false-alarm test
// type B = biomass GENUINELY changed           -> detection test
//
// NOTE: GEDI starts 2019-04-18. Cases with an event date before that
// have NO GEDI labels from before the event. Those are flagged
// 'preGEDI' and must use ESA CCI Biomass (100 m, annual) instead.
// ============================================================

var CASES = [

  // ---------- TYPE A — ash ----------
  {id:'A01', type:'A', name:'Anak Krakatau ashfall',
   lon:105.42, lat:-6.10, event:'2026-09-04', what:'volcanic ash on leaves'},
  {id:'A02', type:'A', name:'Merapi ashfall',
   lon:110.45, lat:-7.54, event:'2023-03-11', what:'volcanic ash on leaves'},
  {id:'A03', type:'A', name:'Semeru ashfall (outer zone)',
   lon:112.92, lat:-8.05, event:'2021-12-04', what:'volcanic ash on leaves'},
  {id:'A04', type:'A', name:'Sinabung ashfall',
   lon:98.39, lat:3.17, event:'2020-08-10', what:'volcanic ash on leaves'},
  {id:'A05', type:'A', name:'Lewotobi Laki-laki ashfall',
   lon:122.78, lat:-8.54, event:'2024-11-03', what:'volcanic ash on leaves'},

  // ---------- TYPE A — smoke haze ----------
  {id:'A06', type:'A', name:'Riau peat haze (outside scars)',
   lon:101.50, lat:0.50, event:'2019-09-15', what:'smoke blocks optical'},
  {id:'A07', type:'A', name:'South Sumatra haze (OKI)',
   lon:105.00, lat:-3.20, event:'2019-09-20', what:'smoke blocks optical'},
  {id:'A08', type:'A', name:'C. Kalimantan haze (Palangkaraya)',
   lon:113.90, lat:-2.20, event:'2023-10-05', what:'smoke blocks optical'},
  {id:'A09', type:'A', name:'W. Kalimantan haze (Ketapang)',
   lon:110.00, lat:-1.85, event:'2019-09-15', what:'smoke blocks optical'},

  // ---------- TYPE A — tidal inundation ----------
  {id:'A10', type:'A', name:'Mangrove tidal — Segara Anakan',
   lon:108.80, lat:-7.70, event:'continuous', what:'water under canopy'},
  {id:'A11', type:'A', name:'Mangrove tidal — Berau delta',
   lon:117.50, lat:2.10, event:'continuous', what:'water under canopy'},
  {id:'A12', type:'A', name:'Mangrove tidal — Bintuni Bay, Papua',
   lon:133.50, lat:-2.30, event:'continuous', what:'water under canopy'},

  // ---------- TYPE A — cloud and phenology ----------
  {id:'A13', type:'A', name:'Monsoon cloud — W. Papua interior',
   lon:132.50, lat:-2.00, event:'2023-01-15', what:'persistent cloud'},
  {id:'A14', type:'A', name:'Drought leaf-drop — Java teak (Cepu)',
   lon:111.55, lat:-7.15, event:'2023-09-01', what:'leaves fall, wood stays'},
  {id:'A15', type:'A', name:'Drought savanna — Sumba, NTT',
   lon:119.90, lat:-9.70, event:'2019-09-01', what:'seasonal browning'},
  {id:'A16', type:'A', name:'Drought savanna — Baluran, E. Java',
   lon:114.40, lat:-7.85, event:'2023-09-01', what:'seasonal browning'},

  // ---------- TYPE B — volcanic destruction ----------
  {id:'B01', type:'B', name:'Semeru pyroclastic flow',
   lon:112.93, lat:-8.13, event:'2021-12-04', what:'vegetation destroyed'},
  {id:'B02', type:'B', name:'Sunda Strait tsunami', preGEDI:true,
   lon:105.60, lat:-6.40, event:'2018-12-22', what:'coastal forest destroyed'},

  // ---------- TYPE B — fire ----------
  {id:'B03', type:'B', name:'Peat fire burn scar — OKI',
   lon:105.20, lat:-3.40, event:'2019-09-20', what:'combustion loss'},
  {id:'B04', type:'B', name:'Peat fire burn scar — C. Kalimantan',
   lon:114.20, lat:-2.45, event:'2023-10-05', what:'combustion loss'},

  // ---------- TYPE B — land conversion ----------
  {id:'B05', type:'B', name:'Oil palm conversion — Riau',
   lon:101.80, lat:0.20, event:'ongoing', what:'clear-cut'},
  {id:'B06', type:'B', name:'Oil palm conversion — C. Kalimantan',
   lon:113.00, lat:-2.50, event:'ongoing', what:'clear-cut'},
  {id:'B07', type:'B', name:'Mangrove to aquaculture — Demak',
   lon:110.60, lat:-6.90, event:'ongoing', what:'mangrove cleared'},
  {id:'B08', type:'B', name:'Nickel mining — Morowali, Sulawesi',
   lon:121.90, lat:-2.60, event:'ongoing', what:'forest stripped'},
  {id:'B09', type:'B', name:'Forest conversion — Merauke, Papua',
   lon:140.30, lat:-8.00, event:'ongoing', what:'clear-cut'},

  // ---------- TYPE B — geohazard ----------
  {id:'B10', type:'B', name:'Palu earthquake landslides', preGEDI:true,
   lon:119.90, lat:-0.90, event:'2018-09-28', what:'vegetation stripped'},
  {id:'B11', type:'B', name:'Cianjur earthquake landslides',
   lon:107.10, lat:-6.80, event:'2022-11-21', what:'vegetation stripped'},
  {id:'B12', type:'B', name:'Cyclone Seroja windthrow — Lembata',
   lon:123.40, lat:-8.40, event:'2021-04-04', what:'windthrow + flooding'}
];

// ============================================================
// GEDI L4A — footprint above-ground biomass density, Mg/ha
// ============================================================

var gedi = ee.ImageCollection('LARSE/GEDI/GEDI04_A_002_MONTHLY');

function clean(img) {
  return img.updateMask(img.select('l4_quality_flag').eq(1))
            .updateMask(img.select('degrade_flag').eq(0))
            .select('agbd');
}

var GEDI_START = '2019-04-18';
var GEDI_END   = '2025-07-09';

var gediAll = gedi.filterDate(GEDI_START, GEDI_END).map(clean);

// ============================================================
// COUNT
// ============================================================

var perBatch = Math.ceil(CASES.length / 3);
var lo = (BATCH - 1) * perBatch;
var hi = Math.min(lo + perBatch, CASES.length);

print('=== GEDI FOOTPRINT COUNT — batch ' + BATCH + ' of 3 ===');
print('Cases ' + (lo + 1) + ' to ' + hi + ' of ' + CASES.length);
print('Box: ' + (BOX_KM * 2) + ' x ' + (BOX_KM * 2) + ' km around each point');
print('---');

for (var i = lo; i < hi; i++) {
  var c = CASES[i];
  var aoi = ee.Geometry.Point([c.lon, c.lat]).buffer(BOX_KM * 1000).bounds();

  var stack = gediAll.filterBounds(aoi);

  // count of valid 25 m observations, summed over the box
  var n = stack.count().rename('n').reduceRegion({
    reducer: ee.Reducer.sum(),
    geometry: aoi,
    scale: 25,
    maxPixels: 1e10,
    bestEffort: true
  }).get('n');

  var agbd = stack.mean().reduceRegion({
    reducer: ee.Reducer.mean(),
    geometry: aoi,
    scale: 100,
    maxPixels: 1e9,
    bestEffort: true
  }).get('agbd');

  print(c.id + ' [' + c.type + '] ' + c.name, {
    'event': c.event,
    'mechanism': c.what,
    'approx footprints': n,
    'mean AGBD Mg/ha': agbd,
    'pre-GEDI event': c.preGEDI ? 'YES — use ESA CCI instead' : 'no'
  });
}

// ============================================================
// ESA CCI BIOMASS — the fallback label source
// Covers 2005-2012 and 2015-2024 at 100 m, so it works for the
// two pre-GEDI cases (B02 tsunami 2018, B10 Palu 2018).
// ============================================================

print('---');
print('ESA CCI Biomass availability check (fallback labels)');
print('Catalog: projects/sat-io/open-datasets/ESA/ESA_CCI_AGB_100m');
print('If the asset below errors, search the GEE Community Catalog');
print('for "ESA CCI Global Forest Above Ground Biomass".');

// ============================================================
// MAP — see where the cases are
// ============================================================

Map.setCenter(115, -3, 5);
Map.addLayer(gediAll.mean(),
  {min: 0, max: 400, palette: ['#8B5A2B', '#E8C547', '#9FD356', '#15803D']},
  'GEDI mean AGBD (Mg/ha)');

var feats = CASES.map(function(c) {
  return ee.Feature(
    ee.Geometry.Point([c.lon, c.lat]).buffer(BOX_KM * 1000).bounds(),
    {id: c.id, name: c.name, type: c.type});
});
var fc = ee.FeatureCollection(feats);

Map.addLayer(ee.Image().paint(fc.filter(ee.Filter.eq('type', 'A')), 0, 2),
  {palette: '2563EB'}, 'Type A — false-alarm tests');
Map.addLayer(ee.Image().paint(fc.filter(ee.Filter.eq('type', 'B')), 0, 2),
  {palette: 'DC2626'}, 'Type B — real loss tests');

// ============================================================
// HOW TO READ THE RESULT
//
//   > 50,000 footprints   excellent. Use this case
//   5,000 - 50,000        workable. Expect wider confidence intervals
//   1,000 - 5,000         tight. Enlarge BOX_KM to 60 or 80 and re-run
//   < 1,000               drop the case, or use ESA CCI labels
//
// SANITY CHECK the mean AGBD:
//   Indonesian lowland rainforest   ~200-400 Mg/ha
//   Mangrove                        ~100-250 Mg/ha
//   Savanna / teak                  ~20-80  Mg/ha
//   If a forest site reads 5, or 2000, the filtering is wrong.
//
// WHAT TO DO NEXT
//   Rank the cases by footprint count. Pick FOUR to implement:
//   one ash, one haze, one tidal, one clear-cut. Keep the rest as
//   a stated candidate pool in the paper — it shows you chose
//   deliberately rather than taking whatever was convenient.
//
// CAVEATS WORTH WRITING DOWN NOW
//   1. Event dates here are approximate. Verify each against PVMBG /
//      MAGMA Indonesia, BNPB, or the Smithsonian GVP before using it.
//   2. GEDI was in storage on the ISS from Mar 2023 to Apr 2024.
//      Cases dated in that window have no GEDI coverage at the event.
//   3. GEDI samples along ISS orbit tracks, so coverage is striped,
//      not wall-to-wall. Footprint counts vary a lot between
//      neighbouring boxes for that reason alone.
// ============================================================
