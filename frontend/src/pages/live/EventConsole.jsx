import { useEffect, useMemo, useState } from 'react'
import { ArrowUpRight, Search, Crosshair, MapPin } from 'lucide-react'
import { num, parseDate } from '../../format'
import { HAZARD, HazardIcon, Severity } from '../../components/hazards'

const TZ = 'Asia/Jakarta'
const GREEN = new Set(['tree', 'mangrove', 'shrub', 'grass', 'crop', 'wetland'])
const COMPASS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW']

function co2(t) {
  if (t == null) return { v: '—', u: '' }
  if (t >= 1e6) return { v: (t / 1e6).toFixed(t >= 1e7 ? 1 : 2), u: 'Mt' }
  if (t >= 1e3) return { v: (t / 1e3).toFixed(t >= 1e5 ? 0 : 1), u: 'kt' }
  return { v: num(t), u: 't' }
}
const big = (t) => { const x = co2(t); return x.u ? `${x.v} ${x.u}` : x.v }
function since(s) {
  const d = parseDate(s); if (!d) return ''
  const m = (Date.now() - d) / 60000
  if (m < 60) return `${Math.max(1, Math.floor(m))}m`
  if (m < 1440) return `${Math.floor(m / 60)}h`
  return `${Math.floor(m / 1440)}d`
}
const hhmm = (s) => parseDate(s)?.toLocaleString('en-GB', { timeZone: TZ, day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })

/** wind / rain from the GFS grid at a point (bilinear) */
function wxAt(wx, lon, lat) {
  const G = wx?.grid
  if (!G) return null
  const fx = (lon - G.lon0) / G.dlon, fy = (lat - G.lat0) / G.dlat
  if (fx < 0 || fy < 0 || fx > G.nx - 1 || fy > G.ny - 1) return null
  const i = Math.min(Math.floor(fx), G.nx - 2), j = Math.min(Math.floor(fy), G.ny - 2), tx = fx - i, ty = fy - j
  const k = (a, b) => b * G.nx + a
  const L = (arr) => arr ? ((arr[k(i, j)] * (1 - tx) + arr[k(i + 1, j)] * tx) * (1 - ty) + (arr[k(i, j + 1)] * (1 - tx) + arr[k(i + 1, j + 1)] * tx) * ty) : null
  const u = L(G.u), v = L(G.v)
  const from = ((Math.atan2(-u, -v) * 180) / Math.PI + 360) % 360
  return { speed: Math.hypot(u, v), from, dir: COMPASS[Math.round(from / 22.5) % 16], rain: L(G.p), cloud: L(G.c) }
}

function Meter({ value, max, tone = 'brand', ticks = 10 }) {
  const pct = value == null ? 0 : Math.max(0, Math.min(100, (100 * value) / max))
  return (
    <div className={'cx-meter ' + tone}>
      <i style={{ width: pct + '%' }} />
      {Array.from({ length: ticks - 1 }, (_, n) => <b key={n} style={{ left: `${((n + 1) * 100) / ticks}%` }} />)}
    </div>
  )
}

function Panel({ title, tag, children, className = '', right }) {
  return (
    <section className={'cx-panel ' + className}>
      <header><span className="cx-bar" /><h5>{title}</h5>{tag && <span className="cx-tag">{tag}</span>}{right && <span className="cx-right">{right}</span>}</header>
      <div className="cx-body">{children}</div>
    </section>
  )
}

function Sensor({ k, v, u, sub, children }) {
  return (
    <div className="cx-sensor">
      <div className="k">{k}</div>
      <div className="v"><span className="num">{v ?? '—'}</span>{u && <small>{u}</small>}</div>
      {sub && <div className="sub">{sub}</div>}
      {children}
    </div>
  )
}

