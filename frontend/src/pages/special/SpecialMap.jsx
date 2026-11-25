import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { renderToStaticMarkup } from 'react-dom/server'
import { HAZARD, HazardIcon } from '../../components/hazards'
import { STYLE, IDN_BOUNDS, circle, FitControl } from '../live/LiveMap'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

const EMPTY = { type: 'FeatureCollection', features: [] }
const LOCK = [[89.5, -15.5], [146.5, 10.5]]        // the map cannot leave Indonesia when lock is on

/* The home page's map (same imagery, Indonesia outline and dim), for the Fire carbon and Palm trees pages.
   rasters: [{ id, url, opacity, visible }]   Earth Engine tile layers, drawn in order (opacity changes fade)
   ring:    { lon, lat, km }                    dashed outline of the area being measured
   discs:   [{ id, lon, lat, km, color }]       filled circles (fire size)
   outline: GeoJSON geometry                    highlighted footprint (selected fire)
   markers: [{ id, lon, lat, type, title, place, color?, tier? }]  clickable icons
   lock:    keep the view on Indonesia (no panning away, no zooming out past the country)
   focus:   { bbox, key } zoom onto this box (the burned area) whenever key changes
   scan:    { bbox } an animated scanner sweeping the box while the scan runs
   plume:   { cells, points, track } where the CO2 is at one hour of the drift model */
