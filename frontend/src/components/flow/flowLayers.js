import maplibregl from 'maplibre-gl'
import { raiseFire } from '../footprint/fpLayers'

/* Draws the carbon-flow prediction (POST /api/carbonflow) on the analysis map.
   view 'hours': where the released CO2 is at the chosen hour (density cells, parcels, plume-centre track, cities underneath).
   view 'years': where the slow release from decaying wood drifts (rose of directions, tonnes in the first year).
   Every source and layer id starts with 'cf-'. */

const P = 'cf-'
const EMPTY = { type: 'FeatureCollection', features: [] }
let marks = []

const kt = (t) => (t == null ? '—' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt` : t >= 1e3 ? `${(t / 1e3).toFixed(t >= 1e5 ? 0 : 1)} kt` : `${Math.round(t)} t`)

export function clearFlow(map) {
  marks.forEach((m) => m.remove()); marks = []
  if (!map || !map.getStyle()) return
  for (const l of [...(map.getStyle().layers || [])].reverse()) if (l.id.startsWith(P)) map.removeLayer(l.id)
  for (const s of Object.keys(map.getStyle().sources || {})) if (s.startsWith(P)) map.removeSource(s)
}

function ensure(map) {
  if (map.getSource(P + 'cells')) return
  for (const s of ['cells', 'pts', 'track', 'trackdone', 'src', 'rose', 'link']) map.addSource(P + s, { type: 'geojson', data: EMPTY })
  map.addLayer({ id: P + 'rose-f', type: 'fill', source: P + 'rose', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['get', 'op'] } })
  map.addLayer({ id: P + 'rose-l', type: 'line', source: P + 'rose', paint: { 'line-color': '#cbbcff', 'line-width': 1, 'line-opacity': 0.8 } })
  map.addLayer({ id: P + 'cells-f', type: 'fill', source: P + 'cells', maxzoom: 10, paint: {
    'fill-color': ['interpolate', ['linear'], ['get', 'r'], 0, '#ddd3ff', 0.2, '#b9a6ff', 0.4, '#9478ff', 0.65, '#7352f2', 0.85, '#5733cc', 1, '#3d1e96'],
    'fill-opacity': ['interpolate', ['linear'], ['get', 'r'], 0.05, 0.1, 0.2, 0.28, 1, 0.62] }, filter: ['>=', ['get', 'r'], 0.05] })
  map.addLayer({ id: P + 'cells-l', type: 'line', source: P + 'cells', maxzoom: 10, filter: ['>=', ['get', 'r'], 0.05], paint: { 'line-color': '#d9ccff', 'line-width': 0.4, 'line-opacity': 0.15 } })
  map.addLayer({ id: P + 'link', type: 'line', source: P + 'link', paint: { 'line-color': '#ffd9b0', 'line-width': 1, 'line-opacity': 0.35, 'line-dasharray': [1, 2] } })
  map.addLayer({ id: P + 'track', type: 'line', source: P + 'track', paint: { 'line-color': '#ffffff', 'line-width': 1.4, 'line-opacity': 0.35, 'line-dasharray': [2, 2] } })
  map.addLayer({ id: P + 'trackdone-halo', type: 'line', source: P + 'trackdone', paint: { 'line-color': '#000', 'line-width': 6, 'line-opacity': 0.35, 'line-blur': 2 } })
  map.addLayer({ id: P + 'trackdone', type: 'line', source: P + 'trackdone', paint: { 'line-color': '#e4dcff', 'line-width': 3 } })
  map.addLayer({ id: P + 'pts', type: 'circle', source: P + 'pts', maxzoom: 10, paint: {
    'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 1.6, 9, 3], 'circle-color': ['case', ['==', ['get', 'lv'], 1], '#a58bff', '#e4dcff'],
    'circle-opacity': 0.85, 'circle-stroke-width': 0 } })
  map.addLayer({ id: P + 'src-glow', type: 'circle', source: P + 'src', paint: { 'circle-radius': ['*', ['get', 'r'], 1.8], 'circle-color': ['get', 'color'], 'circle-opacity': 0.25, 'circle-blur': 0.8 } })
  map.addLayer({ id: P + 'src', type: 'circle', source: P + 'src', paint: {
    'circle-radius': ['get', 'r'], 'circle-color': ['get', 'color'], 'circle-opacity': 0.9, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.2 } })
}

function fc(features) { return { type: 'FeatureCollection', features } }
function pt(c, props = {}) { return { type: 'Feature', geometry: { type: 'Point', coordinates: c }, properties: props } }

function dest(lon, lat, brg, km) {
  const R = 6371, d = km / R, b = (brg * Math.PI) / 180, p1 = (lat * Math.PI) / 180, l1 = (lon * Math.PI) / 180
  const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(b))
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2))
  return [(l2 * 180) / Math.PI, (p2 * 180) / Math.PI]
}

function mark(map, at, html, cls, anchor = 'left', offset = [8, 0]) {
  const d = document.createElement('div')
  d.className = cls
  d.innerHTML = html
  marks.push(new maplibregl.Marker({ element: d, anchor, offset }).setLngLat(at).addTo(map))
}

export function drawFlow(map, flow, { hourIndex = 4, view = 'hours' } = {}) {
  if (!map || !map.getStyle() || !flow?.ok) { clearFlow(map); return }
  ensure(map)
  raiseFire(map)
  marks.forEach((m) => m.remove()); marks = []
  const tr = flow.transport
  const set = (s, d) => map.getSource(P + s)?.setData(d)

  // sources: every affected patch, sized by the carbon it releases
  const maxK = Math.max(1, ...flow.patches.map((p) => p.burned_t + p.dead_t))
  set('src', fc(flow.patches.filter((p) => p.centroid).map((p) => pt(p.centroid, { color: p.color, r: 4 + 14 * Math.sqrt((p.burned_t + p.dead_t) / maxK) }))))
  flow.patches.filter((p) => p.centroid).slice(0, 1).forEach((p) => {
    mark(map, p.centroid, `<b>${p.label}</b><span>${p.burned_t > 0 ? kt(p.burned_t) + ' CO₂ now · ' : ''}${kt(p.dead_t)} rotting</span>`, 'cf-src-mark', 'right', [-12, 0])
  })

  if (view === 'years' || !tr) {
    set('cells', EMPTY); set('pts', EMPTY); set('track', EMPTY); set('trackdone', EMPTY); set('link', EMPTY)
    const r = flow.drift
    if (r) {
      const [lon, lat] = flow.centre
      const maxS = Math.max(...r.sectors.map((s) => s.share), 1e-6)
      const span = Math.max(30, Math.min(220, (flow.bounds[2] - flow.bounds[0]) * 111 * 0.35))
      const petals = r.sectors.map((s) => {
        const len = span * (0.15 + 0.85 * (s.share / maxS))
        const ring = [[lon, lat], ...[-10, -5, 0, 5, 10].map((o) => dest(lon, lat, s.toward_deg + o, len)), [lon, lat]]
        return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [ring] },
          properties: { color: s.toward === r.prevailing_toward ? '#8f7bff' : '#6250d6', op: 0.25 + 0.5 * (s.share / maxS) } }
      })
      set('rose', fc(petals))
      r.sectors.filter((s) => s.share >= maxS * 0.55).forEach((s) => {
        mark(map, dest(lon, lat, s.toward_deg, span * (0.15 + 0.85 * (s.share / maxS)) * 1.08),
          `<b>${s.toward} · ${Math.round(s.share * 100)}%</b><span>${kt(s.t_year1)} CO₂ in year 1</span>`, 'cf-rose-mark', 'center', [0, 0])
      })
    } else set('rose', EMPTY)
    return
  }
  set('rose', EMPTY)
  const f = tr.frames[Math.min(hourIndex, tr.frames.length - 1)]
  const peak = Math.max(1e-6, ...tr.frames.map((x) => x.peak_ppm || 0))
  set('cells', fc((f.cells?.features || []).map((c) => ({ ...c, properties: { ...c.properties, r: Math.min(1, Math.sqrt(c.properties.ppm / peak)) } }))))
  set('pts', fc((f.points || []).map(([x, y, lv]) => pt([x, y], { lv }))))
  set('track', { type: 'Feature', geometry: { type: 'LineString', coordinates: tr.track.map((p) => [p[0], p[1]]) }, properties: {} })
  const done = tr.track.filter((p) => p[2] <= f.h).map((p) => [p[0], p[1]])
  set('trackdone', done.length > 1 ? { type: 'Feature', geometry: { type: 'LineString', coordinates: done }, properties: {} } : EMPTY)
  set('link', f.centre ? { type: 'Feature', geometry: { type: 'LineString', coordinates: [flow.centre, f.centre] }, properties: {} } : EMPTY)
  // travel-time marks along the centre track
  for (const fr of tr.frames) {
    if (!fr.centre || fr.h > f.h || fr.h === f.h) continue
    if ([24, 48].includes(fr.h)) mark(map, fr.centre, `<b>${fr.h} h</b>`, 'cf-tick', 'center', [0, 0])
  }
  if (f.centre) {
    mark(map, f.centre, `<b>${f.h} h · ${Math.round(f.dist_km)} km ${f.toward}</b><span>${kt(f.mass_t)} CO₂ in the air · +${f.peak_ppm.toFixed(2)} ppm peak</span>`, 'cf-centre-mark')
  }
  for (const c of (f.cities || []).slice(0, 4)) {
    mark(map, [c.lon, c.lat], `<b>${c.name}</b><span>${kt(c.t)} overhead</span>`, 'cf-city-mark', 'bottom', [0, -6])
  }
}

export function fitFlow(map, flow, padding) {
  const b = flow?.bounds
  if (!map || !b) return
  map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding, duration: 1100, maxZoom: 11 })
}
