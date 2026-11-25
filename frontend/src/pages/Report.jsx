import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Printer, ArrowLeft, Download, ShieldCheck } from 'lucide-react'
import { get, post } from '../api'
import { useAuth } from '../auth'
import { coord, dateLong, ha, num } from '../format'
import { Brand, PolygonThumb } from '../components/ui'
import SealRings from '../components/SealRings'
import EconomicSection, { economics, rp, PRICES } from './report/Economics'

/* Carbon stock verification report.
   Structure follows a VCS verification report (introduction, process, findings, quantification,
   conclusion, appendices with findings and the unit register), written for print on A4. */

const GREEN = new Set(['forest', 'mangrove', 'vegetated'])
const CF = 0.47, C2 = 44 / 12, RS = 0.25     // same constants as the backend (app/constants.py)
const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)
const t1 = (v) => (v == null ? '—' : num(v, 1))
const sign = (v) => (v == null || Number.isNaN(v) ? '—' : `${v >= 0 ? '+' : ''}${v}`)
const dpct = (a, b) => (a == null || !b ? null : Math.round((100 * (a - b)) / b))

/* ---------------------------------------------------------------- GHG disclosure (ISO 14064-1 Annex D, ISO 14067) */
// IPCC 2006 Vol. 4 Table 2.5, tropical forest (g per kg dry matter burned); IPCC AR6 GWP100 (biogenic CH4 27.0, N2O 273)
const EF = { co2: 1580, ch4: 6.8, n2o: 0.20 }, GWP = { ch4: 27.0, n2o: 273 }
const NATURAL = new Set(['fire', 'volcano', 'earthquake', 'flood', 'landslide', 'storm', 'cyclone', 'tsunami', 'drought', 'haze', 'eruption'])

function ghgSplit(f) {
  const t = f?.totals
  if (!t) return null
  const dm = (t.burned_t || 0) / (CF * C2)                       // dry matter burned (t)
  const ch4 = dm * EF.ch4 / 1000, n2o = dm * EF.n2o / 1000
  const co2Fire = Math.max(0, (CF * dm - ch4 * 12 / 16) * C2)      // all other carbon ends as CO2 (CO oxidises within weeks)
  const decay1 = Math.max(0, (t.air_1y_t || 0) - (t.burned_t || 0))
  const decayLater = Math.max(0, (t.air_30y_t || 0) - (t.air_1y_t || 0))
  const y1 = co2Fire + ch4 * GWP.ch4 + n2o * GWP.n2o + decay1
  return { dm, ch4, n2o, co2Fire, decay1, decayLater, y1, total: y1 + decayLater,
           nonCo2Share: dm ? (ch4 * GWP.ch4 + n2o * GWP.n2o) / (co2Fire + ch4 * GWP.ch4 + n2o * GWP.n2o) : 0 }
}

/* ---------------------------------------------------------------- charts (print-safe SVG) */
function Histogram({ bins }) {
  const W = 640, H = 150, P = 28
  const mx = Math.max(1, ...bins.map((b) => b.count))
  const bw = (W - P - 6) / bins.length
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rc">
      {[0, 0.5, 1].map((f) => <g key={f}><line x1={P} x2={W} y1={H - 22 - f * (H - 34)} y2={H - 22 - f * (H - 34)} className="g" /><text x={P - 4} y={H - 19 - f * (H - 34)} textAnchor="end">{Math.round(mx * f)}</text></g>)}
      {bins.map((b, i) => <rect key={i} x={P + i * bw + 1} width={bw - 2} y={H - 22 - (b.count / mx) * (H - 34)} height={(b.count / mx) * (H - 34)} className="bar" />)}
      {bins.filter((_, i) => i % 4 === 0).map((b, i) => <text key={i} x={P + i * 4 * bw} y={H - 6}>{b.bin}</text>)}
      <text x={W} y={H - 6} textAnchor="end">Mg/ha</text>
    </svg>
  )
}

function Line({ rows, k, label, unit, color = '#0f6b4a', fmt = (v) => v }) {
  const W = 300, H = 120, P = 30
  const pts = rows.map((r, i) => ({ i, v: r[k] })).filter((p) => p.v != null)
  if (pts.length < 2) return <div className="rc-empty">{label}: not enough clear months</div>
  const lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v))
  const pad = (hi - lo) * 0.1 || 0.1
  const x = (i) => P + (i / Math.max(1, rows.length - 1)) * (W - P - 6)
  const y = (v) => 10 + (1 - (v - lo + pad) / (hi - lo + 2 * pad)) * (H - 32)
  return (
    <figure className="rc-fig">
      <svg viewBox={`0 0 ${W} ${H}`} className="rc">
        {[lo, (lo + hi) / 2, hi].map((v, j) => <g key={j}><line x1={P} x2={W} y1={y(v)} y2={y(v)} className="g" /><text x={P - 4} y={y(v) + 3} textAnchor="end">{fmt(v)}</text></g>)}
        <polyline points={pts.map((p) => `${x(p.i)},${y(p.v)}`).join(' ')} fill="none" stroke={color} strokeWidth="1.6" />
        {pts.map((p) => <circle key={p.i} cx={x(p.i)} cy={y(p.v)} r="1.8" fill={color} />)}
        <text x={P} y={H - 6}>{rows[0]?.month}</text><text x={W} y={H - 6} textAnchor="end">{rows[rows.length - 1]?.month}</text>
      </svg>
      <figcaption>{label} <span>({unit})</span></figcaption>
    </figure>
  )
}

function Bars({ rows, k, label, unit, color = '#3b7dd8' }) {
  const W = 300, H = 120, P = 30
  const mx = Math.max(1, ...rows.map((r) => r[k] || 0))
  const bw = (W - P - 6) / Math.max(1, rows.length)
  return (
    <figure className="rc-fig">
      <svg viewBox={`0 0 ${W} ${H}`} className="rc">
        {[0, 1].map((f) => <g key={f}><line x1={P} x2={W} y1={H - 22 - f * (H - 34)} y2={H - 22 - f * (H - 34)} className="g" /><text x={P - 4} y={H - 19 - f * (H - 34)} textAnchor="end">{Math.round(mx * f)}</text></g>)}
        {rows.map((r, i) => <rect key={i} x={P + i * bw + 0.5} width={Math.max(1, bw - 1)} y={H - 22 - ((r[k] || 0) / mx) * (H - 34)} height={((r[k] || 0) / mx) * (H - 34)} fill={color} opacity=".8" />)}
        <text x={P} y={H - 6}>{rows[0]?.month ?? rows[0]?.year}</text><text x={W} y={H - 6} textAnchor="end">{rows[rows.length - 1]?.month ?? rows[rows.length - 1]?.year}</text>
      </svg>
      <figcaption>{label} <span>({unit})</span></figcaption>
    </figure>
  )
}

function Scatter({ pts }) {
  const S = 220, P = 30
  const mx = Math.max(50, ...pts.flatMap((p) => [p.y, p.p])) * 1.05
  const sx = (v) => P + (v / mx) * (S - P - 6), sy = (v) => S - P - (v / mx) * (S - P - 6)
  return (
    <svg viewBox={`0 0 ${S} ${S}`} className="rc">
      {[0, 0.5, 1].map((f) => <g key={f}><line x1={P} x2={S} y1={sy(mx * f)} y2={sy(mx * f)} className="g" /><text x={P - 4} y={sy(mx * f) + 3} textAnchor="end">{Math.round(mx * f)}</text><text x={sx(mx * f)} y={S - P + 12} textAnchor="middle">{Math.round(mx * f)}</text></g>)}
      <line x1={sx(0)} y1={sy(0)} x2={sx(mx)} y2={sy(mx)} stroke="#b7791f" strokeDasharray="3 3" />
      {pts.map((p, i) => <circle key={i} cx={sx(p.y)} cy={sy(p.p)} r="2" fill="#0f6b4a" fillOpacity=".55" />)}
      <text x={S / 2 + 10} y={S - 3} textAnchor="middle">measured AGBD (Mg/ha)</text>
    </svg>
  )
}

/* ---------------------------------------------------------------- layout pieces */
const Page = ({ children, cls = '' }) => <div className={'rv-page ' + cls}>{children}</div>
const H1 = ({ n, children }) => <h2 className="rv-h1" id={`s${n}`}><span>{n}</span>{children}</h2>
const H2 = ({ n, children }) => <h3 className="rv-h2"><span>{n}</span>{children}</h3>
const H3 = ({ n, children }) => <h4 className="rv-h3"><span>{n}</span>{children}</h4>
const Cap = ({ children }) => <div className="rv-cap">{children}</div>
const Status = ({ s }) => <span className={'tg ' + s}>{s === 'done' ? 'Provided' : s === 'part' ? 'Partial' : 'Not covered'}</span>

/* Data / parameter card: the fields of a VCS monitoring table, laid out as an open spec sheet */
function Param({ id, unit, desc, source, method, freq = 'Each analysis run (each monitoring event)', value, equip, qaqc, purpose, calc = 'Measurement', comments, steps }) {
  const pairs = [['Source of data', source], ['Measurement method and procedure', method], ['Frequency of monitoring', freq], ['Monitoring equipment', equip],
    ['QA/QC procedures', qaqc], ['Purpose of data', purpose], ['Calculation method', calc], comments ? ['Comments', comments] : null].filter(Boolean)
  return (
    <div className="rv-spec">
      <div className="rv-spec-h"><b>{id}</b><div><span>{desc}</span><em>{unit}</em></div></div>
      <div className="rv-spec-v"><span>Value monitored</span><div>{value ?? '—'}</div></div>
      <dl className="rv-spec-g">{pairs.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v ?? '—'}</dd></div>)}</dl>
      <div className="rv-spec-s"><span>Steps taken by the assessment team</span>{steps}</div>
    </div>
  )
}

/* ---------------------------------------------------------------- findings */
const COMMODITY = (t) => t.key.startsWith('palm') || t.key === 'rubber' || t.key === 'cocoa'

