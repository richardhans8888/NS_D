import { useMemo, useState } from 'react'
import { Wind, Play, Pause, Eye, EyeOff, Maximize2, Clock3, CalendarRange, MapPin, Flame, Trees, Waves, ChevronDown } from 'lucide-react'
import { Spinner, Seg } from '../components/ui'
import { co2 } from './ChangeCard'

/* Carbon flow: how much of the affected carbon leaves, and where it goes (POST /api/carbonflow).
   The map draws the same prediction (components/flow/flowLayers.js); the hour slider and the view switch drive both. */

const POOL = [
  { k: 'burned', label: 'In the air · burned', color: '#e34948' },
  { k: 'decay_air', label: 'In the air · from decay', color: '#eb6834' },
  { k: 'soil', label: 'In the soil', color: '#1baf7a' },
  { k: 'dead', label: 'Still dead wood', color: '#eda100' },
]
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0)
const day = (iso) => (iso ? new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }) + ' UTC' : '')

export default function CarbonFlow({ flow, busy, error, hourIndex, setHourIndex, playing, setPlaying, view, setView, on, setOn,
  scenario, setScenario, onFit, onFocusPatch, full = false }) {
  const [more, setMore] = useState(full)
  if (!flow && !busy && !error) return null
  const t = flow?.totals
  const tr = flow?.transport
  const f = tr?.frames?.[Math.min(hourIndex, (tr?.frames?.length || 1) - 1)]
  return (
    <div className="pcard2 cf-card">
      <div className="head">
        <h4><Wind />Carbon flow · where it goes</h4>
        <div className="cf-head-tools">
          {busy && <Spinner />}
          {flow?.ok && <button className="icon-btn" title={on ? 'Hide on map' : 'Show on map'} onClick={() => setOn(!on)}>{on ? <Eye size={14} /> : <EyeOff size={14} />}</button>}
          {flow?.ok && <button className="icon-btn" title="Fit the map to the flow" onClick={onFit}><Maximize2 size={14} /></button>}
        </div>
      </div>
      {busy && !flow && <div className="chg-busy">Predicting how much carbon leaves and where the wind takes it…</div>}
      {error && !flow && <div className="chg-busy">Carbon flow unavailable: {error}</div>}
      {flow && !flow.ok && <div className="chg-busy">{flow.reason}</div>}
      {flow?.ok && (
        <>
          <div className="cf-kpi">
            <div><span>Leaving now</span><b className="num">{co2(t.air_now_t)}</b><small>{t.burned_t > 0 ? 'burned, in the air today' : `${co2(t.decay_t_per_day)}/day from decay`}</small></div>
            <div><span>In the air · 1 yr</span><b className="num">{co2(t.air_1y_t)}</b><small>{pct(t.air_1y_t, t.killed_t)}% of the killed carbon</small></div>
            <div><span>In the air · 10 yr</span><b className="num">{co2(t.air_10y_t)}</b><small>{flow.ranges?.air_10y_t ? `range ${co2(flow.ranges.air_10y_t[0])}–${co2(flow.ranges.air_10y_t[1])}` : `${pct(t.air_10y_t, t.killed_t)}%`}</small></div>
            <div><span>In the air · 30 yr</span><b className="num">{co2(t.air_30y_t)}</b><small>{co2(t.soil_30y_t)} into the soil</small></div>
          </div>
          <div className="cf-sub">
            Of {co2(t.stock_t)} CO₂e in the affected trees (incl. roots), <b>{co2(t.killed_t)}</b> is killed{t.at_risk_t > 0 ? <> and <b>{co2(t.at_risk_t)}</b> is still alive but at risk</> : null}.
          </div>

          <Sankey flow={flow} />

          <div className="cf-views">
            <Seg value={view} onChange={setView} options={[
              { value: 'hours', label: 'Next 72 hours', icon: <Clock3 size={13} />, disabled: !tr },
              { value: 'years', label: 'Over the years', icon: <CalendarRange size={13} /> },
            ]} />
          </div>

          {view === 'hours' && tr && f && (
            <div className="cf-hours">
              <div className="cf-when">
                <b>{tr.kind === 'pulse' ? 'Smoke and CO₂ from the burning' : 'CO₂ released by decaying wood'}</b>
                <span>{tr.mode === 'event' ? `wind of ${day(tr.start)}` : `forecast wind from ${day(tr.start)}`} · {tr.wind_source}</span>
                {tr.wind_error && <span className="warn">Weather service unreachable: the wind shown is illustrative.</span>}
              </div>
              <div className="cf-slider">
                <button className="cf-play" onClick={() => { if (hourIndex >= tr.frames.length - 1) setHourIndex(0); setPlaying(!playing) }}>{playing ? <Pause size={14} /> : <Play size={14} />}</button>
                <div className="cf-steps">
                  {tr.frames.map((x, i) => (
                    <button key={x.h} className={(i === hourIndex ? 'on ' : '') + (i < hourIndex ? 'past' : '')} onClick={() => { setPlaying(false); setHourIndex(i) }}>
                      <i /><span>{x.h} h</span>
                    </button>
                  ))}
                </div>
              </div>
              <div className="cf-frame">
                <div><span>In the air</span><b className="num">{co2(f.mass_t)}</b><small>of {co2(tr.carried_t)} released in 72 h</small></div>
                <div><span>Plume centre</span><b className="num">{f.dist_km != null ? `${Math.round(f.dist_km)} km` : '—'}</b><small>{f.toward ? `toward ${f.toward} (${f.bearing}°)` : ''}</small></div>
                <div><span>Spread</span><b className="num">{f.area_km2 != null ? `${f.area_km2.toLocaleString()} km²` : '—'}</b><small>{f.spread_km != null ? `± ${Math.round(f.spread_km)} km · 95% within ${Math.round(f.far_km)} km` : ''}</small></div>
                <div><span>Extra CO₂ overhead</span><b className="num">{f.peak_ppm != null ? `+${f.peak_ppm.toFixed(2)} ppm` : '—'}</b><small>peak column · {f.sea_pct != null ? `${f.sea_pct}% over sea` : ''}</small></div>
              </div>
              {f.cities?.length > 0 && (
                <div className="cf-cities"><MapPin size={12} /> Under the plume at {f.h} h:{f.cities.map((c) => <span key={c.name}>{c.name} <em>{co2(c.t)}</em></span>)}</div>
              )}
              <div className="cf-legend">
                <i className="ramp" /><span>column CO₂ increase, low → high</span>
                <i className="dot lo" /><span>near ground</span><i className="dot hi" /><span>~1.5 km up</span>
              </div>
            </div>
          )}

          {view === 'years' && (
            <div className="cf-years">
              <Pools flow={flow} />
              {flow.drift ? (
                <div className="cf-drift">
                  <Rose drift={flow.drift} />
                  <div>
                    <b>Slow release drifts {flow.drift.prevailing_toward}</b>
                    <p>Decaying wood releases about {co2(t.decay_t_per_day)} CO₂ a day at first. The wind of the last 12 months carries it mostly toward the {flow.drift.prevailing_toward}
                      {flow.drift.steadiness < 0.3 ? ', but it changes with the monsoon, so the CO₂ spreads in many directions' : ''}.</p>
                    <small>{flow.drift.source} · {flow.drift.period}</small>
                  </div>
                </div>
              ) : <div className="chg-busy">{t.dead_t > 0 ? 'The wind record for this site could not be fetched, so the long-term drift is not shown.' : 'No decaying wood in this scenario, so there is no slow release to track.'}</div>}
            </div>
          )}

          <Sinks flow={flow} />

          <button className="cf-more" onClick={() => setMore(!more)}>{more ? 'Less detail' : 'Per class, per patch and scenario'} <ChevronDown size={13} style={{ transform: more ? 'rotate(180deg)' : '' }} /></button>
          {more && (
            <>
              <table className="mini-table cf-table">
                <tbody>
                  <tr className="faint"><td>Class</td><td className="r">Dies</td><td className="r">Killed</td><td className="r">Now</td><td className="r">10 yr</td></tr>
                  {flow.classes.map((c) => (
                    <tr key={c.key} title={c.why}>
                      <td><span className="sw" style={{ background: c.color }} />{c.label}</td>
                      <td className="r">{Math.round(c.mortality * 100)}%</td>
                      <td className="r">{co2(c.killed_t)}</td>
                      <td className="r">{co2(c.burned_t)}</td>
                      <td className="r"><b>{co2(c.air_10y_t)}</b></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="src">{flow.classes.map((c) => <span key={c.key}><b>{c.label}:</b> {c.why}. </span>)}</div>

              <div className="dt-head" style={{ marginTop: 12 }}><span>Biggest sources</span><span className="faint">{flow.n_patches} patches</span></div>
              <div className="cf-patches">
                {flow.patches.slice(0, full ? 12 : 6).map((p) => (
                  <button key={p.id} style={{ '--c': p.color }} onClick={() => onFocusPatch?.(p.id)}>
                    <i /><span>{p.label} <em>{p.area_ha} ha</em></span>
                    <span className="num">{p.burned_t > 0 ? `${co2(p.burned_t)} now` : `${co2(p.decay_t_per_day)}/day`}</span>
                    <span className="num faint">{co2(p.air_10y_t)} by 10 yr</span>
                  </button>
                ))}
              </div>

              <div className="cf-scen">
                <div className="dt-head"><span>Scenario</span><span className="faint">change what happens to the trees</span></div>
                <label><Trees size={13} /> Canopy loss
                  <Seg value={scenario.canopy_fate || flow.assumptions.canopy_fate} onChange={(v) => setScenario({ ...scenario, canopy_fate: v })}
                    options={[{ value: 'rot', label: 'Left to rot' }, { value: 'burn', label: 'Burned' }, { value: 'timber', label: 'Timber' }]} />
                </label>
                <label><Flame size={13} /> Burn severity
                  <Seg value={scenario.dnbr == null ? 'auto' : String(scenario.dnbr)} onChange={(v) => setScenario({ ...scenario, dnbr: v === 'auto' ? null : +v })}
                    options={[{ value: 'auto', label: 'Auto' }, { value: '0.2', label: 'Low' }, { value: '0.44', label: 'Moderate' }, { value: '0.7', label: 'High' }]} />
                </label>
                <label><Waves size={13} /> Flooded trees that die
                  <Seg value={String(scenario.flooded_mortality ?? 0)} onChange={(v) => setScenario({ ...scenario, flooded_mortality: +v })}
                    options={['0', '0.25', '0.5', '1'].map((v) => ({ value: v, label: `${+v * 100}%` }))} />
                </label>
                <label><Trees size={13} /> Stressed plants that die
                  <Seg value={String(scenario.stressed_mortality ?? 0)} onChange={(v) => setScenario({ ...scenario, stressed_mortality: +v })}
                    options={['0', '0.1', '0.25', '0.5'].map((v) => ({ value: v, label: `${+v * 100}%` }))} />
                </label>
              </div>
            </>
          )}
          <div className="src">{flow.method} Decay: AET {flow.decay.aet_mm} mm/yr → k {flow.decay.k_per_year}/yr, half-life {flow.decay.half_life_years} yr ({flow.decay.climate_source}). Computed in {flow.seconds}s.</div>
        </>
      )}
    </div>
  )
}

/* Trees → killed / at risk → burned / rotting / timber → air / soil / wood (30 years). */
function Sankey({ flow }) {
  const t = flow.totals, p = flow.pools
  const y30 = Math.min(30, p.year.length - 1)
  const air = t.burned_t + p.decay_air[y30], soil = p.soil[y30], wood = p.dead[y30]
  const W = 380, H = 150, NW = 7
  const cols = [
    [{ id: 'S', label: 'Trees', v: t.stock_t, c: '#3ee0a1' }],
    [{ id: 'K', label: 'Killed', v: t.killed_t, c: '#9aa7a0' }, { id: 'R', label: 'At risk', v: t.at_risk_t, c: '#8ab8ff' }],
    [{ id: 'B', label: 'Burned', v: t.burned_t, c: '#e34948' }, { id: 'D', label: 'Rotting', v: t.dead_t, c: '#eda100' }, { id: 'T', label: 'Timber', v: t.timber_t, c: '#b08a5a' }],
    [{ id: 'A', label: 'Air', v: air, c: '#eb6834' }, { id: 'O', label: 'Soil', v: soil, c: '#1baf7a' }, { id: 'W', label: 'Wood', v: wood, c: '#eda100' },
      { id: 'X', label: 'Timber', v: t.timber_t, c: '#b08a5a' }, { id: 'Y', label: 'Alive', v: t.at_risk_t, c: '#8ab8ff' }],
  ].map((c) => c.filter((n) => n.v > 0.5))
  const links = [['S', 'K', t.killed_t], ['S', 'R', t.at_risk_t], ['K', 'B', t.burned_t], ['K', 'D', t.dead_t], ['K', 'T', t.timber_t],
    ['B', 'A', t.burned_t], ['D', 'A', p.decay_air[y30]], ['D', 'O', soil], ['D', 'W', wood], ['T', 'X', t.timber_t], ['R', 'Y', t.at_risk_t]].filter((l) => l[2] > 0.5)
  const gap = 6, xs = [4, 92, 180, 268]
  const total = t.stock_t || 1
  const k0 = (H - gap * 4) / total
  const nodes = {}
  cols.forEach((c, ci) => {
    let y = 0
    c.forEach((n) => { const h = Math.max(1.5, n.v * k0); nodes[n.id] = { ...n, x: xs[ci], y, h, out: 0, inn: 0 }; y += h + gap })
  })
  return (
    <svg className="cf-sankey" viewBox={`0 0 ${W} ${H + 4}`} role="img" aria-label="Where the carbon in the affected trees goes">
      {links.map(([a, b, v]) => {
        const s = nodes[a], d = nodes[b]
        if (!s || !d) return null
        const h = Math.max(1, v * k0)
        const y0 = s.y + s.out, y1 = d.y + d.inn
        s.out += h; d.inn += h
        const x0 = s.x + NW, x1 = d.x, xm = (x0 + x1) / 2
        return <path key={a + b} d={`M${x0},${y0} C${xm},${y0} ${xm},${y1} ${x1},${y1} L${x1},${y1 + h} C${xm},${y1 + h} ${xm},${y0 + h} ${x0},${y0 + h} Z`}
          fill={d.c} opacity="0.32"><title>{`${s.label} → ${d.label}: ${co2(v)} CO₂e`}</title></path>
      })}
      {Object.values(nodes).map((n) => (
        <g key={n.id}>
          <rect x={n.x} y={n.y} width={NW} height={n.h} rx="2" fill={n.c} />
          {n.h >= 9 && <text x={n.x + NW + 4} y={n.y + Math.min(n.h / 2, 9) + 3} className="cf-sk-l">{n.label} <tspan className="cf-sk-v">{co2(n.v)}</tspan></text>}
        </g>
      ))}
    </svg>
  )
}

/* Pools over 50 years, stacked, with a hover readout. */
function Pools({ flow }) {
  const p = flow.pools
  const [hi, setHi] = useState(null)
  const W = 340, H = 120, L = 4, B = 16
  const tot = Math.max(1, ...p.year.map((_, i) => POOL.reduce((a, q) => a + p[q.k][i], 0)))
  const x = (i) => L + ((W - L - 6) * i) / (p.year.length - 1)
  const y = (v) => (H - B) - ((H - B - 4) * v) / tot
  const areas = useMemo(() => {
    const base = p.year.map(() => 0)
    return POOL.map((q) => {
      const top = base.map((b, i) => b + p[q.k][i])
      const d = `M${p.year.map((_, i) => `${x(i)},${y(top[i])}`).join(' L')} L${[...p.year.keys()].reverse().map((i) => `${x(i)},${y(base[i])}`).join(' L')} Z`
      top.forEach((v, i) => { base[i] = v })
      return { ...q, d }
    })
  }, [flow])
  const i = hi
  return (
    <div className="cf-pools">
      <div className="dt-head"><span>Carbon pools by year</span><span className="faint">FORMIND</span></div>
      <svg viewBox={`0 0 ${W} ${H}`} onMouseLeave={() => setHi(null)}
        onMouseMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); const k = Math.round(((e.clientX - r.left) / r.width * W - L) / (W - L - 6) * (p.year.length - 1)); setHi(Math.max(0, Math.min(p.year.length - 1, k))) }}>
        {areas.map((a) => <path key={a.k} d={a.d} fill={a.color} opacity="0.88" stroke="var(--elev)" strokeWidth="0.6" />)}
        {[1, 10, 30].map((yr) => <line key={yr} x1={x(yr)} x2={x(yr)} y1={4} y2={H - B} stroke="var(--ink)" strokeOpacity=".25" strokeDasharray="2 3" />)}
        {[[0, 'start'], [10, 'middle'], [30, 'middle'], [50, 'end']].map(([yr, a]) => <text key={yr} x={x(yr)} y={H - 4} className="cf-ax" style={{ textAnchor: a }}>{yr === 0 ? 'now' : `${yr} yr`}</text>)}
        {i != null && <line x1={x(i)} x2={x(i)} y1={2} y2={H - B} stroke="var(--ink)" strokeWidth="1" />}
      </svg>
      <div className="cf-pool-legend">
        {POOL.map((q) => <span key={q.k}><i style={{ background: q.color }} />{q.label}{i != null && <b> {co2(p[q.k][i])}</b>}</span>)}
        {i != null && <span className="faint">year {p.year[i]}</span>}
      </div>
    </div>
  )
}

