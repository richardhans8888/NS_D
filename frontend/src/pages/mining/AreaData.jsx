import { useMemo, useState } from 'react'
import Select from '../../components/Select'
import JSZip from 'jszip'
import { Download, FileArchive, Trees, Layers3, Leaf, Mountain, Droplets, CloudRain, Flame, Ruler } from 'lucide-react'
import { Spinner } from '../../components/ui'
import { num } from '../../format'
import { ramp } from './charts'

const GROUP_ICON = { Area: Ruler, 'Land cover': Layers3, Trees: Trees, 'Biomass & carbon': Leaf, Soil: Layers3, Terrain: Mountain, Water: Droplets, Climate: CloudRain, Fire: Flame }
export const GRID_VARS = [
  ['co2e_t', 'Above-ground CO₂e', 't'], ['agbd_l4b', 'Biomass density (L4B)', 'Mg/ha'], ['tree_frac', 'Tree cover fraction', ''], ['treecover2000', 'Canopy cover 2000', '%'],
  ['canopy_m', 'Canopy height', 'm'], ['loss_frac', 'Tree-cover loss since 2001', 'fraction'], ['green_frac', 'Green fraction', ''], ['soc_t_ha', 'Soil C 0–30 cm', 't/ha'],
  ['elev_m', 'Elevation', 'm'], ['slope_deg', 'Slope', '°'], ['rain_mm_yr', 'Rainfall', 'mm/yr'], ['ndvi', 'NDVI', ''], ['water_occ', 'Water occurrence', '%'], ['fire_pixel_days', 'Fire pixel-days', ''],
]

export function toCSV(rows, cols) {
  if (!rows?.length) return ''
  cols = cols || Object.keys(rows[0])
  const esc = (v) => (v == null ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v)
  return [cols.join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\n')
}
export function download(name, text, type = 'text/csv') {
  const blob = text instanceof Blob ? text : new Blob([text], { type })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 3000)
}
const compact = (v) => (v == null ? '—' : Math.abs(v) >= 1e9 ? `${(v / 1e9).toFixed(2)} B` : Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(2)} M` : Math.abs(v) >= 1e4 ? `${(v / 1e3).toFixed(1)} k` : fmt(v))
const fmt = (v, u) => (v == null ? '—' : typeof v === 'number' ? (Math.abs(v) >= 1000 ? num(v) : Math.abs(v) >= 10 ? num(v, 1) : num(v, 2)) : v)

function readme(d, sel, events) {
  return `NusaCarbon Private Technologies - area data extract
====================================================
Box (west, south, east, north): ${sel.map((v) => v.toFixed(5)).join(', ')}
Area: ${num(d.area_ha)} ha    Analysis scale: ${d.scale_m} m    Grid: ${d.grid_n} x ${d.grid_n} cells
Years (annual series): ${d.years[0]}-${d.years[1]}
Extracted: ${new Date().toISOString()}${d.simulated ? '\n*** SIMULATED DATA (development mode) - not real measurements ***' : ''}

Files
  summary.csv        one row per variable: group, key, label, value, unit, source (Earth Engine asset), note, scale_m
  soil_profile.csv   SoilGrids 2.0 means at six depths; soc g/kg, ocd kg/m3, bdod kg/dm3, clay/silt/sand %, phh2o pH, nitrogen g/kg, cec cmol(c)/kg
  annual_series.csv  per year: forest_loss_ha (Hansen GFC), fire_pixel_days (FIRMS 1 km), rain_mm (CHIRPS), ndvi (MODIS MOD13Q1), t2m_c (ERA5-Land)
  grid_cells.csv     one row per cell (ML-ready): fractions of green/tree/crop/built/water (ESA WorldCover 2021), loss fractions (Hansen),
                     treecover2000 %, canopy_m (ETH 2020), agbd_l4b and agbd_se Mg/ha (GEDI L4B), soc_t_ha 0-30 cm, clay_pct, ph (SoilGrids),
                     elev_m, slope_deg (Copernicus DEM), water_occ % (JRC GSW), rain_mm_yr (CHIRPS 5-yr mean), ndvi (MODIS), co2e_t, fire_pixel_days
