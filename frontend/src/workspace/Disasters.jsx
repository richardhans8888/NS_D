import { useEffect, useMemo, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { renderToStaticMarkup } from 'react-dom/server'
import { X, RefreshCw, Crosshair, BookOpen, Activity, ArrowUpRight, MapPinned, Eye, EyeOff } from 'lucide-react'
import { get } from '../api'
import { loadLive } from '../lib/liveFeed'
import { num, parseDate } from '../format'
import { HAZARD, HazardIcon, Severity } from '../components/hazards'
import { HAZARD_INFO } from '../components/hazardInfo'
import { Spinner } from '../components/ui'
import CarbonFate, { useFootprint } from '../components/footprint/CarbonFate'
import { drawFootprint, clearFootprint, fitFootprint } from '../components/footprint/fpLayers'

const EMPTY = { type: 'FeatureCollection', features: [] }
const ID_BOX = [94, -11.5, 141.5, 6.5]

export function circle(lon, lat, km, n = 72) {
  const pts = []
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * 2 * Math.PI
    pts.push([lon + (km / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.cos(a), lat + (km / 110.574) * Math.sin(a)])
  }
  return { type: 'Polygon', coordinates: [pts] }
}
function hav(a, b) {
  const r = Math.PI / 180, dLa = (b[1] - a[1]) * r, dLo = (b[0] - a[0]) * r
  const h = Math.sin(dLa / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dLo / 2) ** 2
  return 12742 * Math.asin(Math.sqrt(h))
}
function areaInfo(g) {
  if (!g) return null
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
  const pts = polys.flatMap((p) => p[0])
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  const c = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]
  return { c, r: hav([Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]) / 2 }
}
function co2(t) {
  if (t == null) return '—'
  if (t >= 1e6) return `${(t / 1e6).toFixed(t >= 1e7 ? 1 : 2)} Mt CO₂e`
  if (t >= 1e3) return `${(t / 1e3).toFixed(t >= 1e5 ? 0 : 1)} kt CO₂e`
  return `${num(t)} t CO₂e`
}
function since(s) {
  const d = parseDate(s); if (!d) return ''
  const m = (Date.now() - d) / 60000
  if (m < 60) return `${Math.max(1, Math.floor(m))} min ago`
  if (m < 1440) return `${Math.floor(m / 60)} h ago`
  return `${Math.floor(m / 1440)} d ago`
}
const km = (d) => (d < 10 ? d.toFixed(1) : num(d)) + ' km'

/* Live disaster feed for the Analysis map: the button lives in the map toolbar; when it is on,
   every active event is drawn with its impact zone and listed in a panel next to the map. */
export function useDisasters(region) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState(null)
  const seq = useRef(0)
  const load = async (refresh = false) => {
    const me = ++seq.current
    setLoading(true); setErr(null)
    try { await loadLive(region, { refresh, onData: setData, isCurrent: () => me === seq.current }) }
    catch (e) { if (me === seq.current) setErr(e.hint || e.message) }
    finally { if (me === seq.current) setLoading(false) }
  }
  useEffect(() => { setData(null); load() }, [region])
  useEffect(() => { const t = setInterval(() => load(), 5 * 60000); return () => clearInterval(t) }, [region])
  return { data, loading, err, reload: () => load(true) }
}

export function DisasterButton({ on, count, near, onClick }) {
  return (
    <button className={'btn dz-btn' + (on ? ' on' : '')} onClick={onClick} title="Show live disasters on the map">
      <i className={'dz-dot' + (near ? ' hot' : '')} />
      <HazardIcon type="storm" size={14} color="currentColor" /> Disasters
      {count != null && <span className="dz-count">{count}</span>}
    </button>
  )
}

export function regionFor(geometry, map) {
  const c = areaInfo(geometry)?.c || (map ? map.getCenter().toArray() : [118, -2.5])
  return c[0] >= ID_BOX[0] && c[0] <= ID_BOX[2] && c[1] >= ID_BOX[1] && c[1] <= ID_BOX[3] ? 'indonesia' : 'world'
}

