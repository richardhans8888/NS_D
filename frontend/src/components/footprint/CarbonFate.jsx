import { useEffect, useState } from 'react'
import { Eye, EyeOff, Navigation, AlertTriangle } from 'lucide-react'
import { post } from '../../api'
import { Spinner } from '../ui'

const cache = new Map()

/* Fetch the footprint of one live event: what is actually burning / shaking / flooded, and the carbon split. */
export function useFootprint(ev) {
  const [state, setState] = useState({ data: null, loading: false, error: null })
  const key = ev ? `${ev.id}:${ev.time}` : null
  useEffect(() => {
    if (!ev) { setState({ data: null, loading: false, error: null }); return }
    if (cache.has(key)) { setState({ data: cache.get(key), loading: false, error: null }); return }
    let live = true
    setState({ data: null, loading: true, error: null })
    const body = { id: ev.id, type: ev.type, lon: ev.lon, lat: ev.lat, time: ev.time, title: ev.title, place: ev.place,
      magnitude: ev.magnitude == null ? null : String(ev.magnitude), severity: ev.severity, radius_km: ev.radius_km, detail: ev.detail }
    post('/api/footprint', body)
      .then((d) => { cache.set(key, d); if (live) setState({ data: d, loading: false, error: null }) })
      .catch((e) => live && setState({ data: null, loading: false, error: e.message }))
    return () => { live = false }
  }, [key])
  return state
}

export function co2(t) {
  if (t == null) return '—'
  if (t >= 1e6) return `${(t / 1e6).toFixed(t >= 1e7 ? 1 : 2)} Mt`
  if (t >= 1e3) return `${(t / 1e3).toFixed(t >= 1e5 ? 0 : 1)} kt`
  return `${Math.round(t).toLocaleString()} t`
}
const ha = (v) => (v == null ? '—' : v >= 1e4 ? `${(v / 1e3).toFixed(0)}k` : Math.round(v).toLocaleString())

const LOADING = {
  fire: 'Finding the burning pixels (FIRMS), the burn scar (Sentinel-2) and the smoke (Sentinel-5P)…',
  volcano: 'Reading the alert zone, vent hot spots, Sentinel-5P gas and the 5 km wind…',
  earthquake: 'Fetching the USGS ShakeMap and steep forest inside strong shaking…',
  flood: 'Mapping flood water from Sentinel-1 radar…',
}

function Swatch({ L }) {
  if (L.kind === 'raster' && L.legend?.palette) return <i className="fp-sw grad" style={{ background: `linear-gradient(90deg, ${L.legend.palette.join(',')})` }} />
  if (L.kind === 'raster' && L.legend == null) return <i className="fp-sw" style={{ background: '#f7c35c' }} />
  if (L.kind === 'mmi') return <i className="fp-sw grad" style={{ background: 'linear-gradient(90deg,#9ecae1,#fdd049,#fdae61,#f46d43,#d73027)' }} />
  if (L.kind === 'plume') return <i className="fp-sw plume" style={{ '--c': L.color }} />
  return <i className={'fp-sw' + (L.dash ? ' dash' : '')} style={{ '--c': L.color, background: L.kind === 'line' ? 'transparent' : L.color }} />
}

/* The panel: layer legend (toggle each), drift sentence, carbon split and zone table. */
export default function CarbonFate({ fp, loading, error, type, hidden, onToggle, plumeElsewhere }) {
  if (loading) return <div className="fp-box fp-loading"><Spinner /> {LOADING[type] || 'Mapping the event footprint…'}</div>
  if (error) return <div className="fp-box fp-err"><AlertTriangle size={14} /> Footprint unavailable: {error}</div>
  if (!fp) return null
  const f = fp.fate || {}
  const parts = [
    { k: 'now', label: 'To the air now', sub: 'burned', v: f.now_t, c: 'var(--red)' },
    { k: 'later', label: 'To the air over years', sub: f.half_life_yr ? `dead wood rots · half-life ${f.half_life_yr} yr` : 'dead wood rots', v: f.later_t, c: 'var(--amber)' },
    { k: 'risk', label: 'At risk', sub: 'stock in the danger zone', v: f.at_risk_t, c: 'var(--blue)' },
  ].filter((p) => p.v > 0)
  const max = Math.max(...parts.map((p) => p.v), 1)
  return (
    <div className="fp-box">
      <h6>Where it is{fp.simulated && <em> · simulated</em>}</h6>
      <div className="fp-layers">
        {fp.layers.map((L) => (
          <button key={L.id} className={'fp-layer' + (hidden?.has(L.id) ? ' off' : '')} onClick={() => onToggle?.(L.id)} title="Show or hide on the map">
            <Swatch L={L} /><span>{L.label}</span>{hidden?.has(L.id) ? <EyeOff size={13} /> : <Eye size={13} />}
          </button>
        ))}
      </div>
      {plumeElsewhere && hidden?.has('plume') && fp.layers.some((L) => L.id === 'plume') && (
        <div className="fp-drift alt"><Navigation size={14} /><span>The smoke path on the map is your analysis's carbon flow, carried by the wind from when the fire started. Turn on <b>Smoke drift</b> above to see where today's wind blows instead.</span></div>
      )}
      {fp.drift && !(plumeElsewhere && hidden?.has('plume')) && <div className="fp-drift"><Navigation size={14} style={{ transform: `rotate(${(fp.wind?.toward_deg ?? 0) - 45}deg)` }} /><span>{fp.drift}</span></div>}

      <h6 style={{ marginTop: 14 }}>Where the carbon goes <span className="h6-sub">· whole event zone, not only your area</span></h6>
      {parts.length > 0 ? (
        <div className="fp-bars">{parts.map((p) => (
          <div key={p.k}><span>{p.label}<small>{p.sub}</small></span><i><b style={{ width: `${(100 * p.v) / max}%`, background: p.c }} /></i><em className="num">{co2(p.v)} CO₂e</em></div>
        ))}</div>
      ) : f.apparent ? null : <p className="fp-note">No carbon measured in the footprint yet.</p>}
      {f.apparent && <div className="fp-apparent">Apparent-loss zone: satellites may report damage here that did not happen (ash, haze or cloud on a healthy forest).</div>}
      <ul className="fp-lines">{(f.lines || []).map((l, i) => <li key={i}>{l}</li>)}</ul>

      {fp.zones?.length > 0 && (
        <table className="fp-tbl">
          <thead><tr><th>Zone</th><th>Area ha</th><th>Forest ha</th><th>CO₂e stock</th></tr></thead>
          <tbody>{fp.zones.map((z) => (
            <tr key={z.name}><td>{z.name}{z.p_die != null && <small> · {Math.round(z.p_die * 100)}% of trees die</small>}</td><td className="num">{ha(z.area_ha)}</td><td className="num">{ha(z.forest_ha)}</td><td className="num">{co2(z.co2e_stock_t)}</td></tr>
          ))}</tbody>
        </table>
      )}
      {fp.facts?.map((x, i) => <p key={i} className="fp-note">{x}</p>)}
      {fp.notes?.map((x, i) => <p key={'n' + i} className="fp-note">{x}</p>)}
      {fp.errors?.length > 0 && <p className="fp-note warn">Some layers could not be built: {fp.errors.join(' · ')}</p>}
      <p className="fp-src">{fp.sources?.join(' · ')}. Carbon: GEDI L4B biomass on ESA WorldCover vegetation × 0.47 × 44/12; fire mortality weighted by tree size; decay at the site's climate.</p>
    </div>
  )
}
