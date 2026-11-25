import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'

const COLORS = { forest: '#1f7a3f', mangrove: '#0f766e', vegetated: '#9bc53d', water: '#2f6fdf', land: '#a0703a' }
const EMPTY = { type: 'FeatureCollection', features: [] }

const STYLE = {
  version: 8,
  sources: {
    imagery: { type: 'raster', tileSize: 256, maxzoom: 19,
      tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
      attribution: 'Imagery © Esri, Maxar, Earthstar Geographics · Analysis: Google Earth Engine' },
    labels: { type: 'raster', tileSize: 256, maxzoom: 19,
      tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'] },
  },
  layers: [
    { id: 'imagery', type: 'raster', source: 'imagery' },
    { id: 'labels', type: 'raster', source: 'labels', paint: { 'raster-opacity': 0.8 } },
  ],
}

export function bbox(geometry) {
  const polys = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  const pts = polys.flatMap((p) => p[0])
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  return [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]]
}

export default function MapView({ geometry, patches, activeClass, selectedPatch, drawing, onDrawDone, onDrawCancel,
  onPatchClick, eeLayers, fitKey, fitBoost = 0, onReady, padLeft = 440, padRight = 60, scanning = false, reveal = 0, unitTypes = null,
  changes = null, changeReveal = 0, changeOn = true, selectedChange = null, onChangeClick, imageOverlays = null }) {
  const [box, setBox] = useState(null)       // screen-space box of the area being scanned
  const [beam, setBeam] = useState(null)     // 0..1 position of the reveal sweep
  const [chgMode, setChgMode] = useState(false) // second sweep: before/after change
  const el = useRef(null)
  const map = useRef(null)
  const ready = useRef(false)
  const draft = useRef([])
  const cb = useRef({})
  cb.current = { onDrawDone, onDrawCancel, onPatchClick, onChangeClick, drawing }
  const lastChg = useRef(0)

  useEffect(() => {
    const m = new maplibregl.Map({ container: el.current, style: STYLE, center: [118, -2.5], zoom: 4.2, attributionControl: { compact: true } })
    map.current = m
    m.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'bottom-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right')
    const init = () => {
      if (ready.current) return
      m.addSource('patches', { type: 'geojson', data: EMPTY })
      m.addSource('area', { type: 'geojson', data: EMPTY })
      m.addSource('draft', { type: 'geojson', data: EMPTY })
      m.addSource('change', { type: 'geojson', data: EMPTY })
      const color = ['coalesce', ['get', 'tcolor'], ['match', ['get', 'class'], ...Object.entries(COLORS).flat(), '#999']]
      m.addLayer({ id: 'patches-fill', type: 'fill', source: 'patches', paint: { 'fill-color': ['case', ['get', 'green'], color, '#0b1410'], 'fill-opacity': ['case', ['get', 'sel'], 0.6, ['get', 'green'], 0.42, 0.45] } })
      m.addLayer({ id: 'patches-line', type: 'line', source: 'patches', paint: { 'line-color': ['case', ['get', 'green'], color, 'rgba(255,255,255,0.25)'], 'line-width': ['case', ['get', 'sel'], 2.6, ['get', 'green'], 1.4, 0.8] } })
      m.addLayer({ id: 'patches-glow', type: 'line', source: 'patches', filter: ['boolean', false], paint: { 'line-color': '#b6ffe0', 'line-width': 3, 'line-blur': 2.5 } })
      m.addLayer({ id: 'area-fill', type: 'fill', source: 'area', paint: { 'fill-color': '#ffffff', 'fill-opacity': 0.08 } })
      m.addLayer({ id: 'change-fill', type: 'fill', source: 'change', paint: { 'fill-color': ['get', 'color'], 'fill-opacity': ['case', ['get', 'sel'], 0.78, ['get', 'affected'], 0.55, 0.22] } })
      m.addLayer({ id: 'change-halo', type: 'line', source: 'change', paint: { 'line-color': '#04100b', 'line-width': 4.5, 'line-opacity': 0.55, 'line-blur': 1 } })
      m.addLayer({ id: 'change-line', type: 'line', source: 'change', paint: { 'line-color': ['case', ['get', 'sel'], '#ffffff', ['get', 'color']], 'line-width': ['case', ['get', 'sel'], 2.6, 1.4] } })
      m.addLayer({ id: 'change-glow', type: 'line', source: 'change', filter: ['boolean', false], paint: { 'line-color': '#ffd7b0', 'line-width': 4, 'line-blur': 3 } })
      m.addLayer({ id: 'area-halo', type: 'line', source: 'area', paint: { 'line-color': '#000', 'line-width': 5, 'line-opacity': 0.25, 'line-blur': 2 } })
      m.addLayer({ id: 'area-line', type: 'line', source: 'area', paint: { 'line-color': '#ffffff', 'line-width': 2.2 } })
      m.addLayer({ id: 'draft-line', type: 'line', source: 'draft', filter: ['==', '$type', 'LineString'], paint: { 'line-color': '#fff', 'line-width': 2, 'line-dasharray': [2, 1.5] } })
      m.addLayer({ id: 'draft-pts', type: 'circle', source: 'draft', filter: ['==', '$type', 'Point'], paint: { 'circle-radius': 5, 'circle-color': '#fff', 'circle-stroke-color': '#3ee0a1', 'circle-stroke-width': 2 } })
      m.on('click', 'change-fill', (e) => { if (!cb.current.drawing && e.features?.[0] && cb.current.onChangeClick) { lastChg.current = Date.now(); cb.current.onChangeClick(e.features[0].properties.id) } })
      m.on('mouseenter', 'change-fill', () => { if (!cb.current.drawing) m.getCanvas().style.cursor = 'pointer' })
      m.on('mouseleave', 'change-fill', () => { if (!cb.current.drawing) m.getCanvas().style.cursor = '' })
      m.on('click', 'patches-fill', (e) => { if (Date.now() - lastChg.current < 80) return; if (!cb.current.drawing && e.features?.[0]) cb.current.onPatchClick?.(e.features[0].properties.id) })
      m.on('mouseenter', 'patches-fill', () => { if (!cb.current.drawing) m.getCanvas().style.cursor = 'pointer' })
      m.on('mouseleave', 'patches-fill', () => { if (!cb.current.drawing) m.getCanvas().style.cursor = '' })
      ready.current = true
      m.fire('nc-ready')
      onReady?.(m)
    }
    m.once('style.load', init)
    m.once('load', init)
    return () => m.remove()
  }, [])

  const whenReady = (fn) => {
    const m = map.current
    if (!m) return
    if (ready.current) fn(m)
    else m.once('nc-ready', () => fn(m))
  }

  // project area
  useEffect(() => whenReady((m) => m.getSource('area').setData(geometry ? { type: 'Feature', geometry, properties: {} } : EMPTY)), [geometry])

  // patches
  useEffect(() => whenReady((m) => {
    const fs = (patches || []).filter((p) => !activeClass || p.class === activeClass)
      .map((p) => {
        const green = p.green !== false && ['forest', 'mangrove', 'vegetated'].includes(p.class)
        const props = { id: p.id, class: p.class, green, sel: p.id === selectedPatch, cx: p.centroid?.[0] ?? 0 }
        if (green && unitTypes?.[p.id]) props.tcolor = unitTypes[p.id].color
        return { type: 'Feature', geometry: p.geometry, properties: props }
      })
    m.getSource('patches').setData({ type: 'FeatureCollection', features: fs })
  }), [patches, activeClass, selectedPatch, unitTypes])

  // ---- scan animation: box follows the map while scanning or revealing
  const scanBounds = () => {
    if (geometry) return bbox(geometry)
    const ps = patches || []
    if (!ps.length) return null
    return bbox({ type: 'MultiPolygon', coordinates: ps.flatMap((p) => (p.geometry.type === 'Polygon' ? [p.geometry.coordinates] : p.geometry.coordinates)) })
  }
  useEffect(() => {
    if (!scanning && beam == null) { setBox(null); return }
    const m = map.current
    if (!m) return
    const upd = () => {
      const b = scanBounds() || (() => { const v = m.getBounds(); return [[v.getWest(), v.getSouth()], [v.getEast(), v.getNorth()]] })()
      const a = m.project(b[0]), c = m.project(b[1])
      setBox({ left: Math.min(a.x, c.x), top: Math.min(a.y, c.y), width: Math.abs(c.x - a.x), height: Math.abs(c.y - a.y) })
    }
    upd(); m.on('move', upd)
    return () => m.off('move', upd)
  }, [scanning, beam == null, geometry])

  // ---- one single sweep, west -> east.
  // While the model runs the beam advances and slows down (it never restarts);
  // when results arrive it carries on to the far edge and the green units land behind it.
  const fRef = useRef(null), rafRef = useRef(0), phase = useRef(null)
  const setF = (f) => { fRef.current = f; setBeam(f) }
  const clearFilters = (m) => { m.setFilter('patches-fill', null); m.setFilter('patches-line', null); m.setFilter('patches-glow', ['boolean', false]) }

  useEffect(() => {
    if (!scanning) {
      if (phase.current !== 'scan') return
      // detection ended without results (error): fade the beam out
      const t = setTimeout(() => { if (phase.current === 'scan') { cancelAnimationFrame(rafRef.current); phase.current = null; setF(null); whenReady(clearFilters) } }, 1200)
      return () => clearTimeout(t)
    }
    phase.current = 'scan'
    whenReady((m) => { m.setFilter('patches-fill', ['boolean', false]); m.setFilter('patches-line', ['boolean', false]) })
    let t0
    const step = (t) => {
      if (phase.current !== 'scan') return
      t0 = t0 || t
      setF(0.86 * (1 - Math.exp(-(t - t0) / 2200)))
      rafRef.current = requestAnimationFrame(step)
    }
    setF(0)
    rafRef.current = requestAnimationFrame(step)
  }, [scanning])

  useEffect(() => {
    if (!reveal || !patches?.length) return
    cancelAnimationFrame(rafRef.current)
    phase.current = 'reveal'
    const f0 = fRef.current ?? 0
    const DUR = 700 + 1500 * (1 - f0)
    let t0
    whenReady((m) => {
      const b = scanBounds()
      if (!b) { clearFilters(m); setF(null); return }
      const [w, e] = [b[0][0], b[1][0]]
      const step = (t) => {
        if (phase.current !== 'reveal') return
        t0 = t0 || t
        const k = Math.min(1, (t - t0) / DUR)
        const ease = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2
        const lon = w + (e - w) * ease                 // results land behind the beam
        const band = (e - w) * 0.08
        m.setFilter('patches-fill', ['<=', ['get', 'cx'], lon])
        m.setFilter('patches-line', ['<=', ['get', 'cx'], lon])
        m.setFilter('patches-glow', ['all', ['<=', ['get', 'cx'], lon], ['>', ['get', 'cx'], lon - band], ['get', 'green']])
        setF(f0 + (1 - f0) * ease)
        if (k < 1) rafRef.current = requestAnimationFrame(step)
        else { clearFilters(m); phase.current = null; setTimeout(() => setF(null), 300) }
      }
      rafRef.current = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(rafRef.current)
  }, [reveal])

  // ---- CNN prediction overlays (PNG images with geographic bounds)
  useEffect(() => whenReady((m) => {
    m.getStyle().layers.filter((l) => l.id.startsWith('cnn-img-')).forEach((l) => { m.removeLayer(l.id); m.removeSource(l.id) })
    ;(imageOverlays || []).forEach((o, i) => {
      const [w, s, e, n] = o.bounds
      const id = `cnn-img-${i}`
      m.addSource(id, { type: 'image', url: o.png, coordinates: [[w, n], [e, n], [e, s], [w, s]] })
      m.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': 0.88, 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } }, 'area-fill')
    })
  }), [imageOverlays])

  // ---- before / after change patches
  useEffect(() => whenReady((m) => {
    const fs = (changes || []).map((p) => ({ type: 'Feature', geometry: p.geometry,
      properties: { id: p.id, color: p.color, affected: !!p.affected, sel: p.id === selectedChange, cx: p.centroid?.[0] ?? 0 } }))
    m.getSource('change').setData({ type: 'FeatureCollection', features: fs })
    for (const l of ['change-fill', 'change-halo', 'change-line', 'change-glow']) m.setLayoutProperty(l, 'visibility', changeOn ? 'visible' : 'none')
  }), [changes, selectedChange, changeOn])

  // second sweep once the change map arrives: affected parts land behind an amber beam
  useEffect(() => {
    if (!changeReveal || !changes?.length) return
    let cancelled = false, raf = 0, wait = 0
    const go = () => whenReady((m) => {
      if (cancelled) return
      if (phase.current) { wait = setTimeout(go, 200); return }      // let the green reveal finish first
      const b = scanBounds()
      if (!b) return
      phase.current = 'change'
      setChgMode(true)
      const [w, e] = [b[0][0], b[1][0]]
      const DUR = 1900
      let t0
      m.setFilter('change-fill', ['boolean', false]); m.setFilter('change-line', ['boolean', false]); m.setFilter('change-halo', ['boolean', false])
      const step = (t) => {
        if (cancelled || phase.current !== 'change') return
        t0 = t0 || t
        const k = Math.min(1, (t - t0) / DUR)
        const ease = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2
        const lon = w + (e - w) * ease, band = (e - w) * 0.1
        m.setFilter('change-fill', ['<=', ['get', 'cx'], lon])
        m.setFilter('change-line', ['<=', ['get', 'cx'], lon]); m.setFilter('change-halo', ['<=', ['get', 'cx'], lon])
        m.setFilter('change-glow', ['all', ['<=', ['get', 'cx'], lon], ['>', ['get', 'cx'], lon - band], ['get', 'affected']])
        setF(ease)
        if (k < 1) raf = requestAnimationFrame(step)
        else {
          m.setFilter('change-fill', null); m.setFilter('change-line', null); m.setFilter('change-halo', null); m.setFilter('change-glow', ['boolean', false])
          phase.current = null
          setTimeout(() => { setF(null); setChgMode(false) }, 300)
        }
      }
      raf = requestAnimationFrame(step)
    })
    go()
    return () => { cancelled = true; clearTimeout(wait); cancelAnimationFrame(raf); if (phase.current === 'change') { phase.current = null; setF(null); setChgMode(false); whenReady((m) => { m.setFilter('change-fill', null); m.setFilter('change-line', null); m.setFilter('change-halo', null); m.setFilter('change-glow', ['boolean', false]) }) } }
  }, [changeReveal])

  // fit: frame the project area between the side panels. Re-run with a new fitKey ('My area' button).
  const fitArea = useRef(null)
  fitArea.current = (boost = fitBoost) => {
    if (!geometry) return
    whenReady((m) => {
      const W = m.getContainer().clientWidth
      // keep the whole area clear of the side panels (the disaster panel on the right is ~440 px), but never squeeze the view shut
      const opts = { padding: { top: 80, bottom: 60, left: Math.min(padLeft + 40, W * 0.36), right: Math.min(padRight, W * 0.3) }, maxZoom: 16 }
      // an area opened from a disaster: frame it, then go a little closer so the event itself fills the view
      const cam = boost ? m.cameraForBounds(bbox(geometry), opts) : null
      if (cam) m.easeTo({ center: cam.center, zoom: Math.min(16, cam.zoom + boost), bearing: 0, pitch: 0, duration: 1300, essential: true })
      else m.fitBounds(bbox(geometry), { ...opts, bearing: 0, pitch: 0, duration: 900 })
    })
  }
  useEffect(() => { if (fitKey) fitArea.current() }, [fitKey])

  // Earth Engine raster layers
  useEffect(() => whenReady((m) => {
    const want = new Map((eeLayers || []).filter((l) => l.on && l.url).map((l) => [`ee-${l.key}`, l]))
    m.getStyle().layers.filter((l) => l.id.startsWith('ee-') && !want.has(l.id)).forEach((l) => { m.removeLayer(l.id); m.removeSource(l.id) })
    for (const [id, l] of want) {
      if (!m.getSource(id)) {
        m.addSource(id, { type: 'raster', tiles: [l.url], tileSize: 256 })
        m.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': l.opacity ?? 0.85 } }, 'patches-fill')
      } else m.setPaintProperty(id, 'raster-opacity', l.opacity ?? 0.85)
    }
  }), [eeLayers])

  // drawing
  useEffect(() => {
    const m = map.current
    if (!m) return
    const render = (cursor) => {
      const pts = draft.current
      const line = cursor ? [...pts, cursor] : pts
      const fs = pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: p }, properties: {} }))
      if (line.length > 1) fs.push({ type: 'Feature', geometry: { type: 'LineString', coordinates: pts.length > 2 ? [...line, pts[0]] : line }, properties: {} })
      m.getSource('draft')?.setData({ type: 'FeatureCollection', features: fs })
    }
    const finish = () => {
      // a double-click also fires two clicks: drop repeated vertices
      const pts = draft.current.filter((p, i, a) => i === 0 || Math.abs(p[0] - a[i - 1][0]) + Math.abs(p[1] - a[i - 1][1]) > 1e-7)
      draft.current = []
      render()
      if (pts.length >= 3) cb.current.onDrawDone?.({ type: 'Polygon', coordinates: [[...pts, pts[0]]] })
      else cb.current.onDrawCancel?.()
    }
    const click = (e) => {
      const p = [e.lngLat.lng, e.lngLat.lat]
      const pts = draft.current
      if (pts.length >= 3) {
        const a = m.project(pts[0]), b = m.project(p)
        if (Math.hypot(a.x - b.x, a.y - b.y) < 12) return finish()
      }
      draft.current = [...pts, p]
      render()
    }
    const move = (e) => draft.current.length && render([e.lngLat.lng, e.lngLat.lat])
    const dbl = (e) => { e.preventDefault(); finish() }
    const key = (e) => { if (e.key === 'Escape') { draft.current = []; render(); cb.current.onDrawCancel?.() } if (e.key === 'Enter') finish() }
    if (drawing) {
      m.doubleClickZoom.disable()
      m.getCanvas().style.cursor = 'crosshair'
      m.on('click', click); m.on('mousemove', move); m.on('dblclick', dbl)
      window.addEventListener('keydown', key)
    }
    return () => {
      m.off('click', click); m.off('mousemove', move); m.off('dblclick', dbl)
      window.removeEventListener('keydown', key)
      m.getCanvas().style.cursor = ''
      m.doubleClickZoom.enable()
    }
  }, [drawing])

  return (
    <>
      <div ref={el} className="map" />
      {box && (scanning || beam != null) && (
        <div className={'scan-box' + (beam == null ? ' out' : '') + (chgMode ? ' chg' : '')} style={box}>
          <i className="scan-grid" />
          <i className="scan-corners" />
          {beam != null && <i className="scan-done" style={{ width: `${beam * 100}%` }} />}
          {beam != null && <i className="scan-beam" style={{ left: `${beam * 100}%` }} />}
        </div>
      )}
    </>
  )
}