export default function DisasterPanel({ map, feed, region, setRegion, geometry, drawing, frame = true, plumeElsewhere = false, onClose, onGuide, onStatus, onUseZone, focusId = null }) {
  const { data, loading, err, reload } = feed
  const [type, setType] = useState('all')
  const [sel, setSel] = useState(null)
  const markers = useRef({})
  const listRef = useRef(null)
  const a = useMemo(() => areaInfo(geometry), [geometry])

  const events = useMemo(() => (data?.events || []).map((e) => {
    if (!a) return e
    const d = hav(a.c, [e.lon, e.lat])
    return { ...e, dist: d, hits: d <= e.radius_km + a.r }
  }), [data, a])
  const counts = useMemo(() => events.reduce((o, e) => ({ ...o, [e.type]: (o[e.type] || 0) + 1 }), {}), [events])
  const selEv = events.find((e) => e.id === sel)
  const fp = useFootprint(selEv)
  // The Sentinel-5P smoke layer covers the whole region, so it starts hidden. When the analysis already draws the carbon's
  // path (wind from the event time), the panel's straight 'next 24 h' cone is hidden too, so only one plume is on the map.
  const defaultHidden = () => new Set(['co', ...(plumeElsewhere ? ['plume'] : [])])
  const [fpHidden, setFpHidden] = useState(defaultHidden)
  useEffect(() => { setFpHidden(defaultHidden()) }, [sel, plumeElsewhere])
  const toggleFp = (id) => setFpHidden((h) => { const n = new Set(h); n.has(id) ? n.delete(id) : n.add(id); return n })
  useEffect(() => {
    if (!map) return
    if (fp.data && fp.data.event_id === sel) drawFootprint(map, fp.data, fpHidden)
    else clearFootprint(map)
  }, [map, fp.data, fpHidden, sel])
  useEffect(() => () => clearFootprint(map), [map])
  useEffect(() => {
    if (map && fp.data && fp.data.event_id === sel) fitFootprint(map, fp.data, { left: 470, right: 420, top: 80, bottom: 40 })
  }, [fp.data?.event_id, fp.data?.generated])
  const shown = useMemo(() => {
    const l = events.filter((e) => type === 'all' || e.type === type)
    return a ? l.sort((x, y) => x.dist - y.dist) : l.sort((x, y) => y.severity - x.severity || parseDate(y.time) - parseDate(x.time))
  }, [events, type, a])
  const hits = events.filter((e) => e.hits).length
  const near = a ? events.filter((e) => e.dist <= 150).length : null

  // Focus: once there is a project area (or a zone was sent to analysis) the map shows only the events that matter to it,
  // so the analysed zone is not buried under every other marker in the country. 'Show all' brings the rest back.
  const [showAll, setShowAll] = useState(false)
  useEffect(() => { setShowAll(false) }, [focusId, geometry])
  useEffect(() => { if (focusId) setSel(focusId) }, [focusId])
  const focusIds = useMemo(() => {
    if (!a || showAll) return null
    const ids = new Set(focusId ? [focusId] : events.filter((e) => e.hits).map((e) => e.id))
    if (sel) ids.add(sel)
    return ids
  }, [a, showAll, focusId, events, sel])
  const hiddenN = focusIds ? events.filter((e) => (type === 'all' || e.type === type) && !focusIds.has(e.id)).length : 0

  // zones + markers on the analysis map
  useEffect(() => {
    if (!map) return
    if (!map.getSource('dz')) {
      map.addSource('dz', { type: 'geojson', data: EMPTY })
      map.addLayer({ id: 'dz-fill', type: 'fill', source: 'dz', paint: { 'fill-color': ['get', 'c'], 'fill-opacity': ['case', ['get', 'sel'], 0.22, 0.09] } })
      map.addLayer({ id: 'dz-line', type: 'line', source: 'dz', paint: { 'line-color': ['get', 'c'], 'line-width': ['case', ['get', 'sel'], 2.2, 1.2], 'line-dasharray': [2, 1.6], 'line-opacity': 0.9 } })
    }
    return () => {
      Object.values(markers.current).forEach((m) => m.remove()); markers.current = {}
      try { ['dz-line', 'dz-fill'].forEach((l) => map.getLayer(l) && map.removeLayer(l)); map.getSource('dz') && map.removeSource('dz') } catch { /* map gone */ }
    }
  }, [map])

  useEffect(() => {
    if (!map?.getSource('dz')) return
    const vis = events.filter((e) => (type === 'all' || e.type === type) && (!focusIds || focusIds.has(e.id)))
    map.getSource('dz').setData({ type: 'FeatureCollection', features: vis.filter((e) => !(e.id === sel && fp.data?.event_id === sel)).map((e) => ({ type: 'Feature', geometry: circle(e.lon, e.lat, e.radius_km, 48), properties: { c: HAZARD[e.type]?.color || '#aaa', sel: e.id === sel } })) })
    const keep = new Set(vis.map((e) => e.id))
    Object.entries(markers.current).forEach(([id, mk]) => { if (!keep.has(id)) { mk.remove(); delete markers.current[id] } })
    for (const e of vis) {
      if (markers.current[e.id]) continue
      const div = document.createElement('button')
      div.className = `mk dzmk sev${e.severity}`
      div.style.setProperty('--c', HAZARD[e.type]?.color || '#ccc')
      div.innerHTML = `<span class="ring"></span><span class="ring r2"></span><span class="core">${renderToStaticMarkup(<HazardIcon type={e.type} size={15} color="#08130e" stroke={2} />)}</span><span class="tip">${e.title}${e.place ? ' · ' + e.place : ''}</span>`
      div.onclick = (ev) => { ev.stopPropagation(); pick(e.id, true) }
      markers.current[e.id] = new maplibregl.Marker({ element: div }).setLngLat([e.lon, e.lat]).addTo(map)
    }
    const drawn = fp.data?.event_id === sel
    Object.entries(markers.current).forEach(([id, mk]) => { const el = mk.getElement(); el.classList.toggle('on', id === sel); el.classList.toggle('fp', id === sel && drawn) })
  }, [map, events, type, sel, fp.data, focusIds])

  useEffect(() => { Object.values(markers.current).forEach((mk) => { mk.getElement().style.pointerEvents = drawing ? 'none' : '' }) }, [drawing, events, type])

  // first open: frame the area with its nearest events, or the whole region
  const framed = useRef(false)
  useEffect(() => {
    if (!map || !data || framed.current) return
    framed.current = true
    if (!frame) return            // the panel came back open with a project: keep the map on the project area
    const pad = { left: 470, right: 420, top: 90, bottom: 60 }
    if (a) {
      const pts = events.filter((e) => e.dist <= 400).sort((x, y) => x.dist - y.dist).slice(0, 6).map((e) => [e.lon, e.lat])
      pts.push(a.c)
      const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
      const span = Math.max(0.6, a.r / 60)
      map.fitBounds([[Math.min(...xs) - span, Math.min(...ys) - span], [Math.max(...xs) + span, Math.max(...ys) + span]], { padding: pad, duration: 1100, maxZoom: 9 })
    } else if (data.bbox) map.fitBounds([[data.bbox[0], data.bbox[1]], [data.bbox[2], data.bbox[3]]], { padding: pad, duration: 1100 })
  }, [map, data])
  useEffect(() => { framed.current = false; setSel(null) }, [region])

  const pick = (id, fromMap = false) => {
    setSel((s) => (s === id && !fromMap ? null : id))
    const e = events.find((x) => x.id === id)
    if (e && map) map.flyTo({ center: [e.lon, e.lat], zoom: Math.max(7.4, 11 - Math.log2(e.radius_km)), offset: [25, 20], duration: 1200, essential: true })   // offset, not padding: padding on flyTo sticks to the map and adds to every later fit
    setTimeout(() => listRef.current?.querySelector(`[data-id="${id}"]`)?.scrollIntoView({ block: fromMap ? 'nearest' : 'start', behavior: 'smooth' }), 80)
  }

  const types = Object.keys(counts).sort((x, y) => counts[y] - counts[x])
  return (
    <div className="dz-panel" onMouseDown={(e) => e.stopPropagation()}>
      <div className="dz-head">
        <div>
          <span className="dz-kick"><i className={loading ? 'busy' : ''} /> Live disasters</span>
          <h4>{data ? <>{events.length} active {region === 'indonesia' ? 'in Indonesia' : 'worldwide'}</> : 'Connecting to feeds…'}</h4>
        </div>
        <div className="dz-acts">
          <button className="icon-btn" onClick={reload} disabled={loading} title="Refresh"><RefreshCw size={14} className={loading ? 'spinning' : ''} /></button>
          <button className="icon-btn" onClick={onClose} title="Hide disasters"><X size={15} /></button>
        </div>
      </div>

      <div className="dz-region">
        {['indonesia', 'world'].map((r) => <button key={r} className={region === r ? 'on' : ''} onClick={() => setRegion(r)}>{r === 'indonesia' ? 'Indonesia' : 'World'}</button>)}
      </div>

      {a && data && (
        <div className={'dz-sum' + (hits ? ' hot' : near ? ' warm' : '')}>
          <MapPinned size={16} />
          <div>
            <b>{hits ? `${hits} impact zone${hits > 1 ? 's' : ''} overlap your area` : near ? `${near} event${near > 1 ? 's' : ''} within 150 km of your area` : 'No active disaster within 150 km'}</b>
            <span>{hits ? 'Carbon and its measurement may be disturbed here right now.' : 'Sorted by distance from your project area.'}</span>
          </div>
          {onStatus && <button className="btn-plain" onClick={onStatus}><Activity size={13} /> Status</button>}
        </div>
      )}

      {a && data && (focusIds || showAll) && (
        <div className="dz-focus">
          {showAll
            ? <><Eye size={13} /><span>Showing all {events.length} events on the map</span><button onClick={() => setShowAll(false)}>Only {focusId ? 'the analysed zone' : 'my area'}</button></>
            : <><EyeOff size={13} /><span>{focusId ? 'Map shows only the analysed zone' : focusIds.size ? `Map shows only the ${focusIds.size} event${focusIds.size > 1 ? 's' : ''} touching your area` : 'No event touches your area, so the map is clear'}{hiddenN ? ` · ${hiddenN} hidden` : ''}</span>{hiddenN > 0 && <button onClick={() => setShowAll(true)}>Show all</button>}</>}
        </div>
      )}

      {types.length > 0 && (
        <div className="dz-chips">
          <button className={type === 'all' ? 'on' : ''} onClick={() => setType('all')}>All <em>{events.length}</em></button>
          {types.map((t) => (
            <button key={t} className={type === t ? 'on' : ''} style={{ '--c': HAZARD[t]?.color }} onClick={() => setType(t)}>
              <HazardIcon type={t} size={13} /> {HAZARD[t]?.label || t} <em>{counts[t]}</em>
            </button>
          ))}
        </div>
      )}

      <div className="dz-list" ref={listRef}>
        {!data && !err && <div className="dz-empty"><Spinner /> Reading BMKG, MAGMA, PetaBencana, USGS, GDACS, NASA, RADD and CHIRPS…</div>}
        {err && <div className="dz-empty">Live feed unavailable: {err}</div>}
        {data && !shown.length && <div className="dz-empty">No active {type === 'all' ? 'disasters' : HAZARD[type]?.label.toLowerCase() + ' events'} reported right now.</div>}
        {shown.map((e) => {
          const on = e.id === sel
          const info = HAZARD_INFO[e.type]
          return (
            <div key={e.id} data-id={e.id} className={'dz-item' + (on ? ' on' : '') + (e.hits ? ' hit' : '')} style={{ '--c': HAZARD[e.type]?.color }}>
              <button className="dz-row" onClick={() => pick(e.id)}>
                <span className="dz-ic"><HazardIcon type={e.type} size={18} /></span>
                <span className="dz-t">
                  <b>{e.title}</b>
                  <small>{e.place || e.source} · {since(e.time)}</small>
                </span>
                <span className="dz-r">
                  {a ? <em className={e.hits ? 'hit' : ''}>{e.hits ? 'overlaps' : km(e.dist)}</em> : <Severity n={e.severity} />}
                  <small>{co2(e.co2e_t)}</small>
                </span>
              </button>
              {on && (
                <div className="dz-more">
                  <div className="dz-grid">
                    <div><span>Impact zone</span><b>{e.radius_km} km</b></div>
                    <div><span>Carbon in zone</span><b>{co2(e.co2e_t)}</b></div>
                    <div><span>Green land</span><b>{e.m ? num(e.m.green_ha) + ' ha' : '—'}</b></div>
                    <div><span>Trees</span><b>{e.forest_ha != null ? num(e.forest_ha) + ' ha' : '—'}</b></div>
                    <div><span>Biomass</span><b>{e.m?.agbd_mg_ha != null ? e.m.agbd_mg_ha + ' Mg/ha' : '—'}</b></div>
                    <div><span>Fire pixels 72 h</span><b>{e.fires_72h ?? '—'}</b></div>
                  </div>
                  {e.magnitude && <div className="dz-mag"><Severity n={e.severity} /> <span className="tag">{e.magnitude}</span></div>}
                  <CarbonFate fp={fp.data} loading={fp.loading} error={fp.error} type={e.type} hidden={fpHidden} onToggle={toggleFp} plumeElsewhere={plumeElsewhere} />
                  {e.detail && <p className="dz-detail">{e.detail}</p>}
                  {info && (
                    <div className="dz-why">
                      <p><b>Carbon.</b> {info.carbon}</p>
                      <p><b>Measurement.</b> {info.measure}</p>
                    </div>
                  )}
                  <div className="dz-btns">
                    <button className="btn btn-primary btn-sm" onClick={() => onUseZone(e)}><Crosshair size={13} /> Analyse this zone</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => onGuide(e.type)}><BookOpen size={13} /> Hazard guide</button>
                    {e.source_url && <a className="btn btn-ghost btn-sm" href={e.source_url} target="_blank" rel="noreferrer">{e.source} <ArrowUpRight size={12} /></a>}
                  </div>
                </div>
              )}
            </div>
          )
        })}
      </div>
      <div className="dz-foot">Dashed circles are search zones. Pick an event to see what is actually burning, shaking or flooded, and where its CO₂ goes.</div>
    </div>
  )
}
