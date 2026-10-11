import { useCallback, useEffect, useMemo, useState } from 'react'
import Select, { ConfirmDialog } from '../../components/Select'
import { useNavigate } from 'react-router-dom'
import { Database, Download, Play, Save, SquareDashedMousePointer, X, Flame, Layers, Leaf, Code2, FolderOpen, Trash2, RefreshCw, Boxes, Crosshair } from 'lucide-react'
import { del, get, post } from '../../api'
import { useAuth } from '../../auth'
import { useToast } from '../../toast'
import { Modal, Spinner } from '../../components/ui'
import { HazardIcon } from '../../components/hazards'
import { num } from '../../format'
import MineMap from './MineMap'
import AreaData, { cellColor } from './AreaData'
import { CLUSTER, GRChart, HBars, TYPE_COLOR, Timeline, clusterColor, grOf, pearson, ramp } from './charts'

const TYPES = [['earthquake', 'Quakes', 'USGS'], ['volcano', 'Volcano', 'NASA EONET'], ['fire', 'Wildfire', 'NASA EONET'], ['fire_hotspots', 'Hotspots', 'NASA FIRMS'],
  ['flood', 'Flood', 'NASA EONET'], ['storm', 'Storm', 'NASA EONET'], ['landslide', 'Landslide', 'NASA EONET']]
