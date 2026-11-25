import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { renderToStaticMarkup } from 'react-dom/server'
import { HAZARD, HazardIcon } from '../../components/hazards'
import WindRain from './WindRain'
import { drawFootprint, clearFootprint, fitFootprint } from '../../components/footprint/fpLayers'

export const STYLE = {
  version: 8,
  sources: {
    imagery: { type: 'raster', tileSize: 256, maxzoom: 19,
      tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
      attribution: 'Imagery © Esri, Maxar · Feeds: BMKG, USGS, GDACS, NASA EONET & FIRMS, Smithsonian GVP · Google Earth Engine' },
    labels: { type: 'raster', tileSize: 256, maxzoom: 19,
      tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}'] },
  },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#04100b' } },
    { id: 'imagery', type: 'raster', source: 'imagery', paint: { 'raster-brightness-max': 0.62, 'raster-saturation': -0.35, 'raster-contrast': 0.08 } },
    { id: 'labels', type: 'raster', source: 'labels', paint: { 'raster-opacity': 0.55 } },
  ],
}

export function circle(lon, lat, km, n = 72) {
  const pts = []
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * 2 * Math.PI
    pts.push([lon + (km / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.cos(a), lat + (km / 110.574) * Math.sin(a)])
  }
  return { type: 'Feature', geometry: { type: 'Polygon', coordinates: [pts] }, properties: {} }
}

export const IDN_BOUNDS = [[95.0, -11.0], [141.0, 6.1]]

/* Map button: back to the whole region after zooming in. */
export class FitControl {
  constructor(fn, title) { this.fn = fn; this.title = title }
  onAdd() {
    const d = document.createElement('div')
    d.className = 'maplibregl-ctrl maplibregl-ctrl-group fit-ctrl'
    d.innerHTML = `<button type="button" title="${this.title}" aria-label="${this.title}"><svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V5a1 1 0 0 1 1-1h4M15 4h4a1 1 0 0 1 1 1v4M20 15v4a1 1 0 0 1-1 1h-4M9 20H5a1 1 0 0 1-1-1v-4"/><circle cx="12" cy="12" r="2.6"/></svg></button>`
    d.firstChild.onclick = () => this.fn()
    this.el = d
    return d
  }
  onRemove() { this.el.remove() }
}

