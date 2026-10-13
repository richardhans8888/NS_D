import maplibregl from 'maplibre-gl'

/* Draws an event footprint (from POST /api/footprint) on a MapLibre map.
   Every source and layer is prefixed 'fp-' so the whole footprint can be cleared in one call. */

const PFX = 'fp-'
const ROMAN = { 2: 'II', 3: 'III', 4: 'IV', 5: 'V', 6: 'VI', 7: 'VII', 8: 'VIII', 9: 'IX', 10: 'X' }
const MMI_WORD = { 3: 'weak', 4: 'light', 5: 'moderate', 6: 'strong', 7: 'very strong', 8: 'severe', 9: 'violent', 10: 'extreme' }
let marks = []
let pulse = null

export function clearFootprint(map) {
  if (!map || !map.getStyle()) return
  if (pulse) { clearInterval(pulse); pulse = null }
  marks.forEach((m) => m.remove()); marks = []
  for (const l of [...(map.getStyle().layers || [])].reverse()) if (l.id.startsWith(PFX)) map.removeLayer(l.id)
  for (const s of Object.keys(map.getStyle().sources || {})) if (s.startsWith(PFX)) map.removeSource(s)
}

export function drawFootprint(map, fp, hidden = new Set()) {
  clearFootprint(map)
  if (!map || !fp?.layers) return
  const glow = []
  // rasters first so vector outlines sit on top
  const order = [...fp.layers].sort((a, b) => (a.kind === 'raster' ? 0 : a.kind === 'plume' ? 1 : 2) - (b.kind === 'raster' ? 0 : b.kind === 'plume' ? 1 : 2))
  for (const L of order) {
    if (hidden.has(L.id)) continue
    const sid = PFX + L.id
    if (L.kind === 'raster') {
      map.addSource(sid, { type: 'raster', tiles: [L.tiles], tileSize: 256 })
      map.addLayer({ id: sid, type: 'raster', source: sid, paint: { 'raster-opacity': L.opacity ?? 0.8, 'raster-fade-duration': 200 } })
      continue
    }
    if (!L.data) continue
    map.addSource(sid, { type: 'geojson', data: L.data })
    if (L.kind === 'fill') {
      map.addLayer({ id: sid + '-f', type: 'fill', source: sid, paint: { 'fill-color': L.color, 'fill-opacity': L.opacity ?? 0.5 } })
      map.addLayer({ id: sid + '-l', type: 'line', source: sid, paint: { 'line-color': L.color, 'line-width': 1.2, 'line-opacity': 0.95 } })
      if (L.glow) {
        map.addLayer({ id: sid + '-g', type: 'line', source: sid, paint: { 'line-color': L.color, 'line-width': 9, 'line-blur': 7, 'line-opacity': 0.6 } }, sid + '-f')
        glow.push(sid + '-g')
      }
    } else if (L.kind === 'line') {
      map.addLayer({ id: sid + '-l', type: 'line', source: sid, paint: { 'line-color': L.color, 'line-width': 2, ...(L.dash ? { 'line-dasharray': [2, 1.5] } : {}) } })
      map.addLayer({ id: sid + '-f', type: 'fill', source: sid, paint: { 'fill-color': L.color, 'fill-opacity': 0.06 } }, sid + '-l')
    } else if (L.kind === 'point') {
      map.addLayer({ id: sid + '-c', type: 'circle', source: sid, paint: {
        'circle-color': L.color, 'circle-opacity': 0.9, 'circle-stroke-color': '#3a0a00', 'circle-stroke-width': 0.6,
        'circle-radius': ['interpolate', ['linear'], ['coalesce', ['get', 'frp'], 0], 0, 2.5, 50, 5, 300, 9] } })
    } else if (L.kind === 'mmi') {
      map.addLayer({ id: sid + '-f', type: 'fill', source: sid, filter: ['==', ['geometry-type'], 'Polygon'], paint: { 'fill-color': ['get', 'color'], 'fill-opacity': 0.1 } })
      map.addLayer({ id: sid + '-g', type: 'line', source: sid, paint: { 'line-color': ['get', 'color'], 'line-width': 7, 'line-blur': 6, 'line-opacity': 0.35 } })
      map.addLayer({ id: sid + '-l', type: 'line', source: sid, paint: { 'line-color': ['get', 'color'], 'line-width': 2.2, 'line-opacity': 1, ...(L.estimated ? { 'line-dasharray': [3, 2] } : {}) } })
      // label each intensity level once, at its northernmost point
      const seen = new Set()
      for (const f of L.data.features || []) {
        const v = Math.round(f.properties?.mmi || 0)
        if (!v || seen.has(v)) continue
        seen.add(v)
        let top = null
        const walk = (c) => { if (typeof c[0] === 'number') { if (!top || c[1] > top[1]) top = c } else c.forEach(walk) }
        walk(f.geometry.coordinates)
        if (!top) continue
        const d = document.createElement('div')
        d.className = 'fp-mmi'
        d.style.setProperty('--c', f.properties.color || '#fdae61')
        d.innerHTML = `<b>${ROMAN[v] || v}</b><span>${MMI_WORD[v] || ''}</span>`
        marks.push(new maplibregl.Marker({ element: d, anchor: 'bottom' }).setLngLat(top).addTo(map))
      }
    } else if (L.kind === 'plume') {
      map.addLayer({ id: sid + '-f', type: 'fill', source: sid, filter: ['==', ['get', 'kind'], 'plume'], paint: { 'fill-color': L.color, 'fill-opacity': 0.14 } })
      map.addLayer({ id: sid + '-o', type: 'line', source: sid, filter: ['==', ['get', 'kind'], 'plume'], paint: { 'line-color': L.color, 'line-width': 1, 'line-opacity': 0.5, 'line-dasharray': [1, 2] } })
      map.addLayer({ id: sid + '-a', type: 'line', source: sid, filter: ['==', ['get', 'kind'], 'axis'], paint: { 'line-color': L.color, 'line-width': 1.6, 'line-opacity': 0.85, 'line-dasharray': [3, 2] } })
      map.addLayer({ id: sid + '-h', type: 'fill', source: sid, filter: ['==', ['get', 'kind'], 'arrow'], paint: { 'fill-color': L.color, 'fill-opacity': 0.55 } })
    }
  }
  // travel-time marks on the plume
  if (!hidden.has('plume')) {
    for (const m of fp.marks || []) {
      const d = document.createElement('div')
      d.className = 'fp-mark'
      d.innerHTML = `<b>${m.h} h</b><span>${m.km} km${m.place ? ' · ' + m.place : ''}</span>`
      marks.push(new maplibregl.Marker({ element: d, anchor: 'left', offset: [6, 0] }).setLngLat(m.at).addTo(map))
    }
  }
  // "burning now" breathes so it reads as live
  if (glow.length) {
    let t = 0
    pulse = setInterval(() => {
      t += 0.25
      const o = 0.35 + 0.35 * (1 + Math.sin(t)) / 2
      for (const id of glow) if (map.getLayer(id)) map.setPaintProperty(id, 'line-opacity', o)
    }, 120)
  }
}

export function fitFootprint(map, fp, padding) {
  const b = fp?.bounds
  if (!map || !b) return
  map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding, duration: 1200, maxZoom: 12.5, essential: true })
}
