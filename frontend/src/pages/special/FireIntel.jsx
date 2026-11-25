import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, BrainCircuit, Check, Crosshair, FileText, Gauge, Loader2, Pause, Play, RefreshCw, Sparkles, Wind } from 'lucide-react'
import { num } from '../../format'
import { Compare, CountUp, Donut, Radar } from './fx'
import { LayerStack, Ruler, Sankey, WireTerrain } from './fireviz'
import FireTerrain, { SEV_COL } from './fireterrain'
import ConvWalk, { CONV_STEPS } from './convwalk'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* Fire intelligence: a dense black / white / orange dashboard under the map. The scan (live), the burn scar as a
   terrain, the stacked layers, where it burned, where the CO2 goes, the carbon flow, the machine-learning analysis
   and the carbon answers. Everything stays on this page. */

export const SCAN_STEPS = [
  { t: 'Locking on to the burned area', log: (f) => `target ${f.lat.toFixed(3)}, ${f.lon.toFixed(3)} · ${num(f.size_ha)} ha footprint`, s: 2 },
  { t: 'Sentinel-2 pictures before the fire', log: () => 'L2A · 120-day window · Cloud Score+', s: 5 },
  { t: 'Pictures after the fire', log: () => 'cloud-free composite after the last hotspot', s: 5 },
  { t: 'Sentinel-1 radar through the smoke', log: () => 'C-band VV / VH', s: 4 },
  { t: 'Burn ratio, pixel by pixel', log: () => 'dNBR = NBR before − NBR after · 30 m', s: 6 },
  { t: 'Burn severity classes', log: () => 'USGS: low · mod-low · mod-high · high', s: 4 },
  { t: 'Vegetation weighed with GEDI lidar', log: () => 'above-ground biomass × 0.47', s: 5 },
  { t: '600 air parcels into the real wind', log: () => 'hourly wind · 10 m and 850 hPa', s: 5 },
  { t: 'CO₂ tracked for 72 hours', log: () => 'turbulent spreading · cities under the smoke', s: 4 },
]
export const ML_STEPS = CONV_STEPS.map(({ t, s: secs }) => ({ t, s: secs }))

export function useSteps(steps, running, finished) {
  const [el, setEl] = useState(0)
  const t0 = useRef(0)
  useEffect(() => {
    if (!running) return
    t0.current = performance.now(); setEl(0)
    const t = setInterval(() => setEl((performance.now() - t0.current) / 1000), 120)
    return () => clearInterval(t)
  }, [running])
  const total = steps.reduce((a, s) => a + s.s, 0)
  if (finished) return { pct: 100, idx: steps.length, secs: el }
  if (!running) return { pct: 0, idx: -1, secs: 0 }
  const pct = 94 * (1 - Math.exp(-2.2 * (el / total)))
  let acc = 0, idx = steps.length - 1
  const at = (pct / 94) * total
  for (let i = 0; i < steps.length; i++) { acc += steps[i].s; if (at < acc) { idx = i; break } }
  return { pct, idx, secs: el }
}