export default function EventConsole({ data, wx, region, selected, onSelect, onLocate, onAnalyse, busy }) {
  const events = data?.events || []
  const s = data?.summary
  const [cid, setCid] = useState(null)
  const [filter, setFilter] = useState('all')
  const [q, setQ] = useState('')
  const [, tick] = useState(0)
  useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 30000); return () => clearInterval(t) }, [])
  useEffect(() => { if (selected) setCid(selected) }, [selected])

  const listed = events.filter((e) => (filter === 'all' || e.type === filter) && (e.title + ' ' + (e.place || '')).toLowerCase().includes(q.toLowerCase()))
  const ev = events.find((e) => e.id === cid) || listed[0] || events[0]
  const m = ev?.m
  const w = ev ? wxAt(wx, ev.lon, ev.lat) : null
  const maxCo2 = Math.max(1, ...events.map((e) => e.co2e_t || 0))
  const board = useMemo(() => [...events].filter((e) => e.co2e_t > 0).sort((a, b) => b.co2e_t - a.co2e_t).slice(0, 14), [events])
  const pick = (id) => { setCid(id); onSelect?.(id) }

  const totals = useMemo(() => {
    const t = { green: 0, trees: 0, soc: 0, loss: 0, agb: 0 }
    for (const e of events) {
      if (!e.m) continue
      t.green += e.m.green_ha || 0; t.trees += e.m.trees_ha || 0; t.soc += e.m.soc_co2e_t || 0; t.loss += e.m.loss_ha || 0; t.agb += e.m.agb_t || 0
    }
    return t
  }, [events])

  if (!data) return <div className="cx-wrap"><div className="cx-empty">Waiting for live feeds…</div></div>

  return (
    <div className="cx-wrap" id="all-events">
      {/* ---------- header strip */}
      <div className="cx-head">
        <div className="cx-title">
          <span className="cx-led on" />
          <div>
            <h2>Event console <span>// {region === 'indonesia' ? 'Indonesia' : 'World'}</span></h2>
            <p>{events.length} active events · carbon chain per zone · refreshed every 10 min · WIB</p>
          </div>
        </div>
        <div className="cx-feeds">
          {data.sources.map((x) => (
            <div key={x.name} className={'cx-feed ' + (x.ok ? 'ok' : 'bad')} title={x.error || ''}>
              <span className="cx-led" />
              <b>{x.name.replace('Earth Engine carbon', 'EE carbon').replace('Smithsonian ', '')}</b>
              <span className="num">{x.ok ? x.count : 'ERR'}</span>
              <small>{x.ok ? (x.seconds != null ? `${x.seconds}s` : 'ok') : 'offline'}</small>
            </div>
          ))}
        </div>
      </div>

      {/* ---------- totals */}
      <div className="cx-totals">
        <div><span>CO₂e stock at risk</span><b className="num">{big(s?.co2e_exposed_t)}</b><small>above-ground, green land</small></div>
        <div><span>Green land in zones</span><b className="num">{num(totals.green)}</b><small>ha · ESA WorldCover</small></div>
        <div><span>Tree cover in zones</span><b className="num">{num(totals.trees)}</b><small>ha · trees + mangrove</small></div>
        <div><span>Above-ground biomass</span><b className="num">{big(totals.agb)}</b><small>dry matter · GEDI L4B</small></div>
        <div><span>Soil carbon 0–30 cm</span><b className="num">{big(totals.soc)}</b><small>CO₂e · SoilGrids · not in total</small></div>
        <div><span>Hotspots 72 h</span><b className="num">{s?.hotspots_72h != null ? num(s.hotspots_72h) : '—'}</b><small>NASA FIRMS, whole region</small></div>
      </div>

      <div className="cx-grid">
        {/* ---------- event log */}
        <Panel title="Event log" tag={`${listed.length}/${events.length}`} className="cx-log">
          <div className="cx-search"><Search size={13} /><input placeholder="Search events or places" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div className="cx-filters">
            <button className={filter === 'all' ? 'on' : ''} onClick={() => setFilter('all')}>All</button>
            {Object.entries(s?.by_type || {}).map(([t, n]) => (
              <button key={t} className={filter === t ? 'on' : ''} onClick={() => setFilter(t)} style={{ '--c': HAZARD[t]?.color }}><HazardIcon type={t} size={12} /> {n}</button>
            ))}
          </div>
          <div className="cx-rows">
            {listed.map((e) => (
              <button key={e.id} className={'cx-row' + (ev?.id === e.id ? ' on' : '')} onClick={() => pick(e.id)} style={{ '--c': HAZARD[e.type]?.color }}>
                <span className={'cx-sev s' + e.severity} />
                <span className="ic"><HazardIcon type={e.type} size={15} /></span>
                <span className="t"><b>{e.title}</b><small>{e.place || e.source}</small></span>
                <span className="r">
                  <b className="num">{e.co2e_t != null ? big(e.co2e_t) : '—'}</b>
                  <i className="cx-mini"><i style={{ width: `${(100 * (e.co2e_t || 0)) / maxCo2}%` }} /></i>
                  <small>{since(e.time)} · {e.source}</small>
                </span>
              </button>
            ))}
            {!listed.length && <div className="cx-empty">No events match.</div>}
          </div>
        </Panel>

        {/* ---------- methodology readout */}
        {ev && (
          <Panel className="cx-readout" title="Methodology readout" tag={HAZARD[ev.type]?.label}
            right={<><button className="cx-btn" onClick={() => onLocate?.(ev.id)}><Crosshair size={13} /> Map</button>
              <button className="cx-btn brand" disabled={busy} onClick={() => onAnalyse?.(ev)}>{busy ? 'Opening…' : 'Analyse area'}</button></>}>
            <div className="cx-evhead" style={{ '--c': HAZARD[ev.type]?.color }}>
              <span className="ic"><HazardIcon type={ev.type} size={22} /></span>
              <div>
                <h3>{ev.title}</h3>
                <p><MapPin size={12} /> {ev.place || '—'} · {ev.lat.toFixed(2)}, {ev.lon.toFixed(2)}</p>
              </div>
              <div className="meta">
                <Severity n={ev.severity} />
                <span>{ev.magnitude || '—'}</span>
                <span>{hhmm(ev.time)} WIB</span>
                {ev.source_url ? <a href={ev.source_url} target="_blank" rel="noreferrer">{ev.source} <ArrowUpRight size={11} /></a> : <span>{ev.source}</span>}
              </div>
            </div>

            {!m ? (
              <div className="cx-empty">The detailed carbon readout for this event arrives with the next Earth Engine refresh.</div>
            ) : (
              <>
                <div className="cx-hero">
                  <div className="main">
                    <div className="k">Above-ground CO₂e stock · {ev.radius_km} km radius</div>
                    <div className="v"><span className="num">{co2(m.co2e_t).v}</span><small>{co2(m.co2e_t).u} CO₂e</small></div>
                    <div className="sub">± {big(m.co2e_ci90_t)} ({m.rel_ci90_pct ?? '—'}%) at 90% confidence</div>
                  </div>
                  <Sensor k="Zone area" v={num(m.area_ha)} u="ha" sub={`${num(Math.PI * ev.radius_km ** 2, 0)} km²`} />
                  <Sensor k="Green land analysed" v={num(m.green_ha)} u="ha" sub={`${m.green_pct ?? '—'}% of zone`}><Meter value={m.green_pct} max={100} /></Sensor>
                  <Sensor k="Carbon density" v={m.co2e_t_ha ?? '—'} u="t CO₂e/ha" sub="per green hectare"><Meter value={m.co2e_t_ha} max={800} /></Sensor>
                </div>

                <div className="cx-sub">Calculation chain <span>same method as a project run · GEDI L4B 1 km · IPCC 2006</span></div>
                <div className="cx-chain">
                  <div><span>Green area</span><b className="num">{num(m.green_ha)}</b><small>ha · WorldCover v200</small></div>
                  <em>×</em>
                  <div><span>Mean AGBD</span><b className="num">{m.agbd_mg_ha ?? '—'}</b><small>Mg/ha ± {m.agbd_se_mg_ha ?? '—'} SE</small></div>
                  <em>=</em>
                  <div><span>AGB</span><b className="num">{big(m.agb_t)}</b><small>t dry matter</small></div>
                  <em>× {m.constants.carbon_fraction}</em>
                  <div><span>Carbon</span><b className="num">{big(m.c_t)}</b><small>t C</small></div>
                  <em>× 44/12</em>
                  <div className="hl"><span>CO₂e</span><b className="num">{big(m.co2e_t)}</b><small>t CO₂e</small></div>
                </div>
                <div className="cx-formula">
                  <code>CI₉₀ = {m.constants.z90} × SE({m.agbd_se_mg_ha ?? '—'}) × {num(m.green_ha)} ha × {m.constants.carbon_fraction} × 3.667 = ±{big(m.co2e_ci90_t)}</code>
                  <span>GEDI L4B covers {m.l4b_cover_pct ?? '—'}% of the green land; the mean is applied to all of it. Standard errors are treated as fully correlated (conservative).</span>
                </div>

                <div className="cx-sub">Land cover inside the zone <span>green classes are analysed, the rest is excluded</span></div>
                <div className="cx-stack">{m.cover.filter((c) => c.pct > 0).map((c) => <i key={c.key} title={`${c.label} ${c.pct}%`} style={{ width: c.pct + '%', background: c.color }} />)}</div>
                <div className="cx-cover">
                  {m.cover.map((c) => (
                    <div key={c.key} className={c.ha > 0 ? '' : 'zero'}>
                      <span className="sw" style={{ background: c.color }} />
                      <span className="l">{c.label}</span>
                      <span className={'st ' + (GREEN.has(c.key) ? 'in' : 'out')}>{GREEN.has(c.key) ? 'IN' : 'EXCL'}</span>
                      <span className="bar"><i style={{ width: Math.min(100, c.pct) + '%', background: c.color }} /></span>
                      <span className="num ha">{num(c.ha)} ha</span>
                      <span className="num p">{c.pct}%</span>
                    </div>
                  ))}
                </div>

                <div className="cx-sub">Not added to the total <span>shown for context</span></div>
                <div className="cx-aside">
                  <div><span>Below-ground biomass (indicative)</span><b className="num">{big(m.bgb_co2e_t)} CO₂e</b><small>root:shoot {m.constants.root_shoot}, IPCC 2006 tropical rainforest</small></div>
                  <div><span>Soil organic carbon, 0–30 cm</span><b className="num">{big(m.soc_co2e_t)} CO₂e</b><small>{big(m.soc_t)} t C · SoilGrids 2.0, 250 m</small></div>
                </div>
              </>
            )}
          </Panel>
        )}

        {/* ---------- sensors */}
        <div className="cx-sensors">
          <Panel title="Trees" tag="structure">
            <Sensor k="Tree cover" v={m ? num(m.trees_ha) : '—'} u="ha" sub={m ? `${m.trees_pct}% of zone · trees + mangrove` : ''}><Meter value={m?.trees_pct} max={100} /></Sensor>
            <div className="cx-two">
              <Sensor k="Canopy height" v={m?.canopy_m ?? '—'} u="m" sub="ETH 2020, 10 m"><Meter value={m?.canopy_m} max={40} ticks={8} /></Sensor>
              <Sensor k="Tree loss 2001–24" v={m ? num(m.loss_ha) : '—'} u="ha" sub={m?.loss_pct != null ? `${m.loss_pct}% of 2000 forest` : 'Hansen GFC'}><Meter value={m?.loss_pct} max={50} tone="warn" ticks={5} /></Sensor>
            </div>
          </Panel>
          <Panel title="Soil" tag="SoilGrids">
            <Sensor k="Organic carbon 0–30 cm" v={m?.soc_t_ha ?? '—'} u="t C/ha" sub="mean over land in zone"><Meter value={m?.soc_t_ha} max={200} tone="soil" /></Sensor>
            <div className="cx-two">
              <Sensor k="Soil C stock" v={m ? big(m.soc_t) : '—'} u="t C" />
              <Sensor k="Elevation" v={m?.elev_m != null ? num(m.elev_m) : '—'} u="m" sub="Copernicus DEM" />
            </div>
          </Panel>
          <Panel title="Water" tag="hydrology">
            <div className="cx-two">
              <Sensor k="Open water" v={m ? num(m.cover.find((c) => c.key === 'water')?.ha) : '—'} u="ha" />
              <Sensor k="Wetland + mangrove" v={m ? num((m.cover.find((c) => c.key === 'wetland')?.ha || 0) + (m.cover.find((c) => c.key === 'mangrove')?.ha || 0)) : '—'} u="ha" />
            </div>
            <Sensor k="Rain, last 30 days" v={m?.rain30_mm ?? '—'} u="mm" sub={m?.rain_window ? `CHIRPS ${m.rain_window.start} → ${m.rain_window.end}` : 'CHIRPS daily'}><Meter value={m?.rain30_mm} max={600} tone="water" /></Sensor>
          </Panel>
          <Panel title="Atmosphere" tag={wx?.source?.includes('SIMULATED') ? 'simulated' : 'NOAA GFS'}>
            <div className="cx-two">
              <Sensor k="Wind 10 m" v={w ? w.speed.toFixed(1) : '—'} u="m/s" sub={w ? `from ${w.dir} (${Math.round(w.from)}°)` : 'outside grid'}>
                {w && <span className="cx-arrow" style={{ transform: `rotate(${w.from + 180}deg)` }}>↑</span>}
              </Sensor>
              <Sensor k="Rain now" v={w ? w.rain.toFixed(1) : '—'} u="mm/h" sub={w ? `cloud ${Math.round(w.cloud ?? 0)}%` : ''} />
            </div>
            <div className="cx-two">
              <Sensor k="Fire pixels 72 h" v={ev?.fires_72h ?? '—'} sub="1 km FIRMS cells in zone" />
              <Sensor k="Impact radius" v={ev?.radius_km ?? '—'} u="km" sub={ev ? `by event type` : ''} />
            </div>
          </Panel>
        </div>
      </div>

      {/* ---------- leaderboard */}
      <Panel title="Carbon exposure board" tag="top zones by CO₂e" className="cx-board"
        right={<span className="cx-legend">{(events.find((e) => e.m)?.m.cover || []).filter((c) => c.key !== 'other').map((c) => <span key={c.key}><i style={{ background: c.color }} />{c.label}</span>)}</span>}>
        {board.map((e, n) => (
          <button key={e.id} className={'cx-brow' + (ev?.id === e.id ? ' on' : '')} onClick={() => pick(e.id)}>
            <span className="rk num">{String(n + 1).padStart(2, '0')}</span>
            <span className="nm" style={{ '--c': HAZARD[e.type]?.color }}><HazardIcon type={e.type} size={13} /> <b>{e.place || e.title}</b><small>{e.title}</small></span>
            <span className="track">
              <span className="fill" style={{ width: `${(100 * e.co2e_t) / board[0].co2e_t}%` }}>
                {(e.m?.cover || []).filter((c) => GREEN.has(c.key) && c.ha > 0).map((c) => {
                  const g = e.m.green_ha || 1
                  return <i key={c.key} style={{ width: `${(100 * c.ha) / g}%`, background: c.color }} title={`${c.label} ${num(c.ha)} ha`} />
                })}
                {!e.m && <i style={{ width: '100%', background: 'var(--brand)' }} />}
              </span>
            </span>
            <span className="vl num">{big(e.co2e_t)}</span>
            <span className="ci num">{e.m?.rel_ci90_pct != null ? `±${e.m.rel_ci90_pct}%` : ''}</span>
          </button>
        ))}
        {!board.length && <div className="cx-empty">No carbon measured yet.</div>}
      </Panel>
      {data?.note && <p className="cx-note">{data.note}</p>}
    </div>
  )
}
