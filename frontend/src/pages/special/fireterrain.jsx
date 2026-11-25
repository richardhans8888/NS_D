import { useEffect, useMemo, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { Pause, Play } from 'lucide-react'
import { STYLE } from '../live/LiveMap'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* The fire's own land in 3D: real satellite imagery draped over real terrain, the trees, what burned, the NASA hotspots
   day by day, and where the fire front and the smoke are heading.
   Layers (all see-through PNGs made by Earth Engine for the scanned box, so they never expire):
     after / before   Sentinel-2 pictures of the box after and before the fire
     trees            forest standing before the fire (Hansen tree cover >= 30 % + ESA WorldCover trees)
     burn             burn severity from dNBR, USGS classes
   Hotspots: [lon, lat, day, K]. The spread arrow is a straight-line forecast: the daily centre of the hotspots,
   fitted over the days, carried one more day ahead. The smoke arrow is the wind of the CO2 drift model. */

const DEM = { type: 'raster-dem', tiles: ['https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png'], encoding: 'terrarium', tileSize: 256, maxzoom: 14 }
const EMPTY = { type: 'FeatureCollection', features: [] }
export const SEV_COL = { Low: '#ffd166', 'Moderate-low': '#ff9f43', 'Moderate-high': '#ff4d3d', High: '#a3001b' }
const DIRS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']
const compass = (b) => DIRS[Math.round((((b % 360) + 360) % 360) / 22.5) % 16]
const KX = (lat) => 111.32 * Math.cos((lat * Math.PI) / 180)
const dShort = (s) => new Date(s + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

function style() {
  const s = JSON.parse(JSON.stringify(STYLE))
  s.sources.dem = DEM
  s.sources.hs = { ...DEM }
  s.layers = [
    { id: 'bg', type: 'background', paint: { 'background-color': '#0b0b0b' } },
    { id: 'imagery', type: 'raster', source: 'imagery', paint: { 'raster-saturation': 0.08, 'raster-contrast': 0.06 } },
    { id: 'hill', type: 'hillshade', source: 'hs', paint: { 'hillshade-exaggeration': 0.35, 'hillshade-shadow-color': '#000', 'hillshade-highlight-color': '#fff', 'hillshade-accent-color': '#000' } },
  ]
  return s
}

/** Daily centre of the hotspots, a weighted straight-line fit over the days, and one day ahead. */
export function spreadOf(pts) {
  if (!pts?.length) return null
  const days = [...new Set(pts.map((p) => p[2]))].sort()
  const t0 = Date.parse(days[0])
  const C = days.map((d) => {
    const ps = pts.filter((p) => p[2] === d)
    return { d, t: (Date.parse(d) - t0) / 864e5, x: ps.reduce((a, p) => a + p[0], 0) / ps.length, y: ps.reduce((a, p) => a + p[1], 0) / ps.length, n: ps.length }
  })
  const last = C[C.length - 1]
  const out = { days: C, first: days[0], last: last.d, n: pts.length }
  if (C.length < 2) return out
  const W = C.reduce((a, c) => a + c.n, 0), mt = C.reduce((a, c) => a + c.n * c.t, 0) / W
  const mx = C.reduce((a, c) => a + c.n * c.x, 0) / W, my = C.reduce((a, c) => a + c.n * c.y, 0) / W
  const stt = C.reduce((a, c) => a + c.n * (c.t - mt) ** 2, 0) || 1
  const vx = C.reduce((a, c) => a + c.n * (c.t - mt) * (c.x - mx), 0) / stt, vy = C.reduce((a, c) => a + c.n * (c.t - mt) * (c.y - my), 0) / stt
  const kx = KX(last.y), ky = 110.57
  const speed = Math.hypot(vx * kx, vy * ky), bearing = ((Math.atan2(vx * kx, vy * ky) * 180) / Math.PI + 360) % 360
  return { ...out, vx, vy, speed, bearing, dir: compass(bearing), moving: speed >= 0.3, from: [last.x, last.y], to: [last.x + vx, last.y + vy] }
}

function arrow(from, to, widthKm, lat) {
  const kx = KX(lat), ky = 110.57
  const dx = (to[0] - from[0]) * kx, dy = (to[1] - from[1]) * ky, L = Math.hypot(dx, dy) || 1
  const ux = dx / L, uy = dy / L, h = Math.min(L * 0.35, widthKm * 2.6), w = widthKm
  const P = (x, y) => [from[0] + x / kx, from[1] + y / ky]
  const bx = dx - ux * h, by = dy - uy * h
  return {
    type: 'Feature', properties: {},
    geometry: { type: 'Polygon', coordinates: [[P(-uy * w * 0.45, ux * w * 0.45), P(bx - uy * w * 0.45, by + ux * w * 0.45), P(bx - uy * w * 1.3, by + ux * w * 1.3), P(dx, dy),
      P(bx + uy * w * 1.3, by - ux * w * 1.3), P(bx + uy * w * 0.45, by - ux * w * 0.45), P(uy * w * 0.45, -ux * w * 0.45), P(-uy * w * 0.45, ux * w * 0.45)]] },
  }
}

export default function FireTerrain({ fire, a, scanning }) {
  const el = useRef(null), map = useRef(null), [ready, setReady] = useState(false)
  const [view, setView] = useState('after')
  const [on, setOn] = useState({ trees: true, burn: true, hot: true, spread: true })
  const [orbit, setOrbit] = useState(true)
  const orbitRef = useRef(true); orbitRef.current = orbit
  const box = a?.box || fire.bbox || [fire.lon - 0.1, fire.lat - 0.08, fire.lon + 0.1, fire.lat + 0.08]
  const ov = a?.overlays || {}
  const pts = useMemo(() => a?.hotspot_points || [], [a])
  const sp = useMemo(() => spreadOf(pts), [pts])
  const frames = a?.plume?.frames || []
  const wind = frames.find((f) => f.h === 12) || frames[2] || null
  const corners = [[box[0], box[3]], [box[2], box[3]], [box[2], box[1]], [box[0], box[1]]]
  const widthKm = Math.max(0.35, ((box[2] - box[0]) * KX(fire.lat)) / 28)

  // ---------------------------------------------------------------- map
  useEffect(() => {
    const mp = new maplibregl.Map({ container: el.current, pixelRatio: maxDpr(), style: style(), center: [fire.lon, fire.lat], zoom: 11, pitch: 62, bearing: -20, maxPitch: 75,
      attributionControl: { compact: true }, preserveDrawingBuffer: true })
    map.current = mp
    const ro = new ResizeObserver(() => mp.resize()); ro.observe(el.current)
    mp.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'bottom-right')
    mp.on('load', () => {
      try { mp.setTerrain({ source: 'dem', exaggeration: 1.8 }) } catch { /* terrain tiles unavailable: flat imagery */ }
      try { mp.setSky?.({ 'sky-color': '#0b0b0b', 'horizon-color': '#2a1a12', 'fog-color': '#120c09', 'sky-horizon-blend': 0.6, 'horizon-fog-blend': 0.7, 'fog-ground-blend': 0.6 }) } catch { /* older style spec */ }
      for (const k of ['before', 'after', 'trees', 'burn']) {
        mp.addSource('ov-' + k, { type: 'image', url: 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7', coordinates: corners })
        mp.addLayer({ id: 'ov-' + k, type: 'raster', source: 'ov-' + k, paint: { 'raster-opacity': 0, 'raster-fade-duration': 0, 'raster-resampling': 'linear' } })
      }
      mp.addSource('foot', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'foot', type: 'line', source: 'foot', paint: { 'line-color': '#ffffff', 'line-width': 1.4, 'line-dasharray': [2, 2], 'line-opacity': 0.85 } })
      mp.addSource('scan', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'scan', type: 'fill', source: 'scan', paint: { 'fill-color': '#ff6a3d', 'fill-opacity': 0.22 } })
      mp.addSource('smoke', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'smoke', type: 'fill', source: 'smoke', paint: { 'fill-color': '#e8e8e8', 'fill-opacity': 0.55 } })
      mp.addSource('spread', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'spread', type: 'fill', source: 'spread', paint: { 'fill-color': '#ff3d00', 'fill-opacity': 0.85 } })
      mp.addSource('ghost', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'ghost', type: 'circle', source: 'ghost', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, 2, 13, 6], 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#ffd166', 'circle-stroke-width': 1.2, 'circle-stroke-opacity': 0.8 } })
      mp.addSource('hot', { type: 'geojson', data: EMPTY })
      mp.addLayer({ id: 'hot-glow', type: 'circle', source: 'hot', filter: ['==', ['get', 'newest'], 1], paint: { 'circle-radius': 10, 'circle-color': '#ffb000', 'circle-opacity': 0.35, 'circle-blur': 1 } })
      mp.addLayer({ id: 'hot', type: 'circle', source: 'hot', paint: {
        'circle-radius': ['interpolate', ['linear'], ['zoom'], 8, 2.2, 13, 6.5],
        'circle-color': ['interpolate', ['linear'], ['get', 'age'], 0, '#ffe066', 0.35, '#ff7a00', 0.7, '#e03000', 1, '#6b1606'],
        'circle-stroke-color': '#000', 'circle-stroke-width': 0.5, 'circle-opacity': 0.95 } })
      setReady(true)
    })
    const stop = () => setOrbit(false)
    mp.on('mousedown', stop); mp.on('touchstart', stop); mp.on('wheel', stop)
    let raf, t = 0
    const tick = () => {
      t += 1
      if (mp.isStyleLoaded() && !isEco()) {
        if (orbitRef.current && !mp.isMoving()) mp.setBearing(mp.getBearing() + 0.09)   // half the frames, same speed
        if (mp.getLayer('hot-glow')) mp.setPaintProperty('hot-glow', 'circle-radius', 8 + 7 * (0.5 + 0.5 * Math.sin(t / 7)))
      }
      raf = frame(tick, el.current)
    }
    raf = frame(tick, el.current)
    return () => { cancelFrame(raf); ro.disconnect(); mp.remove() }
  }, [fire.id])

  // fly to the box
  useEffect(() => {
    const mp = map.current; if (!mp || !ready) return
    const cam = mp.cameraForBounds([[box[0], box[1]], [box[2], box[3]]], { padding: 30, pitch: 0, bearing: 0 })
    if (cam) mp.flyTo({ center: cam.center, zoom: cam.zoom + 0.5, pitch: 62, bearing: mp.getBearing(), duration: 1800 })
  }, [ready, fire.id, box.join(',')])

  // pictures
  useEffect(() => {
    const mp = map.current; if (!mp || !ready) return
    for (const k of ['before', 'after', 'trees', 'burn']) {
      const src = mp.getSource('ov-' + k)
      const url = ov[k]
      if (url) { src.updateImage({ url, coordinates: corners }) }
      const vis = !!url && (k === 'before' ? view === 'before' : k === 'after' ? view === 'after' : k === 'trees' ? on.trees : on.burn && view !== 'before')
      mp.setPaintProperty('ov-' + k, 'raster-opacity', vis ? (k === 'trees' ? 0.32 : k === 'burn' ? 0.72 : 1) : 0)
    }
  }, [ready, ov.before, ov.after, ov.trees, ov.burn, view, on.trees, on.burn, box.join(',')])

  // footprint, hotspots, spread, smoke
  useEffect(() => {
    const mp = map.current; if (!mp || !ready) return
    mp.getSource('foot').setData(fire.geometry ? { type: 'Feature', geometry: fire.geometry, properties: {} } : EMPTY)
    const days = sp?.days || [], nd = Math.max(1, days.length - 1), idx = Object.fromEntries(days.map((d, i) => [d.d, i]))
    const show = on.hot && view !== 'before'
    mp.getSource('hot').setData(show ? { type: 'FeatureCollection', features: pts.map((p) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [p[0], p[1]] },
      properties: { age: days.length > 1 ? 1 - idx[p[2]] / nd : 0, newest: idx[p[2]] === days.length - 1 ? 1 : 0 } })) } : EMPTY)
    const go = on.spread && sp?.moving && view !== 'before'
    mp.getSource('spread').setData(go ? arrow(days[0] ? [days[0].x, days[0].y] : sp.from, sp.to, widthKm, fire.lat) : EMPTY)
    mp.getSource('ghost').setData(go ? { type: 'FeatureCollection', features: pts.filter((p) => p[2] === sp.last).map((p) => ({ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [p[0] + sp.vx, p[1] + sp.vy] } })) } : EMPTY)
    if (on.spread && wind && view !== 'before') {
      const L = Math.min(0.45 * (box[2] - box[0]) * KX(fire.lat), (wind.dist_km || 10)), b = ((wind.bearing || 0) * Math.PI) / 180
      const c = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
      mp.getSource('smoke').setData(arrow(c, [c[0] + (L * Math.sin(b)) / KX(fire.lat), c[1] + (L * Math.cos(b)) / 110.57], widthKm * 0.7, fire.lat))
    } else mp.getSource('smoke').setData(EMPTY)
  }, [ready, pts, sp, on.hot, on.spread, view, wind?.bearing, fire.geometry])

  // scanner sweeping the box while the scan runs
  useEffect(() => {
    const mp = map.current; if (!mp || !ready) return
    if (!scanning) { mp.getSource('scan').setData(EMPTY); return }
    let raf, t0 = performance.now()
    const tick = (t) => {
      const f = ((t - t0) / 3200) % 1, w = (box[2] - box[0]) * 0.08, x = box[0] + f * (box[2] - box[0] + w) - w
      mp.getSource('scan')?.setData({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[x, box[1]], [x + w, box[1]], [x + w, box[3]], [x, box[3]], [x, box[1]]]] } })
      raf = frame(tick, el.current)
    }
    raf = frame(tick, el.current)
    return () => cancelFrame(raf)
  }, [ready, scanning, box.join(',')])

  const hasAfter = !!ov.after, hasBefore = !!ov.before
  const T = (k, label, dot) => <button className={'ft-t' + (on[k] ? ' on' : '')} onClick={() => setOn((o) => ({ ...o, [k]: !o[k] }))}><i style={{ background: dot }} />{label}</button>
  return (
    <div className="ft">
      <div ref={el} className="ft-map" />
      <div className="ft-bar">
        <div className="ft-seg">
          <button className={view === 'base' ? 'on' : ''} onClick={() => setView('base')}>MAP</button>
          <button className={view === 'before' ? 'on' : ''} disabled={!hasBefore} onClick={() => setView('before')}>BEFORE</button>
          <button className={view === 'after' ? 'on' : ''} disabled={!hasAfter} onClick={() => setView('after')}>AFTER</button>
        </div>
        {T('trees', 'TREES', '#1fbf5a')}{T('burn', 'BURNED', '#ff4d3d')}{T('hot', 'HOTSPOTS', '#ffb000')}{T('spread', 'SPREAD', '#fff')}
        <button className="ft-t" onClick={() => setOrbit((o) => !o)}>{orbit ? <Pause size={11} /> : <Play size={11} />}ORBIT</button>
      </div>
      <div className="ft-read">
        {sp?.days?.length ? (
          <>
            <div className="ft-days"><span>HOTSPOTS BY DAY</span><i /><small>{dShort(sp.first)}</small><small>{dShort(sp.last)}</small></div>
            {sp.moving
              ? <p><b>Front moving {sp.dir}</b> · {sp.speed.toFixed(1)} km/day over {sp.days.length} days. Hollow rings: where it reaches in 24 h if it keeps going.</p>
              : <p><b>{sp.days.length > 1 ? 'Front not moving clearly' : 'One day of hotspots'}</b> · {sp.n} hotspots{wind ? `; if it spreads, most likely downwind (${wind.toward})` : ''}.</p>}
            {wind && <p><b>Smoke → {wind.toward}</b> · {Math.round(wind.dist_km)} km in 12 h</p>}
          </>
        ) : <p>{scanning ? 'Scanning: the satellite pictures, burn map and hotspots appear here.' : 'Imagery © Esri · terrain AWS · press Scan for the burn map'}</p>}
      </div>
    </div>
  )
}