function Rose({ drift }) {
  const R = 46, c = 52
  const max = Math.max(...drift.sectors.map((s) => s.share), 1e-6)
  return (
    <svg className="cf-rose" viewBox="0 0 104 104" role="img" aria-label={`Prevailing drift toward ${drift.prevailing_toward}`}>
      {[0.33, 0.66, 1].map((r) => <circle key={r} cx={c} cy={c} r={R * r} fill="none" stroke="var(--line-2)" />)}
      {drift.sectors.map((s) => {
        const len = R * (s.share / max)
        const a0 = ((s.toward_deg - 10) * Math.PI) / 180, a1 = ((s.toward_deg + 10) * Math.PI) / 180
        return <path key={s.toward_deg} d={`M${c},${c} L${c + len * Math.sin(a0)},${c - len * Math.cos(a0)} A${len},${len} 0 0 1 ${c + len * Math.sin(a1)},${c - len * Math.cos(a1)} Z`}
          fill={s.toward === drift.prevailing_toward ? '#8f7bff' : '#6250d6'} opacity={0.45 + 0.5 * (s.share / max)}><title>{`toward ${s.toward}: ${Math.round(s.share * 100)}% of days · ${co2(s.t_year1)} in year 1`}</title></path>
      })}
      {['N', 'E', 'S', 'W'].map((d, k) => <text key={d} x={c + 50 * Math.sin((k * Math.PI) / 2)} y={c - 50 * Math.cos((k * Math.PI) / 2) + 3} className="cf-ax" textAnchor="middle">{d}</text>)}
    </svg>
  )
}

function Sinks({ flow }) {
  const s = flow.sinks
  const items = [['atmosphere', 'Stays in the atmosphere', '#eb6834'], ['land', 'Taken up by land plants and soils', '#1baf7a'], ['ocean', 'Absorbed by the ocean', '#2a78d6']]
  return (
    <div className="cf-sinks">
      <div className="dt-head"><span>Where it ends up</span><span className="faint">CO₂ in the air by year 30</span></div>
      <div className="stackbar">{items.map(([k, , c]) => <i key={k} style={{ width: `${s[k].share * 100}%`, background: c }} />)}</div>
      {items.map(([k, l, c]) => (
        <div className="lc-row" key={k}><span className="sw" style={{ background: c }} /><span className="l">{l}</span><span className="num">{co2(s[k].t_of_30y)}</span><span className="p num">{Math.round(s[k].share * 100)}%</span></div>
      ))}
      <div className="src">Shares of the global carbon sinks, Global Carbon Budget 2023 (Friedlingstein et al. 2023), 2013–2022 averages.</div>
    </div>
  )
}