const COLOR_MODES = [['cluster', 'Cluster'], ['depth', 'Depth'], ['mag', 'Magnitude'], ['type', 'Type'], ['carbon', 'Carbon']]
const DEPTH_EDGES = [0, 10, 20, 35, 50, 70, 100, 150, 200, 300, 450, 700]
const today = new Date().toISOString().slice(0, 10)
const yearsAgo = (n) => { const d = new Date(); d.setFullYear(d.getFullYear() - n); return d.toISOString().slice(0, 10) }
const rank = (e) => (e.type === 'earthquake' ? e.mag ?? 0 : e.type === 'volcano' ? 5 : 2 + Math.min(1, (e.mag ?? 0) / 100))
const big = (t) => (t == null ? '—' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt` : t >= 1e3 ? `${(t / 1e3).toFixed(1)} kt` : `${Math.round(t)} t`)

function toCSV(rows) {
  const cols = ['id', 'type', 'source', 'time', 'lon', 'lat', 'depth_km', 'mag', 'mag_type', 'place', 'cluster', 'cluster_size', 'dist_centre_km', 'days_into_seq', 'nn_km',
    'co2e_t', 'co2e_ci90_t', 'green_ha', 'trees_ha', 'agbd_mg_ha', 'soc_t_ha', 'canopy_m', 'rain30_mm', 'url']
  const esc = (v) => (v == null ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v)
  return [cols.join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\n')
}
function download(name, text, type = 'text/csv') {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

export default function Mining() {
  const nav = useNavigate()
  const toast = useToast()
  const { system } = useAuth()
  const [presets, setPresets] = useState({})
  const [region, setRegion] = useState('indonesia')
  const [start, setStart] = useState(yearsAgo(10))
  const [end, setEnd] = useState(today)
  const [minMag, setMinMag] = useState(4.5)
  const [types, setTypes] = useState(new Set(['earthquake', 'volcano', 'fire', 'flood']))
  const [eps, setEps] = useState(25)
  const [minPts, setMinPts] = useState(8)
  const [epsDays, setEpsDays] = useState(0)
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState(false)
  const [sel, setSel] = useState(null)
  const [selecting, setSelecting] = useState(false)
  const [mode, setMode] = useState('cluster')
  const [heat, setHeat] = useState(false)
  const [focus, setFocus] = useState(null)
  const [hover3d, setHover3d] = useState(null)
  const [carbon, setCarbon] = useState({})
  const [enriching, setEnriching] = useState(false)
  const [datasets, setDatasets] = useState([])
  const [showSave, setShowSave] = useState(false)
  const [showApi, setShowApi] = useState(false)
  const [area, setArea] = useState(null)
  const [areaBusy, setAreaBusy] = useState(false)
  const [areaErr, setAreaErr] = useState(null)
  const [gridN, setGridN] = useState(12)
  const [gridVar, setGridVar] = useState('co2e_t')
  const [adTab, setAdTab] = useState('overview')
  const [sort, setSort] = useState('mag')
  const [tab, setTab] = useState('area')
  const [delSet, setDelSet] = useState(null)

  useEffect(() => { get('/api/mining/presets').then((r) => setPresets(r.presets)).catch(() => {}); loadSets() }, [])
  const loadSets = () => get('/api/mining/datasets').then(setDatasets).catch(() => {})
  const qBbox = region === 'selection' && sel ? sel.map((v) => +v.toFixed(3)) : presets[region]?.bbox || [94, -11.5, 141.5, 6.5]

  const fetchData = async (refresh = false) => {
    setBusy(true); setFocus(null)
    try {
      const d = await post('/api/mining/fetch', { bbox: qBbox, start, end, min_mag: +minMag, types: [...types], eps_km: +eps, min_pts: +minPts, eps_days: +epsDays, refresh })
      setData(d); setCarbon({}); if (region !== 'selection') setSel(null)
      const bad = d.sources.filter((s) => !s.ok)
      toast(`${num(d.events.length)} events · ${d.mining.n_clusters} clusters${d.cached ? ' · from cache' : ''}${bad.length ? ` · ${bad.map((s) => s.name).join(', ')} unavailable` : ''}`, bad.length ? { error: true } : undefined)
    } catch (e) { toast(e.hint || e.message, { error: true }) } finally { setBusy(false) }
  }
  const remine = async () => {
    if (!data) return
    setBusy(true)
    try { const r = await post('/api/mining/mine', { events: data.events, eps_km: +eps, min_pts: +minPts, eps_days: +epsDays }); setData({ ...data, ...r }) }
    catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }

  const events = data?.events || []
  const inSel = useCallback((e) => !sel || (e.lon >= sel[0] && e.lon <= sel[2] && e.lat >= sel[1] && e.lat <= sel[3]), [sel])
  const selected = useMemo(() => events.filter(inSel), [events, inSel])
  const evById = useMemo(() => Object.fromEntries(events.map((e) => [e.id, e])), [events])

  const mags = events.filter((e) => e.type === 'earthquake').map((e) => e.mag)
  const mlo = Math.min(...mags, 4), mhi = Math.max(...mags, 6)
  const cmax = Math.max(1, ...Object.values(carbon).map((m) => m?.co2e_t || 0))
  const colorOf = useCallback((e) => {
    if (mode === 'cluster') return clusterColor(e.cluster)
    if (mode === 'depth') return e.depth_km == null ? TYPE_COLOR[e.type] : ramp(1 - Math.min(1, e.depth_km / 300))
    if (mode === 'mag') return e.type === 'earthquake' ? ramp((e.mag - mlo) / Math.max(0.1, mhi - mlo)) : TYPE_COLOR[e.type]
    if (mode === 'type') return TYPE_COLOR[e.type] || '#ccc'
    const c = carbon[e.id]?.co2e_t
    return c == null ? 'rgba(150,160,160,.35)' : ramp(Math.log10(1 + c) / Math.log10(1 + cmax))
  }, [mode, carbon, mlo, mhi, cmax])

  /* ---- selection analytics (computed in the browser so the box updates instantly) */
  const S = useMemo(() => {
    const q = selected.filter((e) => e.type === 'earthquake')
    const deps = q.map((e) => e.depth_km).filter((d) => d != null)
    const months = {}
    for (const e of selected) { const m = e.time?.slice(0, 7); if (!m) continue; months[m] = months[m] || { month: m, total: 0 }; months[m][e.type] = (months[m][e.type] || 0) + 1; months[m].total++ }
    const monthly = Object.values(months).sort((a, b) => a.month.localeCompare(b.month))
    const byType = {}; for (const e of selected) byType[e.type] = (byType[e.type] || 0) + 1
    const cl = {}; for (const e of selected) if (e.cluster >= 0) cl[e.cluster] = (cl[e.cluster] || 0) + 1
    const withC = selected.filter((e) => carbon[e.id]?.co2e_t != null)
    const qc = withC.filter((e) => e.type === 'earthquake')
    const r = pearson(qc.map((e) => e.mag), qc.map((e) => carbon[e.id].co2e_t))
    return {
      n: selected.length, nq: q.length, byType, monthly, gr: grOf(q.map((e) => e.mag)),
      mmax: q.length ? Math.max(...q.map((e) => e.mag)) : null,
      dmean: deps.length ? deps.reduce((a, b) => a + b, 0) / deps.length : null,
      shallow: deps.length ? deps.filter((d) => d < 70).length / deps.length : null,
      depth: DEPTH_EDGES.slice(0, -1).map((lo, i) => ({ lo, hi: DEPTH_EDGES[i + 1], n: deps.filter((d) => d >= lo && d < DEPTH_EDGES[i + 1]).length })).filter((x, i, a) => x.n > 0 || i < a.findLastIndex((y) => y.n > 0)),
      clusters: Object.entries(cl).map(([k, n]) => ({ ...(data?.mining?.clusters?.[+k] || { id: +k }), inSel: n })).sort((a, b) => b.inSel - a.inSel),
      span: monthly.length ? `${monthly[0].month} → ${monthly[monthly.length - 1].month}` : '—',
      carbonN: withC.length, carbonSum: withC.reduce((a, e) => a + carbon[e.id].co2e_t, 0), r,
    }
  }, [selected, carbon, data?.mining])

  const list = useMemo(() => [...selected].sort((a, b) => (sort === 'mag' ? rank(b) - rank(a) : sort === 'time' ? (b.time || '').localeCompare(a.time || '') : (carbon[b.id]?.co2e_t ?? -1) - (carbon[a.id]?.co2e_t ?? -1))).slice(0, 250), [selected, sort, carbon])

  const enrich = async () => {
    const pick = [...selected].filter((e) => !carbon[e.id]).sort((a, b) => rank(b) - rank(a)).slice(0, 150)
    if (!pick.length) return toast('Every event in the selection already has carbon.')
    setEnriching(true)
    try {
      const r = await post('/api/mining/enrich', { events: pick.map((e) => ({ id: e.id, type: e.type, lon: e.lon, lat: e.lat, title: e.title, time: e.time })) })
      setCarbon((c) => ({ ...c, ...Object.fromEntries(r.items.filter((x) => x.m).map((x) => [x.id, x.m])) }))
      setMode('carbon'); toast(`Carbon linked for ${r.items.length} events`)
    } catch (e) { toast(e.message, { error: true }) } finally { setEnriching(false) }
  }

  const rowsForExport = (all) => (all ? events : selected).map((e) => {
    const m = carbon[e.id] || {}
    return { ...e, co2e_t: m.co2e_t, co2e_ci90_t: m.co2e_ci90_t, green_ha: m.green_ha, trees_ha: m.trees_ha, agbd_mg_ha: m.agbd_mg_ha, soc_t_ha: m.soc_t_ha, canopy_m: m.canopy_m, rain30_mm: m.rain30_mm }
  })
  const stamp = `${start}_${end}`

  const saveSet = async (name, notes) => {
    try {
      const { labels, ...summary } = data.mining
      await post('/api/mining/datasets', { name, notes, query: { bbox: qBbox, start, end, min_mag: +minMag, types: [...types] }, params: data.mining.params, summary, events, carbon })
      toast('Dataset saved to your cloud database'); setShowSave(false); loadSets()
    } catch (e) { toast(e.message, { error: true }) }
  }
  const openSet = async (id) => {
    setBusy(true)
    try {
      const d = await get(`/api/mining/datasets/${id}`)
      const r = await post('/api/mining/mine', { events: d.events, eps_km: d.params?.eps_km ?? 25, min_pts: d.params?.min_pts ?? 8, eps_days: d.params?.eps_days ?? 0 })
      setData({ events: r.events, mining: r.mining, sources: [{ name: `Saved dataset · ${d.name}`, ok: true, count: d.events.length }], fetched_at: d.created_at })
      setCarbon(d.carbon || {}); setSel(null)
      if (d.query?.start) { setStart(d.query.start); setEnd(d.query.end); setMinMag(d.query.min_mag) }
      toast(`Opened ${d.name}`)
    } catch (e) { toast(e.message, { error: true }) } finally { setBusy(false) }
  }

  const clusterToProject = async (c) => {
    const ms = evById[c.mainshock?.id] || c
    const k = Math.cos((c.lat * Math.PI) / 180)
    const ext = Math.max((c.bbox[2] - c.bbox[0]) * 111 * k, (c.bbox[3] - c.bbox[1]) * 111) / 2
    try {
      const p = await post('/api/projects/from-event', { id: `cluster-${c.id}`, type: ms.type || 'earthquake', title: `Cluster C${c.id + 1} · ${c.mainshock?.title || ''}`.trim(), place: c.mainshock?.place || '', lon: ms.lon ?? c.lon, lat: ms.lat ?? c.lat, time: c.mainshock?.time || c.start, radius_km: Math.min(30, Math.max(5, ext)) })
      nav(`/analyze/${p.id}`)
    } catch (e) { toast(e.message, { error: true }) }
  }

  const api = `${window.location.origin}/api/mining/events?bbox=${qBbox.join(',')}&start=${start}&end=${end}&min_mag=${minMag}&types=${[...types].join(',')}&eps_km=${eps}&min_pts=${minPts}&fmt=csv`
  const hovered = hover3d
  const extract = async (b = sel, n = gridN) => {
    if (!b) return
    setAreaBusy(true); setAreaErr(null)
    try { setArea(await post('/api/mining/area', { bbox: b.map((v) => +v.toFixed(5)), grid_n: n })) }
    catch (e) { setAreaErr(e.hint || e.message); setArea(null) } finally { setAreaBusy(false) }
  }
  useEffect(() => {
    if (!sel) { setArea(null); return }
    const t = setTimeout(() => extract(sel, gridN), 350)
    return () => clearTimeout(t)
  }, [sel?.join(','), gridN])
  const cells = useMemo(() => {
    if (!area?.grid?.length || adTab !== 'grid') return null
    const col = cellColor(area.grid, gridVar)
    return area.grid.map((r) => ({ bbox: [r.west, r.south, r.east, r.north], color: col(r), label: r[gridVar] }))
  }, [area, gridVar, adTab])
  const disastersInBox = sel && data ? rowsForExport(false) : null

  return (
    <div className="mine">
      {/* ---------------- query bar */}
      <div className="mq">
        <div className="mq-title"><Database size={16} /><b>Data mining</b></div>
        <label>Region<Select variant="dark" size="sm" style={{ width: 170 }} menuWidth={240} value={region} onChange={setRegion}
          options={[...Object.entries(presets).map(([k, v]) => ({ value: k, label: v.label })), { value: 'selection', label: 'Current selection box', disabled: !sel, hint: sel ? null : 'draw a box first' }]} /></label>
        <label>From<input type="date" value={start} max={end} onChange={(e) => setStart(e.target.value)} /></label>
        <label>To<input type="date" value={end} min={start} max={today} onChange={(e) => setEnd(e.target.value)} /></label>
        <label>Min M<input type="number" step="0.1" min="2.5" max="8" value={minMag} onChange={(e) => setMinMag(e.target.value)} style={{ width: 56 }} /></label>
        <div className="mq-types">
          {TYPES.map(([k, l, src]) => (
            <button key={k} className={types.has(k) ? 'on' : ''} title={`${l} · ${src}`} style={{ '--c': TYPE_COLOR[k === 'fire_hotspots' ? 'fire' : k] }}
              onClick={() => setTypes((t) => { const n = new Set(t); n.has(k) ? n.delete(k) : n.add(k); return n })}>
              {k === 'fire_hotspots' ? <Flame size={12} /> : <HazardIcon type={k} size={12} />}{l}
            </button>
          ))}
        </div>
        <button className="btn btn-primary btn-sm mq-go" disabled={busy || !types.size} onClick={() => fetchData(false)}>{busy ? <Spinner /> : <Play size={13} />} Fetch & mine</button>
      </div>

      <div className="mbody">
        {/* ---------------- left: catalogue */}
        <aside className="mcol left">
          <section className="mp">
            <header><span className="bar" /><h5>Catalogue</h5>{data && <button className="mlink" title="Fetch again, ignoring the cache" onClick={() => fetchData(true)}><RefreshCw size={11} /></button>}</header>
            {!data ? <p className="mhint">Choose a region, a time window and the event types, then <b>Fetch & mine</b>. Earthquakes come from the USGS catalogue, other disasters from NASA EONET, fire hotspots from NASA FIRMS via Earth Engine.</p> : (
              <>
                <div className="msrc">{data.sources.map((s) => <div key={s.name} className={s.ok ? 'ok' : 'bad'} title={s.error || ''}><i />{s.name}<b>{s.ok ? num(s.count) : 'error'}</b></div>)}</div>
                <div className="mtypes">{Object.entries(data.mining.by_type).map(([t, n]) => <span key={t} style={{ '--c': TYPE_COLOR[t] }}><HazardIcon type={t} size={11} />{num(n)}</span>)}</div>
                {data.simulated && <div className="msim">SIMULATED catalogue · development mode</div>}
              </>
            )}
          </section>
          <section className="mp">
            <header><span className="bar" /><h5>Clustering</h5><span className="mtag">{data?.mining?.params?.algorithm || 'DBSCAN'}</span></header>
            <div className="mparams">
              <label>Radius ε<span><input type="number" value={eps} min="2" max="300" onChange={(e) => setEps(e.target.value)} /> km</span></label>
              <label>Min points<span><input type="number" value={minPts} min="2" max="200" onChange={(e) => setMinPts(e.target.value)} /></span></label>
              <label>Time window<span><input type="number" value={epsDays} min="0" max="3650" onChange={(e) => setEpsDays(e.target.value)} /> days</span></label>
            </div>
            <p className="mhint">Time window 0 = space only. A value (e.g. 30) gives ST-DBSCAN, which separates aftershock sequences.</p>
            <button className="btn btn-ghost btn-sm" style={{ width: '100%' }} disabled={!data || busy} onClick={remine}><Boxes size={13} /> Re-cluster</button>
            {data && <div className="mres">{data.mining.n_clusters} clusters · {num(data.mining.noise)} unclustered · {data.mining.seconds}s</div>}
          </section>
          <section className="mp grow">
            <header><span className="bar" /><h5>Events {sel ? 'in selection' : ''}</h5><span className="mtag">{num(selected.length)}</span>
              <Select variant="dark ghost" size="xs" className="msort" menuWidth={150} value={sort} onChange={setSort} options={[{ value: 'mag', label: 'by magnitude' }, { value: 'time', label: 'by time' }, { value: 'carbon', label: 'by carbon' }]} /></header>
            <div className="mlist">
              {list.map((e) => (
                <button key={e.id} className={'mrow' + (focus?.id === e.id ? ' on' : '')} onClick={() => setFocus(e)} onMouseEnter={() => setHover3d(e)} onMouseLeave={() => setHover3d(null)}>
                  <i style={{ background: colorOf(e) }} />
                  <span className="t"><b>{e.type === 'earthquake' ? `M${e.mag}` : e.title}</b><small>{e.place || `${e.lat.toFixed(2)}, ${e.lon.toFixed(2)}`}</small></span>
                  <span className="r"><small>{e.time?.slice(0, 10)}</small><small>{e.depth_km != null ? `${e.depth_km} km` : e.type}{carbon[e.id] ? ` · ${big(carbon[e.id].co2e_t)}` : ''}</small></span>
                </button>
              ))}
              {data && selected.length > 250 && <div className="mhint" style={{ textAlign: 'center' }}>Showing 250 of {num(selected.length)}. Export for the full list.</div>}
            </div>
          </section>
          <section className="mp">
            <header><span className="bar" /><h5>Saved datasets</h5><span className="mtag">cloud</span></header>
            {!datasets.length && <p className="mhint">Save a mined catalogue to reopen it or cite it later.</p>}
            {datasets.slice(0, 6).map((d) => (
              <div key={d.id} className="mset"><button onClick={() => openSet(d.id)}><FolderOpen size={12} /><span>{d.name}<small>{num(d.n_events)} events · {d.created_at.slice(0, 10)}</small></span></button>
                <a href={`/api/mining/datasets/${d.id}?fmt=csv`} title="CSV"><Download size={12} /></a>
                <button title="Delete" onClick={() => setDelSet(d)}><Trash2 size={12} /></button></div>
            ))}
          </section>
        </aside>

        {/* ---------------- centre: map + area data */}
        <main className="mcenter">
          <div className="mstage">
            <div className="mlabel">MAP VIEW <span>{data ? `${num(events.length)} events · ${data.fetched_at?.slice(0, 16).replace('T', ' ')} UTC` : 'select an area to extract its data · fetch a disaster catalogue to overlay events'}</span></div>
            <MineMap events={events} colorOf={colorOf} bbox={qBbox} sel={sel} cells={cells} setSel={setSel} selecting={selecting} setSelecting={setSelecting}
              heat={heat} focus={focus} hoverExt={hovered} onPick={setFocus} />
            <div className="mtools">
              <button className={selecting ? 'on' : ''} onClick={() => setSelecting((s) => !s)}><SquareDashedMousePointer size={13} /> {selecting ? 'Drag on the map…' : 'Select area'}</button>
              {sel && <button onClick={() => setSel(null)}><X size={13} /> Clear</button>}
              <button className={heat ? 'on' : ''} onClick={() => setHeat((h) => !h)} disabled={!data}><Layers size={13} /> Density</button>
              <span className="msep" />
              {COLOR_MODES.map(([k, l]) => <button key={k} className={mode === k ? 'on' : ''} onClick={() => setMode(k)} disabled={k === 'carbon' && !Object.keys(carbon).length}>{l}</button>)}
            </div>
            <ColorLegend mode={mode} mlo={mlo} mhi={mhi} cmax={cmax} clusters={data?.mining?.n_clusters || 0} />
            {busy && <div className="mbusy"><Spinner /> {data ? 'Mining…' : 'Fetching catalogues…'}</div>}
          </div>
          <div className="m3dwrap area">
            <AreaData sel={sel} data={area} busy={areaBusy} error={areaErr} gridN={gridN} setGridN={setGridN} gridVar={gridVar} setGridVar={setGridVar}
              tab={adTab} setTab={setAdTab} disasters={disastersInBox} onRetry={() => extract()} />
          </div>
          {hovered && (
            <div className="m3tip" style={{ top: 50, right: 16 }}>
              <b>{hovered.type === 'earthquake' ? `Magnitude ${hovered.mag}` : hovered.title}</b>
              <span>{hovered.place}</span>
              <span className="mono">{hovered.lat.toFixed(4)}, {hovered.lon.toFixed(4)}</span>
              {hovered.depth_km != null && <span>Depth {hovered.depth_km} km</span>}
              {hovered.cluster >= 0 && <span>Cluster C{hovered.cluster + 1} · {hovered.cluster_size} events</span>}
            </div>
          )}
        </main>

        {/* ---------------- right: selected area analytics */}
        <aside className="mcol right">
          <div className="mtabs">
            {[['area', 'Selected area'], ['clusters', 'Clusters'], ['carbon', 'Carbon link'], ['export', 'Research']].map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}
          </div>
          {!data ? <p className="mhint" style={{ padding: 14 }}>Analytics for the whole catalogue, or for the area inside the selection box, appear here.</p> : (
            <>
              {tab === 'area' && (
                <>
                  <section className="mp">
                    <header><span className="bar" /><h5>{sel ? 'Selected area' : 'Whole catalogue'}</h5>{sel && <span className="mtag">A–D box</span>}</header>
                    <div className="mkpi">
                      <div><span>Events</span><b>{num(S.n)}</b></div>
                      <div><span>Max M</span><b>{S.mmax ?? '—'}</b></div>
                      <div><span>b-value</span><b>{S.gr?.b ?? '—'}</b><small>{S.gr?.b_sd != null ? `± ${S.gr.b_sd}` : 'n ≥ 20 above Mc'}</small></div>
                      <div><span>Mc</span><b>{S.gr?.mc ?? '—'}</b></div>
                      <div><span>Mean depth</span><b>{S.dmean != null ? Math.round(S.dmean) : '—'}<em> km</em></b><small>{S.shallow != null ? `${Math.round(S.shallow * 100)}% shallow (<70 km)` : ''}</small></div>
                      <div><span>Span</span><b className="sm">{S.span}</b></div>
                    </div>
                    {sel && <div className="mcoords mono">A {sel[3].toFixed(2)}, {sel[0].toFixed(2)} · C {sel[1].toFixed(2)}, {sel[2].toFixed(2)}</div>}
                  </section>
                  <section className="mp"><header><span className="bar" /><h5>Gutenberg–Richter</h5><span className="mtag">log N(≥M)</span></header><GRChart gr={S.gr} />
                    {S.gr?.b != null && <p className="mhint">log₁₀N = {S.gr.a} − {S.gr.b}·M (Aki 1965 maximum likelihood; Mc by maximum curvature + 0.2). b ≈ 1 is typical of tectonic seismicity; lower b points to higher stress.</p>}</section>
                  <section className="mp"><header><span className="bar" /><h5>Depth distribution</h5></header>
                    {S.depth.length ? <HBars rows={S.depth} label={(r) => `${r.lo}–${r.hi} km`} color={(r) => ramp(1 - Math.min(1, r.lo / 300))} /> : <div className="mc-empty">No hypocentre depths</div>}</section>
                  <section className="mp"><header><span className="bar" /><h5>Events over time</h5><span className="mtag">monthly</span></header>
                    <Timeline rows={S.monthly} types={Object.keys(S.byType)} />
                    <div className="mtypes">{Object.entries(S.byType).map(([t, n]) => <span key={t} style={{ '--c': TYPE_COLOR[t] }}><HazardIcon type={t} size={11} />{num(n)}</span>)}</div></section>
                </>
              )}
              {tab === 'clusters' && (
                <section className="mp">
                  <header><span className="bar" /><h5>Clusters {sel ? 'in selection' : ''}</h5><span className="mtag">{S.clusters.length}</span></header>
                  <div className="mclist">
                    {S.clusters.slice(0, 40).map((c) => (
                      <div key={c.id} className="mcl">
                        <i style={{ background: CLUSTER[c.id % CLUSTER.length] }} />
                        <div className="t"><b>C{c.id + 1} · {num(c.n)} events</b>
                          <small>{c.mainshock?.title} · {c.mainshock?.place || ''}</small>
                          <small>{c.start?.slice(0, 10)} → {c.end?.slice(0, 10)} · {Math.round(c.days || 0)} d{c.depth_mean != null ? ` · ${c.depth_mean} km` : ''}{c.b != null ? ` · b ${c.b}` : ''}</small></div>
                        <div className="a">
                          <button title="Show on map" onClick={() => setFocus(evById[c.mainshock?.id] || { id: `c${c.id}`, lon: c.lon, lat: c.lat })}><Crosshair size={12} /></button>
                          <button title="Open as a carbon project" onClick={() => clusterToProject(c)}><Leaf size={12} /></button>
                        </div>
                      </div>
                    ))}
                    {!S.clusters.length && <p className="mhint">No clusters here. Lower Min points or raise the radius, then Re-cluster.</p>}
                  </div>
                </section>
              )}
              {tab === 'carbon' && (
                <section className="mp">
                  <header><span className="bar" /><h5>Disaster × carbon</h5></header>
                  <p className="mhint">Measures above-ground carbon on green land inside each event's impact radius (green area × GEDI L4B biomass × 0.47 × 44/12), for up to 150 of the strongest events in the {sel ? 'selection' : 'catalogue'} per click.</p>
                  <button className="btn btn-primary btn-sm" style={{ width: '100%' }} disabled={enriching} onClick={enrich}>{enriching ? <><Spinner /> Measuring in Earth Engine…</> : <><Leaf size={13} /> Link carbon to events</>}</button>
                  <div className="mkpi" style={{ marginTop: 12 }}>
                    <div><span>Events with carbon</span><b>{num(S.carbonN)}</b></div>
                    <div><span>CO₂e at risk</span><b className="sm">{big(S.carbonSum)}</b></div>
                    <div><span>r(M, CO₂e)</span><b>{S.r != null ? S.r.toFixed(2) : '—'}</b><small>Pearson, earthquakes</small></div>
                  </div>
                  {S.carbonN > 0 && <p className="mhint" style={{ marginTop: 8 }}>Sum counts each event's radius separately; overlapping radii are counted more than once.</p>}
                  {S.carbonN > 0 && (
                    <div className="mctop">
                      {[...selected].filter((e) => carbon[e.id]).sort((a, b) => carbon[b.id].co2e_t - carbon[a.id].co2e_t).slice(0, 10).map((e) => (
                        <button key={e.id} onClick={() => setFocus(e)}><span>{e.type === 'earthquake' ? `M${e.mag}` : e.title}<small>{e.place}</small></span><b>{big(carbon[e.id].co2e_t)}</b></button>
                      ))}
                    </div>
                  )}
                </section>
              )}
              {tab === 'export' && (
                <section className="mp">
                  <header><span className="bar" /><h5>Research data</h5></header>
                  <p className="mhint">Every row carries ML-ready features: cluster id and size, distance to the cluster centre, days into the sequence, nearest-neighbour distance, and the carbon metrics if linked.</p>
                  <div className="mexp">
                    <button onClick={() => download(`nusacarbon-mining-${sel ? 'selection' : 'all'}-${stamp}.csv`, toCSV(rowsForExport(false)))}><Download size={13} /> CSV · {sel ? 'selection' : 'all'}</button>
                    <button onClick={() => download(`nusacarbon-mining-${stamp}.geojson`, JSON.stringify({ type: 'FeatureCollection', features: rowsForExport(false).map(({ lon, lat, ...p }) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties: p })) }), 'application/geo+json')}><Download size={13} /> GeoJSON</button>
                    <button onClick={() => download(`nusacarbon-mining-clusters-${stamp}.json`, JSON.stringify({ query: { bbox: qBbox, start, end, min_mag: minMag, types: [...types] }, params: data.mining.params, clusters: data.mining.clusters, gr: data.mining.gr }, null, 2), 'application/json')}><Download size={13} /> Clusters JSON</button>
                    <button onClick={() => setShowSave(true)}><Save size={13} /> Save to cloud</button>
                    <button onClick={() => setShowApi(true)}><Code2 size={13} /> API</button>
                  </div>
                </section>
              )}
            </>
          )}
        </aside>
      </div>

      {delSet && <ConfirmDialog kicker="Delete dataset" title={`Delete ${delSet.name}?`} onClose={() => setDelSet(null)}
        onConfirm={async () => { await del(`/api/mining/datasets/${delSet.id}`); setDelSet(null); loadSets(); toast('Dataset deleted') }}
        message={<>The saved catalogue, its mining results and linked carbon are removed from your cloud database. <b>This cannot be undone.</b></>} detail={<div><b>{delSet.name}</b><span>{num(delSet.n_events)} events · saved {delSet.created_at.slice(0, 10)}</span></div>} />}
      {showSave && <SaveModal onClose={() => setShowSave(false)} onSave={saveSet} defaultName={`${presets[region]?.label || 'Selection'} · ${start.slice(0, 4)}–${end.slice(0, 4)} · M${minMag}+`} />}
      {showApi && (
        <Modal title="Fetch this data from your research code" width={640} onClose={() => setShowApi(false)}>
          <p className="sub">The same catalogue and mining, as CSV, JSON or GeoJSON. Log in once in the browser or with <code>/api/auth/login</code>, then reuse the <code>nc_session</code> cookie. All parameters are documented at <a href="/docs#/data%20mining" target="_blank" rel="noreferrer">/docs</a>.</p>
          <pre className="mcode">{`curl -c nc.txt -H 'content-type: application/json' \\
  -d '{"email":"you@example.com","password":"…"}' ${window.location.origin}/api/auth/login

curl -b nc.txt "${api}" -o events.csv`}</pre>
          <pre className="mcode">{`# Python
import io, pandas as pd, requests
s = requests.Session()
s.post("${window.location.origin}/api/auth/login", json={"email": "you@example.com", "password": "…"})
df = pd.read_csv(io.StringIO(s.get("${api}").text))`}</pre>
          <div className="foot"><button className="btn btn-ghost" onClick={() => navigator.clipboard?.writeText(api).then(() => toast('URL copied'))}>Copy URL</button><button className="btn btn-primary" onClick={() => setShowApi(false)}>Done</button></div>
        </Modal>
      )}
      {system?.simulated && null}
    </div>
  )
}

function ColorLegend({ mode, mlo, mhi, cmax, clusters }) {
  if (mode === 'cluster') return <div className="mleg"><b>Clusters</b>{CLUSTER.slice(0, Math.min(8, clusters)).map((c, i) => <span key={i}><i style={{ background: c }} />C{i + 1}</span>)}<span><i style={{ background: 'rgba(170,190,185,.45)' }} />noise</span></div>
  if (mode === 'type') return <div className="mleg"><b>Type</b>{Object.entries(TYPE_COLOR).map(([k, c]) => <span key={k}><i style={{ background: c }} />{k}</span>)}</div>
  const lab = mode === 'depth' ? ['300+ km', '0 km'] : mode === 'mag' ? [`M${mlo.toFixed(1)}`, `M${mhi.toFixed(1)}`] : ['0', big(cmax)]
  return <div className="mleg"><b>{mode === 'depth' ? 'Depth' : mode === 'mag' ? 'Magnitude' : 'CO₂e at risk'}</b><span>{lab[0]}</span><i className="grad" /><span>{lab[1]}</span></div>
}

function SaveModal({ onClose, onSave, defaultName }) {
  const [name, setName] = useState(defaultName)
  const [notes, setNotes] = useState('')
  return (
    <Modal title="Save dataset" sub="Stored in your cloud database with the query, clustering parameters, mining results and any linked carbon." onClose={onClose}
      foot={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-primary" onClick={() => onSave(name, notes)}>Save</button></>}>
      <div className="field"><label>Name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} /></div>
      <div className="field"><label>Research notes</label><textarea className="input" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Hypothesis, case IDs, what this sample is for…" /></div>
    </Modal>
  )
}
