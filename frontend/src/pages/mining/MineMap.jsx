import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'

const STYLE = {
  version: 8,
  sources: {
    shade: { type: 'raster', tileSize: 256, maxzoom: 16, tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Elevation/World_Hillshade_Dark/MapServer/tile/{z}/{y}/{x}'],
      attribution: 'Relief © Esri · Catalogues: USGS, NASA EONET, NASA FIRMS' },
    base: { type: 'raster', tileSize: 256, maxzoom: 16, tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}'] },
    labels: { type: 'raster', tileSize: 256, maxzoom: 16, tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}'] },
  },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#0b0f14' } },
    { id: 'base', type: 'raster', source: 'base', paint: { 'raster-opacity': 0.9 } },
    { id: 'shade', type: 'raster', source: 'shade', paint: { 'raster-opacity': 0.55 } },
    { id: 'labels', type: 'raster', source: 'labels', paint: { 'raster-opacity': 0.75 } },
  ],
}
const EMPTY = { type: 'FeatureCollection', features: [] }
const boxPoly = (b) => ({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]], [b[0], b[1]]]] } })

export default function MineMap({ events, colorOf, bbox, sel, setSel, selecting, setSelecting, heat, focus, onPick, hoverExt, onReady, cells }) {
  const el = useRef(null)
  const map = useRef(null)
  const ready = useRef(false)
  const handles = useRef([])
  const ripple = useRef(null)
  const cb = useRef({})
  cb.current = { events, onPick, setSel, selecting, setSelecting }
  const [tip, setTip] = useState(null)

  useEffect(() => {
    const m = new maplibregl.Map({ container: el.current, style: STYLE, center: [118, -2.5], zoom: 4, dragRotate: false, attributionControl: { compact: true } })
    map.current = m
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    const init = () => {
      if (ready.current) return
      m.addSource('ev', { type: 'geojson', data: EMPTY })
      m.addSource('sel', { type: 'geojson', data: EMPTY })
      m.addSource('cells', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'cells-fill', type: 'fill', source: 'cells', paint: { 'fill-color': ['get', 'c'], 'fill-opacity': 0.6 } })
      m.addLayer({ id: 'cells-line', type: 'line', source: 'cells', paint: { 'line-color': 'rgba(255,255,255,.18)', 'line-width': 0.5 } })
      m.addLayer({ id: 'heat', type: 'heatmap', source: 'ev', layout: { visibility: 'none' }, paint: {
        'heatmap-weight': ['interpolate', ['linear'], ['get', 'mag'], 3, 0.2, 8, 1], 'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 3, 10, 9, 30],
        'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'], 0, 'rgba(0,0,0,0)', 0.2, '#2f8cff', 0.45, '#2ee6c8', 0.7, '#ffcc33', 1, '#ff5a3c'], 'heatmap-opacity': 0.75 } })
      m.addLayer({ id: 'ev-glow', type: 'circle', source: 'ev', paint: { 'circle-radius': ['*', ['get', 'r'], 2.2], 'circle-color': ['get', 'c'], 'circle-opacity': 0.12, 'circle-blur': 1 } })
      m.addLayer({ id: 'ev', type: 'circle', source: 'ev', paint: { 'circle-radius': ['get', 'r'], 'circle-color': ['get', 'c'], 'circle-opacity': ['case', ['get', 'in'], 0.92, 0.25], 'circle-stroke-color': 'rgba(0,0,0,.4)', 'circle-stroke-width': 0.4 } })
      m.addLayer({ id: 'sel-fill', type: 'fill', source: 'sel', paint: { 'fill-color': '#6ec8ff', 'fill-opacity': 0.05 } })
      m.addLayer({ id: 'sel-line', type: 'line', source: 'sel', paint: { 'line-color': '#9fd8ff', 'line-width': 1.4, 'line-dasharray': [3, 2] } })
      m.on('mousemove', 'ev', (e) => {
        const f = e.features?.[0]
        if (!f) return
        m.getCanvas().style.cursor = 'pointer'
        const ev = cb.current.events[f.properties.i]
        setTip({ ev, x: e.point.x, y: e.point.y })
      })
      m.on('mouseleave', 'ev', () => { m.getCanvas().style.cursor = ''; setTip(null) })
      m.on('click', 'ev', (e) => { const f = e.features?.[0]; if (f && !cb.current.selecting) cb.current.onPick?.(cb.current.events[f.properties.i]) })
      ready.current = true
      m.fire('nc-ready')
      onReady?.(m)
    }
    m.once('style.load', init); m.once('load', init)
    return () => m.remove()
  }, [])

  const whenReady = (fn) => { const m = map.current; if (!m) return; if (ready.current) fn(m); else m.once('nc-ready', () => fn(m)) }

  // data
  useEffect(() => whenReady((m) => {
    const inSel = (e) => !sel || (e.lon >= sel[0] && e.lon <= sel[2] && e.lat >= sel[1] && e.lat <= sel[3])
    m.getSource('ev').setData({ type: 'FeatureCollection', features: events.map((e, i) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [e.lon, e.lat] },
      properties: { i, c: colorOf(e), r: Math.max(2, ((e.type === 'earthquake' ? e.mag : 4.2) ?? 4) * 1.6 - 4.2), mag: e.mag ?? 4, in: inSel(e) } })) })
  }), [events, colorOf, sel])

  useEffect(() => whenReady((m) => {
    m.setLayoutProperty('heat', 'visibility', heat ? 'visible' : 'none')
    m.setPaintProperty('ev', 'circle-opacity', heat ? ['case', ['get', 'in'], 0.35, 0.1] : ['case', ['get', 'in'], 0.92, 0.25])
  }), [heat])

  // research grid cells coloured by the chosen variable
  useEffect(() => whenReady((m) => {
    m.getSource('cells').setData(cells ? { type: 'FeatureCollection', features: cells.map((c) => ({ ...boxPoly(c.bbox), properties: { c: c.color } })) } : EMPTY)
  }), [cells])

  // frame the query area
  useEffect(() => { if (bbox) whenReady((m) => m.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding: 30, duration: 900 })) }, [bbox?.join(',')])

  // selection box + A/B/C/D handles
  useEffect(() => whenReady((m) => {
    m.getSource('sel').setData(sel ? boxPoly(sel) : EMPTY)
    handles.current.forEach((h) => h.remove()); handles.current = []
    if (!sel) return
    const corners = [[sel[0], sel[3], 'A'], [sel[2], sel[3], 'B'], [sel[2], sel[1], 'C'], [sel[0], sel[1], 'D']]
    corners.forEach(([lon, lat, k], idx) => {
      const d = document.createElement('div'); d.className = 'mh'; d.textContent = k
      const mk = new maplibregl.Marker({ element: d, draggable: true }).setLngLat([lon, lat]).addTo(m)
      mk.on('dragend', () => {
        const p = mk.getLngLat(), b = [...sel]
        if (idx === 0) { b[0] = p.lng; b[3] = p.lat } else if (idx === 1) { b[2] = p.lng; b[3] = p.lat } else if (idx === 2) { b[2] = p.lng; b[1] = p.lat } else { b[0] = p.lng; b[1] = p.lat }
        cb.current.setSel([Math.min(b[0], b[2]), Math.min(b[1], b[3]), Math.max(b[0], b[2]), Math.max(b[1], b[3])])
      })
      handles.current.push(mk)
    })
  }), [sel?.join(',')])

  // drag a rectangle to select
  useEffect(() => {
    const m = map.current
    if (!m || !selecting) return
    m.dragPan.disable(); m.getCanvas().style.cursor = 'crosshair'
    let start = null
    const down = (e) => { start = e.lngLat }
    const move = (e) => { if (start) m.getSource('sel').setData(boxPoly([Math.min(start.lng, e.lngLat.lng), Math.min(start.lat, e.lngLat.lat), Math.max(start.lng, e.lngLat.lng), Math.max(start.lat, e.lngLat.lat)])) }
    const up = (e) => {
      if (!start) return
      const b = [Math.min(start.lng, e.lngLat.lng), Math.min(start.lat, e.lngLat.lat), Math.max(start.lng, e.lngLat.lng), Math.max(start.lat, e.lngLat.lat)]
      start = null
      if (b[2] - b[0] > 0.02 && b[3] - b[1] > 0.02) cb.current.setSel(b)
      cb.current.setSelecting(false)
    }
    m.on('mousedown', down); m.on('mousemove', move); m.on('mouseup', up)
    return () => { m.off('mousedown', down); m.off('mousemove', move); m.off('mouseup', up); m.dragPan.enable(); m.getCanvas().style.cursor = '' }
  }, [selecting])

  // ripple on the focused event (picked in the list, the 3D model or the map)
  const show = hoverExt || focus
  useEffect(() => whenReady((m) => {
    ripple.current?.remove(); ripple.current = null
    if (!show) return
    const d = document.createElement('div'); d.className = 'mripple'; d.innerHTML = '<i></i><i></i><i></i><b></b>'
    ripple.current = new maplibregl.Marker({ element: d }).setLngLat([show.lon, show.lat]).addTo(m)
  }), [show?.id])
  useEffect(() => { if (focus) whenReady((m) => m.easeTo({ center: [focus.lon, focus.lat], zoom: Math.max(m.getZoom(), 6), duration: 800 })) }, [focus?.id])

  return (
    <div className="mmap-wrap">
      <div ref={el} className="mmap" />
      {tip && (
        <div className="mtip" style={{ left: tip.x + 14, top: tip.y + 14 }}>
          <b>{tip.ev.type === 'earthquake' ? `M ${tip.ev.mag}` : tip.ev.title}</b>
          <span>{tip.ev.place || '—'}</span>
          <span className="mono">{tip.ev.lat.toFixed(4)}, {tip.ev.lon.toFixed(4)}</span>
          {tip.ev.depth_km != null && <span>Depth {tip.ev.depth_km} km</span>}
          <span>{tip.ev.time?.slice(0, 16).replace('T', ' ')} UTC{tip.ev.cluster >= 0 ? ` · cluster C${tip.ev.cluster + 1}` : ''}</span>
        </div>
      )}
    </div>
  )
}