function buildFindings(p, r) {
  const c = r.carbon, d = r.disturbance || {}, land = p.settings?.land || {}, std = p.standard || 'the reference standard'
  const F = []
  F.push({ t: 'CAR', title: 'Field inventory of carbon stocks', ref: `${std}: measurement of carbon stocks in the project area`,
    desc: 'The carbon stock is estimated from GEDI lidar footprints and satellite data only. No permanent sample plots inside the project area were provided. The project proponent shall establish permanent sample plots in each green stratum (stem diameter at 1.3 m, total height, species and wood density), document the allometric equations used, and calibrate the biomass estimate against them.' })
  F.push({ t: 'CAR', title: 'Baseline scenario and additionality', ref: `${std}: baseline and additionality`,
    desc: 'The baseline scenario, additionality and regulatory surplus were not assessed in this report. The project proponent shall provide the baseline scenario, the additionality demonstration and evidence of regulatory surplus required by the reference standard.' })
  F.push({ t: 'CAR', title: 'Leakage', ref: `${std}: leakage`,
    desc: 'Activity-shifting and market leakage were not assessed. The project proponent shall identify the leakage belt and quantify leakage as the reference standard requires.' })
  const outside = c.classes.filter((x) => GREEN.has(x.key) && x.area_ha > 0 && x.method && !/inside the area/i.test(x.method))
  if (outside.length) F.push({ t: 'CL', title: 'Classes estimated from data outside the area', ref: 'Section 4.1, parameter AGBDc',
    desc: `${outside.map((x) => `${x.label} (${x.method.toLowerCase()})`).join('; ')}. Too few GEDI footprints fell inside the area for these classes. The project proponent shall confirm that the neighbouring footprints or the 1 km grid represent the project's vegetation, or provide field data for these classes.` })
  if (!land.certificate) F.push({ t: 'CL', title: 'Land tenure evidence', ref: 'Section 3.4, land tenure',
    desc: 'No land title, concession or permit number was recorded for the project. The project proponent shall provide the land title, concession or permit covering the project area, and evidence of the landholder\'s right to the carbon.' })
  else if (land.area_ha != null && r.area_ha && Math.abs(land.area_ha - r.area_ha) / r.area_ha > 0.05) F.push({ t: 'CL', title: 'Mapped area differs from the title area', ref: 'Section 3.1, parameter A',
    desc: `The mapped boundary covers ${ha(r.area_ha)} ha, while the land title states ${ha(land.area_ha)} ha (${sign(dpct(r.area_ha, land.area_ha))}%). The project proponent shall explain the difference or correct the boundary.` })
  else F.push({ t: 'CL', title: 'Copy of the land title', ref: 'Section 3.4, land tenure',
    desc: `The title ${land.certType ? land.certType.split('·')[0].trim() + ' ' : ''}${land.certificate} was recorded but not inspected. The project proponent shall provide a copy of the title and its boundary map so that the mapped boundary can be checked against it.` })
  if (d.verdict === 'possible_loss') F.push({ t: 'CL', title: 'Possible loss of forest', ref: 'Section 5.1, disturbance screening',
    desc: `${d.title}. ${d.message || ''} The project proponent shall explain the cause of the change, with field photographs or very-high-resolution imagery, before any carbon is credited.` })
  if (r.change?.affected?.area_ha > 0) F.push({ t: 'CL', title: 'Land affected between the two observation windows', ref: 'Section 5.2, before / after comparison; Section 6.1',
    desc: `${r.change.headline}. These parts hold ${num(r.change.affected.co2e_t)} tCO₂e of stock. The project proponent shall state whether this is a natural disturbance, a management activity or a mapping artefact. The answer decides whether the emissions in Section 6 may be reported as non-anthropogenic biogenic emissions (ISO 14064-1:2018, 3.3.7).` })
  const crops = (r.plantation?.types || []).filter(COMMODITY)
  if (crops.length) F.push({ t: 'CL', title: 'Commodity plantations inside the boundary', ref: 'Section 3.3, vegetation type',
    desc: `Commodity crops (${crops.map((t) => `${t.label.toLowerCase()} ${t.pct}%`).join(', ')}) were detected. The project proponent shall confirm the land-use history and that these areas meet the eligibility rules of the reference standard.` })
  if (r.ml?.ok && c.co2e_t && Math.abs(r.ml.co2e_t - c.co2e_t) / c.co2e_t > 0.15) F.push({ t: 'CL', title: 'Independent model disagrees with the estimate', ref: 'Section 4.7, cross-checks',
    desc: `The Random Forest cross-check gives ${num(r.ml.co2e_t)} tCO₂e, ${sign(dpct(r.ml.co2e_t, c.co2e_t))}% from the reported estimate. The project proponent shall explain the difference, preferably with field plots.` })
  F.push({ t: 'FAR', title: 'Carbon pools not yet included', ref: 'Section 4.4, carbon pools',
    desc: 'Only above-ground live biomass is in the total. Below-ground biomass, dead wood, litter and soil organic carbon shall be added in later monitoring periods if the methodology requires them.' })
  F.push({ t: 'FAR', title: 'Monitoring frequency', ref: 'Appendix 4, monitoring plan',
    desc: 'The analysis shall be repeated at least once a year, and after any disaster that affects the area, with the same parameters, so that a continuous monitoring record exists for each verification.' })
  if ((c.rel_ci90_pct ?? 0) > 10) F.push({ t: 'FAR', title: 'Uncertainty above 10%', ref: 'Section 4.5, uncertainty',
    desc: `The 90% confidence interval is ±${c.rel_ci90_pct}%. Field plots or more GEDI months shall be added to bring it below 10%; until then the conservative estimate shall be used.` })
  if (r.change?.affected?.area_ha > 0) F.push({ t: 'FAR', title: 'Attribution of disturbance emissions', ref: 'Section 6.2; ISO 14064-1:2018, Annex D',
    desc: 'The emissions in Section 6 count all carbon lost inside the affected land, so they are an upper bound. Before they enter a GHG inventory or product footprint, the attribution test (event footprint against the rest of the area and the pre-event trend) shall be run, so that only the share caused by the event is reported as non-anthropogenic.' })
  if ((r.change?.classes || []).some((x) => x.key === 'recovering' && x.area_ha > 0)) F.push({ t: 'FAR', title: 'Removals from regrowth', ref: 'Section 6.3, removals',
    desc: 'Parts of the area show recovery, but removals are reported as zero. Regrowth shall be measured in the next monitoring period (repeat lidar or field plots) and reported as biogenic removals, separately from emissions.' })
  const cnt = {}
  return F.map((f) => ({ ...f, no: `${f.t} ${(cnt[f.t] = (cnt[f.t] || 0) + 1)}` }))
}

