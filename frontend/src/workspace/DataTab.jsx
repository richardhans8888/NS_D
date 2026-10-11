import { useState } from 'react'
import { Download } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, ComposedChart, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Seg } from '../components/ui'
import { ha, num } from '../format'

const AX = { fontSize: 10, fill: '#7f988b' }
const GRID = 'rgba(190,255,225,.07)'
const TT = { contentStyle: { borderRadius: 12, border: '1px solid rgba(190,255,225,.14)', background: '#132520', boxShadow: '0 12px 30px rgba(0,0,0,.5)', fontSize: 12, color: '#ecf5f0' }, labelStyle: { fontWeight: 600, color: '#ecf5f0' }, cursor: { fill: 'rgba(62,224,161,.06)', stroke: 'rgba(62,224,161,.3)' } }

function csv(rows, name) {
  if (!rows?.length) return
  const keys = Object.keys(rows[0])
  const body = [keys.join(','), ...rows.map((r) => keys.map((k) => r[k] ?? '').join(','))].join('\n')
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([body], { type: 'text/csv' }))
  a.download = name
  a.click()
}

export default function DataTab({ project, run }) {
  const r = run.results
  const [tab, setTab] = useState('series')
  return (
    <>
      <div className="pcard2" style={{ padding: 10 }}>
        <Seg full value={tab} onChange={setTab} options={[
          { value: 'series', label: 'Series' }, { value: 'biomass', label: 'Biomass' },
          { value: 'soil', label: 'Soil' }, { value: 'change', label: 'Change' }]} />
      </div>
      {tab === 'series' && <Series r={r} project={project} />}
      {tab === 'biomass' && <Biomass r={r} />}
      {tab === 'soil' && <Soil r={r} />}
      {tab === 'change' && <Change r={r} />}
    </>
  )
}

function Series({ r, project }) {
  const [k, setK] = useState('veg')
  const rows = r.series?.rows || []
  const ev = project.settings?.case?.event
  const evMonth = ev && /^\d{4}-\d{2}/.test(ev) ? ev.slice(0, 7) : null
  const ref = evMonth && rows.some((x) => x.month === evMonth) ? <ReferenceLine x={evMonth} stroke="#ff8a80" strokeDasharray="3 3" label={{ value: 'event', fontSize: 10, fill: '#ff8a80', position: 'insideTopRight' }} /> : null
  return (
    <div className="pcard2">
      <div className="head"><h4>Time series data</h4>
        <button className="btn btn-ghost btn-sm btn-square" onClick={() => csv(rows, `${project.name}-timeseries.csv`)}><Download size={13} /> CSV</button></div>
      <div className="hint">{r.series.start} → {r.series.end} · {r.series.clear_months} of {r.series.months} months with clear optical imagery</div>
      <div style={{ marginTop: 12 }}><Seg full value={k} onChange={setK} options={[{ value: 'veg', label: 'Vegetation' }, { value: 'radar', label: 'Radar' }, { value: 'weather', label: 'Weather' }]} /></div>
      <div className="chart-wrap">
        <ResponsiveContainer>
          {k === 'veg' ? (
            <LineChart data={rows}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="month" tick={AX} tickLine={false} axisLine={false} minTickGap={24} /><YAxis tick={AX} tickLine={false} axisLine={false} domain={[0, 1]} width={34} /><Tooltip {...TT} /><Legend wrapperStyle={{ fontSize: 11 }} />
              <Line dataKey="ndvi" name="NDVI (cloud-masked)" stroke="#3ee0a1" strokeWidth={2} dot={false} connectNulls={false} />
              <Line dataKey="ndvi_raw" name="NDVI (raw)" stroke="#6f8a7d" strokeDasharray="4 3" strokeWidth={1.5} dot={false} />{ref}</LineChart>
          ) : k === 'radar' ? (
            <LineChart data={rows}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="month" tick={AX} tickLine={false} axisLine={false} minTickGap={24} /><YAxis tick={AX} tickLine={false} axisLine={false} width={34} domain={['auto', 'auto']} unit="" /><Tooltip {...TT} /><Legend wrapperStyle={{ fontSize: 11 }} />
              <Line dataKey="vv_db" name="VV dB" stroke="#8ab8ff" strokeWidth={2} dot={false} />
              <Line dataKey="vh_db" name="VH dB" stroke="#c39bff" strokeWidth={2} dot={false} />{ref}</LineChart>
          ) : (
            <ComposedChart data={rows}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="month" tick={AX} tickLine={false} axisLine={false} minTickGap={24} />
              <YAxis yAxisId="l" tick={AX} tickLine={false} axisLine={false} width={34} /><YAxis yAxisId="r" orientation="right" tick={AX} tickLine={false} axisLine={false} width={30} domain={['auto', 'auto']} /><Tooltip {...TT} /><Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar yAxisId="l" dataKey="rain_mm" name="Rain (mm)" fill="#2f6fdf" radius={[3, 3, 0, 0]} />
              <Line yAxisId="r" dataKey="temp_c" name="Temp (°C)" stroke="#ff8fa3" strokeWidth={2} dot={false} />{ref}</ComposedChart>
          )}
        </ResponsiveContainer>
      </div>
      <div className="src">
        {k === 'veg' && 'Sentinel-2 L2A. The gap between raw and cloud-masked NDVI is the optical corruption the false-alarm tests measure.'}
        {k === 'radar' && 'Sentinel-1 C-band GRD, IW mode. Radar sees through cloud, haze and ash, so a stable line here during an optical drop means the trees are still standing.'}
        {k === 'weather' && 'CHIRPS daily rainfall summed by month · ERA5-Land 2 m air temperature.'}
      </div>
    </div>
  )
}

