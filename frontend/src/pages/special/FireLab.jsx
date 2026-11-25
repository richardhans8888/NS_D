import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, FileDown, Flame, Sparkles, TreeDeciduous, X } from 'lucide-react'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { get, post } from '../../api'
import { num } from '../../format'
import { Spinner } from '../../components/ui'
import { HazardIcon } from '../../components/hazards'
import SpecialMap, { flyTo } from './SpecialMap'
import FireCalendar, { rangeText, ymd } from './FireCalendar'
import { fireReport } from './report'
import FireIntel, { useSteps, SCAN_STEPS } from './FireIntel'
import ReportPreview from './ReportPreview'

/* Fire carbon: every fire in Indonesia for a day or a date range, how big it was, how many trees were lost,
   and a full carbon analysis of one fire, all on this page. */
export const TIERS = [   // colour follows the size of the fire: light orange -> deep red
  { max: 10, color: '#ffc067', label: 'Small' },
  { max: 30, color: '#ff9a3d', label: 'Medium' },
  { max: 100, color: '#ff6a3d', label: 'Large' },
  { max: 300, color: '#ff3b30', label: 'Very large' },
  { max: Infinity, color: '#c4001d', label: 'Extreme' },
]
export const tierOf = (n) => TIERS.findIndex((t) => n < t.max)
export function haBig(h) {
  if (h == null) return { v: '—', u: '' }
  if (h >= 1e6) return { v: (h / 1e6).toFixed(2), u: 'million ha' }
  if (h >= 1e4) return { v: num(h / 1e3, 0), u: 'thousand ha' }
  return { v: num(h), u: 'ha' }
}
export const haS = (h) => { const x = haBig(h); return h == null ? '—' : `${x.v} ${x.u}` }
export const tcS = (t) => (t == null ? '—' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt C` : t >= 1e3 ? `${num(t / 1e3, 1)} kt C` : `${num(t)} t C`)
export const co2S = (t) => (t == null ? '—' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt CO₂e` : t >= 1e3 ? `${num(t / 1e3, 1)} kt CO₂e` : `${num(t)} t CO₂e`)
const bigNum = (v) => (v == null ? '—' : v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : v >= 1e4 ? `${num(v / 1e3, 0)}k` : num(v))
const dS = (s) => new Date(s + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
/** Scroll the page (the app's .main scroller) down to a section. */
export function toDetail(ref) {
  const main = document.querySelector('.main'), el = ref.current
  if (!main || !el) return
  // after React has drawn the new section (a scroll started before a re-render is cancelled by the browser)
  setTimeout(() => main.scrollTo({ top: main.scrollTop + el.getBoundingClientRect().top - main.getBoundingClientRect().top - 12, behavior: 'smooth' }), 80)
}
export const errText = (e) => (e?.status === 404 ? 'The app server is still running the old version. Stop it and start it again with make run.' : e?.hint || e?.message || 'Something went wrong')

/* The four parts of a window load at the same time; fires appear as soon as their positions arrive.
   Answers are remembered for this browser session, so going back to a range is instant. */
const memo = new Map()
function load(kind, r) {
  const k = `${kind}|${r.start}|${r.end}`
  if (!memo.has(k)) memo.set(k, get(`/api/special/fire/${kind}?start=${r.start}&end=${r.end}`).catch((e) => { memo.delete(k); throw e }))
  return memo.get(k)
}
const P = '…'

export default function FireLab() {
  const today = new Date()
  const [range, setRange] = useState({ start: ymd(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 89)), end: ymd(today), label: 'Last 90 days' })
  const [ev, setEv] = useState(null)
  const [st, setSt] = useState(null)
  const [se, setSe] = useState(null)
  const [ly, setLy] = useState(null)
  const [err, setErr] = useState(null)
  const [sel, setSel] = useState(null)
  const [an, setAn] = useState(null)            // the scan: { id, loading, data, error }
  const [ml, setMl] = useState(null)            // machine-learning analysis: { id, loading, data, error }
  const [hour, setHour] = useState(4)           // which hour of the CO2 drift is on the map (index into 1,3,6,12,24,48,72)
  const [focus, setFocus] = useState(null)
  const [preview, setPreview] = useState(null)  // { loading, url, name, error }
  const [show, setShow] = useState({ hot: true, size: true, labels: true, severity: true, co2: true, ml: true })
  const [fitKey, setFitKey] = useState(0)
  const mapRef = useRef(null)
  const detailRef = useRef(null)

  useEffect(() => {
    let on = true
    setEv(null); setSt(null); setSe(null); setLy(null); setErr(null); setSel(null); setAn(null); setMl(null)
    load('events', range).then((d) => { if (on) { setEv(d); setFitKey((k) => k + 1) } }).catch((e) => on && setErr(errText(e)))
    load('stats', range).then((d) => on && setSt(d)).catch(() => on && setSt({ by_id: {}, totals: {}, failed: true }))
    load('series', range).then((d) => on && setSe(d)).catch(() => {})
    load('layer', range).then((d) => on && setLy(d)).catch(() => {})
    return () => { on = false }
  }, [range.start, range.end])
  const loading = !ev && !err
  // this page wears black, white and orange instead of the app's green
  useEffect(() => { document.body.classList.add('theme-fire'); return () => document.body.classList.remove('theme-fire') }, [])
  const measured = !!st && !st.failed
  const fires = useMemo(() => (ev?.fires || []).map((f) => ({ ...f, ...(st?.by_id?.[f.id] || {}) })), [ev, st])
  const data = ev && { ...ev, layer: ly?.layer, series: se?.series || [], totals: { ...ev.totals, ...(st?.totals || {}) } }
  const fire = fires.find((f) => f.id === sel)
  // click a fire: zoom onto the burned area, then the scan starts by itself
  useEffect(() => {
    if (!fire) return
    setHour(4)
    setFocus({ bbox: fire.bbox, key: fire.id + ':' + Date.now() })
  }, [sel])
  const onFocused = (key) => { if (fire && key.startsWith(fire.id) && !(an?.id === fire.id && (an.loading || an.data))) analyse() }

  const markers = useMemo(() => fires.map((f) => {
    const t = tierOf(f.hotspots)
    return { id: f.id, lon: f.lon, lat: f.lat, type: 'fire', color: TIERS[t].color, tier: t + 1, severity: t >= 3 ? 3 : t >= 1 ? 2 : 1, title: `${TIERS[t].label} fire`, place: f.place }
  }), [fires])
  const discs = useMemo(() => (show.size ? fires.map((f) => ({ id: f.id, lon: f.lon, lat: f.lat, km: Math.sqrt(f.size_ha / 100 / Math.PI), color: TIERS[tierOf(f.hotspots)].color })) : []), [fires, show.size])
  const result = an?.id === sel ? an?.data : null
  const scanNow = an?.id === sel ? an : null
  const mlNow = ml?.id === sel ? ml : null
  const rasters = useMemo(() => [
    { id: 'hot', url: data?.layer, opacity: show.hot ? 0.85 : 0, visible: show.hot },
    { id: 'sev', url: result?.severity_tile, opacity: show.severity ? 0.9 : 0, visible: show.severity },
    { id: 'ml', url: mlNow?.data?.ml_tile, opacity: show.ml ? 0.8 : 0, visible: !!show.ml },
  ], [data?.layer, show.hot, result?.severity_tile, show.severity, mlNow?.data?.ml_tile, show.ml])
  const frames = result?.plume?.frames
  const plume = useMemo(() => (frames && show.co2 ? { ...frames[Math.min(hour, frames.length - 1)], track: result.plume.track.filter((p) => p[2] <= frames[Math.min(hour, frames.length - 1)].h) } : null), [frames, hour, show.co2])
  const SP = useSteps(SCAN_STEPS, !!scanNow?.loading, !!result)

  const body = (f) => ({ id: f.id, lon: f.lon, lat: f.lat, start: f.first, end: f.last, place: f.place, forest_ha: f.forest_ha, size_ha: f.size_ha, geometry: f.geometry })
  const analyse = async () => {
    if (!fire) return
    const id = fire.id
    setAn({ id, loading: true }); setMl((x) => (x?.id === id ? x : null))
    try {
      const d = await post('/api/special/fire/analyze', body(fire))
      setAn((x) => (x?.id === id ? { id, data: d } : x))
    } catch (e) { setAn((x) => (x?.id === id ? { id, error: errText(e) } : x)) }
  }
  const runML = async () => {
    if (!fire) return
    const id = fire.id
    setMl({ id, loading: true })
    try {
      const d = await post('/api/special/fire/ml', body(fire))
      setMl((x) => (x?.id === id ? { id, data: d } : x))
      setShow((s) => ({ ...s, ml: true }))
    } catch (e) { setMl((x) => (x?.id === id ? { id, error: errText(e) } : x)) }
  }
  const pdf = async () => {
    if (!fire || !result) return
    setPreview({ loading: true })
    let mapImg = null
    try { mapImg = mapRef.current?.getCanvas().toDataURL('image/jpeg', 0.82) } catch { /* map pictures from another site cannot be copied */ }
    try { setPreview({ ...(await fireReport(fire, result, mlNow?.data, mapImg)) }) } catch (e) { console.error(e); setPreview({ error: e.message || 'Could not build the report' }) }
  }

  const T = data?.totals
  const series = data?.series || []
  const maxS = Math.max(1, ...series.map((s) => s.hotspots))
  const ft = fire ? TIERS[tierOf(fire.hotspots)] : null

  return (
    <div className="live special fire-lab">
      <section className={'live-hero' + (fire ? ' ev-on' : '')}>
        <SpecialMap rasters={rasters} markers={markers} discs={fire ? discs.filter((d) => d.id !== sel) : discs} outline={fire?.geometry || null} selected={sel} onSelect={setSel}
          labels={show.labels} fitKey={fitKey} onMap={(m) => { mapRef.current = m }} accent="#ff6a3d" lock
          focus={focus} onFocused={onFocused} scan={scanNow?.loading && fire ? { bbox: fire.bbox } : null} plume={plume} tone="fire" />
        {fire && scanNow?.loading && (
          <div className="fi-hud">
            <div className="fi-hud-ring"><svg viewBox="0 0 40 40"><circle cx="20" cy="20" r="17" /><circle cx="20" cy="20" r="17" className="p" style={{ strokeDashoffset: 106.8 * (1 - SP.pct / 100) }} /></svg><b>{Math.round(SP.pct)}</b></div>
            <div><span>Scanning the burned area</span><b>{SCAN_STEPS[Math.max(0, SP.idx)]?.t}</b></div>
          </div>
        )}
        {fire && result && frames && show.co2 && (
          <div className="fi-hud co2">
            <div className="fi-hud-ic">CO₂</div>
            <div><span>Drift after {frames[Math.min(hour, frames.length - 1)].h} h</span><b>{num(frames[Math.min(hour, frames.length - 1)].dist_km)} km {frames[Math.min(hour, frames.length - 1)].toward} · {frames[Math.min(hour, frames.length - 1)].sea_pct}% over sea</b></div>
          </div>
        )}
        <div className="live-shade" />

        <header className="live-top">
          <span className="sp-badge fire"><HazardIcon type="fire" size={14} color="currentColor" /> Fire carbon</span>
          <FireCalendar value={range} onChange={setRange} />
          <span className="live-pill"><i className={loading ? 'busy' : ''} />
            {loading ? `Finding fires · ${rangeText(range)}…` : err ? 'Not available' : <>{fires.length} fire{fires.length === 1 ? '' : 's'} · {rangeText(range)}</>}
          </span>
        </header>

        <div className="live-main">
          <div className="live-now">
            <div className="live-date">Fires in Indonesia · {rangeText(range)}</div>
            {err ? <div className="live-na"><b>Fires not available</b><span>{err}</span></div>
              : !data ? <div className="live-loading"><Spinner /> Finding every fire between {dS(range.start)} and {dS(range.end)} from NASA FIRMS…</div>
                : (
                  <>
                    <div className="live-big fire"><span className="num">{num(T.fires)}</span><span className="unit">fire{T.fires === 1 ? '' : 's'}</span></div>
                    <div className="live-cap">burned {haS(T.size_ha)} across Indonesia, {rangeText(range).toLowerCase().startsWith('last') ? 'in the ' + rangeText(range).toLowerCase() : rangeText(range)}</div>
                    <div className="live-most">{measured ? <><b>{haS(T.trees_lost_ha)}</b> of trees lost, about <b>{bigNum(T.trees_lost)}</b> trees</> : st ? 'Tree loss not available' : <span className="sp-measuring">Measuring forest and trees lost…</span>}{fires[0] ? <> · biggest: <button className="linkish" onClick={() => setSel(fires[0].id)}>{fires[0].place}</button></> : null}</div>
                  </>
                )}
          </div>
          {T && !loading && (
            <div className="live-details">
              <h6>{rangeText(range)}</h6>
              <div><span>Fires</span><b className="num">{num(T.fires)}</b></div>
              <div><span>Hotspot detections</span><b className="num">{num(T.hotspots)}</b></div>
              <div><span>Area burned</span><b className="num">{haS(T.size_ha)}</b></div>
              <div><span>Forest inside fires</span><b className="num">{measured ? haS(T.forest_ha) : P}</b></div>
              <div><span>Trees lost</span><b className="num">{measured ? haS(T.trees_lost_ha) : P}</b></div>
              <div><span>Carbon in burned forest</span><b className="num">{measured ? tcS(T.stock_tc) : P}</b></div>
            </div>
          )}
        </div>

        <aside className="live-panel">
          {fire ? (
            <div className="ev-detail">
              <div className="ev-head">
                <span className="ev-type" style={{ color: ft.color }}><HazardIcon type="fire" size={18} color={ft.color} /> {ft.label} fire</span>
                <button className="icon-btn" onClick={() => setSel(null)} aria-label="Close"><X size={16} /></button>
              </div>
              <h3>{fire.place}</h3>
              <div className="ev-place">{fire.first === fire.last ? dS(fire.first) : `${dS(fire.first)} – ${dS(fire.last)}`} · {fire.days} day{fire.days === 1 ? '' : 's'} burning</div>
              <div className="ev-big"><span className="num">{haBig(fire.size_ha).v}</span><span>{haBig(fire.size_ha).u} burned</span></div>
              <div className="ev-cap">{num(fire.hotspots)} hotspot detections (NASA FIRMS)</div>
              <div className="ev-grid">
                <div><span>Forest</span><b className="num">{measured ? num(fire.forest_ha) : P}</b><small>ha</small></div>
                <div><span>Trees lost</span><b className="num">{measured ? num(fire.trees_lost_ha) : P}</b><small>ha</small></div>
                <div><span>≈ Trees</span><b className="num">{measured ? bigNum(fire.trees_lost) : P}</b></div>
              </div>
              <div className={'fi-pscan' + (result ? ' done' : '')}>
                <div className="bar"><i style={{ width: `${SP.pct}%` }} /></div>
                <span>{result ? `Scan complete · ${haS(result.burned_ha)} burned · ${tcS(result.killed_tc)} killed` : scanNow?.error ? 'Scan stopped' : scanNow?.loading ? SCAN_STEPS[Math.max(0, SP.idx)]?.t + '…' : 'Zooming in…'}</span>
              </div>
              <div className="ev-actions">
                <button className="btn btn-primary fire" onClick={() => toDetail(detailRef)}><Sparkles size={15} /> {result ? 'See the results' : 'Watch the scan'} <ArrowDown size={14} /></button>
                {result && <button className="btn btn-ghost" onClick={pdf}><FileDown size={14} /> Report</button>}
              </div>
            </div>
          ) : (
            <div className="fire-week">
              <h6>Hotspots · {rangeText(range)}</h6>
              {series.length ? (
                <>
                  <div className="fw-dense">
                    {series.map((d) => <span key={d.date} className="fw-dbar" title={`${d.bin === 'week' ? `${d.date} – ${d.end}` : d.date}: ${num(d.hotspots)} hotspots`}><i style={{ height: `${Math.max(2, (100 * d.hotspots) / maxS)}%` }} /></span>)}
                  </div>
                  <div className="fw-axis"><span>{dS(series[0].date)}</span><span>{series[0].bin === 'week' ? 'per week' : 'per day'}</span><span>{dS(series[series.length - 1].end)}</span></div>
                </>
              ) : <div className="faint" style={{ fontSize: 12, padding: '8px 0' }}>{!se ? 'Loading…' : 'No hotspots'}</div>}
              <h6 style={{ marginTop: 18 }}>Fire size</h6>
              <div className="sp-tiers">{TIERS.map((t, i) => <span key={t.label}><i style={{ background: t.color }} />{t.label}<small>{i === 0 ? `< ${t.max}` : t.max === Infinity ? `${TIERS[i - 1].max}+` : `${TIERS[i - 1].max}–${t.max}`} hotspots</small></span>)}</div>
              <p className="faint sp-note">Pick a day or a range with the calendar. Click a fire to see how big it was and how many trees were lost, then analyse its carbon below.</p>
            </div>
          )}
        </aside>

        <div className="live-bottom">
          <div className="live-tabs">
            <button className="on">Fires · biggest first</button>
            <div className="lt-layers">
              {[['hot', 'Hotspots'], ['size', 'Fire size'], ['severity', 'Burn severity'], ['ml', 'ML burned'], ['co2', 'CO₂ drift'], ['labels', 'Place names']].map(([k, l]) => (
                <button key={k} className={'lt-chip fire' + (show[k] ? ' on' : '')} onClick={() => setShow({ ...show, [k]: !show[k] })}
                  disabled={(k === 'hot' && !data?.layer) || (k === 'severity' && !result?.severity_tile) || (k === 'ml' && !mlNow?.data?.ml_tile) || (k === 'co2' && !frames)}>{l}</button>
              ))}
            </div>
          </div>
          <div className="live-strip">
            {fires.slice(0, 40).map((f) => {
              const t = TIERS[tierOf(f.hotspots)]
              return (
                <button key={f.id} className={'ev-card fire-card' + (sel === f.id ? ' on' : '')} onClick={() => setSel(f.id)} style={{ '--c': t.color }}>
                  <div className="ec-top"><span className="ec-day">{f.first === f.last ? dS(f.first).slice(0, -5) : `${dS(f.first).slice(0, -5)} – ${dS(f.last).slice(0, -5)}`}</span><span className="tier-dot" /></div>
                  <HazardIcon type="fire" size={28} color={t.color} />
                  <b className="ec-title">{f.place}</b>
                  <span className="ec-place">{t.label} · {num(f.hotspots)} hotspots</span>
                  <span className="ec-co2"><b className="num">{haBig(f.size_ha).v}</b> {haBig(f.size_ha).u}</span>
                  <span className="ec-r"><TreeDeciduous size={11} /> {measured ? `${num(f.trees_lost_ha)} ha trees lost` : 'measuring trees…'}</span>
                </button>
              )
            })}
            {data && !loading && !fires.length && <div className="faint" style={{ padding: 20 }}>No fires in Indonesia in {rangeText(range)}. Try a longer range or the dry season (August to October).</div>}
          </div>
        </div>
      </section>

      <section className="sp-detail fi-wrap" ref={detailRef}>
        {!fire ? (
          <div className="page"><div className="sp-empty"><Flame size={22} /><div><b>Click a fire on the map</b><span>The map zooms in and scans the burned area; the scan, the CO₂ drift, the machine-learning analysis and the carbon appear here.</span></div></div></div>
        ) : (
          <FireIntel fire={fire} tier={ft} scan={scanNow} ml={mlNow} onScan={analyse} onML={runML} hour={hour} setHour={setHour} onReport={pdf} />
        )}
      </section>
      {preview && <ReportPreview p={preview} onClose={() => { if (preview.url) URL.revokeObjectURL(preview.url); setPreview(null) }} />}
    </div>
  )
}

export function Kpi({ label, value, note, c, big }) {
  return (
    <div className={'spd-kpi' + (big ? ' big' : '')} style={c ? { '--k': c } : undefined}>
      <span>{label}</span><b className="num">{value}</b>{note && <small>{note}</small>}
    </div>
  )
}