export default function LiveMap({ onMap, events, selected, onSelect, bbox, layers, show, wx, region = 'indonesia', fitKey = 0, padLeft = 520, padBottom = 260, footprint = null, fpHidden }) {
  const el = useRef(null)
  const map = useRef(null)
  const markers = useRef({})
  const ready = useRef(false)
  const idnRef = useRef(null)
  const [mapObj, setMapObj] = useState(null)
  const fitRef = useRef(() => {})
  const homeZoom = useRef(null)

  useEffect(() => {
    const m = new maplibregl.Map({ container: el.current, style: STYLE, center: [118, -2.5], zoom: 4, attributionControl: { compact: true }, dragRotate: false })
    map.current = m
    m.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    m.addControl(new FitControl(() => fitRef.current(), 'Show the whole region'), 'bottom-right')
    const init = () => {
      if (ready.current) return
      m.addSource('radius', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      m.addLayer({ id: 'radius-fill', type: 'fill', source: 'radius', paint: { 'fill-color': '#3ee0a1', 'fill-opacity': 0.08 } })
      m.addLayer({ id: 'radius-line', type: 'line', source: 'radius', paint: { 'line-color': '#3ee0a1', 'line-width': 1.4, 'line-dasharray': [2, 2] } })
      // Indonesia outline + a soft dim over everything outside it
      m.addSource('idn', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      m.addSource('idn-mask', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      m.addLayer({ id: 'idn-mask', type: 'fill', source: 'idn-mask', paint: { 'fill-color': '#020806', 'fill-opacity': 0.52 } }, 'radius-fill')
      m.addLayer({ id: 'idn-glow', type: 'line', source: 'idn', paint: { 'line-color': '#3ee0a1', 'line-width': 4, 'line-blur': 4, 'line-opacity': 0.16 } }, 'radius-fill')
      m.addLayer({ id: 'idn-line', type: 'line', source: 'idn', paint: { 'line-color': '#9ff2cf', 'line-width': 0.8, 'line-opacity': 0.55 } }, 'radius-fill')
      fetch('/geo/indonesia.json').then((r) => r.json()).then((f) => {
        idnRef.current = f
        m.getSource('idn')?.setData(f)
        const holes = f.geometry.coordinates.map((p) => p[0].slice().reverse())
        m.getSource('idn-mask')?.setData({ type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]], ...holes] } })
        m.fire('nc-idn')
      }).catch(() => {})
      ready.current = true
      m.fire('nc-ready')
      setMapObj(m)
      onMap?.(m)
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

  // frame the region: Indonesia exactly (its own border), the world by the feed's box
  const fit = (animate = true) => whenReady((m) => {
    const w = m.getContainer().clientWidth, h = m.getContainer().clientHeight
    const b = region === 'indonesia' ? IDN_BOUNDS : bbox ? [[bbox[0], bbox[1]], [bbox[2], bbox[3]]] : null
    if (!b) return
    const pad = region === 'indonesia'
      ? { left: Math.min(70, w * 0.05), right: Math.min(70, w * 0.05), top: Math.min(290, h * 0.3), bottom: Math.min(padBottom + 10, h * 0.3) }
      : { left: Math.min(padLeft, w * 0.34), right: Math.min(410, w * 0.26), top: Math.min(330, h * 0.36), bottom: padBottom }
    m.stop()                                   // cancel any zoom or fly still running, so the reset always lands
    m.fitBounds(b, { padding: pad, duration: animate ? 1200 : 0, essential: true })
    if (region === 'indonesia') m.once('moveend', () => { homeZoom.current = m.getZoom() })
  })
  fitRef.current = () => fit(true)
  useEffect(() => { fit(true) }, [region, bbox?.join(','), fitKey])
  useEffect(() => whenReady((m) => {
    const vis = region === 'indonesia' ? 'visible' : 'none'
    for (const id of ['idn-mask', 'idn-glow', 'idn-line']) if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', vis)
  }), [region, mapObj])

  // Indonesia view: zoomed well out, or panned away from Indonesia, the disaster circles step aside
  useEffect(() => {
    const m = mapObj
    if (!m) return
    const check = () => {
      let far = false
      if (region === 'indonesia') {
        const b = m.getBounds()
        const away = b.getEast() < IDN_BOUNDS[0][0] || b.getWest() > IDN_BOUNDS[1][0] || b.getNorth() < IDN_BOUNDS[0][1] || b.getSouth() > IDN_BOUNDS[1][1]
        far = away || m.getZoom() < (homeZoom.current ?? 4.4) - 1.1
      }
      el.current?.classList.toggle('mk-off', far)
    }
    check()
    m.on('zoom', check); m.on('moveend', check)
    return () => { m.off('zoom', check); m.off('moveend', check) }
  }, [region, mapObj])

  // markers
  useEffect(() => {
    const m = map.current
    if (!m) return
    const keep = new Set((events || []).map((e) => e.id))
    Object.entries(markers.current).forEach(([id, mk]) => { if (!keep.has(id)) { mk.remove(); delete markers.current[id] } })
    for (const e of events || []) {
      if (markers.current[e.id]) continue
      const div = document.createElement('button')
      div.className = `mk sev${e.severity}`
      div.style.setProperty('--c', HAZARD[e.type]?.color || '#ccc')
      div.innerHTML = `<span class="ring"></span><span class="ring r2"></span><span class="core">${renderToStaticMarkup(<HazardIcon type={e.type} size={15} color="#08130e" stroke={2} />)}</span><span class="tip">${e.title}${e.place ? ' · ' + e.place : ''}</span>`
      div.onclick = (ev) => { ev.stopPropagation(); onSelect(e.id) }
      markers.current[e.id] = new maplibregl.Marker({ element: div }).setLngLat([e.lon, e.lat]).addTo(m)
    }
  }, [events])

  // selection
  useEffect(() => {
    Object.entries(markers.current).forEach(([id, mk]) => mk.getElement().classList.toggle('on', id === selected))
    const e = (events || []).find((x) => x.id === selected)
    whenReady((m) => {
      m.getSource('radius').setData({ type: 'FeatureCollection', features: e ? [circle(e.lon, e.lat, e.radius_km)] : [] })
      if (e) m.flyTo({ center: [e.lon, e.lat], zoom: Math.max(7.6, 11.2 - Math.log2(e.radius_km)), padding: { left: Math.min(padLeft + 40, m.getContainer().clientWidth * 0.38), right: 400, top: Math.min(400, m.getContainer().clientHeight * 0.44), bottom: padBottom }, duration: 1400, essential: true })
    })
  }, [selected])

  // event footprint: what is actually burning / shaking / flooded, and where the smoke and CO2 drift
  useEffect(() => whenReady((m) => {
    if (footprint && footprint.event_id === selected) drawFootprint(m, footprint, fpHidden || new Set())
    else clearFootprint(m)
    if (m.getLayer('radius-fill')) m.setPaintProperty('radius-fill', 'fill-opacity', footprint ? 0 : 0.08)
    if (m.getLayer('radius-line')) m.setPaintProperty('radius-line', 'line-opacity', footprint ? 0.35 : 1)
  }), [footprint, fpHidden, selected, mapObj])
  useEffect(() => whenReady((m) => {
    if (!footprint || footprint.event_id !== selected) return
    const w = m.getContainer().clientWidth, h = m.getContainer().clientHeight
    fitFootprint(m, footprint, { left: Math.min(padLeft + 40, w * 0.38), right: 420, top: Math.min(130, h * 0.2), bottom: padBottom })
  }), [footprint?.event_id, footprint?.generated])

  // Earth Engine layers
  useEffect(() => whenReady((m) => {
    for (const k of ['carbon', 'fires']) {
      const id = 'ee-' + k
      const want = show?.[k] && layers?.[k]
      if (!want && m.getLayer(id)) { m.removeLayer(id); m.removeSource(id) }
      if (want && !m.getSource(id)) {
        m.addSource(id, { type: 'raster', tiles: [layers[k]], tileSize: 256 })
        m.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': k === 'carbon' ? 0.55 : 0.95 } }, m.getLayer('idn-mask') ? 'idn-mask' : 'radius-fill')
      }
    }
    if (m.getLayer('labels')) m.setPaintProperty('labels', 'raster-opacity', show?.labels === false ? 0 : 0.55)
  }), [layers?.carbon, layers?.fires, show?.carbon, show?.fires, show?.labels])

  return (
    <>
      <div ref={el} className="live-map" />
      <WindRain map={mapObj} wx={wx} showWind={show?.wind !== false} showRain={show?.rain !== false} />
    </>
  )
}