${events ? '  disasters.csv      catalogue events inside the box (USGS / NASA EONET / NASA FIRMS) with cluster features\n' : ''}
Carbon chain: CO2e = mean AGBD (GEDI L4B, green land) x green area x 0.47 (IPCC 2006) x 44/12.
Interval: 1.645 x SE x area x 0.47 x 44/12, SE treated as fully correlated (conservative).
Soil carbon and below-ground biomass are NOT included in the above-ground total.

Sources (Google Earth Engine asset IDs)
${Object.entries(d.sources || {}).map(([k, v]) => `  ${k.padEnd(11)} ${v}`).join('\n')}
`
}

export default function AreaData({ sel, data, busy, error, gridN, setGridN, gridVar, setGridVar, tab, setTab, disasters, onRetry }) {
  const groups = useMemo(() => {
    const g = {}
    for (const r of data?.summary || []) (g[r.group] = g[r.group] || []).push(r)
    return g
  }, [data])
  const val = (k) => data?.summary?.find((r) => r.key === k)?.value
  const stamp = sel ? `${sel.map((v) => v.toFixed(2)).join('_')}` : 'area'

  const zipAll = async () => {
    const z = new JSZip()
    z.file('README.txt', readme(data, sel, disasters?.length))
    z.file('summary.csv', toCSV(data.summary))
    z.file('soil_profile.csv', toCSV(data.profile))
    z.file('annual_series.csv', toCSV(data.series))
    z.file('grid_cells.csv', toCSV(data.grid))
    if (disasters?.length) z.file('disasters.csv', toCSV(disasters))
    download(`nusacarbon-area-${stamp}.zip`, await z.generateAsync({ type: 'blob' }))
  }

  if (!sel) return <div className="ad-empty"><b>Select an area on the map</b><span>Drag a box with <i>Select area</i>. Land cover, trees, biomass and carbon, soil by depth, terrain, water, climate and fire history are extracted for that box from Earth Engine, ready to download as CSV.</span></div>

  return (
    <div className="ad">
      <div className="ad-head">
        <div className="ad-title"><span className="bar" /><b>AREA DATA</b>
          <span>{sel.map((v) => v.toFixed(3)).join(', ')} · {data ? `${num(data.area_ha)} ha · ${data.scale_m} m scale` : ''}{data?.cached ? ' · cached' : ''}{data?.simulated ? ' · SIMULATED' : ''}</span></div>
        <nav>{[['overview', 'Overview'], ['soil', 'Soil profile'], ['series', 'Annual series'], ['grid', 'Grid cells'], ['download', 'Download']].map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>{l}</button>)}</nav>
      </div>
      {busy && <div className="ad-busy"><Spinner /> Extracting from Earth Engine: land cover, GEDI, SoilGrids, Hansen, JRC water, CHIRPS, ERA5, MODIS, FIRMS…</div>}
      {error && !busy && <div className="ad-err">{error} <button onClick={onRetry}>Try again</button></div>}
      {data && !busy && (
        <div className="ad-body">
          {Object.keys(data.errors || {}).length > 0 && <div className="ad-err">Some parts failed: {Object.entries(data.errors).map(([k, v]) => `${k} (${v.slice(0, 80)})`).join(' · ')}</div>}

          {tab === 'overview' && (
            <>
              <div className="ad-kpis">
                {[['Tree cover', val('tree_cover_ha'), 'ha'], ['Canopy height', val('canopy_mean_m'), 'm'], ['Biomass', val('l4b_agbd_mean'), 'Mg/ha'], ['CO₂e above-ground', val('co2e_t'), 't'],
                  ['Soil C 0–30 cm', val('soc_stock_0_30_t_ha'), 't C/ha'], ['Elevation', val('elev_mean_m'), 'm'], ['Rainfall', val('rain_mm_yr'), 'mm/yr'], ['Loss since 2001', val('loss_2001_ha'), 'ha']].map(([l, v, u]) => (
                  <div key={l}><span>{l}</span><b>{compact(v)}</b><small>{u}</small></div>
                ))}
              </div>
              <div className="ad-groups">
                {Object.entries(groups).map(([g, rows]) => {
                  const Ic = GROUP_ICON[g] || Layers3
                  return (
                    <section key={g}>
                      <h6><Ic size={12} /> {g}</h6>
                      <table><tbody>{rows.map((r) => <tr key={r.key} title={`${r.source}${r.note ? ' · ' + r.note : ''}`}><td>{r.label}</td><td className="v">{fmt(r.value)}</td><td className="u">{r.unit}</td></tr>)}</tbody></table>
                    </section>
                  )
                })}
              </div>
            </>
          )}

          {tab === 'soil' && (
            <div className="ad-soil">
              <table className="ad-t">
                <thead><tr><th>Depth</th>{data.soil_vars.map((v) => <th key={v.key} className="r">{v.label}<small>{v.unit}</small></th>)}</tr></thead>
                <tbody>{data.profile.map((r) => <tr key={r.depth}><td>{r.depth}</td>{data.soil_vars.map((v) => <td key={v.key} className="r">{fmt(r[v.key])}</td>)}</tr>)}</tbody>
              </table>
              <div className="ad-prof">
                <h6>Organic carbon by depth</h6>
                {data.profile.map((r) => {
                  const mx = Math.max(...data.profile.map((x) => x.soc || 0)) || 1
                  return <div key={r.depth}><span>{r.depth}</span><i><b style={{ width: `${(100 * (r.soc || 0)) / mx}%` }} /></i><em>{fmt(r.soc)} g/kg</em></div>
                })}
                <p>SoilGrids 2.0 (ISRIC), 250 m, mean over the box. Stock 0–30 cm: {fmt(val('soc_stock_0_30_t_ha'))} t C/ha.</p>
              </div>
            </div>
          )}

          {tab === 'series' && (
            <div className="ad-series">
              <div className="ad-sparks">
                {[['forest_loss_ha', 'Forest loss', 'ha', '#ff7a59'], ['fire_pixel_days', 'Fire pixel-days', '', '#ffb347'], ['rain_mm', 'Rainfall', 'mm', '#5aa9ff'], ['ndvi', 'NDVI', '', '#3ee0a1'], ['t2m_c', 'Temperature', '°C', '#f2c14e']].map(([k, l, u, c]) => {
                  const vs = data.series.map((r) => r[k]).filter((v) => v != null)
                  const lo = Math.min(...vs), hi = Math.max(...vs)
                  return (
                    <div key={k}><span>{l} <small>{u}</small></span>
                      <svg viewBox={`0 0 ${data.series.length * 6} 40`} preserveAspectRatio="none">{data.series.map((r, i) => r[k] != null && <rect key={i} x={i * 6 + 0.5} width="5" y={40 - 4 - (36 * (r[k] - (k === 'forest_loss_ha' || k === 'fire_pixel_days' ? 0 : lo))) / Math.max(1e-9, hi - (k === 'forest_loss_ha' || k === 'fire_pixel_days' ? 0 : lo))} height={4 + (36 * (r[k] - (k === 'forest_loss_ha' || k === 'fire_pixel_days' ? 0 : lo))) / Math.max(1e-9, hi - (k === 'forest_loss_ha' || k === 'fire_pixel_days' ? 0 : lo))} fill={c}><title>{`${r.year}: ${r[k]}`}</title></rect>)}</svg>
                      <em>{data.series[0].year}–{data.series[data.series.length - 1].year}</em></div>
                  )
                })}
              </div>
              <table className="ad-t"><thead><tr><th>Year</th><th className="r">Forest loss (ha)</th><th className="r">Fire pixel-days</th><th className="r">Rainfall (mm)</th><th className="r">NDVI</th><th className="r">Temp (°C)</th></tr></thead>
                <tbody>{data.series.map((r) => <tr key={r.year}><td>{r.year}</td><td className="r">{fmt(r.forest_loss_ha)}</td><td className="r">{fmt(r.fire_pixel_days)}</td><td className="r">{fmt(r.rain_mm)}</td><td className="r">{r.ndvi ?? '—'}</td><td className="r">{r.t2m_c ?? '—'}</td></tr>)}</tbody></table>
            </div>
          )}

          {tab === 'grid' && (
            <div className="ad-grid">
              <div className="ad-gctl">
                <label>Colour the map by<Select variant="dark" size="sm" style={{ width: 240 }} value={gridVar} onChange={setGridVar} options={GRID_VARS.map(([k, l, u]) => ({ value: k, label: l, badge: u || null, badgeTone: 'unit' }))} /></label>
                <label>Grid<Select variant="dark" size="sm" style={{ width: 190 }} value={gridN} onChange={(v) => setGridN(+v)} options={[6, 8, 10, 12, 15, 20, 25, 30].map((n) => ({ value: n, label: `${n} × ${n}`, badge: `${n * n} cells`, badgeTone: 'unit' }))} /></label>
                <span>Each cell is a row in grid_cells.csv with {Object.keys(data.grid[0] || {}).length} columns.</span>
              </div>
              <table className="ad-t sm">
                <thead><tr>{['cell', 'lat', 'lon', 'area_ha', 'green_frac', 'tree_frac', 'canopy_m', 'agbd_l4b', 'co2e_t', 'soc_t_ha', 'elev_m', 'rain_mm_yr', 'loss_frac', 'fire_pixel_days'].map((c) => <th key={c} className={c === 'cell' ? '' : 'r'}>{c}</th>)}</tr></thead>
                <tbody>{data.grid.slice(0, 60).map((r) => <tr key={r.cell}>{['cell', 'lat', 'lon', 'area_ha', 'green_frac', 'tree_frac', 'canopy_m', 'agbd_l4b', 'co2e_t', 'soc_t_ha', 'elev_m', 'rain_mm_yr', 'loss_frac', 'fire_pixel_days'].map((c) => <td key={c} className={c === 'cell' ? '' : 'r'}>{fmt(r[c])}</td>)}</tr>)}</tbody>
              </table>
              {data.grid.length > 60 && <p className="ad-note">Showing 60 of {data.grid.length} cells. The CSV has all of them.</p>}
            </div>
          )}

          {tab === 'download' && (
            <div className="ad-dl">
              <button className="main" onClick={zipAll}><FileArchive size={16} /><span><b>Everything (ZIP)</b><small>summary, soil profile, annual series, grid cells{disasters?.length ? ', disasters' : ''} + README with units and sources</small></span></button>
              {[['summary', 'Summary', `${data.summary.length} variables · one row each`], ['profile', 'Soil profile', '6 depths × 9 soil properties'], ['series', 'Annual series', `${data.series.length} years × 5 variables`], ['grid', 'Grid cells', `${data.grid.length} cells × ${Object.keys(data.grid[0] || {}).length} columns · ML-ready`]].map(([k, l, s]) => (
                <button key={k} onClick={() => download(`nusacarbon-${k}-${stamp}.csv`, toCSV(data[k]))}><Download size={14} /><span><b>{l} CSV</b><small>{s}</small></span></button>
              ))}
              {disasters?.length > 0 && <button onClick={() => download(`nusacarbon-disasters-${stamp}.csv`, toCSV(disasters))}><Download size={14} /><span><b>Disasters in box CSV</b><small>{disasters.length} catalogue events with cluster features</small></span></button>}
              <p className="ad-note">From code: <code>GET /api/mining/area?bbox={sel.map((v) => v.toFixed(4)).join(',')}&amp;part=grid&amp;grid_n={gridN}</code> (part = summary, profile, series, grid or json).</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function cellColor(rows, key) {
  const vs = rows.map((r) => r[key]).filter((v) => v != null)
  const lo = Math.min(...vs), hi = Math.max(...vs)
  return (r) => (r[key] == null ? 'rgba(0,0,0,0)' : ramp((r[key] - lo) / Math.max(1e-9, hi - lo)))
}