const tc = (t) => (t == null ? '—' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt` : t >= 1e3 ? `${num(t / 1e3, 1)} kt` : `${num(t)} t`)
const haF = (h) => (h == null ? '—' : h >= 1e4 ? `${num(h / 1e3, 1)}k` : num(h))
const pctF = (x) => (x == null ? '—' : `${(100 * x).toFixed(1)}%`)
const dS = (s) => new Date(s + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const dShort = (s) => new Date(s + 'T00:00:00').toLocaleDateString('en-GB', { day: '2-digit', month: 'short' }).toUpperCase()

function Panel({ title, tag, className = '', children, idx }) {
  return (
    <section className={'p2 ' + className}>
      <i className="p2-c c-tl" /><i className="p2-c c-tr" /><i className="p2-c c-bl" /><i className="p2-c c-br" />
      <header className="p2-h">{idx && <span className="p2-i">{idx}</span>}<b>{title}</b>{tag && <span className="p2-tag">{tag}</span>}</header>
      {children}
    </section>
  )
}

export default function FireIntel({ fire, tier, scan, ml, onScan, onML, hour, setHour, onReport }) {
  const a = scan?.data
  const S = useSteps(SCAN_STEPS, !!scan?.loading, !!a)
  const M = useSteps(ML_STEPS, !!ml?.loading, !!ml?.data)
  const r = ml?.data
  const C = r?.carbon || (a && { before_tc: a.burned_stock_tc, burned_now_tc: a.released_now_tc, lost_tc: a.killed_tc, left_tc: Math.max(0, (a.burned_stock_tc || 0) - (a.killed_tc || 0)), lost_share: a.burned_stock_tc ? a.killed_tc / a.burned_stock_tc : 0 })
  const status = a ? 'SCAN COMPLETE' : scan?.loading ? `SCANNING ${Math.round(S.pct)}%` : scan?.error ? 'SCAN STOPPED' : 'STANDBY'

  return (
    <div className="fx2" style={{ '--tc': tier.color }}>
      {/* ---------------------------------------------------------------- info column | signature | scan */}
      <div className="fx2-row r0">
        <aside className="fx2-info">
          <div className="fx2-eye">FIRE INTELLIGENCE <em>//</em> {tier.label.toUpperCase()} FIRE</div>
          <h2>{fire.place}</h2>
          <div className="fx2-meta">{dShort(fire.first)} → {dShort(fire.last)} {new Date(fire.last + 'T00:00:00').getFullYear()} · {fire.days} DAYS<br />{fire.lat.toFixed(4)}°, {fire.lon.toFixed(4)}° · <span className={a ? 'ok' : 'run'}>{status}</span></div>
          <div className="fx2-cells">
            <div><span>FOOTPRINT</span><b><CountUp value={fire.size_ha} /></b><small>HA</small></div>
            <div><span>HOTSPOTS</span><b><CountUp value={fire.hotspots} /></b><small>NASA FIRMS</small></div>
            <div><span>DAYS</span><b><CountUp value={fire.days} /></b><small>BURNING</small></div>
            <div><span>TREES LOST</span><b>{fire.trees_lost_ha != null ? <CountUp value={fire.trees_lost_ha} /> : '…'}</b><small>HA · RADD</small></div>
          </div>
          <div className="fx2-icons">
            <div><Crosshair size={20} /><b>SCAN</b><small>Sentinel-1 + 2 before and after</small></div>
            <div><Gauge size={20} /><b>MEASURE</b><small>burn severity, biomass, carbon</small></div>
            <div><Wind size={20} /><b>TRACK</b><small>CO₂ drift for 72 hours</small></div>
            <div><BrainCircuit size={20} /><b>PREDICT</b><small>convolution + random forest</small></div>
          </div>
          <p className="fx2-desc">The map zoomed onto the burned area and scanned it from space. Below: what burned and how badly, the carbon in it, where the smoke and CO₂ drift, and a machine-learning check of every 30 m pixel.</p>
          <div className="fx2-act">
            <button className="b2" onClick={onScan} disabled={scan?.loading}><RefreshCw size={14} className={scan?.loading ? 'spinning' : ''} /> {a ? 'Rescan' : 'Scan'}</button>
            <button className="b2 hot" onClick={onReport} disabled={!a}><FileText size={14} /> Report</button>
          </div>
        </aside>
        <Panel idx="01" title="The land, the trees and the fire" tag="SATELLITE ON 3D TERRAIN · DRAG TO TURN" className="sig">
          <FireTerrain fire={fire} a={a} scanning={!!scan?.loading} />
          <div className="sig-tl"><span>CENTRE</span><b>{fire.lat.toFixed(4)}° {fire.lat < 0 ? 'S' : 'N'}</b><b>{fire.lon.toFixed(4)}° E</b><span style={{ marginTop: 8 }}>SCANNED</span><b>{a ? `${haF(a.area_ha)} HA` : '—'}</b></div>
          <div className="sig-tr">
            {(a?.severity || [{ name: 'Low' }, { name: 'Moderate-low' }, { name: 'Moderate-high' }, { name: 'High' }]).map((s, i) => (
              <div key={s.name}><i style={{ background: SEV_COL[s.name] || '#ff6a3d' }} /><span>{s.name.toUpperCase()}</span><b>{s.area_ha != null ? `${haF(s.area_ha)} HA` : '—'}</b></div>
            ))}
          </div>
          <div className="sig-b">
            <div><span>MEAN dNBR</span><b>{a?.dnbr_mean != null ? a.dnbr_mean.toFixed(3) : '—'}</b></div>
            <Ruler value={a?.dnbr_mean} min={0} max={0.8} marks={[0.1, 0.27, 0.44, 0.66]} />
            <div className="sig-scale"><span>0</span><span>LOW .10</span><span>.27</span><span>.44</span><span>HIGH .66</span><span>.80</span></div>
          </div>
        </Panel>
        <Panel title="Scan" tag={a ? `${a.images.pre}+${a.images.post} S2 · ${a.images.radar} S1` : `${Math.round(S.secs)} S`} className="con">
          <div className="con-top"><Radar pct={S.pct} done={!!a} label="scanning" /></div>
          <ol className="con-steps">
            {SCAN_STEPS.map((st, i) => {
              const state = a ? 'ok' : i < S.idx ? 'ok' : i === S.idx ? 'run' : 'wait'
              const log = i === 2 && a ? (a.images.post ? `${a.images.post} pictures after the fire` : 'none yet · hotspot footprint') : i === 4 && a?.dnbr_mean != null ? `mean dNBR ${a.dnbr_mean.toFixed(3)}` : i === 6 && a?.agb_mg_ha != null ? `${num(a.agb_mg_ha)} Mg/ha where it burned` : i === 8 && a?.plume?.frames ? `${a.plume.frames[4]?.dist_km ?? '—'} km ${a.plume.frames[4]?.toward ?? ''} after 24 h` : st.log(fire)
              return <li key={i} className={state}><span className="ic">{state === 'ok' ? <Check size={11} /> : state === 'run' ? <Loader2 size={11} className="spinning" /> : String(i + 1).padStart(2, '0')}</span><div><b>{st.t}</b>{state !== 'wait' && <code>› {log}</code>}</div></li>
            })}
          </ol>
          {scan?.error && <div className="fi-err"><AlertTriangle size={15} /> {scan.error}</div>}
        </Panel>
      </div>

      {/* ---------------------------------------------------------------- quick tiles */}
      <div className="fx2-tiles">
        <Tile k="BURNED" v={a?.burned_ha} u="HA" f={haF} r={[a?.burned_ha, 0, Math.max(1, fire.size_ha)]} />
        <Tile k="FOREST BURNED" v={a?.burned_forest_ha} u="HA" f={haF} r={[a?.burned_forest_ha, 0, Math.max(1, a?.burned_ha || 1)]} />
        <Tile k="BIOMASS" v={a?.agb_mg_ha} u="MG/HA" f={num} r={[a?.agb_mg_ha, 0, 300]} />
        <Tile k="CARBON BEFORE" v={C?.before_tc} u="C" f={tc} hot />
        <Tile k="CARBON LOST" v={C?.lost_tc} u="C" f={tc} r={[C?.lost_share, 0, 1]} hot />
        <Tile k="CO₂ IN THE FIRE" v={a?.released_now_co2e} u="CO₂" f={tc} />
        <Tile k="TREES KILLED" v={a?.trees_killed_est} u="EST." f={num} />
        <Tile k="SMOKE · 24 H" v={a?.plume?.frames?.[4]?.dist_km} u={`KM ${a?.plume?.frames?.[4]?.toward || ''}`} f={num} />
      </div>

      {a && <Layers a={a} r={r} fire={fire} />}
      {a && <Burned a={a} />}
      {a && <Plume a={a} hour={hour} setHour={setHour} />}
      {a && C && <Flow C={C} sinks={a.plume?.sinks} ml={!!r} />}
      {a && <MLBlock ml={ml} M={M} onML={onML} a={a} fire={fire} />}
      {r && <Answers r={r} />}
      {a && (
        <section className="fx2-rep">
          <div><span className="p2-tag">REPORT · 10 PAGES · STRICTLY CONFIDENTIAL</span><b>The full fire report</b><p>The fire, satellite evidence, burn severity, the machine-learning map, carbon accounting, where the CO₂ goes, method and sources. Preview first, then download.</p></div>
          <button className="b2 hot big" onClick={onReport}><FileText size={16} /> Preview the report</button>
        </section>
      )}
    </div>
  )
}

function Tile({ k, v, u, f, r, hot }) {
  return (
    <div className={'t2' + (hot ? ' hot' : '')}>
      <span>{k}</span>
      <b>{v == null ? '—' : <CountUp value={v} format={f} />}</b>
      <small>{u}</small>
      {r ? <Ruler value={r[0]} min={r[1]} max={r[2]} n={24} /> : <div className="t2-bar" />}
    </div>
  )
}

function Layers({ a, r, fire }) {
  const layers = [
    { key: 'plume', label: 'CO₂ DRIFT', sub: a.plume?.frames ? `${num(a.plume.frames[6]?.dist_km)} KM ${a.plume.frames[6]?.toward} · 72 H` : 'NOT MODELLED', src: null, tone: 'plume' },
    { key: 'ml', label: 'ML BURNED', sub: r ? `${haF(r.burned_ha)} HA · ${pctF(r.accuracy)} ACC.` : 'RUN THE MODEL BELOW', src: r?.picture, tone: 'ml' },
    { key: 'sev', label: 'BURN SEVERITY', sub: `${haF(a.burned_ha)} HA · dNBR ${a.dnbr_mean != null ? a.dnbr_mean.toFixed(2) : '—'}`, src: a.pictures?.severity },
    { key: 'after', label: 'AFTER', sub: `${dShort(a.post_window[0])} → ${dShort(a.post_window[1])} · ${a.images.post} IMG`, src: a.pictures?.after },
    { key: 'before', label: 'BEFORE', sub: `${dShort(a.pre_window[0])} → ${dShort(a.pre_window[1])} · ${a.images.pre} IMG`, src: a.pictures?.before },
  ]
  return (
    <div className="fx2-row r2">
      <Panel idx="02" title="Layers" tag="WHAT THE SCAN STACKED · HOVER TO SPREAD" className="lay">
        <LayerStack layers={layers} />
      </Panel>
      <Panel title="Layer index" tag={`${layers.length} LAYERS`} className="idx">
        <table className="idx-t">
          <tbody>
            {layers.map((l, i) => (
              <tr key={l.key}>
                <td className="n">{String(layers.length - i).padStart(2, '0')}</td>
                <td className="th">{l.src ? <img src={l.src} alt="" /> : <span className={'ph ' + (l.tone || '')} />}</td>
                <td><b>{l.label}</b><small>{l.sub}</small></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="idx-src">SOURCES · SENTINEL-2 L2A · SENTINEL-1 GRD · NASA FIRMS · GEDI L4B · HANSEN GFC · RADD · OPEN-METEO</div>
      </Panel>
      <Histogram a={a} />
    </div>
  )
}

/** Area per burn class drawn as a histogram curve, with the class table under it. */
function Histogram({ a }) {
  const rows = [{ name: 'Unburned', area_ha: a.unburned_ha || 0, color: '#3a3a3a', min: -0.1 }, ...a.severity]
  const max = Math.max(1, ...rows.map((x) => x.area_ha))
  const W = 300, H = 150
  const pts = rows.map((x, i) => [20 + (i * (W - 40)) / (rows.length - 1), H - 12 - ((H - 30) * x.area_ha) / max])
  const path = pts.reduce((d, [x, y], i) => (i ? `${d} S ${x - 18},${y} ${x},${y}` : `M ${x},${y}`), '')
  const tot = rows.reduce((t, x) => t + x.area_ha, 0) || 1
  return (
    <Panel title="Severity histogram" tag="AREA PER dNBR CLASS" className="hist">
      <svg viewBox={`0 0 ${W} ${H}`} className="hist-svg">
        <defs><linearGradient id="hg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#ff6a3d" stopOpacity=".55" /><stop offset="1" stopColor="#ff6a3d" stopOpacity="0" /></linearGradient></defs>
        {[0.25, 0.5, 0.75].map((k) => <line key={k} x1="10" x2={W - 10} y1={H - 12 - (H - 30) * k} y2={H - 12 - (H - 30) * k} stroke="rgba(255,255,255,.06)" />)}
        <path d={`${path} L ${pts[pts.length - 1][0]},${H - 12} L ${pts[0][0]},${H - 12} Z`} fill="url(#hg)" />
        <path d={path} fill="none" stroke="#ff6a3d" strokeWidth="1.6" />
        {pts.map(([x, y], i) => <g key={i}><line x1={x} x2={x} y1={y} y2={H - 12} stroke="rgba(255,255,255,.2)" strokeDasharray="2 3" /><circle cx={x} cy={y} r="3" fill={i ? '#fff' : '#777'} /></g>)}
      </svg>
      <table className="hist-t"><tbody>
        {rows.map((x) => <tr key={x.name}><td><i style={{ background: x.color }} />{x.name.toUpperCase()}</td><td>{haF(x.area_ha)} HA</td><td>{((100 * x.area_ha) / tot).toFixed(1)}%</td></tr>)}
      </tbody></table>
      <div className="hist-f"><span>MEAN dNBR</span><b>{a.dnbr_mean != null ? a.dnbr_mean.toFixed(3) : '—'}</b><span>SOURCE</span><b>{a.severity_source === 'sentinel-2' ? 'SENTINEL-2' : a.severity_source === 'sentinel-2+hotspots' ? 'SENTINEL-2 + HOTSPOTS' : 'HOTSPOTS'}</b></div>
    </Panel>
  )
}

function Burned({ a }) {
  const maxA = Math.max(1, ...a.severity.map((s) => s.area_ha))
  const p = a.pictures || {}
  return (
    <Panel idx="03" title="Where it burned" tag={a.severity_source === 'sentinel-2' ? 'SENTINEL-2 dNBR · DRAG TO COMPARE' : a.severity_source === 'hotspots' ? 'HOTSPOT FOOTPRINT · NO CLEAR PICTURE YET' : 'SENTINEL-2 dNBR + HOTSPOTS UNDER CLOUD · DRAG TO COMPARE'} className="burn">
      {a.severity_source === 'sentinel-2+hotspots' && <div className="fi-warn"><AlertTriangle size={15} /> Cloud or smoke hid part of the ground on every pass since the fire: there the burned area is the NASA hotspot footprint at moderate-low severity. It sharpens by itself as clearer pictures arrive.</div>}
      {a.severity_source === 'hotspots' && <div className="fi-warn"><AlertTriangle size={15} /> No cloud-free picture after this fire yet: the burned area is the hotspot footprint at moderate-low severity. It sharpens by itself once Sentinel-2 sees the ground.</div>}
      <div className="burn-g">
        {p.before && p.after ? <Compare before={p.before} after={p.after} labels={['Before', 'After']} /> : <div className="fi-nopic">{p.before ? <img src={p.before} alt="Before" /> : null}<span>{p.before ? 'Before · no clear picture after yet' : 'No cloud-free picture yet'}</span></div>}
        {p.severity ? <figure className="fi-sevpic"><img src={p.severity} alt="Burn severity" /><figcaption>BURN SEVERITY · WHITE = SCANNED AREA</figcaption></figure> : <div className="fi-nopic"><span>Severity map not available</span></div>}
        <div className="burn-side">
          <div className="fi-big"><span>BURNED AREA</span><b><CountUp value={a.burned_ha} /></b><small>HA · {num(a.burned_forest_ha)} HA FOREST · {num(a.unburned_ha)} HA UNBURNED</small></div>
          <div className="fi-sev">
            {a.severity.map((s, i) => (
              <div key={s.code} className="fi-sev-row" style={{ '--c': s.color, '--i': i }}>
                <span className="n"><i />{s.name}</span>
                <span className="bar"><i style={{ width: `${(100 * s.area_ha) / maxA}%` }} /></span>
                <span className="v">{haF(s.area_ha)}</span>
              </div>
            ))}
          </div>
          <div className="fi-mini">
            <div><span>CARBON BEFORE</span><b>{tc(a.burned_stock_tc)} C</b></div>
            <div><span>CARBON KILLED</span><b>{tc(a.killed_tc)} C</b></div>
            <div><span>TREES LOST · RADAR</span><b>{num(a.trees_lost_ha)} HA</b></div>
            <div><span>BIOMASS</span><b>{a.agb_mg_ha != null ? num(a.agb_mg_ha) : '—'} MG/HA</b></div>
          </div>
        </div>
      </div>
    </Panel>
  )
}

function Plume({ a, hour, setHour }) {
  const pl = a.plume
  const [play, setPlay] = useState(true)
  const frames = pl?.frames || []
  useEffect(() => {
    if (!play || frames.length < 2) return
    const t = setInterval(() => setHour((h) => (h + 1) % frames.length), 1700)
    return () => clearInterval(t)
  }, [play, frames.length])
  if (!pl || pl.error || !frames.length) return (
    <Panel idx="04" title="Where does the CO₂ go?" tag="WIND SERVICE UNREACHABLE"><div className="fi-warn"><AlertTriangle size={15} /> The drift could not be modelled this time. {pl?.error || ''}</div></Panel>
  )
  const f = frames[Math.min(hour, frames.length - 1)]
  const d24 = frames.find((x) => x.h === 24) || f
  const last = frames[frames.length - 1]
  const sinks = pl.sinks || {}
  const cities = [...new Map(frames.flatMap((x) => x.cities || []).map((c) => [c.name, c])).values()]
  return (
    <Panel idx="04" title="Where does the CO₂ go?" tag={`600 PARCELS · 72 H · ${pl.synthetic ? 'ILLUSTRATIVE WIND' : 'REAL HOURLY WIND'}`} className="plume">
      <div className="fi-plume">
        <div className="fi-plume-view">
          <PlumeCanvas frames={frames} hour={hour} origin={[a.lon, a.lat]} track={pl.track} />
          <div className="fi-hours">
            <button className="fi-play" onClick={() => setPlay(!play)} aria-label={play ? 'Pause' : 'Play'}>{play ? <Pause size={14} /> : <Play size={14} />}</button>
            {frames.map((x, i) => <button key={x.h} className={i === hour ? 'on' : ''} onClick={() => { setHour(i); setPlay(false) }}>{x.h}H</button>)}
          </div>
        </div>
        <div className="fi-plume-side">
          <div className="fi-now">
            <span>AFTER {f.h} HOUR{f.h === 1 ? '' : 'S'}</span>
            <b>{num(f.dist_km)} km <em>{f.toward}</em></b>
            <small>PLUME CENTRE · SPREAD {num(f.spread_km)} KM · {num(f.area_km2)} KM² · {f.sea_pct}% OVER SEA</small>
          </div>
          <div className="pl-grid">
            <div><span>24 H</span><b>{num(d24.dist_km)} km {d24.toward}</b></div>
            <div><span>72 H</span><b>{num(last.dist_km)} km {last.toward}</b></div>
            <div><span>CO₂ IN THE FIRE</span><b>{tc(pl.t_co2)}</b></div>
            <div><span>PEAK, {f.h} H</span><b>{f.peak_ppm >= 0.01 ? f.peak_ppm.toFixed(2) : '< 0.01'} ppm</b></div>
          </div>
          <div className="pl-cities"><span>UNDER THE SMOKE</span><p>{cities.length ? cities.slice(0, 6).map((c) => c.name).join(' · ') : 'No large city under the plume in the first three days.'}</p></div>
          <div className="fi-fate">
            <Donut size={112} stroke={12} parts={[{ v: sinks.atmosphere || 0.46, color: '#ff6a3d' }, { v: sinks.ocean || 0.25, color: 'rgba(255,255,255,.75)' }, { v: sinks.land || 0.29, color: 'rgba(255,255,255,.3)' }]} center={<><b>{tc(a.killed_co2e)}</b><span>CO₂ in time</span></>} />
            <p>After the first weeks the CO₂ mixes into the whole atmosphere: <strong className="a">{pctF(sinks.atmosphere)}</strong> stays in the air, <strong className="o">{pctF(sinks.ocean)}</strong> goes into the ocean, <strong className="l">{pctF(sinks.land)}</strong> into plants on land (Global Carbon Budget).</p>
          </div>
          <div className="fi-years">
            {a.emissions.map((e) => <div key={e.years} style={{ '--h': `${e.share * 100}%` }}><i /><b>{Math.round(e.share * 100)}%</b><small>{e.years === 0 ? 'FIRE' : `${e.years} YR`}</small></div>)}
          </div>
        </div>
        <div className="pl-table">
          <span className="p2-tag">HOUR BY HOUR</span>
          <table><thead><tr><th>T</th><th>KM</th><th>DIR</th><th>SPREAD</th><th>SEA</th><th>PPM</th></tr></thead>
            <tbody>{frames.map((x, i) => <tr key={x.h} className={i === hour ? 'on' : ''} onClick={() => { setHour(i); setPlay(false) }}><td>{x.h}H</td><td>{num(x.dist_km)}</td><td>{x.toward}</td><td>{num(x.spread_km)}</td><td>{x.sea_pct}%</td><td>{x.peak_ppm >= 0.01 ? x.peak_ppm.toFixed(2) : '<.01'}</td></tr>)}</tbody>
          </table>
          <div className="pl-compass"><svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="44" /><circle cx="50" cy="50" r="28" />{['N', 'E', 'S', 'W'].map((d, i) => <text key={d} x={50 + 38 * Math.sin((i * Math.PI) / 2)} y={53 - 38 * Math.cos((i * Math.PI) / 2)}>{d}</text>)}<line x1="50" y1="50" x2={50 + 40 * Math.sin(((f.bearing || 0) * Math.PI) / 180)} y2={50 - 40 * Math.cos(((f.bearing || 0) * Math.PI) / 180)} /><circle cx="50" cy="50" r="3" /></svg><div><span>BEARING</span><b>{f.bearing ?? '—'}° {f.toward}</b></div></div>
        </div>
      </div>
    </Panel>
  )
}

/** The plume on a dark mini-map: coastline, graticule, the fire, the path of the plume centre and the parcels. */
function PlumeCanvas({ frames, hour, origin, track }) {
  const ref = useRef(null)
  const coast = useRef(null)
  const [ready, setReady] = useState(false)
  useEffect(() => { fetch('/geo/indonesia.json').then((r) => r.json()).then((f) => { coast.current = f; setReady(true) }).catch(() => setReady(true)) }, [])
  const ext = useMemo(() => {
    const xs = [origin[0]], ys = [origin[1]]
    frames.forEach((f) => (f.points || []).forEach((p) => { xs.push(p[0]); ys.push(p[1]) }))
    xs.sort((a, b) => a - b); ys.sort((a, b) => a - b)
    const q = (arr, k) => arr[Math.floor((arr.length - 1) * k)]
    let w = q(xs, 0.02), e = q(xs, 0.98), s = q(ys, 0.02), n = q(ys, 0.98)
    w = Math.min(w, origin[0]); e = Math.max(e, origin[0]); s = Math.min(s, origin[1]); n = Math.max(n, origin[1])
    const pad = Math.max(0.3, (e - w) * 0.12, (n - s) * 0.12)
    return [w - pad, s - pad, e + pad, n + pad]
  }, [frames, origin[0], origin[1]])
  const prev = useRef({ pts: null })
  useEffect(() => {
    const cv = ref.current
    if (!cv) return
    const ctx = cv.getContext('2d')
    const dpr = maxDpr()
    const W = cv.clientWidth, H = cv.clientHeight
    cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    const [w, s, e, n] = ext
    const sc = Math.min(W / (e - w), H / (n - s))
    const ox = (W - sc * (e - w)) / 2, oy = (H - sc * (n - s)) / 2
    const X = (x) => ox + (x - w) * sc, Y = (y) => oy + (n - y) * sc
    const target = frames[Math.min(hour, frames.length - 1)]?.points || []
    const from = prev.current.pts && prev.current.pts.length === target.length ? prev.current.pts : target.map(() => [origin[0], origin[1], 0])
    let raf
    const t0 = performance.now()
    const draw = (t) => {
      const k = Math.min(1, (t - t0) / 1100), ease = 1 - Math.pow(1 - k, 3)
      ctx.clearRect(0, 0, W, H)
      ctx.fillStyle = '#050505'; ctx.fillRect(0, 0, W, H)
      ctx.strokeStyle = 'rgba(255,255,255,.06)'; ctx.lineWidth = 1; ctx.font = '10px "JetBrains Mono", monospace'; ctx.fillStyle = 'rgba(255,255,255,.35)'
      const step = (e - w) > 8 ? 2 : (e - w) > 3 ? 1 : 0.5
      for (let x = Math.ceil(w / step) * step; x < e; x += step) { ctx.beginPath(); ctx.moveTo(X(x), 0); ctx.lineTo(X(x), H); ctx.stroke(); ctx.fillText(`${x.toFixed(step < 1 ? 1 : 0)}°E`, X(x) + 3, H - 6) }
      for (let y = Math.ceil(s / step) * step; y < n; y += step) { ctx.beginPath(); ctx.moveTo(0, Y(y)); ctx.lineTo(W, Y(y)); ctx.stroke(); ctx.fillText(`${Math.abs(y).toFixed(step < 1 ? 1 : 0)}°${y < 0 ? 'S' : 'N'}`, 4, Y(y) - 3) }
      if (coast.current?.geometry) {
        ctx.fillStyle = 'rgba(255,255,255,.05)'; ctx.strokeStyle = 'rgba(255,255,255,.4)'; ctx.lineWidth = 0.8
        for (const poly of coast.current.geometry.coordinates) {
          ctx.beginPath()
          poly[0].forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y))))
          ctx.closePath(); ctx.fill(); ctx.stroke()
        }
      }
      if (track?.length > 1) {
        const upto = frames[Math.min(hour, frames.length - 1)].h
        ctx.setLineDash([5, 5]); ctx.lineDashOffset = -t / 40; ctx.strokeStyle = 'rgba(255,255,255,.75)'; ctx.lineWidth = 1.4
        ctx.beginPath(); track.filter((p) => p[2] <= upto).forEach(([x, y], i) => (i ? ctx.lineTo(X(x), Y(y)) : ctx.moveTo(X(x), Y(y)))); ctx.stroke(); ctx.setLineDash([])
      }
      ctx.globalCompositeOperation = 'lighter'
      const cur = target.map((p, i) => [from[i][0] + (p[0] - from[i][0]) * ease, from[i][1] + (p[1] - from[i][1]) * ease, p[2]])
      for (const [x, y, up] of cur) {
        const g = ctx.createRadialGradient(X(x), Y(y), 0, X(x), Y(y), 6)
        g.addColorStop(0, up ? 'rgba(255,255,255,.5)' : 'rgba(255,120,60,.6)'); g.addColorStop(1, 'rgba(0,0,0,0)')
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(X(x), Y(y), 6, 0, 6.283); ctx.fill()
      }
      ctx.globalCompositeOperation = 'source-over'
      const pulse = 8 + 4 * Math.sin(t / 220)
      ctx.strokeStyle = 'rgba(255,106,61,.6)'; ctx.beginPath(); ctx.arc(X(origin[0]), Y(origin[1]), pulse + 6, 0, 6.283); ctx.stroke()
      ctx.fillStyle = '#ff6a3d'; ctx.beginPath(); ctx.arc(X(origin[0]), Y(origin[1]), 4.5, 0, 6.283); ctx.fill()
      const km = 100, px = (km / (111.32 * Math.cos((origin[1] * Math.PI) / 180))) * sc
      ctx.strokeStyle = 'rgba(255,255,255,.6)'; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(W - 20 - px, H - 18); ctx.lineTo(W - 20, H - 18); ctx.stroke()
      ctx.fillStyle = 'rgba(255,255,255,.7)'; ctx.fillText(`${km} KM`, W - 20 - px, H - 24)
      if (k === 1) prev.current.pts = cur
      raf = frame(draw, ref.current)
    }
    raf = frame(draw, ref.current)
    return () => cancelFrame(raf)
  }, [hour, ext, ready, frames])
  return (
    <div className="fi-canvas">
      <canvas ref={ref} />
      <div className="fi-canvas-legend"><span><i className="lo" />NEAR THE GROUND</span><span><i className="up" />LIFTED ~1.5 KM</span><span><i className="tr" />PLUME CENTRE PATH</span></div>
    </div>
  )
}

function Flow({ C, sinks = {}, ml }) {
  const before = C.before_tc || 0, lost = C.lost_tc || 0, now = C.burned_now_tc || 0, rot = Math.max(0, lost - now), alive = Math.max(0, before - lost)
  const sk = { atmosphere: sinks.atmosphere || 0.46, ocean: sinks.ocean || 0.25, land: sinks.land || 0.29 }
  const cols = [
    [{ id: 'b', label: 'CARBON BEFORE', v: before }],
    [{ id: 'al', label: 'STILL ALIVE', v: alive }, { id: 'now', label: 'BURNED IN THE FIRE', v: now, hot: true }, { id: 'rot', label: 'ROTS IN 30 YEARS', v: rot, hot: true }],
    [{ id: 'pl', label: 'STAYS IN PLANTS', v: alive }, { id: 'atm', label: 'ATMOSPHERE', v: lost * sk.atmosphere, hot: true }, { id: 'oc', label: 'OCEAN', v: lost * sk.ocean }, { id: 'ld', label: 'LAND SINKS', v: lost * sk.land }],
  ]
  const links = [
    { from: 'b', to: 'al', v: alive }, { from: 'b', to: 'now', v: now, hot: true }, { from: 'b', to: 'rot', v: rot, hot: true },
    { from: 'al', to: 'pl', v: alive },
    ...['atm', 'oc', 'ld'].map((k) => ({ from: 'now', to: k, v: now * sk[{ atm: 'atmosphere', oc: 'ocean', ld: 'land' }[k]], hot: k === 'atm' })),
    ...['atm', 'oc', 'ld'].map((k) => ({ from: 'rot', to: k, v: rot * sk[{ atm: 'atmosphere', oc: 'ocean', ld: 'land' }[k]], hot: k === 'atm' })),
  ]
  return (
    <Panel idx="05" title="Carbon flow" tag={`BEFORE → FATE → SINKS · ${ml ? 'ML BURNED AREA' : 'BURN SEVERITY AREA'} · TONNES C`} className="flow">
      {before > 0
        ? <Sankey cols={cols} links={links} fmt={(v) => `${tc(v)} C`} height={300} />
        : <div className="fi-nopic flow-empty"><span>No burned vegetation measured yet, so there is no carbon to follow. This fills in as soon as the burned area is mapped.</span></div>}
    </Panel>
  )
}

function MLBlock({ ml, M, onML, a, fire }) {
  const r = ml?.data
  if (!ml) return (
    <section className="fx2-mlcta">
      <div className="ml-ic"><BrainCircuit size={28} /></div>
      <div><span className="p2-tag">06 · MACHINE LEARNING</span><b>Machine-learning analysis</b><p>A random forest learns what burned ground looks like at this fire from NASA hotspots, Sentinel-2 and Sentinel-1, classifies every 30 m pixel, then answers: how much carbon was there, how much burned, how much is lost.</p></div>
      <button className="b2 hot big" onClick={onML}><Sparkles size={16} /> Run machine-learning analysis</button>
    </section>
  )
  return (
    <Panel idx="06" title="How the machine sees the fire · 8 steps" tag={r ? `CONVOLUTION + RANDOM FOREST · 80 TREES · ${num(r.n_train)} TRAIN / ${num(r.n_test)} TEST PX` : `TRAINING · ${Math.round(M.secs)} S`} className="ml">
      <ConvWalk a={a} r={r} running={!!ml.loading} idx={M.idx} pct={M.pct} secs={M.secs} fire={fire} />
      {ml.error && <div className="fi-err"><AlertTriangle size={15} /> {ml.error} <button className="b2" onClick={onML}>Try again</button></div>}
      {r && (
        <>
          <div className="ml-g" style={{ marginTop: 12 }}>
            <div className="ml-wire">
              <WireTerrain src={r.picture} seed={fire.id} />
              <div className="ml-wire-l"><span>ML BURNED SURFACE</span><b>{haF(r.burned_ha)} HA</b><small>PINS = MOST BURNED CELLS</small></div>
            </div>
            <div className="ml-side">
              <div className="ml-acc">
                <Donut size={104} stroke={10} parts={[{ v: r.accuracy || 0, color: '#ff6a3d' }, { v: 1 - (r.accuracy || 0), color: 'rgba(255,255,255,.06)' }]} center={<><b>{pctF(r.accuracy)}</b><span>ACCURACY</span></>} />
                <div><span>KAPPA</span><b>{r.kappa != null ? r.kappa.toFixed(2) : '—'}</b><small>AGREEMENT BEYOND CHANCE</small></div>
              </div>
              <div className="fi-cm">
                <span />
                <span className="h">PRED · NOT</span><span className="h">PRED · BURNED</span>
                <span className="h r">TRUE · NOT</span><b className="ok">{r.confusion?.[0]?.[0] ?? '—'}</b><b>{r.confusion?.[0]?.[1] ?? '—'}</b>
                <span className="h r">TRUE · BURNED</span><b>{r.confusion?.[1]?.[0] ?? '—'}</b><b className="ok">{r.confusion?.[1]?.[1] ?? '—'}</b>
              </div>
              <div className="fi-cmp">
                <div><span>ML MAP</span><b>{haF(r.compare.ml_ha)}</b></div>
                <div><span>dNBR</span><b>{String(a.severity_source).startsWith('sentinel-2') ? haF(r.compare.dnbr_ha) : '—'}</b></div>
                <div><span>HOTSPOT PX</span><b>{haF(r.compare.hotspot_ha)}</b></div>
              </div>
            </div>
            <div className="fi-imp">
              <span className="p2-tag">FEATURE IMPORTANCE</span>
              {r.importance.slice(0, 10).map((x, i) => <div key={x.feature} style={{ '--i': i }}><span>{x.feature}</span><i><em style={{ width: `${(100 * x.share) / r.importance[0].share}%` }} /></i><small>{(100 * x.share).toFixed(0)}%</small></div>)}
              {r.picture && <img className="ml-thumb" src={r.picture} alt="Machine-learning burned map" />}
            </div>
          </div>
        </>
      )}
    </Panel>
  )
}

function Answers({ r }) {
  const c = r.carbon
  return (
    <Panel idx="07" title="The carbon, answered" tag="ON THE ML BURNED AREA · GEDI LIDAR BIOMASS" className="qa">
      <div className="fi-qa">
        <div className="q q1"><span className="qn">Q1</span><p>How much carbon was there before the fire?</p><b><CountUp value={c.before_tc} format={(v) => tc(v)} /> <em>C</em></b><small>{tc(c.before_co2e)} CO₂e locked in the vegetation that burned</small><Ruler value={1} n={30} /></div>
        <div className="q q2"><span className="qn">Q2</span><p>How much carbon burned in the fire?</p><b><CountUp value={c.burned_now_tc} format={(v) => tc(v)} /> <em>C</em></b><small>{tc(c.burned_now_co2e)} CO₂ straight into the air</small><Ruler value={c.burned_now_tc / (c.before_tc || 1)} n={30} /></div>
        <div className="q q3"><span className="qn">Q3</span><p>How much carbon is lost?</p><b><CountUp value={c.lost_tc} format={(v) => tc(v)} /> <em>C</em></b><small>{pctF(c.lost_share)} of what was there · {tc(c.lost_co2e)} CO₂e as the dead wood rots</small><Ruler value={c.lost_share} n={30} /></div>
      </div>
      <p className="fi-eq">The lost carbon equals the yearly CO₂ of about <b>{num(c.cars_year)}</b> passenger cars (4.6 t CO₂ per car per year, US EPA).</p>
    </Panel>
  )
}