function FindingBox({ f, date }) {
  const kind = f.t === 'CAR' ? 'Corrective action request' : f.t === 'CL' ? 'Clarification request' : 'Forward action request'
  return (
    <div className={'rv-find ' + f.t.toLowerCase()}>
      <div className="rv-find-h"><span className="chip">{f.no}</span><b>{f.title}</b><em>{kind}</em></div>
      <div className="rv-find-m"><span>Reference</span>{f.ref}<span>Raised</span>{date}<span>Status</span>Open</div>
      <p>{f.desc}</p>
      <div className="rv-find-r">
        <div><span>Project proponent response</span><i /><i /></div>
        <div><span>Assessment team conclusion</span><i /></div>
        <div className="d"><span>Date</span><i /></div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- report */
export default function Report() {
  const { id } = useParams()
  const { user } = useAuth()
  const [p, setP] = useState(null)
  const [seal, setSeal] = useState(null)
  useEffect(() => { get(`/api/projects/${id}`).then(setP) }, [id])
  useEffect(() => { if (p?.latest) get(`/api/projects/${id}/seal?rid=${p.latest.id}`).then(setSeal).catch(() => setSeal(null)) }, [p?.latest?.id])
  const [flow, setFlow] = useState(undefined)          // undefined loading · null not available
  useEffect(() => {
    const ch = p?.latest?.results?.change
    if (!ch) { if (p) setFlow(null); return }
    const slim = { windows: ch.windows, indices: ch.indices, patches: (ch.patches || []).map(({ geometry: _g, ...x }) => x) }
    post('/api/carbonflow', { geometry: p.latest.geometry || p.geometry, change: slim, event: p.settings?.event || ch.windows?.event || null, scenario: {} })
      .then((f) => setFlow(f?.ok ? f : null)).catch(() => setFlow(null))
  }, [p?.latest?.id])
  useEffect(() => { if (p) document.title = `Verification report · ${p.name}`; return () => { document.title = 'NusaCarbon Private Technologies' } }, [p])
  if (!p) return null
  if (!p.latest) return <div className="page"><div className="card empty"><h3>No analysis yet</h3><p>Run an analysis on this project first.</p><Link to={`/analyze/${id}`} className="btn btn-primary">Open project</Link></div></div>

  const run = p.latest, r = run.results, prov = run.provenance || {}, c = r.carbon, d = r.disturbance || {}, conf = r.confidence
  const lc = r.landcover, g = lc.green || {}, land = p.settings?.land || {}, params = run.params || prov.windows || {}
  const docId = `NC-VER-${run.id.slice(0, 8).toUpperCase()}`
  const today = dateLong(new Date().toISOString())
  const geometry = run.geometry || p.geometry
  const greenRows = c.classes.filter((x) => GREEN.has(x.key) && x.area_ha > 0)
  const agbT = c.co2e_t / C2 / CF
  const cons = greenRows.reduce((a, x) => a + Math.max(0, x.co2e_t - (x.co2e_ci90_t || 0)), 0)
  const rows = r.series?.rows || []
  const loss = (d.forest_loss_by_year || []).filter((x) => x.year >= 2001)
  const units = [...(r.green_units || [])].sort((a, b) => b.area_ha - a.area_ha)
  const typeOf = Object.fromEntries((r.plantation?.units || []).map((u) => [u.id, u]))
  const steps = (r.execution?.steps || []).filter((s) => s.key !== 'save' && s.status === 'done')
  const place = [land.village, land.district, land.regency, land.province].filter(Boolean).join(', ')
  const std = p.standard || 'None selected'
  const F = buildFindings(p, r)
  const nT = (t) => F.filter((f) => f.t === t).length
  const owner = land.owner || user?.organization || '—'
  const preparer = user?.name || '—'
  const ds = prov.datasets || []
  const k = c.constants || {}
  const titleArea = land.area_ha != null ? sign(dpct(r.area_ha, land.area_ha)) : null
  const pdName = p.name.replace(/["\\]/g, '')
  const ev = p.settings?.event || r.change?.windows?.event || null
  const natural = !!(ev && NATURAL.has(String(ev.type || '').toLowerCase()))
  const ghg = flow ? ghgSplit(flow) : null
  const recovering = (r.change?.classes || []).find((x) => x.key === 'recovering' && x.area_ha > 0)
  const econ = economics({ r, c, g, d, cons, ghg, flow, runId: run.id })

  const outline = [
    ['1', 'Introduction', ['Objective', 'Scope and criteria', 'Level of assurance', 'Summary description of the project']],
    ['2', 'Assessment process', ['Assessment team', 'Method and criteria', 'Data and document review', 'Remote site inspection', 'Stakeholder information', 'Resolution of findings']],
    ['3', 'Project boundary and eligibility', ['Project boundary', 'Land cover and eligible area', 'Vegetation and plantation type', 'Land tenure and legal status']],
    ['4', 'Quantification of carbon stock', ['Data and parameters', 'Carbon stock by land-cover class', 'Distribution of biomass measurements', 'Carbon pools', 'Uncertainty and confidence', 'Conservative estimate', 'Independent cross-checks']],
    ['5', 'Disturbance and permanence', ['Disturbance screening', 'Before / after comparison', 'Time series', 'Natural risk indicators']],
    ['6', 'GHG disclosure: natural-disaster emissions', ['Attribution', 'Emissions by gas and period', 'Removals and uncertainty']],
    ['7', 'Site conditions', ['Soil', 'Canopy structure and terrain']],
    ['8', 'Conformance with the reference standard', ['Requirements', 'Methodology deviations']],
    ['9', 'Economic assessment and risk mitigation', ['From satellite evidence to an economic decision', 'Valuation basis', 'Value of the carbon stock', 'Economic cost of the disturbance', 'Value at risk', 'Sensitivity analysis', 'Economic risk register', 'Mitigation measures and instruments', 'Economic monitoring indicators', 'Limitations']],
    ['10', 'Verification conclusion', []],
  ]
  const apps = ['Findings', 'Register of green units', 'Processing record', 'Monitoring plan and sign-off']

  return (
    <div className="rv">
      <style>{`@page { size: A4; margin: 20mm 17mm 18mm;
        @top-left { content: "Carbon stock verification report"; font: 500 7.5pt Inter, sans-serif; color: #6b7a73; }
        @top-right { content: "${docId} · ${pdName}"; font: 500 7.5pt Inter, sans-serif; color: #6b7a73; }
        @bottom-left { content: "NusaCarbon Private Technologies · Confidential"; font: 7.5pt Inter, sans-serif; color: #6b7a73; }
        @bottom-right { content: "Page " counter(page) " of " counter(pages); font: 7.5pt Inter, sans-serif; color: #6b7a73; } }
        @page :first { @top-left { content: none; } @top-right { content: none; } @bottom-left { content: none; } @bottom-right { content: none; } }`}</style>

      <div className="rpt-bar no-print">
        <Link to={`/analyze/${id}`} className="btn btn-ghost btn-sm"><ArrowLeft size={14} /> Back to analysis</Link>
        <span className="faint" style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 10 }}>{docId} · {F.length} findings
          {seal && <a className="seal-chip" href={seal.url} target="_blank" rel="noreferrer" title="Open the public verification page"><ShieldCheck size={13} /> Sealed {seal.code}</a>}</span>
        <div style={{ display: 'flex', gap: 8 }}>
          {['csv', 'geojson', 'json'].map((f) => <a key={f} className="btn btn-ghost btn-sm" href={`/api/projects/${id}/export?fmt=${f}`}><Download size={13} /> {f.toUpperCase()}</a>)}
          <button className="btn btn-primary btn-sm" onClick={() => window.print()}><Printer size={14} /> Print / save PDF</button>
        </div>
      </div>

      {/* ================= cover */}
      <Page cls="cover">
        <div className="cv-top">
          <Brand size={30} paper />
          <div className="cv-code"><span>Document</span><b>{docId}</b><span>Version 1.0 · Confidential</span></div>
        </div>
        {r.simulated && <div className="rv-sim">Simulated data · development mode · not for clients</div>}
        <div className="cv-kicker">Carbon stock verification report</div>
        <h1 className="cv-title">{p.name}</h1>
        <div className="cv-loc">{place || `Centred ${coord(r.centroid)}`} · {ha(r.area_ha)} ha · {p.ecosystem}</div>

        <div className="cv-main">
          <div className="cv-map">
            <PolygonThumb geometry={geometry} w={330} h={250} stroke="#0f6b4a" fill="rgba(15,107,74,.12)" />
            <div className="cv-map-cap">Project boundary · {r.vertices} vertices · centroid {coord(r.centroid)}</div>
          </div>
          <div className="cv-figure">
            <span>Above-ground carbon stock</span>
            <b>{num(c.co2e_t)}</b>
            <em>tCO₂e</em>
            <small>± {num(c.co2e_ci90_t)} tCO₂e (±{c.rel_ci90_pct ?? '—'}%) at 90% confidence</small>
            <div className="cv-mini">
              <div><span>Eligible area</span><b>{ha(g.area_ha)} ha</b></div>
              <div><span>Conservative</span><b>{num(cons)} t</b></div>
              <div><span>Confidence</span><b>{conf.score}% · {conf.tier}</b></div>
              <div><span>Findings</span><b>{nT('CAR')} CAR · {nT('CL')} CL · {nT('FAR')} FAR</b></div>
            </div>
          </div>
        </div>

        {seal && (
          <div className="cv-seal">
            <SealRings hash={seal.hash} size={58} />
            <div><span>Digital seal · SHA-256</span><b>{seal.code}</b>
              <small>Fingerprint of the boundary, satellite data, every result and the code version. Scan to check that this report is unchanged.</small></div>
            {seal.qr_svg && <div className="cv-qr" dangerouslySetInnerHTML={{ __html: seal.qr_svg }} />}
          </div>
        )}
        <table className="cv-meta"><tbody>
          <tr><td>Prepared for</td><td>{owner}</td><td>Date of issue</td><td>{today}</td></tr>
          <tr><td>Prepared by</td><td>{preparer}{user?.organization ? `, ${user.organization}` : ''}</td><td>Analysis run</td><td>{dateLong(run.created_at)} · {run.id}</td></tr>
          <tr><td>Reference standard</td><td>{std}</td><td>Land title</td><td>{land.certType ? `${land.certType.split('·')[0].trim()}${land.certificate ? ' · ' + land.certificate : ''}` : '—'}</td></tr>
          <tr><td>Status</td><td colSpan={3}><b>Remote-sensing verification by NusaCarbon.</b> Not a statement by an accredited validation/verification body; does not authorise credit issuance.</td></tr>
        </tbody></table>
        <div className="cv-foot">NusaCarbon Private Technologies · Satellite carbon intelligence for Indonesia</div>
      </Page>

      {/* ================= summary */}
      <Page>
        <div className="rv-sum">
          <div className="rv-kick">Summary</div>
          <p>The {p.name} project covers {ha(r.area_ha)} ha of {p.ecosystem} land{place ? ` in ${place}` : ''}, centred at {coord(r.centroid)}.{land.owner ? ` The landholder is ${land.owner}${land.certType ? `, under ${land.certType.split('·')[0].trim()}${land.certificate ? ' ' + land.certificate : ''}` : ''}.` : ''} It is assessed against {std === 'None selected' ? 'general VCS AFOLU expectations, as no specific standard was selected' : std}.</p>
          <p>The purpose of this verification is to establish, from independent Earth-observation evidence, how much carbon the project area holds in above-ground live biomass, which parts of the area are eligible, whether the forest has been disturbed, and what the project proponent must still provide before an accredited body can verify emission reductions or removals.</p>
          <p>The assessment was carried out remotely. It used land cover from {lc.n_dynamic_world ?? '—'} Dynamic World scenes, {num(c.footprints_inside)} GEDI lidar footprints inside the area, Sentinel-1 radar and Sentinel-2 optical time series, recorded tree-cover loss, active-fire detections, and soil and terrain layers. All steps were run on the NusaCarbon platform in Google Earth Engine and logged under run {run.id}.</p>
          <p>Of the project area, {ha(g.area_ha)} ha ({g.pct}%) is eligible green land in {g.units ?? '—'} separate units; {ha(g.excluded_ha ?? (lc.total_ha - g.area_ha))} ha of built-up land, bare ground and water is excluded. Disturbance screening result: {(d.title || 'not assessed').toLowerCase()}.</p>
          <p>The assessment raised {F.length} findings: {nT('CAR')} corrective action requests (CAR), {nT('CL')} clarification requests (CL) and {nT('FAR')} forward action requests (FAR). They are listed in Appendix 1 and remain open until the project proponent responds.</p>
          <p>The above-ground carbon stock of the eligible area is estimated at <b>{num(c.co2e_t)} tCO₂e</b> (90% confidence interval ± {num(c.co2e_ci90_t)} tCO₂e, ±{c.rel_ci90_pct ?? '—'}%). The conservative estimate, the sum of the lower bounds by class, is <b>{num(cons)} tCO₂e</b>. This is a carbon stock, not a quantity of emission reductions or removals.</p>
        </div>
        <div className="rv-kpis">
          <div><span>Carbon stock</span><b>{num(c.co2e_t)}</b><small>tCO₂e, above-ground</small></div>
          <div><span>Conservative</span><b>{num(cons)}</b><small>tCO₂e, 90% lower bound</small></div>
          <div><span>Eligible area</span><b>{ha(g.area_ha)}</b><small>ha · {g.pct}% of the area</small></div>
          <div><span>Confidence</span><b>{conf.score}%</b><small>{conf.tier}</small></div>
        </div>
      </Page>

      {/* ================= contents */}
      <Page>
        <div className="rv-toc-h">Table of contents</div>
        <div className="rv-toc">
          {outline.map(([n, t, subs]) => (
            <div key={n} className="rv-toc-g">
              <a href={`#s${n}`} className="l1"><span>{n}</span>{t}</a>
              {subs.map((s, i) => <div key={s} className="l2"><span>{n}.{i + 1}</span>{s}</div>)}
            </div>
          ))}
          <div className="rv-toc-g">{apps.map((a, i) => <a key={a} href={`#a${i + 1}`} className="l1 app"><span>Appendix {i + 1}</span>{a}</a>)}</div>
        </div>
        <div className="rv-keepblk">
        <div className="rv-toc-h sm">Abbreviations</div>
        <table className="rv-t rv-abbr"><tbody>
          {[['AGB / AGBD', 'Above-ground biomass / above-ground biomass density (Mg/ha)'], ['CAR / CL / FAR', 'Corrective action / clarification / forward action request'], ['CF', 'Carbon fraction of dry matter'], ['CI', 'Confidence interval'],
            ['CO₂e', 'Carbon dioxide equivalent'], ['DE', 'Design effect for spatially correlated samples'], ['GEDI', 'Global Ecosystem Dynamics Investigation (space lidar)'], ['NDVI / NBR', 'Normalised difference vegetation index / normalised burn ratio'],
            ['S1 / S2', 'Sentinel-1 radar / Sentinel-2 optical'], ['VH / VV', 'Radar backscatter polarisations'], ['VVB', 'Validation/verification body']].map(([a, b]) => <tr key={a}><td>{a}</td><td>{b}</td></tr>)}
        </tbody></table>
        </div>
      </Page>

      {/* ================= 1 introduction */}
      <Page>
        <H1 n="1">Introduction</H1>
        <H2 n="1.1">Objective</H2>
        <p>The objective of this verification is to assess, from independent satellite and lidar evidence, the carbon stock held in the above-ground live biomass of the project area; to confirm which parts of the area are eligible; to screen the area for disturbance that would affect permanence; and to identify what the project proponent must provide before emission reductions or removals can be verified under {std === 'None selected' ? 'a carbon standard' : std}. The monitoring data assessed are those of analysis run {run.id}, computed on {dateLong(run.created_at)}.</p>
        <H2 n="1.2">Scope and criteria</H2>
        <p>The scope of the work covered in this verification is:</p>
        <ul className="rv-list">
          <li>The project boundary as recorded on the NusaCarbon platform ({r.vertices} vertices, {ha(r.area_ha)} ha).</li>
          <li>The reference standard selected by the project proponent: {std}.</li>
          <li>Default factors of the IPCC 2006 Guidelines for National Greenhouse Gas Inventories, Volume 4 (carbon fraction, combustion factor) and the forest root-to-shoot ratio of Huang et al. 2021.</li>
          <li>Natural-risk indicators relevant to the VCS AFOLU Non-Permanence Risk Tool (fire, loss of tree cover, disturbance).</li>
          <li>The NusaCarbon remote-sensing method, code version {prov.code_version || '—'}, with all parameters listed in Section 4.1.</li>
          <li>Confirmation that the information presented is complete, consistent, transparent and free of material error, as far as remote evidence allows.</li>
          <li>Issuance of findings (CAR, CL and FAR) and of this report.</li>
        </ul>
        <H2 n="1.3">Level of assurance</H2>
        <p>This report gives a <b>limited level of assurance</b> on the carbon stock of the eligible area, because it rests on remote evidence only. A reasonable level of assurance, as required for the issuance of credits, needs field measurement inside the project area and an audit by an accredited validation/verification body. The corrective action requests in Appendix 1 set out what is missing.</p>
        <H2 n="1.4">Summary description of the project</H2>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Project name</td><td>{p.name}</td><td>Project ID</td><td>{p.id}</td></tr>
          <tr><td>Ecosystem</td><td style={{ textTransform: 'capitalize' }}>{p.ecosystem}</td><td>Reference standard</td><td>{std}</td></tr>
          <tr><td>Landholder</td><td>{land.owner || '—'}</td><td>Land title</td><td>{land.certType ? `${land.certType}${land.certificate ? ' · ' + land.certificate : ''}` : '—'}</td></tr>
          <tr><td>Location</td><td colSpan={3}>{place || '—'}</td></tr>
          <tr><td>Centroid (lat, lon)</td><td>{coord(r.centroid)}</td><td>Project area</td><td>{ha(r.area_ha)} ha</td></tr>
          <tr><td>Eligible green area</td><td>{ha(g.area_ha)} ha ({g.pct}%)</td><td>Dominant vegetation</td><td>{r.plantation?.dominant?.label || '—'}</td></tr>
          <tr><td>Project registered</td><td>{dateLong(p.created_at)}</td><td>Monitoring run</td><td>{dateLong(run.created_at)}</td></tr>
        </tbody></table>
        <p>{p.description || `The project area lies ${place ? `in ${place}` : `around ${coord(r.centroid)}`}. Satellite land cover shows ${lc.classes.filter((x) => x.area_ha > 0).sort((a, b) => b.area_ha - a.area_ha).slice(0, 3).map((x) => `${x.label.toLowerCase()} (${x.pct}%)`).join(', ')}.${r.terrain?.elev_min != null ? ` Elevation ranges from ${Math.round(r.terrain.elev_min)} to ${Math.round(r.terrain.elev_max)} m, with a mean slope of ${r.terrain.slope_mean}°.` : ''}${r.canopy ? ` The mean canopy height is ${r.canopy.mean_m} m.` : ''}`}</p>
      </Page>

      {/* ================= 2 process */}
      <Page>
        <H1 n="2">Assessment process</H1>
        <H2 n="2.1">Assessment team</H2>
        <p>Table 1 lists the team and the phases of the work each member carried out.</p>
        <Cap>Table 1. Assessment team</Cap>
        <table className="rv-t"><thead><tr><th>Name</th><th>Role</th><th>Phase</th><th>Relevant expertise</th></tr></thead><tbody>
          <tr><td>{preparer}</td><td>Lead assessor</td><td>Analysis set-up, data review, findings, report</td><td>Remote sensing and forest carbon accounting</td></tr>
          <tr><td><span className="rv-fill" /></td><td>Technical reviewer</td><td>Review of the draft and final report</td><td>Forestry and carbon methodologies</td></tr>
          <tr><td>NusaCarbon platform</td><td>Analysis engine</td><td>Processing of all satellite and lidar data</td><td>Code version {prov.code_version || '—'} on {prov.engine || 'Google Earth Engine'}</td></tr>
        </tbody></table>
        <H2 n="2.2">Method and criteria</H2>
        <p>The verification was carried out with the NusaCarbon remote-sensing method, in line with the criteria in Section 1.2. It consisted of a review of the project boundary and records, an independent computation of the carbon stock from satellite and lidar data, a remote inspection of the site through optical and radar imagery, and the issuance of findings. The analysis ran in the steps shown in Table 2.</p>
        <Cap>Table 2. Analysis steps</Cap>
        <table className="rv-t"><thead><tr><th>#</th><th>Step</th><th>Result</th><th className="r">Time</th></tr></thead><tbody>
          {(steps.length ? steps : [{ label: 'Land cover' }, { label: 'Biomass sampling' }, { label: 'Carbon calculation' }]).map((s, i) => (
            <tr key={i}><td>{i + 1}</td><td>{s.label}</td><td className="fine">{s.detail || '—'}</td><td className="r">{s.seconds != null ? `${s.seconds}s` : '—'}</td></tr>
          ))}
        </tbody></table>
        <H2 n="2.3">Data and document review</H2>
        <p>The project records on the NusaCarbon platform (boundary, landholder and title details, chosen standard) were reviewed for completeness. The datasets in Table 3 were used as evidence.</p>
        <Cap>Table 3. Data reviewed</Cap>
        <table className="rv-t rv-long"><thead><tr><th>No.</th><th>Dataset</th><th>Identifier</th><th>Use in this verification</th></tr></thead><tbody>
          <tr><td>/1/</td><td>Project boundary and records</td><td className="mono">project {p.id}</td><td className="fine">Boundary, area, landholder, title</td></tr>
          {ds.map((x, i) => <tr key={x.name}><td>/{i + 2}/</td><td>{x.name}</td><td className="mono">{x.id}</td><td className="fine">{x.use}</td></tr>)}
        </tbody></table>
      </Page>

      <Page>
        <H2 n="2.4">Remote site inspection</H2>
        <p>No physical site visit was made. The site was inspected remotely through the observation windows in Table 4. Optical scenes were cloud-masked with Cloud Score+ (clear ≥ 0.6); radar is not affected by cloud.</p>
        <Cap>Table 4. Observation windows</Cap>
        <table className="rv-t"><thead><tr><th>Window</th><th>Purpose</th><th>From</th><th>To</th><th>Label</th></tr></thead><tbody>
          {[['landcover', 'Land cover', 'Land cover and eligible area'], ['baseline', 'Baseline', 'Disturbance baseline'], ['recent', 'Recent', 'Disturbance comparison'], ['series', 'Series', 'Monthly time series']].map(([key, nm, u]) => params[key] && (
            <tr key={key}><td>{nm}</td><td>{u}</td><td>{params[key].start}</td><td>{params[key].end}</td><td>{params[key].label}</td></tr>
          ))}
        </tbody></table>
        <Cap>Table 5. Observations used</Cap>
        <table className="rv-t"><thead><tr><th>Source</th><th className="r">Count</th><th>Notes</th></tr></thead><tbody>
          <tr><td>Dynamic World land-cover scenes</td><td className="r">{lc.n_dynamic_world ?? '—'}</td><td className="fine">Mean top-1 class probability {pct(lc.model?.top1)}</td></tr>
          <tr><td>Sentinel-2 scenes, land-cover window</td><td className="r">{lc.n_sentinel2 ?? '—'}</td><td className="fine">Mean NDVI {lc.ndvi ?? '—'}</td></tr>
          <tr><td>Sentinel-2 / Sentinel-1 scenes, disturbance windows</td><td className="r">{d.scenes ? `${d.scenes.s2_base + d.scenes.s2_recent} / ${d.scenes.s1_base + d.scenes.s1_recent}` : '—'}</td><td className="fine">Baseline and recent windows together</td></tr>
          <tr><td>GEDI L4A footprints inside the area</td><td className="r">{num(c.footprints_inside)}</td><td className="fine">Quality flag 1, not degraded</td></tr>
          <tr><td>Months in the time series</td><td className="r">{rows.length || '—'}</td><td className="fine">{conf.parts?.find((x) => /optical/i.test(x.label))?.detail || ''}</td></tr>
        </tbody></table>
        <H2 n="2.5">Stakeholder information</H2>
        <p>No interviews were held for this remote verification. The information below was provided by the project proponent when the project was registered on the platform. It was used as stated and is subject to the clarification requests in Appendix 1.</p>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Landholder</td><td>{land.owner || 'Not provided'}</td></tr>
          <tr><td>Title type and number</td><td>{land.certType ? `${land.certType}${land.certificate ? ' · ' + land.certificate : ''}` : 'Not provided'}</td></tr>
          <tr><td>Area stated on the title</td><td>{land.area_ha != null ? `${ha(land.area_ha)} ha` : 'Not provided'}</td></tr>
          <tr><td>Boundary file</td><td>{land.file || 'Drawn on the platform'}</td></tr>
        </tbody></table>
        <div className="rv-keepblk">
        <H2 n="2.6">Resolution of findings</H2>
        <p>Findings are raised where evidence is missing (CAR), unclear (CL) or needed in future monitoring (FAR). Each finding in Appendix 1 has space for the project proponent's response and the assessment team's conclusion.</p>
        <Cap>Table 6. Summary of findings</Cap>
        <table className="rv-t"><thead><tr><th>Type</th><th className="r">Raised</th><th className="r">Closed</th><th className="r">Open</th></tr></thead><tbody>
          {[['CAR', 'Corrective action requests'], ['CL', 'Clarification requests'], ['FAR', 'Forward action requests']].map(([t, l]) => <tr key={t}><td>{l} ({t})</td><td className="r">{nT(t)}</td><td className="r">0</td><td className="r">{nT(t)}</td></tr>)}
          <tr className="tot"><td>Total</td><td className="r">{F.length}</td><td className="r">0</td><td className="r">{F.length}</td></tr>
        </tbody></table>
        </div>
      </Page>

      {/* ================= 3 boundary */}
      <Page>
        <H1 n="3">Project boundary and eligibility</H1>
        <H2 n="3.1">Project boundary</H2>
        <div className="rv-two">
          <div className="rv-map"><PolygonThumb geometry={geometry} w={280} h={190} stroke="#0f6b4a" fill="rgba(15,107,74,.12)" /><span>Project boundary · {r.vertices} vertices</span></div>
          <table className="rv-t rv-kv"><tbody>
            <tr><td>Area (geodesic)</td><td>{ha(r.area_ha)} ha</td></tr>
            <tr><td>Area on the title</td><td>{land.area_ha != null ? `${ha(land.area_ha)} ha` : '—'}</td></tr>
            <tr><td>Centroid</td><td>{coord(r.centroid)}</td></tr>
            <tr><td>Vertices</td><td>{r.vertices}</td></tr>
            <tr><td>Analysis grid</td><td>{prov.analysis_scale_m ?? '—'} m</td></tr>
            <tr><td>Geometry check</td><td>Closed, valid, within size limit</td></tr>
          </tbody></table>
        </div>
        <p>The boundary was checked for validity (closed ring, no self-intersection, area within the platform limit) before the analysis, and its area was computed geodesically in Earth Engine. {titleArea ? `It differs from the area on the title by ${titleArea}%.` : 'No title area was provided for comparison.'}</p>
        <H2 n="3.2">Land cover and eligible area</H2>
        <p>Land cover was mapped with the Dynamic World segmentation network over {lc.n_dynamic_world ?? '—'} Sentinel-2 scenes, with ESA WorldCover marking mangrove. Only green classes (forest, mangrove and other vegetation) are eligible and analysed; built-up land, bare ground and water are excluded.</p>
        <div className="stack">{lc.classes.filter((x) => x.area_ha > 0).map((x) => <i key={x.key} style={{ width: x.pct + '%', background: x.color }} />)}</div>
        <Cap>Table 7. Land cover and eligibility</Cap>
        <table className="rv-t"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">Share</th><th className="r">Patches</th><th>Status</th></tr></thead><tbody>
          {lc.classes.map((x) => <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{x.pct}%</td><td className="r">{x.patches ?? '—'}</td><td>{GREEN.has(x.key) ? <span className="tg in">Eligible</span> : <span className="tg out">Excluded</span>}</td></tr>)}
          <tr className="tot"><td>Total</td><td className="r">{ha(lc.total_ha)}</td><td className="r">100%</td><td /><td>{ha(g.area_ha)} ha eligible ({g.pct}%)</td></tr>
        </tbody></table>
        <p className="fine">Green units are connected green pixels of at least 0.05 ha. {g.units} were found and {g.units_outlined ?? units.length} outlined; all are listed in Appendix 2.</p>
      </Page>

      <Page>
        <H2 n="3.3">Vegetation and plantation type</H2>
        {r.plantation?.types?.length ? (
          <>
            <p>Each green pixel was assigned a vegetation type from published machine-learning maps, in priority order: {r.plantation.rule.replace('Priority: ', '')} The dominant type is <b>{r.plantation.dominant.label.toLowerCase()}</b>.</p>
            <div className="stack">{r.plantation.types.map((t) => <i key={t.key} style={{ width: t.pct + '%', background: t.color }} />)}</div>
            <Cap>Table 8. Vegetation type of the green land</Cap>
            <table className="rv-t"><thead><tr><th>Type</th><th className="r">Area (ha)</th><th className="r">Share</th><th className="r">Confidence</th><th className="r">AGBD (Mg/ha)</th><th className="r">n</th><th>Determined by</th></tr></thead><tbody>
              {r.plantation.types.map((t) => <tr key={t.key}><td><i className="sw" style={{ background: t.color }} />{t.label}</td><td className="r">{ha(t.area_ha)}</td><td className="r">{t.pct}%</td><td className="r">{pct(t.confidence)}</td><td className="r">{t.agbd_mean ?? '—'}</td><td className="r">{t.gedi_n || '—'}</td><td className="fine">{t.basis}</td></tr>)}
            </tbody></table>
            <p className="fine">Models used: {r.plantation.models_used.join(', ') || 'none'}.{r.plantation.models_missing?.length ? ` Not available for this run: ${r.plantation.models_missing.join(', ')}.` : ''} Thresholds: palm, rubber and cocoa probability ≥ 0.6; natural forest ≥ 0.52. The type maps date from 2019–2023, so recent planting or clearing may not be reflected.</p>
          </>
        ) : <p>Vegetation type detection was not part of this run.</p>}
        <H2 n="3.4">Land tenure and legal status</H2>
        <p>{land.certificate
          ? `The project proponent recorded a ${land.certType || 'land title'} numbered ${land.certificate}${land.owner ? `, held by ${land.owner}` : ''}. The document itself was not inspected in this remote verification, so a clarification request is raised (Appendix 1).`
          : 'No land title, concession or permit was recorded for the project, so a clarification request is raised (Appendix 1).'}</p>
        <p>The project proponent remains responsible for demonstrating the right to use the land and to claim its carbon, and for compliance with national rules on carbon trading, including registration in Indonesia's national registry where required.</p>
      </Page>

      {/* ================= 4 quantification */}
      <Page>
        <H1 n="4">Quantification of carbon stock</H1>
        <p>Above-ground live biomass is estimated per land-cover class from GEDI L4A lidar footprints and converted to carbon dioxide equivalent:</p>
        <div className="eq">
          <div><var>AGB</var><sub>c</sub> = <var>AGBD</var><sub>c</sub> × <var>A</var><sub>c</sub></div>
          <div><var>C</var><sub>c</sub> = <var>AGB</var><sub>c</sub> × <var>CF</var>,&nbsp;&nbsp; <var>CO₂e</var><sub>c</sub> = <var>C</var><sub>c</sub> × 44/12,&nbsp;&nbsp; <var>CO₂e</var> = Σ<sub>c ∈ green</sub> <var>CO₂e</var><sub>c</sub></div>
          <div><var>SE</var><sub>c</sub> = √[(<var>s</var><sub>c</sub>² + <span className="ov">σ²</span><sub>c</sub>) / <var>n</var><sub>eff</sub>],&nbsp; <var>n</var><sub>eff</sub> = <var>n</var> / <var>DE</var></div>
          <div><var>CI</var><sub>90</sub> = <var>z</var> × √Σ(<var>SE</var><sub>c</sub> × <var>A</var><sub>c</sub> × <var>CF</var> × 44/12)²</div>
        </div>
        <p className="fine"><var>AGBD</var><sub>c</sub> is the mean footprint biomass density of class <i>c</i>, <var>A</var><sub>c</sub> its mapped area, <var>s</var><sub>c</sub> the spread between footprints, <span className="ov">σ²</span><sub>c</sub> the mean per-footprint model variance reported by GEDI, and <var>DE</var> a design effect for footprints that are correlated along a track.</p>
        <H2 n="4.1">Data and parameters</H2>
        <p>The carbon stock was quantified in accordance with the method above. The data and parameters used, and the steps the assessment team took to check each, are as follows.</p>
        <Param id="A" unit="ha" desc="Project area inside the recorded boundary" source="Project boundary on the NusaCarbon platform"
          method="Geodesic area of the boundary polygon, computed in Google Earth Engine" value={`${ha(r.area_ha)} ha`} equip="Earth Engine geometry engine"
          qaqc="Boundary checked for a closed ring, no self-intersection and the platform size limit" purpose="Defines the project boundary for all other parameters"
          steps={`Area computed independently; ${land.area_ha != null ? `compared with the title area of ${ha(land.area_ha)} ha` : 'no title area was available for comparison'}.`} />
        <Param id="Ac" unit="ha" desc="Area of each land-cover class inside the boundary" source="Dynamic World V1; ESA WorldCover 2021 v200 (mangrove)"
          method={`Most frequent Dynamic World class per pixel over ${lc.n_dynamic_world ?? '—'} cloud-masked scenes, at ${prov.analysis_scale_m ?? '—'} m`}
          value={<table className="rv-sub"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">Share</th></tr></thead><tbody>
            {lc.classes.filter((x) => x.area_ha > 0).map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{x.pct}%</td></tr>)}
            <tr className="tot"><td>Total</td><td className="r">{ha(lc.total_ha)}</td><td className="r">100%</td></tr></tbody></table>}
          equip="Sentinel-2 MSI (10 m) through Dynamic World" qaqc={`Mean top-1 class probability ${pct(lc.model?.top1)}; mangrove confirmed with ESA WorldCover`}
          purpose="Stratification of the project area; eligible area" steps="Class areas summed against the total area; eligible classes checked against the exclusion rule (built-up, bare, water)." />
        <Param id="AGBDc" unit="Mg/ha (dry matter)" desc="Mean above-ground biomass density of each green class" source="GEDI L4A v2.1 footprints (25 m), quality flag 1, not degraded"
          method="Mean of all good-quality footprints whose centre falls in the class inside the area; below the minimum count, the 5 km neighbourhood or the GEDI L4B 1 km grid is used"
          value={<table className="rv-sub"><thead><tr><th>Class</th><th className="r">AGBD ± 90%</th><th className="r">SD</th><th>Basis</th></tr></thead><tbody>
            {greenRows.map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{x.agbd_mean != null ? `${x.agbd_mean} ± ${x.agbd_ci90}` : '—'}</td><td className="r">{x.agbd_sd ?? '—'}</td><td className="fine">{x.method}</td></tr>)}</tbody></table>}
          equip="GEDI full-waveform lidar on the International Space Station" qaqc="l4_quality_flag = 1 and degrade_flag = 0; per-footprint model variance carried into the uncertainty"
          purpose="Calculation of the carbon stock" steps="Footprint means and spreads recomputed per class; classes that rely on data outside the area are raised as a clarification request." />
        <Param id="nc" unit="Number of footprints" desc="GEDI footprints used for each green class, and the effective number after the design effect"
          source="GEDI L4A v2.1" method="Count of quality-filtered footprints per class; n_eff = n / DE"
          value={<table className="rv-sub"><thead><tr><th>Class</th><th className="r">n</th><th className="r">n_eff</th></tr></thead><tbody>
            {greenRows.map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{num(x.n)}</td><td className="r">{x.n_eff ?? '—'}</td></tr>)}
            <tr className="tot"><td>Inside the area</td><td className="r">{num(c.footprints_inside)}</td><td /></tr></tbody></table>}
          equip="GEDI lidar" qaqc={`At least ${k.min_footprints ?? 10} footprints per class before the fallback is used`} purpose="Precision of the class means"
          calc="Count" steps="Counts checked against the area of each class." />
        <Param id="CF" unit="t C / t dry matter" desc="Carbon fraction of dry biomass" source="IPCC 2006 Guidelines, Vol. 4, Ch. 4 (tropical and subtropical forest)"
          method="Default value" freq="Fixed for the crediting period" value={k.carbon_fraction ?? CF} equip="Not applicable" qaqc="Default value; no local measurement"
          purpose="Conversion of biomass to carbon" calc="Default" steps="Value confirmed against the IPCC default for the ecosystem." />
        <Param id="44/12" unit="t CO₂ / t C" desc="Ratio of the molecular weights of CO₂ and carbon" source="Stoichiometry" method="Constant" freq="Fixed"
          value="3.667" equip="Not applicable" qaqc="Not applicable" purpose="Conversion of carbon to CO₂ equivalent" calc="Constant" steps="Confirmed." />
        <Param id="DE" unit="Dimensionless" desc="Design effect for spatially correlated footprints along a GEDI track" source="NusaCarbon method"
          method="Conservative allowance that divides the footprint count before the standard error is computed" freq="Fixed" value={k.design_effect ?? 4}
          equip="Not applicable" qaqc="Chosen conservatively; a larger value widens the interval" purpose="Avoids understating the uncertainty" calc="Default" steps="Effect on the confidence interval reviewed in Section 4.5." />
        <Param id="z" unit="Dimensionless" desc="Standard normal quantile for a two-sided 90% interval" source="Statistics" method="Constant" freq="Fixed"
          value={k.z90 ?? 1.645} equip="Not applicable" qaqc="Not applicable" purpose="Width of the 90% confidence interval" calc="Constant" steps="Confirmed." />
        <Param id="CS+" unit="Score 0–1" desc="Cloud Score+ threshold below which an optical pixel is treated as cloud, haze or shadow" source="Google Cloud Score+ for Sentinel-2"
          method="Per-pixel mask applied to every Sentinel-2 scene" freq="Each scene" value="0.6" equip="Sentinel-2 MSI" qaqc="Months with too few clear pixels are left blank, not filled"
          purpose="Cloud-free optical composites" calc="Threshold" steps="Share of clear months reviewed in Section 4.5." />
        <Param id="Grid" unit="m" desc="Resolution of the analysis grid" source="NusaCarbon method" method="Chosen by project size; GEDI sampled at its native 25 m"
          value={`${prov.analysis_scale_m ?? '—'} m`} equip="Earth Engine" qaqc="Same grid for all layers of a run" purpose="Pixel size of land cover and units" calc="Rule by area" steps="Confirmed in the run record (Appendix 3)." />
        <Param id="Umin" unit="ha" desc="Minimum size of an outlined green unit" source="NusaCarbon method" method="Connected green pixels; smaller fragments are counted in area but not outlined"
          value="0.05 ha" equip="Earth Engine" qaqc="All units listed in Appendix 2" purpose="Register of green units" calc="Threshold" steps="Unit areas summed and compared with the green area." />
        <Param id="R" unit="t root / t shoot" desc="Root-to-shoot ratio for indicative below-ground biomass" source="Huang et al. 2021, global forest mean (± 0.10); the same ratio is used throughout NusaCarbon"
          method="Default value" freq="Fixed" value={c.constants?.root_shoot ?? RS} equip="Not applicable" qaqc="Not included in the reported total" purpose="Indicative below-ground carbon (Section 4.4)" calc="Default"
          steps="Reported separately so the total stays conservative." />
        <Param id="SOC" unit="t C/ha" desc="Soil organic carbon stock, 0–30 cm" source="SoilGrids 2.0 (250 m)" method="Mean over the project area"
          value={`${r.soil?.ocs_0_30_t_ha ?? '—'} t C/ha`} equip="Global soil model" qaqc="Not included in the reported total" purpose="Indicative soil carbon (Section 4.4)" calc="Measurement (modelled)"
          steps="Reported separately; field sampling is needed before inclusion." />
      </Page>

      <Page>
        <H2 n="4.2">Carbon stock by land-cover class</H2>
        <Cap>Table 9. Above-ground carbon stock of the eligible area</Cap>
        <table className="rv-t"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">n</th><th className="r">AGBD ± 90%</th><th className="r">tCO₂e</th><th className="r">± 90%</th></tr></thead><tbody>
          {greenRows.map((x) => (
            <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{num(x.n)}</td><td className="r">{x.agbd_mean != null ? `${x.agbd_mean} ± ${x.agbd_ci90}` : '—'}</td><td className="r"><b>{num(x.co2e_t)}</b></td><td className="r">{num(x.co2e_ci90_t)}</td></tr>
          ))}
          <tr className="tot"><td>Total, eligible land</td><td className="r">{ha(g.area_ha)}</td><td className="r">{num(c.footprints_inside)}</td><td className="r">{t1(c.agbd_mean)}</td><td className="r">{num(c.co2e_t)}</td><td className="r">{num(c.co2e_ci90_t)}</td></tr>
        </tbody></table>
        <table className="rv-t rv-kv" style={{ marginTop: 10 }}><tbody>
          <tr><td>Above-ground biomass</td><td>{num(agbT)} t dry matter</td><td>Carbon</td><td>{num(c.carbon_t)} t C</td></tr>
          <tr><td>CO₂e stock</td><td><b>{num(c.co2e_t)} tCO₂e</b></td><td>Per eligible hectare</td><td>{t1(c.co2e_per_ha)} tCO₂e/ha</td></tr>
          <tr><td>90% confidence interval</td><td>{num(c.co2e_t - c.co2e_ci90_t)} – {num(c.co2e_t + c.co2e_ci90_t)}</td><td>Relative</td><td>±{c.rel_ci90_pct ?? '—'}%</td></tr>
        </tbody></table>
        {c.notes?.length > 0 && <p className="fine">Processing notes: {c.notes.join(' · ')}</p>}
        <H2 n="4.3">Distribution of biomass measurements</H2>
        <p>Figure 1 shows the biomass density of the GEDI footprints inside the area. A wide or two-peaked distribution indicates mixed forest condition and supports stratification by class.</p>
        {c.histogram?.some((b) => b.count) ? <Histogram bins={c.histogram} /> : <p className="fine">No L4A footprints fell inside the area.</p>}
        <Cap>Figure 1. GEDI footprint biomass inside the project area</Cap>
        <H2 n="4.4">Carbon pools</H2>
        <p>Only above-ground live biomass is included in the reported total. Other pools are given for information and are excluded, which keeps the total conservative.</p>
        <Cap>Table 10. Carbon pools</Cap>
        <table className="rv-t"><thead><tr><th>Pool</th><th>Included</th><th className="r">Estimate</th><th>Basis</th></tr></thead><tbody>
          <tr><td>Above-ground live biomass</td><td><span className="tg in">Yes</span></td><td className="r">{num(c.co2e_t)} tCO₂e</td><td className="fine">GEDI L4A, Section 4.1</td></tr>
          <tr><td>Below-ground biomass</td><td><span className="tg out">No</span></td><td className="r">{num(c.co2e_t * RS)} tCO₂e</td><td className="fine">Root-to-shoot ratio {RS}</td></tr>
          <tr><td>Soil organic carbon, 0–30 cm</td><td><span className="tg out">No</span></td><td className="r">{r.soil_co2e_0_30_t ? `${num(r.soil_co2e_0_30_t)} tCO₂e` : '—'}</td><td className="fine">SoilGrids 2.0, {r.soil?.ocs_0_30_t_ha ?? '—'} t C/ha</td></tr>
          <tr><td>Dead wood and litter</td><td><span className="tg out">No</span></td><td className="r">Not estimated</td><td className="fine">Requires field measurement</td></tr>
        </tbody></table>
      </Page>

      <Page>
        <H2 n="4.5">Uncertainty and confidence</H2>
        <p>The 90% confidence interval of ±{c.rel_ci90_pct ?? '—'}% combines the spread of footprint biomass within each class with GEDI's own per-footprint model error, after the design effect. The overall confidence score weighs three components (Table 11).</p>
        <Cap>Table 11. Confidence score</Cap>
        <table className="rv-t"><thead><tr><th>Component</th><th className="r">Weight</th><th>Evidence</th><th className="r">Score</th><th style={{ width: 110 }} /></tr></thead><tbody>
          {conf.parts.map((x) => <tr key={x.label}><td>{x.label}</td><td className="r">{x.weight}%</td><td className="fine">{x.detail}</td><td className="r"><b>{x.value}</b></td><td><span className="mbar"><i style={{ width: x.value + '%' }} /></span></td></tr>)}
          <tr className="tot"><td>Overall</td><td className="r">100%</td><td>{conf.tier}</td><td className="r">{conf.score}</td><td><span className="mbar"><i style={{ width: conf.score + '%' }} /></span></td></tr>
        </tbody></table>
        <H2 n="4.6">Conservative estimate</H2>
        <p>Carbon standards discount estimates for uncertainty. As a conservative figure, this report uses the lower bound of the 90% confidence interval of each class, summed over the classes.</p>
        <Cap>Table 12. Estimate and conservative estimate by class</Cap>
        <table className="rv-t"><thead><tr><th>Class</th><th className="r">Estimate (tCO₂e)</th><th className="r">± 90%</th><th className="r">Conservative (tCO₂e)</th><th className="r">Discount</th></tr></thead><tbody>
          {greenRows.map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{num(x.co2e_t)}</td><td className="r">{num(x.co2e_ci90_t)}</td><td className="r">{num(Math.max(0, x.co2e_t - x.co2e_ci90_t))}</td><td className="r">{x.co2e_t ? `${Math.round((100 * Math.min(x.co2e_ci90_t, x.co2e_t)) / x.co2e_t)}%` : '—'}</td></tr>)}
          <tr className="tot"><td>Total</td><td className="r">{num(c.co2e_t)}</td><td className="r">{num(c.co2e_ci90_t)}</td><td className="r">{num(cons)}</td><td className="r">{c.co2e_t ? `${Math.round((100 * (c.co2e_t - cons)) / c.co2e_t)}%` : '—'}</td></tr>
        </tbody></table>
        <p className="fine">Summing the class lower bounds gives a larger discount than the combined interval in Table 9. This is deliberate, so that the figure stays conservative.</p>
        <H2 n="4.7">Independent cross-checks</H2>
        <p>The reported stock rests on GEDI footprints. Independent methods were run on the same area to test it; they are not part of the reported total.</p>
        {r.ml?.ok ? (
          <>
            <H3 n="4.7.1">Random Forest wall-to-wall model</H3>
            <p>A Random Forest regression ({r.ml.hyper.trees} trees, minimum leaf {r.ml.hyper.min_leaf}) was trained on {num(r.ml.n_train)} GEDI footprints in the {r.ml.training_region} using {r.ml.features.length} features per pixel, tested on {num(r.ml.n_test)} withheld footprints, and applied to every green pixel.</p>
            <div className="rv-two">
              <table className="rv-t rv-kv"><tbody>
                <tr><td>R² (held-out)</td><td><b>{r.ml.metrics.r2}</b></td></tr>
                <tr><td>RMSE</td><td>{r.ml.metrics.rmse} Mg/ha ({r.ml.metrics.rel_rmse_pct}%)</td></tr>
                <tr><td>Bias</td><td>{r.ml.metrics.bias} Mg/ha</td></tr>
                <tr><td>Model CO₂e</td><td>{num(r.ml.co2e_t)} tCO₂e</td></tr>
                <tr><td>Difference</td><td>{sign(dpct(r.ml.co2e_t, c.co2e_t))}%</td></tr>
              </tbody></table>
              <figure className="rc-fig"><Scatter pts={r.ml.scatter} /><figcaption>Predicted vs measured biomass, held-out footprints <span>(1:1 dashed)</span></figcaption></figure>
            </div>
          </>
        ) : <p className="fine">{r.ml?.reason || 'The Random Forest cross-check was not part of this run.'}</p>}
      </Page>

      {(r.cnn?.ok || r.trees?.ok || r.ml?.ok) && (
        <Page>
          {r.ml?.ok && (
            <>
              <H3 n="4.7.2">Features driving the model</H3>
              {r.ml.importance.slice(0, 10).map((f) => <div key={f.key} className="fi"><span>{f.label}</span><i><b style={{ width: `${(100 * f.value) / r.ml.importance[0].value}%` }} /></i><em>{f.value}%</em></div>)}
            </>
          )}
          {r.cnn?.ok && (
            <>
              <H3 n="4.7.3">Convolutional network (U-Net)</H3>
              <p>A multi-task U-Net trained on Sentinel-2 and Sentinel-1 patches, with Dynamic World labels and GEDI L4A biomass as targets, was run on the area at {(r.cnn.variant || '').replace('_', ' ').toUpperCase()} precision.</p>
              <table className="rv-t rv-kv"><tbody>
                <tr><td>Agreement with Dynamic World</td><td><b>{r.cnn.agreement_dw_pct}%</b> of pixels · mean confidence {r.cnn.mean_confidence != null ? Math.round(r.cnn.mean_confidence * 100) + '%' : '—'}</td></tr>
                <tr><td>Biomass on green land</td><td>{r.cnn.agbd_mean} Mg/ha → {num(r.cnn.co2e_t)} tCO₂e ({sign(dpct(r.cnn.co2e_t, c.co2e_t))}%)</td></tr>
                {r.cnn.gedi_check && <tr><td>Against GEDI footprints</td><td>RMSE {r.cnn.gedi_check.rmse} Mg/ha · bias {r.cnn.gedi_check.bias} · n = {r.cnn.gedi_check.n}</td></tr>}
                {r.cnn.test_metrics && <tr><td>Held-out region test</td><td>OA {Math.round((r.cnn.test_metrics.overall_accuracy || 0) * 1000) / 10}% · mIoU {r.cnn.test_metrics.miou} · biomass RMSE {r.cnn.test_metrics.agbd_rmse} Mg/ha</td></tr>}
              </tbody></table>
            </>
          )}
          {r.trees?.ok && (
            <>
              <H3 n="4.7.4">Individual trees from 1 m canopy height</H3>
              <p>{r.trees.method}. {r.trees.caveat}</p>
              <table className="rv-t rv-kv"><tbody>
                <tr><td>Canopy-dominant trees per ha</td><td><b>{r.trees.trees_per_ha}</b> ± {r.trees.trees_per_ha_ci90} ({r.trees.plots} plots of 1 ha)</td></tr>
                <tr><td>Trees on tree cover</td><td>{num(r.trees.trees_total)} ± {num(r.trees.trees_total_ci90)} on {ha(r.trees.tree_cover_ha)} ha</td></tr>
                <tr><td>Mean tree-top height</td><td>{r.trees.mean_top_height_m} m</td></tr>
                {r.trees.mean_crown_diameter_m != null && <tr><td>Mean crown / stem diameter</td><td>{r.trees.mean_crown_diameter_m} m / {r.trees.mean_stem_diameter_cm} cm</td></tr>}
                <tr><td>Bottom-up AGB (Chave 2014, ρ = {r.trees.allometry.rho})</td><td><b>{r.trees.agb_chave_mg_ha}</b> ± {r.trees.agb_chave_ci90} Mg/ha</td></tr>
                {r.trees.carbon_mg_ha != null && <tr><td>Carbon, above + below ground</td><td>{r.trees.carbon_mg_ha} ± {r.trees.carbon_ci90} Mg C/ha · {r.trees.co2e_t_ha} tCO₂e/ha</td></tr>}
                <tr><td>Compared with GEDI</td><td>{c.agbd_mean} Mg/ha · difference {sign(dpct(r.trees.agb_chave_mg_ha, c.agbd_mean))}%</td></tr>
              </tbody></table>
              <p className="fine">Stem: {r.trees.allometry.h_to_d}. Biomass: {r.trees.allometry.equation}. {r.trees.allometry.roots || ''}</p>
            </>
          )}
          <Cap>Table 13. Cross-checks against the reported estimate</Cap>
          <table className="rv-t"><thead><tr><th>Method</th><th className="r">Result</th><th className="r">Difference</th><th>Use</th></tr></thead><tbody>
            <tr><td>GEDI footprints (reported)</td><td className="r">{num(c.co2e_t)} tCO₂e</td><td className="r">—</td><td className="fine">Reported estimate</td></tr>
            {r.ml?.ok && <tr><td>Random Forest</td><td className="r">{num(r.ml.co2e_t)} tCO₂e</td><td className="r">{sign(dpct(r.ml.co2e_t, c.co2e_t))}%</td><td className="fine">Wall-to-wall check</td></tr>}
            {r.cnn?.ok && <tr><td>U-Net</td><td className="r">{num(r.cnn.co2e_t)} tCO₂e</td><td className="r">{sign(dpct(r.cnn.co2e_t, c.co2e_t))}%</td><td className="fine">Pixel-level check</td></tr>}
            {r.trees?.ok && <tr><td>Tree crowns (biomass density)</td><td className="r">{r.trees.agb_chave_mg_ha} Mg/ha</td><td className="r">{sign(dpct(r.trees.agb_chave_mg_ha, c.agbd_mean))}%</td><td className="fine">Bottom-up check</td></tr>}
          </tbody></table>
        </Page>
      )}

      {/* ================= 5 disturbance */}
      <Page>
        <H1 n="5">Disturbance and permanence</H1>
        <H2 n="5.1">Disturbance screening</H2>
        <div className={'verdict-box ' + (d.verdict || '')}><b>{d.title || 'Not assessed'}</b><p>{d.message}</p></div>
        <Cap>Table 14. Disturbance indicators</Cap>
        <table className="rv-t"><thead><tr><th>Indicator</th><th className="r">{d.baseline?.label || 'Baseline'}</th><th className="r">{d.recent?.label || 'Recent'}</th><th className="r">Change</th></tr></thead><tbody>
          <tr><td>NDVI, all pixels</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent_raw?.toFixed(3) ?? '—'}</td><td className="r">{d.delta_ndvi_raw ?? '—'}</td></tr>
          <tr><td>NDVI, cloud-masked</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent?.toFixed(3) ?? '—'}</td><td className="r">{d.delta_ndvi ?? '—'}</td></tr>
          <tr><td>Radar VH backscatter (dB)</td><td className="r">{d.vh_base?.toFixed(2) ?? '—'}</td><td className="r">{d.vh_recent?.toFixed(2) ?? '—'}</td><td className="r">{d.delta_vh_db ?? '—'}</td></tr>
          <tr><td>Scenes (S2 / S1)</td><td className="r">{d.scenes ? `${d.scenes.s2_base} / ${d.scenes.s1_base}` : '—'}</td><td className="r">{d.scenes ? `${d.scenes.s2_recent} / ${d.scenes.s1_recent}` : '—'}</td><td /></tr>
        </tbody></table>
        <p className="fine">{d.rule}. Windows: {d.baseline?.start} → {d.baseline?.end} and {d.recent?.start} → {d.recent?.end}.</p>
        <H2 n="5.2">Before / after comparison</H2>
        {r.change ? (
          <>
            <p>{r.change.windows.basis === 'event' ? `Around ${r.change.windows.event?.title || 'the event'}. ` : 'Same season, previous year against now. '}Before {r.change.windows.before.start} → {r.change.windows.before.end}; after {r.change.windows.after.start} → {r.change.windows.after.end}. {r.change.headline}.</p>
            <Cap>Table 15. Change classes</Cap>
            <table className="rv-t"><thead><tr><th>Change class</th><th className="r">Area (ha)</th><th className="r">Share</th><th className="r">Stock in it (tCO₂e)</th><th className="r">± 90%</th></tr></thead><tbody>
              {r.change.classes.map((x) => (
                <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}{x.affected ? '' : ' (not affected)'}</td>
                  <td className="r">{ha(x.area_ha)}</td><td className="r">{x.pct}%</td><td className="r">{x.affected ? num(x.co2e_t) : '—'}</td><td className="r">{x.affected ? num(x.co2e_ci90_t) : '—'}</td></tr>
              ))}
              <tr className="tot"><td>Affected in total</td><td className="r">{ha(r.change.affected.area_ha)}</td><td className="r">{r.change.affected.pct_of_area}%</td><td className="r">{num(r.change.affected.co2e_t)}</td><td className="r">{num(r.change.affected.co2e_ci90_t)}</td></tr>
            </tbody></table>
            <p className="fine">{r.change.method} Thresholds: dNBR &gt; {r.change.thresholds.dnbr}, MNDWI &gt; {r.change.thresholds.mndwi}, VV &lt; {r.change.thresholds.vv_after} dB, dNDVI &lt; {r.change.thresholds.ndvi_stress} (stress) / &lt; {r.change.thresholds.ndvi_loss} (canopy loss).</p>
          </>
        ) : <p>The before / after comparison was not part of this run.</p>}
      </Page>

      <Page>
        <H2 n="5.3">Time series</H2>
        <p>Monthly vegetation, radar and weather series over the monitoring window show whether the forest condition is stable. A sustained fall in NDVI together with a change in radar backscatter would indicate real loss of canopy.</p>
        {rows.length > 1 ? (
          <div className="chart-grid">
            <Line rows={rows} k="ndvi" label="NDVI, cloud-masked" unit="index" fmt={(v) => v.toFixed(2)} />
            <Line rows={rows} k="vh_db" label="Radar VH backscatter" unit="dB" color="#5b4bb7" fmt={(v) => v.toFixed(1)} />
            <Bars rows={rows} k="rain_mm" label="Monthly rainfall, CHIRPS" unit="mm" />
            <Line rows={rows} k="temp_c" label="Air temperature, ERA5-Land" unit="°C" color="#b7791f" fmt={(v) => v.toFixed(1)} />
          </div>
        ) : <p className="fine">Not enough months for a time series.</p>}
        <Cap>Figure 2. Monthly series, {rows[0]?.month || '—'} to {rows[rows.length - 1]?.month || '—'}</Cap>
        <H2 n="5.4">Natural risk indicators</H2>
        <p>The indicators below inform the natural-risk part of a non-permanence risk assessment. They are observations, not a risk score.</p>
        <Cap>Table 16. Natural risk indicators</Cap>
        <table className="rv-t"><thead><tr><th>Indicator</th><th className="r">Value</th><th>Source</th></tr></thead><tbody>
          <tr><td>Recorded tree-cover loss, last 3 years</td><td className="r">{ha(d.forest_loss_recent_ha)} ha ({d.forest_loss_recent_pct ?? '—'}%)</td><td className="fine">{d.forest_loss_source || 'Hansen Global Forest Change'}</td></tr>
          <tr><td>Active-fire detections, last 12 months</td><td className="r">{d.fire_pixel_days_12m ?? '—'} pixel-days</td><td className="fine">VIIRS / MODIS active fire</td></tr>
          <tr><td>Disturbance screening</td><td className="r">{d.title || '—'}</td><td className="fine">Section 5.1</td></tr>
          <tr><td>Affected land between windows</td><td className="r">{r.change ? `${ha(r.change.affected.area_ha)} ha` : '—'}</td><td className="fine">Section 5.2</td></tr>
          <tr><td>Mean / maximum slope</td><td className="r">{r.terrain?.slope_mean != null ? `${r.terrain.slope_mean}° / ${r.terrain.slope_max}°` : '—'}</td><td className="fine">Landslide exposure, Copernicus DEM</td></tr>
        </tbody></table>
        {loss.length > 0 && (
          <>
            <Cap>Table 17. Recorded tree-cover loss by year</Cap>
            <div className="rv-two">
              <table className="rv-t"><thead><tr><th>Year</th><th className="r">Loss (ha)</th></tr></thead><tbody>
                {loss.slice(-10).map((x) => <tr key={x.year}><td>{x.year}</td><td className="r">{ha(x.ha)}</td></tr>)}
              </tbody></table>
              <Bars rows={loss} k="ha" label="Tree-cover loss by year" unit="ha" color="#c0392b" />
            </div>
          </>
        )}
      </Page>

      {/* ================= 6 GHG disclosure */}
      <Page>
        <H1 n="6">GHG disclosure: natural-disaster emissions</H1>
        <p>ISO 14064-1:2018 calls emissions "from biogenic material caused by natural disasters (e.g. wildfire or infestation by insects)" non-anthropogenic biogenic GHG emissions (3.3.7) and requires biogenic emissions to be quantified and reported separately (Annex D). ISO 14067:2018 likewise keeps biogenic emissions apart. This section reports them on their own line, so they can go into the client's inventory or product footprint without being mixed with operational emissions.</p>
        <H2 n="6.1">Attribution</H2>
        {!r.change ? <p>No before / after comparison was part of this run, so no disturbance emissions are reported for this period.</p> : (
          <>
            <table className="rv-t rv-kv"><tbody>
              <tr><td>Comparison</td><td>Before {r.change.windows.before.start} → {r.change.windows.before.end}; after {r.change.windows.after.start} → {r.change.windows.after.end}</td></tr>
              <tr><td>Linked event</td><td>{ev ? `${ev.title || ev.type} (${ev.type}${ev.time ? ', ' + String(ev.time).slice(0, 10) : ''})` : 'None: same season, previous year against now'}</td></tr>
              <tr><td>Reported as</td><td><b>{natural ? 'Non-anthropogenic biogenic emissions (natural disaster)' : 'Unattributed biogenic emissions'}</b></td></tr>
              <tr><td>Affected land</td><td>{ha(r.change.affected.area_ha)} ha ({r.change.affected.pct_of_area}% of the area)</td></tr>
            </tbody></table>
            <p className="fine">{natural
              ? 'Losses inside the affected land are attributed to the linked natural event. Ordinary clearing in the same window is not separated pixel by pixel, so the amounts below are an upper bound until the attribution test (event footprint against the rest of the area and the pre-event trend) is run for this project.'
              : 'The change is not linked to a recorded natural disaster. It may be natural or human-caused, so it is reported separately but must not be filed as non-anthropogenic until a cause is confirmed (clarification request in Appendix 1).'}</p>
          </>
        )}
        <H2 n="6.2">Emissions by gas and period</H2>
        {flow === undefined ? <p className="fine">Calculating the carbon flow…</p> : !ghg ? <p>{r.change ? 'The carbon flow could not be calculated for this run.' : 'Nothing to report.'}</p> : (
          <>
            <Cap>Table 18. Biogenic GHG emissions from the disturbance, reported separately</Cap>
            <table className="rv-t"><thead><tr><th>Source</th><th>Gas</th><th className="r">Mass (t)</th><th className="r">GWP100</th><th className="r">tCO₂e</th><th>When</th></tr></thead><tbody>
              <tr><td>Fire: burned biomass</td><td>CO₂</td><td className="r">{num(ghg.co2Fire)}</td><td className="r">1</td><td className="r">{num(ghg.co2Fire)}</td><td>Days (year 1)</td></tr>
              <tr><td>Fire: burned biomass</td><td>CH₄</td><td className="r">{num(ghg.ch4, 1)}</td><td className="r">{GWP.ch4}</td><td className="r">{num(ghg.ch4 * GWP.ch4)}</td><td>Days (year 1)</td></tr>
              <tr><td>Fire: burned biomass</td><td>N₂O</td><td className="r">{num(ghg.n2o, 2)}</td><td className="r">{GWP.n2o}</td><td className="r">{num(ghg.n2o * GWP.n2o)}</td><td>Days (year 1)</td></tr>
              <tr><td>Dead wood decaying</td><td>CO₂</td><td className="r">{num(ghg.decay1)}</td><td className="r">1</td><td className="r">{num(ghg.decay1)}</td><td>Year 1</td></tr>
              <tr className="tot"><td colSpan={4}>In the reporting period (year 1)</td><td className="r">{num(ghg.y1)}</td><td /></tr>
              <tr><td>Dead wood decaying</td><td>CO₂</td><td className="r">{num(ghg.decayLater)}</td><td className="r">1</td><td className="r">{num(ghg.decayLater)}</td><td>Years 2–30</td></tr>
              <tr className="tot"><td colSpan={4}>Committed over 30 years</td><td className="r">{num(ghg.total)}</td><td /></tr>
            </tbody></table>
            <p className="fine">Fire: FORMIND mortality weighted by tree size, IPCC combustion factor 0.32 of the killed trees' above-ground biomass ({num(ghg.dm)} t dry matter burned). CH₄ and N₂O from IPCC 2006 emission factors for tropical forest ({EF.ch4} and {EF.n2o} g per kg); they make up {Math.round(100 * ghg.nonCo2Share)}% of the fire's CO₂e. Decay at {num(flow.decay.aet_mm)} mm AET (k = {flow.decay.k_per_year} per year), 70% to the air. No fossil emissions are included.</p>
            <Cap>Table 19. Carbon by type of disturbance (tCO₂e)</Cap>
            <table className="rv-t"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">Stock</th><th className="r">Killed</th><th className="r">Burned</th><th className="r">Air, year 1</th><th className="r">Air, 30 years</th></tr></thead><tbody>
              {flow.classes.map((x) => <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{num(x.stock_t)}</td><td className="r">{num(x.killed_t)}</td><td className="r">{num(x.burned_t)}</td><td className="r">{num(x.air_1y_t)}</td><td className="r">{num(x.air_30y_t)}</td></tr>)}
            </tbody></table>
          </>
        )}
        <H2 n="6.3">Removals and uncertainty</H2>
        <Cap>Table 20. Removals and uncertainty</Cap>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Removals (regrowth)</td><td>{recovering ? `${ha(recovering.area_ha)} ha shows recovery; removals are not yet quantified and are reported as zero` : 'Not quantified; reported as zero'}</td></tr>
          <tr><td>Stock uncertainty</td><td>±{c.rel_ci90_pct ?? '—'}% at 90% (Section 4.5), carried into every amount above</td></tr>
          <tr><td>Emission range, 10 years</td><td>{flow?.ranges?.air_10y_t ? `${num(flow.ranges.air_10y_t[0])} – ${num(flow.ranges.air_10y_t[1])} tCO₂e (combustion 0.20–0.45, AET ±20%)` : '—'}</td></tr>
          <tr><td>Emission factors</td><td>CO₂ {EF.co2} ± 90, CH₄ {EF.ch4} ± 2.0 g/kg (IPCC 2006)</td></tr>
          <tr><td>GWP basis</td><td>IPCC AR6, 100 years</td></tr>
        </tbody></table>
      </Page>

      {/* ================= 7 site, 8 conformance */}
      <Page>
        <H1 n="7">Site conditions</H1>
        <H2 n="7.1">Soil</H2>
        <div className="rv-two">
          <table className="rv-t"><thead><tr><th>Soil depth</th><th className="r">Organic carbon (g/kg)</th></tr></thead><tbody>
            {(r.soil?.soc_profile || []).map((x) => <tr key={x.depth}><td>{x.depth}</td><td className="r">{x.soc_g_kg ?? '—'}</td></tr>)}
          </tbody></table>
          <table className="rv-t rv-kv"><tbody>
            <tr><td>SOC stock 0–30 cm</td><td>{r.soil?.ocs_0_30_t_ha ?? '—'} t C/ha</td></tr>
            <tr><td>Clay / sand (0–5 cm)</td><td>{r.soil?.clay_pct ?? '—'}% / {r.soil?.sand_pct ?? '—'}%</td></tr>
            <tr><td>pH (H₂O)</td><td>{r.soil?.ph ?? '—'}</td></tr>
          </tbody></table>
        </div>
        <p className="fine">{r.soil?.source}</p>
        <H2 n="7.2">Canopy structure and terrain</H2>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Canopy height</td><td>{r.canopy ? `${r.canopy.mean_m} m mean · ${r.canopy.p90_m} m (90th percentile)` : '—'}</td></tr>
          <tr><td>Elevation</td><td>{r.terrain?.elev_min != null ? `${Math.round(r.terrain.elev_min)}–${Math.round(r.terrain.elev_max)} m (mean ${Math.round(r.terrain.elev_mean)} m)` : '—'}</td></tr>
          <tr><td>Slope</td><td>{r.terrain?.slope_mean != null ? `${r.terrain.slope_mean}° mean, ${r.terrain.slope_max}° maximum` : '—'}</td></tr>
        </tbody></table>
        <p className="fine">{r.canopy?.source || 'ETH Global Canopy Height 2020'} · {r.terrain?.source}</p>

        <H1 n="8">Conformance with the reference standard</H1>
        <H2 n="8.1">Requirements</H2>
        <p>Reference standard: <b>{std}</b>. Table 21 shows what this verification provides and what an accredited body will additionally expect before credits can be issued.</p>
        <Cap>Table 21. Conformance with the reference standard</Cap>
        <table className="rv-t"><thead><tr><th>Requirement</th><th>Evidence in this report</th><th>Status</th><th>Still needed</th></tr></thead><tbody>
          {[
            ['Project boundary', `${r.vertices}-vertex boundary, ${ha(r.area_ha)} ha (3.1)`, 'done', 'Title map for comparison'],
            ['Eligible area', `${g.units ?? '—'} green units, ${ha(g.area_ha)} ha (3.2)`, 'part', 'Ground-truthed land-eligibility evidence'],
            ['Land tenure', land.certificate ? 'Title number recorded (3.4)' : 'Not recorded (3.4)', land.certificate ? 'part' : 'gap', 'Copy of title or permit; carbon rights'],
            ['Carbon pools', 'Above-ground live biomass (4.4)', 'part', 'Below-ground, dead wood, litter, soil as required'],
            ['Field measurement', 'None; remote sensing only', 'gap', 'Permanent sample plots per stratum'],
            ['Uncertainty', `±${c.rel_ci90_pct ?? '—'}% at 90%; conservative estimate (4.5–4.6)`, 'done', 'Deduction rule of the standard'],
            ['Baseline and additionality', 'Not assessed', 'gap', 'Baseline scenario, additionality, regulatory surplus'],
            ['Leakage', 'Not assessed', 'gap', 'Activity-shifting and market leakage'],
            ['Non-permanence risk', 'Natural risk indicators (5.4)', 'part', 'Full risk assessment and buffer contribution'],
            ['Monitoring and records', `Logged run ${run.id.slice(0, 8)} (Appendix 3)`, 'done', 'Monitoring plan agreed with the proponent'],
            ['Natural-disaster emissions reported separately (ISO 14064-1 Annex D)', r.change ? 'Section 6, by gas and period' : 'No disturbance this period', r.change ? (natural ? 'done' : 'part') : 'done', natural || !r.change ? 'Attribution test for this project' : 'Confirm the cause of the change'],
          ].map(([a, b, s, e]) => <tr key={a}><td>{a}</td><td>{b}</td><td><Status s={s} /></td><td className="fine">{e}</td></tr>)}
        </tbody></table>
        <H2 n="8.2">Methodology deviations</H2>
        <p>The analysis followed the NusaCarbon method without deviation; all parameters are those in Section 4.1. Where the method differs from the reference standard (no field plots, above-ground pool only), the difference is recorded as a finding in Appendix 1 rather than as a deviation.</p>
      </Page>

      {/* ================= 9 economic assessment */}
      <EconomicSection r={r} c={c} g={g} d={d} cons={cons} ghg={ghg} flow={flow} natural={natural} ev={ev} runId={run.id} greenRows={greenRows} n="9" />

      {/* ================= 10 conclusion */}
      <Page>
        <H1 n="10">Verification conclusion</H1>
        <p>Based on the evidence reviewed, NusaCarbon concludes, at a limited level of assurance, that:</p>
        <ul className="rv-list">
          <li>The project boundary is valid and encloses {ha(r.area_ha)} ha.</li>
          <li>{ha(g.area_ha)} ha ({g.pct}%) is eligible green land in {g.units ?? '—'} units; the rest is excluded.</li>
          <li>The carbon stock was quantified with the data and parameters in Section 4.1 and can be reproduced from run {run.id}.</li>
          <li>The above-ground carbon stock is {num(c.co2e_t)} tCO₂e, ±{c.rel_ci90_pct ?? '—'}% at 90% confidence, with an overall confidence of {conf.score}% ({String(conf.tier).toLowerCase()}).</li>
          <li>Disturbance screening: {(d.title || 'not assessed').toLowerCase()}{r.change ? `; ${ha(r.change.affected.area_ha)} ha changed between the two windows` : ''}.</li>
          {ghg && <li>{natural ? 'Non-anthropogenic' : 'Unattributed'} biogenic emissions from the disturbance are reported separately (Section 6): {num(ghg.y1)} tCO₂e in the reporting period and {num(ghg.total)} tCO₂e committed over 30 years.</li>}
          <li>At the IDXCarbon price the stock is worth {rp(c.co2e_t * PRICES[1].idr)} (conservative {rp(cons * PRICES[1].idr)}); the expected annual loss is {rp(econ.eal)} and the 1-in-20-year loss {rp(econ.mc.p95)} (Section 9).</li>
          <li>{F.length} findings remain open ({nT('CAR')} CAR, {nT('CL')} CL, {nT('FAR')} FAR). The CARs must be closed before an accredited body can verify emission reductions or removals.</li>
        </ul>
        <p>The above-ground carbon stock of the eligible area at the time of monitoring is:</p>
        <Cap>Table 22. Verified above-ground carbon stock</Cap>
        <table className="rv-t rv-final"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">Carbon stock (tCO₂e)</th><th className="r">90% interval (tCO₂e)</th><th className="r">Conservative (tCO₂e)</th></tr></thead><tbody>
          {greenRows.map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{num(x.co2e_t)}</td><td className="r">{num(x.co2e_t - x.co2e_ci90_t)} – {num(x.co2e_t + x.co2e_ci90_t)}</td><td className="r">{num(Math.max(0, x.co2e_t - x.co2e_ci90_t))}</td></tr>)}
          <tr className="tot"><td>Total</td><td className="r">{ha(g.area_ha)}</td><td className="r">{num(c.co2e_t)}</td><td className="r">{num(c.co2e_t - c.co2e_ci90_t)} – {num(c.co2e_t + c.co2e_ci90_t)}</td><td className="r">{num(cons)}</td></tr>
        </tbody></table>
        <p>This is a carbon stock at one point in time. Emission reductions or removals are the change in stock against a baseline over a monitoring period, and require the baseline, leakage and permanence work listed in Appendix 1.</p>
        <div className="rv-sign">
          {[['Lead assessor', preparer], ['Technical reviewer', ''], ['Approved by', '']].map(([x, nm]) => (
            <div key={x}><span>{x}</span><b>{nm}</b><i /><small>Name · signature · date</small></div>
          ))}
        </div>
      </Page>

      {/* ================= appendix 1: findings */}
      <Page>
        <h2 className="rv-h1 app" id="a1"><span>Appendix 1</span>Findings</h2>
        <p>Corrective action requests (CAR) must be resolved before verification can conclude. Clarification requests (CL) ask for information to confirm a point. Forward action requests (FAR) apply to the next monitoring period.</p>
        {F.map((f) => <FindingBox key={f.no} f={f} date={today} />)}
      </Page>

      {/* ================= appendix 2: unit register */}
      <Page>
        <h2 className="rv-h1 app" id="a2"><span>Appendix 2</span>Register of green units</h2>
        <p>Each outlined unit of eligible green land, largest first, with its location and the carbon stock it holds. Units can be checked on the ground from their centroids.</p>
        <table className="rv-t rv-reg"><thead><tr><th>Unit</th><th>Class</th><th>Vegetation type</th><th className="r">Lat</th><th className="r">Lon</th><th className="r">Area (ha)</th><th className="r">tCO₂e</th><th className="r">± 90%</th></tr></thead><tbody>
          {units.slice(0, 250).map((u, i) => (
            <tr key={u.id}><td>U{String(i + 1).padStart(3, '0')}</td><td style={{ textTransform: 'capitalize' }}>{u.class === 'vegetated' ? 'vegetation' : u.class}</td><td>{typeOf[u.id] ? typeOf[u.id].label : '—'}</td>
              <td className="r">{u.centroid ? u.centroid[1].toFixed(4) : '—'}</td><td className="r">{u.centroid ? u.centroid[0].toFixed(4) : '—'}</td>
              <td className="r">{ha(u.area_ha)}</td><td className="r">{num(u.co2e_t)}</td><td className="r">{num(u.co2e_ci90_t)}</td></tr>
          ))}
          <tr className="tot"><td colSpan={5}>{units.length} units</td><td className="r">{ha(units.reduce((a, u) => a + (u.area_ha || 0), 0))}</td><td className="r">{num(units.reduce((a, u) => a + (u.co2e_t || 0), 0))}</td><td /></tr>
        </tbody></table>
        {units.length > 250 && <p className="fine">{units.length - 250} smaller units are listed in the CSV and GeoJSON exports.</p>}
        <p className="fine">Green land in fragments under 0.05 ha is counted in the area and carbon totals but not outlined, so the register sums to less than the eligible total.</p>
      </Page>

      {/* ================= appendix 3: processing record */}
      <Page>
        <h2 className="rv-h1 app" id="a3"><span>Appendix 3</span>Processing record</h2>
        <p>The record below allows the analysis to be repeated and audited. Every number in this report comes from this run.</p>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Run ID</td><td className="mono">{run.id}</td><td>Computed</td><td>{dateLong(run.created_at)} · {prov.seconds}s</td></tr>
          <tr><td>Compute</td><td>{prov.engine || 'Google Earth Engine'}</td><td>Cloud project</td><td className="mono">{prov.ee_project || '—'}</td></tr>
          <tr><td>Software</td><td>{prov.code_version || '—'}</td><td>Earth Engine API</td><td>{prov.earthengine_api || '—'}</td></tr>
          <tr><td>Analysis grid</td><td>{prov.analysis_scale_m ?? '—'} m</td><td>Data mode</td><td>{r.simulated ? 'Simulated (development)' : 'Live Earth Engine data'}</td></tr>
          {seal && <tr><td>Digital seal (SHA-256)</td><td colSpan={3} className="mono">{seal.hash}</td></tr>}
          {seal && <tr><td>Verify at</td><td colSpan={3} className="mono">{seal.url}</td></tr>}
        </tbody></table>
        <Cap>Table 23. Processing log</Cap>
        <table className="rv-t rv-long"><thead><tr><th>#</th><th>Step</th><th className="r">Start (s)</th><th className="r">Duration (s)</th><th>Result</th></tr></thead><tbody>
          {steps.map((s, i) => <tr key={i}><td>{i + 1}</td><td>{s.label}</td><td className="r">{s.start_s ?? '—'}</td><td className="r">{s.seconds ?? '—'}</td><td className="fine">{s.detail || '—'}</td></tr>)}
        </tbody></table>
        <Cap>Table 24. Thresholds</Cap>
        <table className="rv-t"><thead><tr><th>Threshold</th><th className="r">Value</th></tr></thead><tbody>
          <tr><td>Cloud Score+ clear pixel</td><td className="r">≥ 0.6</td></tr>
          <tr><td>Natural forest probability</td><td className="r">≥ {prov.thresholds?.natural_forest_probability ?? 0.52}</td></tr>
          <tr><td>Commodity crop probability</td><td className="r">≥ {prov.thresholds?.commodity_probability ?? 0.6}</td></tr>
          <tr><td>Minimum footprints per class</td><td className="r">{k.min_footprints ?? 10}</td></tr>
          <tr><td>Minimum green unit</td><td className="r">0.05 ha</td></tr>
          {r.change && <>
            <tr><td>Burn (dNBR)</td><td className="r">&gt; {r.change.thresholds.dnbr}</td></tr>
            <tr><td>Flooding (MNDWI)</td><td className="r">&gt; {r.change.thresholds.mndwi}</td></tr>
            <tr><td>Canopy loss (dNDVI)</td><td className="r">&lt; {r.change.thresholds.ndvi_loss}</td></tr>
          </>}
        </tbody></table>
        {prov.thresholds?.note && <p className="fine">{prov.thresholds.note}</p>}
      </Page>

      {/* ================= appendix 4: monitoring plan and sign-off */}
      <Page>
        <h2 className="rv-h1 app" id="a4"><span>Appendix 4</span>Monitoring plan and sign-off</h2>
        <p>The parameters below should be monitored in each period so that successive verifications are comparable.</p>
        <Cap>Table 25. Monitoring plan</Cap>
        <table className="rv-t"><thead><tr><th>Parameter</th><th>Method</th><th>Frequency</th><th>Responsible</th></tr></thead><tbody>
          {[
            ['Project boundary (A)', 'Boundary file on the platform; title map', 'Each verification', 'Project proponent'],
            ['Land cover and eligible area (Ac)', 'Dynamic World, Section 3.2', 'Yearly', 'NusaCarbon'],
            ['Above-ground biomass (AGBDc)', 'GEDI footprints and field plots', 'Yearly; plots every 5 years', 'NusaCarbon and proponent'],
            ['Field inventory plots', 'Stem diameter, height, species', 'Every 5 years', 'Project proponent'],
            ['Disturbance', 'Optical and radar screening, Section 5', 'Quarterly and after any disaster', 'NusaCarbon'],
            ['Fire', 'Active-fire detections, burn severity', 'Continuous', 'NusaCarbon'],
            ['Tree-cover loss', 'Hansen loss and before / after comparison', 'Yearly', 'NusaCarbon'],
            ['Economic risk position', 'Valuation, value at risk and risk register, Section 9', 'Each verification; prices monthly', 'NusaCarbon and proponent'],
          ].map(([a, b, fq, e]) => <tr key={a}><td>{a}</td><td className="fine">{b}</td><td>{fq}</td><td>{e}</td></tr>)}
        </tbody></table>
        <h3 className="rv-h2">Document history</h3>
        <table className="rv-t"><thead><tr><th>Version</th><th>Date</th><th>Description</th><th>Author</th></tr></thead><tbody>
          <tr><td>1.0</td><td>{today}</td><td>First issue</td><td>{preparer}</td></tr>
          <tr><td><span className="rv-fill" /></td><td><span className="rv-fill" /></td><td><span className="rv-fill" /></td><td><span className="rv-fill" /></td></tr>
        </tbody></table>
        <h3 className="rv-h2">Sign-off</h3>
        <p>This report was prepared by NusaCarbon Private Technologies for {owner}. It is confidential to the named client and may not be distributed without permission.</p>
        <div className="rv-sign">
          {[['Prepared by', preparer], ['Reviewed by', ''], ['Approved by', '']].map(([x, nm]) => (
            <div key={x}><span>{x}</span><b>{nm}</b><i /><small>Name · signature · date</small></div>
          ))}
        </div>
        <p className="fine" style={{ marginTop: 22 }}>© {new Date().getFullYear()} NusaCarbon Private Technologies.</p>
      </Page>
    </div>
  )
}
