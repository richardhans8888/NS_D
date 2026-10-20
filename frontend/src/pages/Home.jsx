import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowDown, ArrowUpRight, Plus, RefreshCw, X, ChevronRight } from 'lucide-react'
import { get, post } from '../api'
import { loadLive } from '../lib/liveFeed'
import { useAuth } from '../auth'
import { useToast } from '../toast'
import { num, parseDate } from '../format'
import { Seg, Spinner } from '../components/ui'
import { HAZARD, HazardIcon, Severity } from '../components/hazards'
import ProjectCard from '../components/ProjectCard'
import NewProjectModal from '../components/NewProjectModal'
import LiveMap from './live/LiveMap'
import EventConsole from './live/EventConsole'
import TimeRange, { rangeLabel } from '../components/TimeRange'
import CarbonTransition from '../components/CarbonTransition'
import HazardGuide, { HazardNote } from '../components/HazardGuide'
import CarbonFate, { useFootprint } from '../components/footprint/CarbonFate'

const TZ = 'Asia/Jakarta'
function co2(t) {
  if (t == null) return { v: '—', u: '' }
  if (t >= 1e6) return { v: (t / 1e6).toFixed(t >= 1e7 ? 1 : 2), u: 'Mt CO₂e' }
  if (t >= 1e3) return { v: (t / 1e3).toFixed(t >= 1e5 ? 0 : 1), u: 'kt CO₂e' }
  return { v: num(t), u: 't CO₂e' }
}
const co2s = (t) => { const x = co2(t); return `${x.v} ${x.u}` }
function since(s) {
  const d = parseDate(s); if (!d) return ''
  const m = (Date.now() - d) / 60000
  if (m < 1) return 'just now'
  if (m < 60) return `${Math.floor(m)} min ago`
  if (m < 1440) return `${Math.floor(m / 60)} h ago`
  return `${Math.floor(m / 1440)} d ago`
}
const wib = (s) => parseDate(s)?.toLocaleString('en-GB', { timeZone: TZ, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + ' WIB'

function Clock() {
  const [now, setNow] = useState(new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(t) }, [])
  return <>{now.toLocaleDateString('en-GB', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long' })} <span className="faint">·</span> {now.toLocaleTimeString('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit' })} WIB</>
}

export default function Home() {
  const nav = useNavigate()
  const toast = useToast()
  const { system } = useAuth()
  const [region, setRegion] = useState('indonesia')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [sel, setSel] = useState(null)
  const [tab, setTab] = useState('severe')
  const [show, setShow] = useState({ carbon: true, fires: true, labels: true, wind: true, rain: true })
  const [wx, setWx] = useState(null)
  const [projects, setProjects] = useState(null)
  const [showNew, setShowNew] = useState(false)
  const [busy, setBusy] = useState(false)
  const [range, setRange] = useState(null)      // null = live; else { start, end, label }
  const [launch, setLaunch] = useState(null)    // the carbon hand-off to the analysis page
  const mapRef = useRef(null)
  const [guide, setGuide] = useState(null)
  const [fitKey, setFitKey] = useState(0)
  const [, tick] = useState(0)

  const seq = useRef(0)
  const load = async (refresh = false) => {
    const me = ++seq.current
    setLoading(true)
    try {
      if (range) {
        const d = await get(`/api/live/history?region=${region}&start=${range.start}&end=${range.end}`)
        if (me === seq.current) setData(d)
      } else await loadLive(region, { refresh, onData: setData, isCurrent: () => me === seq.current })
    }
    catch (e) { if (me === seq.current) toast((range ? 'History: ' : 'Live feed: ') + (e.hint || e.message), { error: true }) }
    finally { if (me === seq.current) setLoading(false) }
  }
  useEffect(() => { setSel(null); setData(null); load() }, [region, range?.start, range?.end])
  useEffect(() => {
    const t = range ? null : setInterval(() => load(), 5 * 60000)        // a past window does not change: no polling
    const u = setInterval(() => tick((x) => x + 1), 30000)
    return () => { clearInterval(t); clearInterval(u) }
  }, [region, range?.start, range?.end])
  // the rail's Live button and the logo, clicked while already here: back to the whole of Indonesia
  useEffect(() => {
    const h = () => { setSel(null); setFitKey((k) => k + 1); document.querySelector('.main')?.scrollTo({ top: 0, behavior: 'smooth' }) }
    window.addEventListener('nc:home', h)
    return () => window.removeEventListener('nc:home', h)
  }, [])
  useEffect(() => { get('/api/projects').then(setProjects).catch(() => {}) }, [])
  useEffect(() => {
    const f = () => get(`/api/weather?region=${region}`).then(setWx).catch(() => setWx(null))
    f(); const t = setInterval(f, 45 * 60000); return () => clearInterval(t)
  }, [region])

  const events = data?.events || []
  const s = data?.summary
  const ev = events.find((e) => e.id === sel)
  const fp = useFootprint(ev)
  const [fpHidden, setFpHidden] = useState(() => new Set())
  const toggleFp = (id) => setFpHidden((h) => { const n = new Set(h); n.has(id) ? n.delete(id) : n.add(id); return n })
  const strip = useMemo(() => (tab === 'severe' ? events : [...events].sort((a, b) => parseDate(b.time) - parseDate(a.time))).slice(0, 12), [events, tab])
  const big = co2(s?.co2e_exposed_t)
  const days = data?.fire_days || []
  const maxDay = Math.max(1, ...days.map((d) => d.hotspots))

  const analyse = async (e) => {
    setBusy(true)
    // carbon hand-off: the map dives into the event while the carbon gathers there, then the analysis page opens
    const m = mapRef.current
    let pt = null
    try {
      const top = (document.querySelector('.main')?.scrollTop || 0) < 80
      if (m && top) {
        const p = m.project([e.lon, e.lat]), r = m.getContainer().getBoundingClientRect()
        if (p.x >= 0 && p.y >= 0 && p.x <= r.width && p.y <= r.height) pt = { x: r.left + p.x, y: r.top + p.y }
        m.easeTo({ center: [e.lon, e.lat], zoom: Math.min(13, m.getZoom() + 2.4), duration: 1500, padding: 0 })
      }
    } catch { /* no map: animate from the centre */ }
    const anim = new Promise((res) => setLaunch({ ...(pt || {}), color: HAZARD[e.type]?.color || '#3ee0a1', done: res }))
    try {
      const [p] = await Promise.all([post('/api/projects/from-event', e), anim])
      nav(`/analyze/${p.id}`, { state: { intro: { color: HAZARD[e.type]?.color || '#3ee0a1' } } })
    } catch (err) { setLaunch(null); toast(err.message, { error: true }); setBusy(false) }
  }

  return (
    <div className="live">
      <section className={'live-hero' + (ev ? ' ev-on' : '')}>
        <LiveMap onMap={(m) => { mapRef.current = m }} events={events} selected={sel} onSelect={setSel} bbox={data?.bbox} layers={data?.layers} show={show} wx={wx} region={region} fitKey={fitKey} footprint={fp.data} fpHidden={fpHidden} padLeft={ev ? 90 : 520} />
        {wx && (show.wind || show.rain) && (
          <div className="wx-legend">
            {show.wind && <><i /> Wind 10 m · avg {wx.mean_wind_ms} m/s</>}
            {show.rain && <><span className="rain-scale"><i /><span><em>0.5</em><em>2</em><em>6</em><em>12+</em></span></span> Rain mm/h · {wx.raining_pct}% of the map</>}
            <span className="faint">{wx.source}{wx.valid_time ? ` · ${wib(wx.valid_time)}` : ''}</span>
          </div>
        )}
        <div className="live-shade" />

        <header className="live-top">
          <Seg value={region} onChange={(v) => { if (v === region) { setSel(null); setFitKey((k) => k + 1) } else setRegion(v) }} options={[{ value: 'indonesia', label: 'Indonesia' }, { value: 'world', label: 'World' }]} />
          <span className={'live-pill' + (range ? ' hist' : '')}><i className={loading ? 'busy' : ''} />{range ? (loading ? `Loading ${rangeLabel(range)}… this can take a minute` : <>History · {rangeLabel(range)} · {s?.events ?? 0} events</>) : loading && !data ? 'Connecting to live feeds…' : data?.pending ? <>Live · {data.updated_at ? `updated ${since(data.updated_at)} · ` : ''}refreshing…</> : <>Live · updated {since(data?.updated_at)}</>}</span>
          <button className="icon-btn glass-btn" onClick={() => load(true)} title={range ? 'Reload this window' : 'Refresh now'} disabled={loading}><RefreshCw size={15} className={loading ? 'spinning' : ''} /></button>
          <TimeRange value={range} onChange={(r) => { setRange(r); setFitKey((k) => k + 1) }} />
          <button className="hz-btn" onClick={() => setGuide(ev?.type || 'storm')}><HazardIcon type="storm" size={14} color="currentColor" /> Hazard guide</button>
        </header>
        <button className="btn btn-primary live-new" onClick={() => setShowNew(true)}><Plus size={16} /> New project</button>

        <div className="live-main">
          <div className="live-now">
            <div className="live-date"><Clock /></div>
            {!data ? (
              <div className="live-loading"><Spinner /> {range ? `Collecting every disaster from ${rangeLabel(range)} from the USGS, GDACS and NASA archives, NASA FIRMS, RADD, CHIRPS and the NusaCarbon archive, then measuring carbon in each zone…` : 'Collecting live reports from BMKG, MAGMA, PetaBencana, USGS, GDACS, NASA, RADD and CHIRPS, then measuring carbon in each zone with Earth Engine…'}</div>
            ) : (
              <>
                {data.carbon_ok === false
                  ? <div className="live-na"><b>Carbon not measured</b><span>Earth Engine is not reachable right now, so the carbon in each zone could not be measured. The events below are still live.</span></div>
                  : <div className="live-big"><span className="num">{big.v}</span><span className="unit">{big.u}</span></div>}
                <div className="live-cap">carbon stock inside {s.events} {range ? '' : 'active '}disaster zone{s.events === 1 ? '' : 's'} {region === 'indonesia' ? 'across Indonesia' : 'worldwide'}{range ? `, ${rangeLabel(range)}` : ''}</div>
                {s.most_exposed && <button className="live-most" onClick={() => setSel(s.most_exposed.id)}>Most exposed: <b>{s.most_exposed.title}</b>{s.most_exposed.place ? `, ${s.most_exposed.place}` : ''} · {co2s(s.most_exposed.co2e_t)} within {s.most_exposed.radius_km} km <ChevronRight size={13} /></button>}
              </>
            )}
          </div>
          {s && (
            <div className="live-details">
              <h6>{range ? rangeLabel(range) : 'Live details'}</h6>
              <div><span>{range ? 'Events' : 'Active events'}</span><b className="num">{s.events}</b></div>
              <div><span>Volcanoes reporting activity</span><b className="num">{s.volcanoes}</b></div>
              <div><span>Earthquakes M5+{range ? '' : ', 7 days'}</span><b className="num">{s.quakes_m5}</b></div>
              <div><span>Fire hotspots{range ? ', whole window' : ', 72 h'}</span><b className="num">{s.hotspots_72h != null ? num(s.hotspots_72h) : '—'}</b></div>
              <div><span>Forest inside zones</span><b className="num">{num(s.forest_exposed_ha)} ha</b></div>
            </div>
          )}
        </div>

        <aside className="live-panel">
          {ev ? (
            <div className="ev-detail">
              <div className="ev-head">
                <span className="ev-type" style={{ color: HAZARD[ev.type]?.color }}><HazardIcon type={ev.type} size={18} /> {HAZARD[ev.type]?.label}</span>
                <button className="icon-btn" onClick={() => setSel(null)}><X size={16} /></button>
              </div>
              <h3>{ev.title}</h3>
              <div className="ev-place">{ev.place || '—'}</div>
              <div className="ev-meta"><Severity n={ev.severity} />{ev.magnitude && <span className="tag">{ev.magnitude}</span>}<span className="faint">{wib(ev.time)} · {since(ev.time)}</span></div>
              <div className="ev-big"><span className="num">{co2(ev.co2e_t).v}</span><span>{co2(ev.co2e_t).u}</span></div>
              <div className="ev-cap">above-ground carbon stock within {ev.radius_km} km</div>
              <div className="ev-grid">
                <div><span>Green land</span><b className="num">{ev.m ? num(ev.m.green_ha) : '—'}</b><small>ha</small></div>
                <div><span>Biomass</span><b className="num">{ev.m?.agbd_mg_ha ?? '—'}</b><small>Mg/ha</small></div>
                <div><span>Trees</span><b className="num">{ev.forest_ha != null ? num(ev.forest_ha) : '—'}</b><small>ha</small></div>
                <div><span>Soil C</span><b className="num">{ev.m?.soc_t_ha ?? '—'}</b><small>t/ha</small></div>
                <div><span>Fire px</span><b className="num">{ev.fires_72h ?? '—'}</b><small>{range ? 'window' : '72 h'}</small></div>
                <div><span>Radius</span><b className="num">{ev.radius_km}</b><small>km</small></div>
              </div>
              <CarbonFate fp={fp.data} loading={fp.loading} error={fp.error} type={ev.type} hidden={fpHidden} onToggle={toggleFp} />
              {ev.m && <button className="btn-plain ev-more" onClick={() => document.getElementById('all-events')?.scrollIntoView({ behavior: 'smooth' })}>Full methodology readout ↓</button>}
              {ev.detail && <p className="ev-detail-txt">{ev.detail}</p>}
              <HazardNote type={ev.type} />
              <div className="ev-actions">
                <button className="btn btn-primary" disabled={busy} onClick={() => analyse(ev)}>{busy ? 'Opening…' : 'Analyse this area'}</button>
                {ev.source_url && <a className="btn btn-ghost" href={ev.source_url} target="_blank" rel="noreferrer">{ev.source} <ArrowUpRight size={14} /></a>}
              </div>
            </div>
          ) : (
            <div className="fire-week">
              <h6>Fire hotspots · {range ? rangeLabel(range) : 'last 8 days'}{days.length > 8 && <span className="fw-total"> · {num(days.reduce((a, d) => a + d.hotspots, 0))} total</span>}</h6>
              {days.length > 8 ? (
                <>
                  <div className="fw-dense">
                    {days.map((d) => (
                      <span key={d.date} className="fw-dbar" title={`${d.bin === 'week' ? `${d.date} – ${d.end}` : d.date}: ${d.has_data ? num(d.hotspots) + ' hotspots' : 'not processed yet'}`}>
                        <i style={{ height: `${Math.max(2, (100 * d.hotspots) / maxDay)}%` }} />
                      </span>
                    ))}
                  </div>
                  <div className="fw-axis"><span>{new Date(days[0].date + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</span><span>{days[0].bin === 'week' ? 'per week' : 'per day'}</span><span>{new Date(days[days.length - 1].date + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</span></div>
                </>
              ) : (
              <div className="fw-row">
                {days.map((d) => (
                  <div key={d.date} className="fw-col">
                    <span className="fw-day">{new Date(d.date + 'T00:00:00').toLocaleDateString('en-GB', { weekday: 'short' })}</span>
                    <HazardIcon type="fire" size={18} color={d.has_data ? '#ff6a3d' : '#3a4a43'} />
                    <b className="num">{d.has_data ? num(d.hotspots) : '…'}</b>
                    <span className="fw-bar"><i style={{ height: `${(100 * d.hotspots) / maxDay}%` }} /></span>
                    <span className="fw-date">{d.date.slice(8)}</span>
                  </div>
                ))}
                {!days.length && <div className="faint" style={{ fontSize: 12 }}>{data ? 'Hotspot series unavailable' : 'Loading…'}</div>}
              </div>
              )}
              <p className="faint" style={{ fontSize: 11, margin: '10px 0 0' }}>NASA FIRMS detections over {region === 'indonesia' ? 'Indonesia' : 'the region'}. "…" means the day is not processed yet.</p>
            </div>
          )}
        </aside>

        <div className="live-bottom">
          <div className="live-tabs">
            <button className={tab === 'severe' ? 'on' : ''} onClick={() => setTab('severe')}>Most severe</button>
            <button className={tab === 'latest' ? 'on' : ''} onClick={() => setTab('latest')}>Latest</button>
            <div className="lt-layers">
              {[['wind', 'Wind'], ['rain', 'Rain'], ['carbon', 'Carbon density'], ['fires', 'Fire hotspots'], ['labels', 'Place names']].map(([k, l]) => (
                <button key={k} className={'lt-chip' + (show[k] ? ' on' : '')} onClick={() => setShow({ ...show, [k]: !show[k] })}
                  disabled={(k === 'wind' || k === 'rain') ? !wx : k !== 'labels' && !data?.layers?.[k]}>{l}</button>
              ))}
            </div>
            <button className="lt-all" onClick={() => document.getElementById('all-events')?.scrollIntoView({ behavior: 'smooth' })}>Event console <ArrowDown size={13} /></button>
          </div>
          <div className="live-strip">
            {strip.map((e) => {
              const c = co2(e.co2e_t)
              return (
                <button key={e.id} className={'ev-card' + (sel === e.id ? ' on' : '')} onClick={() => setSel(e.id)} style={{ '--c': HAZARD[e.type]?.color }}>
                  <div className="ec-top"><span className="ec-day">{since(e.time)}</span><Severity n={e.severity} /></div>
                  <HazardIcon type={e.type} size={30} />
                  <b className="ec-title">{e.title}</b>
                  <span className="ec-place">{e.place || e.source}</span>
                  <span className="ec-co2"><b className="num">{c.v}</b> {c.u}</span>
                  <span className="ec-r">within {e.radius_km} km</span>
                </button>
              )
            })}
            {data && !events.length && <div className="faint" style={{ padding: 20 }}>No active events reported right now.</div>}
          </div>
        </div>
      </section>

      <section className="page live-list">
        <EventConsole data={data} wx={wx} region={region} selected={sel} busy={busy} onAnalyse={analyse}
          onLocate={(id) => { setSel(id); document.querySelector('.main')?.scrollTo({ top: 0, behavior: 'smooth' }) }} />

        <div className="section-head"><h2>Your research</h2>{projects?.length > 0 && <Link to="/projects">All projects <ChevronRight size={14} style={{ verticalAlign: -2 }} /></Link>}</div>
        <div className="grid-cards">
          <button className="newcard" onClick={() => setShowNew(true)}><div style={{ textAlign: 'center' }}><Plus size={26} /><div style={{ marginTop: 8, fontWeight: 500 }}>New project</div></div></button>
          {(projects || []).slice(0, 7).map((p) => <ProjectCard key={p.id} p={p} onClick={() => nav(`/analyze/${p.id}`)} />)}
        </div>
        <p className="faint" style={{ fontSize: 12, marginTop: 30 }}>© {new Date().getFullYear()} NusaCarbon Private Technologies · {system?.simulated ? 'simulated feed' : 'live feed'}</p>
      </section>
      {showNew && <NewProjectModal onClose={() => setShowNew(false)} />}
      {launch && <CarbonTransition mode="launch" x={launch.x} y={launch.y} color={launch.color} onDone={launch.done} />}
      {guide && <HazardGuide initial={guide} counts={s?.by_type || {}} onClose={() => setGuide(null)} />}
    </div>
  )
}