export default function SpecialMap({ rasters = [], ring = null, discs = [], outline = null, markers = [], selected, onSelect, onClick,
  labels = true, fitKey = 0, padBottom = 260, onMap, accent = '#3ee0a1', clickable = false, lock = false, focus = null, scan = null, plume = null, onFocused, tone = 'green' }) {
  const el = useRef(null)
  const map = useRef(null)
  const ready = useRef(false)
  const [m, setM] = useState(null)
  const urls = useRef({})
  const mk = useRef({})
  const clickRef = useRef(onClick)
  clickRef.current = onClick
  const selRef = useRef(onSelect)
  selRef.current = onSelect
  const onFocusedRef = useRef(onFocused)
  onFocusedRef.current = onFocused
  const fitRef = useRef(() => {})
  const locked = useRef(false)

  useEffect(() => {
    const mp = new maplibregl.Map({ container: el.current, pixelRatio: maxDpr(), style: STYLE, center: [118, -2.5], zoom: 4, attributionControl: { compact: true },
      dragRotate: false, renderWorldCopies: !lock, preserveDrawingBuffer: true, ...(lock ? { maxBounds: LOCK } : {}) })
    map.current = mp
    mp.touchZoomRotate.disableRotation()
    mp.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    mp.addControl(new FitControl(() => fitRef.current(), 'Show all of Indonesia'), 'bottom-right')
    const init = () => {
      if (ready.current) return
      mp.addSource('discs', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'discs-fill', type: 'fill', source: 'discs', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': 0.3 } })
      mp.addLayer({ id: 'discs-line', type: 'line', source: 'discs', paint: { 'line-color': ['get', 'color'], 'line-width': 1.2, 'line-opacity': 0.75 } })
      // CO2 plume: concentration cells, drifting parcels and the path of the plume centre
      mp.addSource('plume', { type: 'geojson', data: EMPTY })
      const fire = tone === 'fire', palm = tone === 'palm'
      mp.addLayer({ id: 'plume-fill', type: 'fill', source: 'plume', paint: { 'fill-color': fire ? ['interpolate', ['linear'], ['get', 'r'], 0, '#ffffff', 0.5, '#ffb38a', 1, '#ff6a3d'] : ['interpolate', ['linear'], ['get', 'r'], 0, '#7a5cff', 0.35, '#c04dff', 0.7, '#ff4d8d', 1, '#ffd166'], 'fill-opacity': ['interpolate', ['linear'], ['get', 'r'], 0, 0.1, 1, 0.5] } })
      mp.addSource('plume-pts', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'plume-pts', type: 'circle', source: 'plume-pts', paint: { 'circle-radius': 2.2, 'circle-color': ['case', ['==', ['get', 'up'], 1], fire ? '#ffffff' : '#e6dcff', '#ffb38a'], 'circle-opacity': 0.75, 'circle-blur': 0.4 } })
      mp.addSource('plume-track', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'plume-track', type: 'line', source: 'plume-track', layout: { 'line-cap': 'round' }, paint: { 'line-color': '#ffffff', 'line-width': 2.2, 'line-opacity': 0.85, 'line-dasharray': [0, 2, 2] } })
      // scanner over the burned area
      mp.addSource('scan', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'scan-band', type: 'fill', source: 'scan', filter: ['==', ['get', 'k'], 'band'], paint: { 'fill-color': '#ff6a3d', 'fill-opacity': 0.18 } })
      mp.addLayer({ id: 'scan-grid', type: 'line', source: 'scan', filter: ['==', ['get', 'k'], 'grid'], paint: { 'line-color': '#ffb38a', 'line-width': 0.6, 'line-opacity': 0.35 } })
      mp.addLayer({ id: 'scan-box', type: 'line', source: 'scan', filter: ['==', ['get', 'k'], 'box'], paint: { 'line-color': '#ff6a3d', 'line-width': 2, 'line-opacity': 0.95 } })
      mp.addLayer({ id: 'scan-glow', type: 'line', source: 'scan', filter: ['==', ['get', 'k'], 'line'], paint: { 'line-color': '#ff6a3d', 'line-width': 14, 'line-blur': 10, 'line-opacity': 0.8 } })
      mp.addLayer({ id: 'scan-line', type: 'line', source: 'scan', filter: ['==', ['get', 'k'], 'line'], paint: { 'line-color': '#fff1e6', 'line-width': 3, 'line-blur': 1.5 } })
      mp.addSource('outline', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'outline-line', type: 'line', source: 'outline', paint: { 'line-color': '#ffffff', 'line-width': 2, 'line-opacity': 0.9 } })
      mp.addSource('ring', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'ring-fill', type: 'fill', source: 'ring', paint: { 'fill-color': accent, 'fill-opacity': 0.07 } })
      mp.addLayer({ id: 'ring-line', type: 'line', source: 'ring', paint: { 'line-color': accent, 'line-width': 1.8, 'line-dasharray': [2, 2] } })
      mp.addSource('idn', { type: 'geojson', data: EMPTY })
      mp.addSource('idn-mask', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'idn-mask', type: 'fill', source: 'idn-mask', paint: { 'fill-color': fire ? '#000000' : '#020806', 'fill-opacity': lock ? 0.7 : 0.52 } }, 'discs-fill')
      mp.addLayer({ id: 'idn-glow', type: 'line', source: 'idn', paint: { 'line-color': fire ? '#ff6a3d' : palm ? '#d9bc85' : '#3ee0a1', 'line-width': 4, 'line-blur': 4, 'line-opacity': fire ? 0.2 : 0.16 } }, 'discs-fill')
      mp.addLayer({ id: 'idn-line', type: 'line', source: 'idn', paint: { 'line-color': fire ? '#ffffff' : palm ? '#f1e2bf' : '#9ff2cf', 'line-width': 0.8, 'line-opacity': fire ? 0.45 : 0.55 } }, 'discs-fill')
      if (fire && mp.getLayer('imagery')) {           // black and white satellite picture, so only the fire is in colour
        mp.setPaintProperty('imagery', 'raster-saturation', -1)
        mp.setPaintProperty('imagery', 'raster-contrast', 0.15)
        mp.setPaintProperty('imagery', 'raster-brightness-max', 0.7)
      }
      if (palm && mp.getLayer('imagery')) {           // warmer, a little brighter: the palms are what we look for in the picture
        mp.setPaintProperty('imagery', 'raster-saturation', -0.45)
        mp.setPaintProperty('imagery', 'raster-brightness-max', 0.55)
      }
      fetch('/geo/indonesia.json').then((r) => r.json()).then((f) => {
        mp.getSource('idn')?.setData(f)
        const holes = f.geometry.coordinates.map((p) => p[0].slice().reverse())
        mp.getSource('idn-mask')?.setData({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]], ...holes] } })
      }).catch(() => {})
      mp.on('click', (e) => clickRef.current?.(e.lngLat))
      ready.current = true
      setM(mp)
      onMap?.(mp)
    }
    mp.once('style.load', init)
    mp.once('load', init)
    return () => mp.remove()
  }, [])

  fitRef.current = () => {
    const mp = map.current
    if (!mp) return
    const w = mp.getContainer().clientWidth, h = mp.getContainer().clientHeight
    mp.stop()
    mp.fitBounds(IDN_BOUNDS, { padding: { left: Math.min(70, w * 0.05), right: Math.min(70, w * 0.05), top: Math.min(290, h * 0.3), bottom: Math.min(padBottom + 10, h * 0.3) }, duration: 1200, essential: true })
    if (lock && !locked.current) mp.once('moveend', () => { locked.current = true; mp.setMinZoom(Math.max(0, mp.getZoom() - 0.35)) })
  }
  useEffect(() => { if (m) fitRef.current() }, [m, fitKey])

  // Earth Engine tile layers, kept below the Indonesia dim so the sea stays quiet
  useEffect(() => {
    if (!m) return
    const want = new Set(rasters.filter((r) => r.url).map((r) => r.id))
    for (const id of Object.keys(urls.current)) {
      if (!want.has(id)) { if (m.getLayer('r-' + id)) m.removeLayer('r-' + id); if (m.getSource('r-' + id)) m.removeSource('r-' + id); delete urls.current[id] }
    }
    for (const r of rasters) {
      const sid = 'r-' + r.id
      if (!r.url) continue
      if (urls.current[r.id] && urls.current[r.id] !== r.url) { m.removeLayer(sid); m.removeSource(sid); delete urls.current[r.id] }
      if (!urls.current[r.id]) {
        m.addSource(sid, { type: 'raster', tiles: [r.url], tileSize: 256 })
        m.addLayer({ id: sid, type: 'raster', source: sid, layout: { visibility: r.visible === false ? 'none' : 'visible' },
          paint: { 'raster-opacity': 0, 'raster-opacity-transition': { duration: 650, delay: 0 }, 'raster-fade-duration': 250 } }, 'idn-mask')
        urls.current[r.id] = r.url
      }
      m.setLayoutProperty(sid, 'visibility', r.visible === false ? 'none' : 'visible')
      m.setPaintProperty(sid, 'raster-opacity', r.opacity ?? 0.9)
    }
  }, [m, rasters])

  useEffect(() => { if (m?.getLayer('labels')) m.setPaintProperty('labels', 'raster-opacity', labels ? 0.55 : 0) }, [m, labels])
  useEffect(() => { m?.getSource('ring')?.setData(ring ? { type: 'FeatureCollection', features: [circle(ring.lon, ring.lat, ring.km)] } : EMPTY) }, [m, ring?.lon, ring?.lat, ring?.km])
  useEffect(() => {
    m?.getSource('discs')?.setData({ type: 'FeatureCollection', features: discs.map((d) => ({ ...circle(d.lon, d.lat, Math.max(0.6, d.km), 48), properties: { color: d.color } })) })
  }, [m, discs])
  useEffect(() => { m?.getSource('outline')?.setData(outline ? { type: 'Feature', properties: {}, geometry: outline } : EMPTY) }, [m, outline])
  useEffect(() => { if (m) m.getCanvas().style.cursor = clickable ? 'crosshair' : '' }, [m, clickable])

  // zoom onto the burned area
  useEffect(() => {
    if (!m || !focus?.bbox) return
    const [w, s, e, n] = focus.bbox
    const pad = Math.max(0.04, (e - w) * 0.35, (n - s) * 0.35)
    const W = m.getContainer().clientWidth, H = m.getContainer().clientHeight
    m.stop()
    m.fitBounds([[w - pad, s - pad], [e + pad, n + pad]], { padding: { left: Math.min(520, W * 0.36), right: Math.min(430, W * 0.3), top: Math.min(140, H * 0.18), bottom: Math.min(padBottom, H * 0.3) }, duration: 1800, maxZoom: 13, essential: true })
    const k = focus.key
    m.once('moveend', () => onFocusedRef.current?.(k))
  }, [m, focus?.key])

  // the scanner: a glowing line sweeps back and forth across the box over a fine grid
  useEffect(() => {
    if (!m) return
    const src = m.getSource('scan')
    if (!scan?.bbox) { src?.setData(EMPTY); return }
    const [w, s, e, n] = scan.bbox
    const grid = []
    for (let i = 1; i < 12; i++) {
      const x = w + ((e - w) * i) / 12, y = s + ((n - s) * i) / 12
      grid.push({ type: 'Feature', properties: { k: 'grid' }, geometry: { type: 'LineString', coordinates: [[x, s], [x, n]] } })
      grid.push({ type: 'Feature', properties: { k: 'grid' }, geometry: { type: 'LineString', coordinates: [[w, y], [e, y]] } })
    }
    const box = { type: 'Feature', properties: { k: 'box' }, geometry: { type: 'LineString', coordinates: [[w, s], [e, s], [e, n], [w, n], [w, s]] } }
    let raf
    const t0 = performance.now()
    const tick = (t) => {
      const ph = ((t - t0) / 2200) % 2
      const p = ph < 1 ? ph : 2 - ph                     // there and back
      const x = w + (e - w) * p
      const x2 = Math.min(e, Math.max(w, x + (e - w) * 0.16 * (ph < 1 ? -1 : 1)))
      src?.setData({ type: 'FeatureCollection', features: [...grid, box,
        { type: 'Feature', properties: { k: 'band' }, geometry: { type: 'Polygon', coordinates: [[[Math.min(x, x2), s], [Math.max(x, x2), s], [Math.max(x, x2), n], [Math.min(x, x2), n], [Math.min(x, x2), s]]] } },
        { type: 'Feature', properties: { k: 'line' }, geometry: { type: 'LineString', coordinates: [[x, s], [x, n]] } }] })
      raf = frame(tick, el.current)
    }
    raf = frame(tick, el.current)
    return () => { cancelFrame(raf); src?.setData(EMPTY) }
  }, [m, scan?.bbox?.join(',')])

  // the CO2 plume at the chosen hour; the path of the plume centre is drawn with a moving dash
  useEffect(() => {
    if (!m) return
    const cells = plume?.cells?.features || []
    const peak = Math.max(1e-9, ...cells.map((f) => f.properties.ppm || 0))
    m.getSource('plume')?.setData({ type: 'FeatureCollection', features: cells.map((f) => ({ ...f, properties: { ...f.properties, r: Math.sqrt((f.properties.ppm || 0) / peak) } })) })
    m.getSource('plume-pts')?.setData({ type: 'FeatureCollection', features: (plume?.points || []).map(([x, y, up]) => ({ type: 'Feature', properties: { up }, geometry: { type: 'Point', coordinates: [x, y] } })) })
    m.getSource('plume-track')?.setData(plume?.track?.length > 1 ? { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: plume.track.map((p) => [p[0], p[1]]) } } : EMPTY)
  }, [m, plume])
  useEffect(() => {
    if (!m || !plume?.track) return
    const steps = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0], [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]]
    let i = 0
    const t = setInterval(() => { if (!isEco() && !document.hidden && m.getLayer('plume-track')) m.setPaintProperty('plume-track', 'line-dasharray', steps[i = (i + 1) % steps.length]) }, 140)
    return () => clearInterval(t)
  }, [m, !!plume?.track])


  // clickable icons (same look as the home page markers; colour and size can follow the fire's intensity)
  useEffect(() => {
    if (!m) return
    for (const x of Object.values(mk.current)) x.remove()
    mk.current = {}
    for (const e of markers) {
      const div = document.createElement('button')
      div.className = `mk sev${e.severity || 2}${e.tier ? ' tier' + e.tier : ''}`
      div.style.setProperty('--c', e.color || HAZARD[e.type]?.color || '#ccc')
      div.innerHTML = `<span class="ring"></span><span class="ring r2"></span><span class="core">${renderToStaticMarkup(<HazardIcon type={e.type} size={15} color="#08130e" stroke={2} />)}</span><span class="tip">${e.title}${e.place ? ' · ' + e.place : ''}</span>`
      div.onclick = (ev) => { ev.stopPropagation(); selRef.current?.(e.id) }
      mk.current[e.id] = new maplibregl.Marker({ element: div }).setLngLat([e.lon, e.lat]).addTo(m)
    }
  }, [m, markers])
  useEffect(() => {
    Object.entries(mk.current).forEach(([id, x]) => x.getElement().classList.toggle('on', id === selected))
  }, [selected, markers])

  return <div ref={el} className="live-map" />
}

/** Fly the map to a point, leaving room for the panels. */
export function flyTo(m, lon, lat, km = 10, padBottom = 260) {
  if (!m) return
  const w = m.getContainer().clientWidth, h = m.getContainer().clientHeight
  m.flyTo({ center: [lon, lat], zoom: Math.max(6.5, 11.6 - Math.log2(Math.max(1, km))), padding: { left: Math.min(520, w * 0.36), right: Math.min(420, w * 0.3), top: Math.min(200, h * 0.25), bottom: Math.min(padBottom, h * 0.3) }, duration: 1400, essential: true })
}