function Biomass({ r }) {
  const c = r.carbon
  return (
    <>
      <div className="pcard2">
        <h4>GEDI footprint biomass</h4>
        <div className="hint">{num(c.footprints_inside)} quality-filtered GEDI L4A footprints inside the area (2019 onward).</div>
        <div className="chart-wrap">
          <ResponsiveContainer>
            <BarChart data={c.histogram}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="bin" tick={AX} tickLine={false} axisLine={false} unit="" /><YAxis tick={AX} tickLine={false} axisLine={false} width={34} /><Tooltip {...TT} labelFormatter={(v) => `${v}–${v + 25} Mg/ha`} />
              <Bar dataKey="count" name="Footprints" fill="#3ee0a1" radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </div>
        <div className="src">Above-ground biomass density, Mg/ha, in 25 Mg/ha bins.</div>
      </div>
      <div className="pcard2">
        <h4>By land-cover class</h4>
        <table className="mini-table"><tbody>
          <tr className="faint"><td>Class</td><td className="r">Area ha</td><td className="r">Mean ± 90%</td><td className="r">SD</td><td className="r">n eff</td></tr>
          {c.classes.filter((x) => x.area_ha > 0).map((x) => (
            <tr key={x.key}><td>{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{x.agbd_mean != null ? `${x.agbd_mean} ± ${x.agbd_ci90}` : '—'}</td><td className="r">{x.agbd_sd ?? '—'}</td><td className="r">{x.n_eff || '—'}</td></tr>
          ))}
        </tbody></table>
        {c.classes.filter((x) => x.area_ha > 0).map((x) => <div key={x.key} className="src"><b>{x.label}:</b> {x.method}</div>)}
      </div>
    </>
  )
}

function Soil({ r }) {
  const s = r.soil || {}, t = r.terrain || {}
  const max = Math.max(...(s.soc_profile || []).map((x) => x.soc_g_kg || 0), 1)
  return (
    <>
      <div className="pcard2">
        <h4>Soil organic carbon depth profile</h4>
        <div className="hint">Carbon concentration by depth (0–200 cm). {s.source}</div>
        <div style={{ marginTop: 12 }}>
          {(s.soc_profile || []).map((x) => (
            <div key={x.depth} style={{ display: 'flex', alignItems: 'center', gap: 10, margin: '7px 0', fontSize: 12 }}>
              <span style={{ width: 66, textAlign: 'right' }} className="muted">{x.depth}</span>
              <div style={{ flex: 1 }}><div style={{ height: 22, width: `${(100 * (x.soc_g_kg || 0)) / max}%`, background: 'linear-gradient(90deg,#0f6b4a,#3ee0a1)', borderRadius: 5 }} /></div>
              <b className="num" style={{ width: 62 }}>{x.soc_g_kg ?? '—'} g/kg</b>
            </div>
          ))}
        </div>
        <div className="tiles">
          <div className="tile"><div className="k">Stock 0–30</div><div className="v num">{s.ocs_0_30_t_ha ?? '—'}</div><div className="u">t C/ha</div></div>
          <div className="tile"><div className="k">Clay / sand</div><div className="v num">{s.clay_pct ?? '—'} / {s.sand_pct ?? '—'}</div><div className="u">% topsoil</div></div>
          <div className="tile"><div className="k">pH</div><div className="v num">{s.ph ?? '—'}</div><div className="u">in water</div></div>
        </div>
        {r.soil_co2e_0_30_t != null && <div className="src">Soil stock 0–30 cm ≈ {num(r.soil_co2e_0_30_t)} tCO₂e over the area. Reported for context, not added to the above-ground total.</div>}
      </div>
      <div className="pcard2">
        <h4>Terrain</h4>
        <div className="tiles">
          <div className="tile"><div className="k">Elev. min</div><div className="v num">{t.elev_min != null ? Math.round(t.elev_min) : '—'}</div><div className="u">m</div></div>
          <div className="tile"><div className="k">Elev. mean</div><div className="v num">{t.elev_mean != null ? Math.round(t.elev_mean) : '—'}</div><div className="u">m</div></div>
          <div className="tile"><div className="k">Elev. max</div><div className="v num">{t.elev_max != null ? Math.round(t.elev_max) : '—'}</div><div className="u">m</div></div>
          <div className="tile"><div className="k">Slope mean</div><div className="v num">{t.slope_mean ?? '—'}</div><div className="u">degrees</div></div>
          <div className="tile"><div className="k">Slope max</div><div className="v num">{t.slope_max ?? '—'}</div><div className="u">degrees</div></div>
          <div className="tile"><div className="k">Canopy p90</div><div className="v num">{r.canopy?.p90_m ?? '—'}</div><div className="u">m</div></div>
        </div>
        <div className="src">{t.source}{r.canopy?.source ? ` · ${r.canopy.source}` : ''}</div>
      </div>
    </>
  )
}

function Change({ r }) {
  const d = r.disturbance || {}
  const bars = [
    { k: 'NDVI raw', base: d.ndvi_base, recent: d.ndvi_recent_raw },
    { k: 'NDVI masked', base: d.ndvi_base, recent: d.ndvi_recent },
  ]
  return (
    <>
      <div className="pcard2">
        <h4>Optical vs radar</h4>
        <div className="hint">{d.title}. {d.rule}</div>
        <div className="chart-wrap" style={{ height: 170 }}>
          <ResponsiveContainer>
            <BarChart data={bars}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="k" tick={AX} tickLine={false} axisLine={false} /><YAxis tick={AX} tickLine={false} axisLine={false} width={34} domain={[0, 1]} /><Tooltip {...TT} /><Legend wrapperStyle={{ fontSize: 11 }} />
              <Bar dataKey="base" name={d.baseline?.label || 'Baseline'} fill="#1f7a55" radius={[3, 3, 0, 0]} /><Bar dataKey="recent" name={d.recent?.label || 'Recent'} fill="#3ee0a1" radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </div>
        <div className="tiles">
          <div className="tile"><div className="k">ΔNDVI raw</div><div className="v num">{d.delta_ndvi_raw ?? '—'}</div></div>
          <div className="tile"><div className="k">ΔVH</div><div className="v num">{d.delta_vh_db ?? '—'}</div><div className="u">dB</div></div>
          <div className="tile"><div className="k">Scenes</div><div className="v num">{d.scenes ? `${d.scenes.s2_recent_raw}/${d.scenes.s1_recent}` : '—'}</div><div className="u">S2 / S1 recent</div></div>
        </div>
      </div>
      <div className="pcard2">
        <h4>Forest loss by year</h4>
        <div className="hint">Hansen Global Forest Change, hectares lost inside the area each year.</div>
        <div className="chart-wrap" style={{ height: 180 }}>
          <ResponsiveContainer>
            <BarChart data={d.forest_loss_by_year || []}><CartesianGrid stroke={GRID} vertical={false} /><XAxis dataKey="year" tick={AX} tickLine={false} axisLine={false} /><YAxis tick={AX} tickLine={false} axisLine={false} width={34} /><Tooltip {...TT} />
              <Bar dataKey="ha" name="Loss (ha)" fill="#ff6b6b" radius={[3, 3, 0, 0]} /></BarChart>
          </ResponsiveContainer>
        </div>
        <div className="src">{d.fire_pixel_days_12m} FIRMS active-fire pixel-days in the 12 months to {d.recent?.end}. Source: {d.forest_loss_source}</div>
      </div>
    </>
  )
}
