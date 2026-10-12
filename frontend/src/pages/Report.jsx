import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Printer, ArrowLeft, Download } from 'lucide-react'
import { get } from '../api'
import { useAuth } from '../auth'
import { coord, dateLong, ha, num, tonnes } from '../format'
import { Brand, PolygonThumb } from '../components/ui'

const GREEN = new Set(['forest', 'mangrove', 'vegetated'])
const CF = 0.47, C2 = 44 / 12, RS = 0.37
const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)
const t1 = (v) => (v == null ? '—' : num(v, 1))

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

const Sec = ({ n, title, children, brk }) => (
  <section className={'rpt-sec' + (brk ? ' brk' : '')} id={`s${n}`}>
    <h2><span>{n}</span>{title}</h2>
    {children}
  </section>
)

/* ---------------------------------------------------------------- narrative */
function findings(p, r) {
  const c = r.carbon, g = r.landcover.green || {}, d = r.disturbance || {}, conf = r.confidence, typ = r.plantation?.dominant
  const out = []
  out.push(`Above-ground live biomass on the ${ha(g.area_ha)} ha of green land holds an estimated ${num(c.co2e_t)} tCO₂e (90% CI ± ${num(c.co2e_ci90_t)}, ±${c.rel_ci90_pct ?? '—'}%), or ${t1(c.co2e_per_ha)} tCO₂e per green hectare.`)
  if (typ) out.push(`The dominant vegetation type detected is ${typ.label.toLowerCase()} (${typ.pct}% of green land${typ.confidence != null ? `, model confidence ${pct(typ.confidence)}` : ''}).`)
  if (d.title) out.push(`Disturbance screening: ${d.title.toLowerCase()}. ${d.message || ''}`)
  const nIn = c.footprints_inside ?? 0
  out.push(nIn >= 50 ? `The estimate rests on ${num(nIn)} GEDI lidar footprints inside the area.` : `Only ${num(nIn)} GEDI footprints fall inside the area, so some classes draw on neighbouring footprints or the GEDI L4B 1 km grid (see Section 5).`)
  if (r.ml?.ok) {
    const dlt = c.co2e_t ? Math.round((100 * (r.ml.co2e_t - c.co2e_t)) / c.co2e_t) : null
    out.push(`An independent Random Forest trained on GEDI footprints (held-out R² ${r.ml.metrics.r2}, RMSE ${r.ml.metrics.rmse} Mg/ha) predicts ${num(r.ml.co2e_t)} tCO₂e${dlt != null ? ` (${dlt >= 0 ? '+' : ''}${dlt}% versus the reported figure)` : ''}.`)
  }
  if (r.change) out.push(r.change.affected.area_ha > 0
    ? `Before/after comparison: ${r.change.headline.charAt(0).toLowerCase() + r.change.headline.slice(1)}; those parts hold ${num(r.change.affected.co2e_t)} tCO₂e of exposed stock.`
    : 'Before/after comparison: no affected land above the change thresholds.')
  out.push(`Overall confidence is ${conf.score}% (${conf.tier}).`)
  return out
}

function recommendations(r) {
  const c = r.carbon, conf = r.confidence, d = r.disturbance || {}
  const out = []
  if ((c.footprints_inside ?? 0) < 100 || conf.tier !== 'High') out.push('Establish field inventory plots in each green stratum to calibrate biomass and narrow the confidence interval.')
  if (c.classes.some((x) => x.method?.includes('L4B') || x.method?.includes('within'))) out.push('Classes estimated from neighbouring footprints or the 1 km L4B grid should be prioritised for ground measurement.')
  if (d.verdict === 'possible_loss') out.push('Investigate the flagged loss on the ground or with very-high-resolution imagery before any crediting.')
  if (r.plantation?.types?.some((t) => t.key.startsWith('palm') || t.key === 'rubber')) out.push('Commodity plantations are present: confirm land-use history and eligibility under the chosen standard (deforestation cut-off dates).')
  out.push('Add below-ground biomass, dead wood, litter and soil pools if the chosen methodology requires them.')
  out.push('Re-run the analysis on a fixed schedule to build the monitoring record.')
  return out
}

/* ---------------------------------------------------------------- report */
export default function Report() {
  const { id } = useParams()
  const { user } = useAuth()
  const [p, setP] = useState(null)
  useEffect(() => { get(`/api/projects/${id}`).then(setP) }, [id])
  useEffect(() => { if (p) document.title = `NusaCarbon report · ${p.name}` ; return () => { document.title = 'NusaCarbon Private Technologies' } }, [p])
  if (!p) return null
  if (!p.latest) return <div className="page"><div className="card empty"><h3>No analysis yet</h3><p>Run an analysis on this project first.</p><Link to={`/analyze/${id}`} className="btn btn-primary">Open project</Link></div></div>

  const run = p.latest, r = run.results, prov = run.provenance || {}, c = r.carbon, d = r.disturbance || {}, conf = r.confidence
  const lc = r.landcover, g = lc.green || {}, land = p.settings?.land || {}, params = run.params || prov.windows || {}
  const docId = `NC-SCR-${run.id.slice(0, 8).toUpperCase()}`
  const geometry = run.geometry || p.geometry
  const greenRows = c.classes.filter((x) => GREEN.has(x.key) && x.area_ha > 0)
  const agbT = c.co2e_t / C2 / CF
  const rows = r.series?.rows || []
  const loss = (d.forest_loss_by_year || []).filter((x) => x.year >= 2001)
  const units = r.green_units || []
  const typeOf = Object.fromEntries((r.plantation?.units || []).map((u) => [u.id, u]))
  const steps = (r.execution?.steps || []).filter((s) => s.key !== 'save' && s.status === 'done')
  const place = [land.village, land.district, land.regency, land.province].filter(Boolean).join(', ')

  const toc = ['Project description', 'Land cover and eligible area', 'Vegetation and plantation type', 'Methodology', 'Results: carbon stock', 'Uncertainty and confidence',
    'Machine-learning cross-check', 'Disturbance and time series', 'Soil, structure and terrain', 'Standards alignment and gaps', 'Limitations', 'Provenance and sign-off']

  return (
    <div className="rpt">
      <div className="rpt-bar no-print">
        <Link to={`/analyze/${id}`} className="btn btn-ghost btn-sm"><ArrowLeft size={14} /> Back to analysis</Link>
        <span className="faint" style={{ fontSize: 12 }}>{docId} · {toc.length} sections</span>
        <div style={{ display: 'flex', gap: 8 }}>
          {['csv', 'geojson', 'json'].map((f) => <a key={f} className="btn btn-ghost btn-sm" href={`/api/projects/${id}/export?fmt=${f}`}><Download size={13} /> {f.toUpperCase()}</a>)}
          <button className="btn btn-primary btn-sm" onClick={() => window.print()}><Printer size={14} /> Print / save PDF</button>
        </div>
      </div>

      {/* ================= cover */}
      <div className="rpt-page cover">
        <div className="cv-top">
          <Brand size={30} paper />
          <div className="cv-code"><span>Document</span><b>{docId}</b><span>Version 1.0 · Confidential</span></div>
        </div>
        {r.simulated && <div className="rpt-sim">SIMULATED DATA · development mode · not for clients</div>}
        <div className="cv-kicker">Carbon stock screening report</div>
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
              <div><span>Green area</span><b>{ha(g.area_ha)} ha</b></div>
              <div><span>Density</span><b>{t1(c.co2e_per_ha)} t/ha</b></div>
              <div><span>Confidence</span><b>{conf.score}% · {conf.tier}</b></div>
              <div><span>Detected</span><b>{r.plantation?.dominant?.label || '—'}</b></div>
            </div>
          </div>
        </div>

        <table className="cv-meta"><tbody>
          <tr><td>Prepared for</td><td>{land.owner || user?.organization || '—'}</td><td>Report date</td><td>{dateLong(new Date().toISOString())}</td></tr>
          <tr><td>Prepared by</td><td>{user?.name}{user?.organization ? `, ${user.organization}` : ''}</td><td>Analysis run</td><td>{dateLong(run.created_at)} · {run.id}</td></tr>
          <tr><td>Reference standard</td><td>{p.standard || 'None selected'}</td><td>Land title</td><td>{land.certType ? `${land.certType.split('·')[0].trim()}${land.certificate ? ' · ' + land.certificate : ''}` : '—'}</td></tr>
          <tr><td>Status</td><td colSpan={3}><b>Screening estimate.</b> Not a verified emission reduction or removal; not for credit issuance.</td></tr>
        </tbody></table>
        <div className="cv-foot">NusaCarbon Private Technologies · Satellite carbon intelligence for Indonesia · Generated on the NusaCarbon platform from public Earth-observation data processed in Google Earth Engine</div>
      </div>

      {/* ================= executive summary */}
      <div className="rpt-page es">
        <div className="rpt-head"><Brand size={18} paper /><span>{docId} · {p.name}</span></div>
        <h2 className="rpt-h">Executive summary</h2>
        <div className="es-kpis">
          <div><span>CO₂e stock</span><b>{tonnes(c.co2e_t)}</b><small>± {c.rel_ci90_pct ?? '—'}% (90% CI)</small></div>
          <div><span>Carbon (C)</span><b>{tonnes(c.carbon_t)}</b><small>t C, above-ground</small></div>
          <div><span>Biomass</span><b>{tonnes(agbT)}</b><small>t dry matter</small></div>
          <div><span>Mean AGBD</span><b>{t1(c.agbd_mean)}</b><small>Mg/ha, green land</small></div>
          <div><span>Project area</span><b>{ha(r.area_ha)}</b><small>ha</small></div>
          <div><span>Green area</span><b>{ha(g.area_ha)}</b><small>{g.pct}% · {g.units} units</small></div>
          <div><span>Confidence</span><b>{conf.score}%</b><small>{conf.tier}</small></div>
          <div><span>Disturbance</span><b className="sm">{d.title || '—'}</b><small>{d.recent?.label || ''}</small></div>
        </div>
        <h3>Key findings</h3>
        <ul className="rpt-list">{findings(p, r).map((x, i) => <li key={i}>{x}</li>)}</ul>
        <h3>Recommended next steps</h3>
        <ol className="rpt-list">{recommendations(r).map((x, i) => <li key={i}>{x}</li>)}</ol>
        <h3>Contents</h3>
        <ol className="rpt-toc">{toc.map((t, i) => <li key={t}><a href={`#s${i + 1}`}>{t}</a></li>)}</ol>
      </div>

      {/* ================= body */}
      <div className="rpt-page">
        <Sec n={1} title="Project description">
          <table className="rt kv"><tbody>
            <tr><td>Project name</td><td>{p.name}</td><td>Project ID</td><td>{p.id}</td></tr>
            <tr><td>Ecosystem</td><td>{p.ecosystem}</td><td>Reference standard</td><td>{p.standard || '—'}</td></tr>
            <tr><td>Landholder</td><td>{land.owner || '—'}</td><td>Title</td><td>{land.certType ? `${land.certType}${land.certificate ? ' · ' + land.certificate : ''}` : '—'}</td></tr>
            <tr><td>Administrative location</td><td colSpan={3}>{place || '—'}</td></tr>
            <tr><td>Centroid (lat, lon)</td><td>{coord(r.centroid)}</td><td>Boundary</td><td>{r.vertices} vertices{land.file ? ` · ${land.file}` : ''}</td></tr>
            <tr><td>Project area</td><td>{ha(r.area_ha)} ha</td><td>Area on title</td><td>{land.area_ha != null ? `${ha(land.area_ha)} ha` : '—'}</td></tr>
            <tr><td>Project created</td><td>{dateLong(p.created_at)}</td><td>Analysed</td><td>{dateLong(run.created_at)} ({prov.seconds}s)</td></tr>
          </tbody></table>
          <h4>Observation windows</h4>
          <table className="rt"><thead><tr><th>Window</th><th>Purpose</th><th>From</th><th>To</th><th>Label</th></tr></thead><tbody>
            {[['landcover', 'Land cover and green-area detection'], ['baseline', 'Disturbance baseline'], ['recent', 'Disturbance comparison'], ['series', 'Monthly time series']].map(([k, u]) => params[k] && (
              <tr key={k}><td style={{ textTransform: 'capitalize' }}>{k === 'landcover' ? 'Land cover' : k}</td><td>{u}</td><td>{params[k].start}</td><td>{params[k].end}</td><td>{params[k].label}</td></tr>
            ))}
          </tbody></table>
        </Sec>

        <Sec n={2} title="Land cover and eligible area">
          <p>Land cover is mapped with the Dynamic World segmentation network over {lc.n_dynamic_world ?? '—'} Sentinel-2 scenes, with ESA WorldCover marking mangrove. Only green classes (forest, mangrove and other vegetation) are eligible and analysed; built-up land, bare ground and water are excluded.</p>
          <div className="stack">{lc.classes.filter((x) => x.area_ha > 0).map((x) => <i key={x.key} style={{ width: x.pct + '%', background: x.color }} />)}</div>
          <table className="rt"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">Share</th><th className="r">Patches</th><th>Status</th></tr></thead><tbody>
            {lc.classes.map((x) => <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{x.pct}%</td><td className="r">{x.patches ?? '—'}</td><td>{GREEN.has(x.key) ? <span className="tg in">Eligible</span> : <span className="tg out">Excluded</span>}</td></tr>)}
            <tr className="tot"><td>Total</td><td className="r">{ha(lc.total_ha)}</td><td className="r">100%</td><td /><td>{ha(g.area_ha)} ha eligible ({g.pct}%)</td></tr>
          </tbody></table>
          {lc.model?.top1 != null && <p className="fine">Mean top-1 class probability of the segmentation model over the area: {pct(lc.model.top1)}. Green units are connected green pixels of at least 0.05 ha; {g.units} were found, {g.units_outlined ?? units.length} outlined.</p>}
          {units.length > 0 && (
            <>
              <h4>Largest green units</h4>
              <table className="rt"><thead><tr><th>Unit</th><th>Class</th><th>Detected type</th><th className="r">Area (ha)</th><th className="r">tCO₂e</th><th className="r">± 90%</th></tr></thead><tbody>
                {[...units].sort((a, b) => b.area_ha - a.area_ha).slice(0, 12).map((u, i) => (
                  <tr key={u.id}><td>U{String(i + 1).padStart(2, '0')}</td><td style={{ textTransform: 'capitalize' }}>{u.class === 'vegetated' ? 'vegetation' : u.class}</td><td>{typeOf[u.id] ? <><i className="sw" style={{ background: typeOf[u.id].color }} />{typeOf[u.id].label}</> : '—'}</td><td className="r">{ha(u.area_ha)}</td><td className="r">{num(u.co2e_t)}</td><td className="r">{num(u.co2e_ci90_t)}</td></tr>
                ))}
              </tbody></table>
              {units.length > 12 && <p className="fine">{units.length - 12} smaller units are listed in the JSON export.</p>}
            </>
          )}
        </Sec>

        <Sec n={3} title="Vegetation and plantation type">
          {r.plantation?.types?.length ? (
            <>
              <p>Each green pixel is assigned a type from published machine-learning maps, in priority order: {r.plantation.rule.replace('Priority: ', '')} The dominant type is <b>{r.plantation.dominant.label.toLowerCase()}</b>.</p>
              <div className="stack">{r.plantation.types.map((t) => <i key={t.key} style={{ width: t.pct + '%', background: t.color }} />)}</div>
              <table className="rt"><thead><tr><th>Type</th><th className="r">Area (ha)</th><th className="r">Share</th><th className="r">Model confidence</th><th className="r">GEDI AGBD (Mg/ha)</th><th className="r">n</th><th>Determined by</th></tr></thead><tbody>
                {r.plantation.types.map((t) => <tr key={t.key}><td><i className="sw" style={{ background: t.color }} />{t.label}</td><td className="r">{ha(t.area_ha)}</td><td className="r">{t.pct}%</td><td className="r">{pct(t.confidence)}</td><td className="r">{t.agbd_mean ?? '—'}</td><td className="r">{t.gedi_n || '—'}</td><td className="fine">{t.basis}</td></tr>)}
              </tbody></table>
              <p className="fine">Models used: {r.plantation.models_used.join(', ') || 'none'}.{r.plantation.models_missing?.length ? ` Not available for this run: ${r.plantation.models_missing.join(', ')}.` : ''} Thresholds: palm, rubber and cocoa probability ≥ 0.6; natural forest ≥ 0.52. Reference maps date from 2019–2023; recent planting or clearing may not be reflected.</p>
            </>
          ) : <p className="fine">Vegetation type detection was not part of this run. Re-run the analysis to include it.</p>}
        </Sec>
      </div>

      <div className="rpt-page">
        <Sec n={4} title="Methodology">
          <h4>4.1 Carbon accounting</h4>
          <p>Above-ground live biomass is estimated per land-cover class from GEDI L4A lidar footprints and converted to carbon dioxide equivalent:</p>
          <div className="eq">
            <div><var>AGB</var><sub>c</sub> = <var>AGBD</var><sub>c</sub> × <var>A</var><sub>c</sub></div>
            <div><var>C</var><sub>c</sub> = <var>AGB</var><sub>c</sub> × <var>CF</var></div>
            <div><var>CO₂e</var><sub>c</sub> = <var>C</var><sub>c</sub> × 44/12</div>
            <div><var>CO₂e</var> = Σ<sub>c ∈ green</sub> <var>CO₂e</var><sub>c</sub></div>
          </div>
          <p className="fine">where <var>AGBD</var><sub>c</sub> is the mean footprint biomass density of class <i>c</i> (Mg/ha), <var>A</var><sub>c</sub> its mapped area (ha) and <var>CF</var> the carbon fraction of dry matter.</p>
          <h4>4.2 Uncertainty</h4>
          <div className="eq">
            <div><var>SE</var><sub>c</sub> = √[(<var>s</var><sub>c</sub>² + <span className="ov">σ²</span><sub>c</sub>) / <var>n</var><sub>eff</sub>],&nbsp; <var>n</var><sub>eff</sub> = <var>n</var> / <var>DE</var></div>
            <div><var>CI</var><sub>90</sub> = <var>z</var> × √Σ(<var>SE</var><sub>c</sub> × <var>A</var><sub>c</sub> × <var>CF</var> × 44/12)²</div>
          </div>
          <p className="fine"><var>s</var><sub>c</sub> is the between-footprint standard deviation, <span className="ov">σ²</span><sub>c</sub> the mean per-footprint model variance reported by GEDI, and <var>DE</var> a design effect for along-track autocorrelation.</p>
          <h4>4.3 Parameters</h4>
          <table className="rt"><thead><tr><th>Parameter</th><th className="r">Value</th><th>Source / rationale</th></tr></thead><tbody>
            <tr><td>Carbon fraction of dry matter (CF)</td><td className="r">{c.constants?.carbon_fraction ?? CF}</td><td>IPCC 2006 Guidelines, Vol. 4, Ch. 4, default for tropical forest</td></tr>
            <tr><td>CO₂ : C molecular ratio</td><td className="r">44/12 = 3.667</td><td>Stoichiometric</td></tr>
            <tr><td>Design effect (DE)</td><td className="r">{c.constants?.design_effect ?? 4}</td><td>Conservative allowance for spatially correlated footprints along GEDI tracks</td></tr>
            <tr><td>Confidence level (z)</td><td className="r">{c.constants?.z90 ?? 1.645}</td><td>Two-sided 90% interval</td></tr>
            <tr><td>Minimum footprints per class</td><td className="r">{c.constants?.min_footprints ?? 10}</td><td>Below this, the 5 km neighbourhood or the GEDI L4B 1 km grid is used</td></tr>
            <tr><td>GEDI quality filter</td><td className="r">flag = 1</td><td>l4_quality_flag = 1 and degrade_flag = 0</td></tr>
            <tr><td>Cloud Score+ threshold</td><td className="r">0.6</td><td>Pixels below are treated as cloud, haze or shadow</td></tr>
            <tr><td>Analysis grid</td><td className="r">{prov.analysis_scale_m} m</td><td>Chosen by project size; GEDI sampled at its native 25 m</td></tr>
            <tr><td>Minimum green unit</td><td className="r">0.05 ha</td><td>Smaller fragments are counted in area but not outlined</td></tr>
          </tbody></table>
          <h4>4.4 Processing workflow</h4>
          <table className="rt"><thead><tr><th>#</th><th>Step</th><th>Result</th><th className="r">Time</th></tr></thead><tbody>
            {(steps.length ? steps : [{ label: 'Land cover', detail: '' }, { label: 'Biomass sampling', detail: '' }, { label: 'Carbon calculation', detail: '' }]).map((s, i) => (
              <tr key={i}><td>{i + 1}</td><td>{s.label}</td><td className="fine">{s.detail || '—'}</td><td className="r">{s.seconds != null ? `${s.seconds}s` : '—'}</td></tr>
            ))}
          </tbody></table>
          {steps.length > 0 && <p className="fine">Steps 3–8 run in parallel on separate worker threads, each distributed across Google Earth Engine's tile workers.</p>}
        </Sec>
      </div>

      <div className="rpt-page">
        <Sec n={5} title="Results: carbon stock">
          <table className="rt"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">n</th><th className="r">n<sub>eff</sub></th><th className="r">AGBD ± 90%</th><th className="r">SD</th><th className="r">tCO₂e</th><th className="r">± 90%</th></tr></thead><tbody>
            {greenRows.map((x) => (
              <tr key={x.key}><td><i className="sw" style={{ background: x.color }} />{x.label}<div className="fine">{x.method}</div></td><td className="r">{ha(x.area_ha)}</td><td className="r">{num(x.n)}</td><td className="r">{x.n_eff || '—'}</td><td className="r">{x.agbd_mean != null ? `${x.agbd_mean} ± ${x.agbd_ci90}` : '—'}</td><td className="r">{x.agbd_sd ?? '—'}</td><td className="r"><b>{num(x.co2e_t)}</b></td><td className="r">{num(x.co2e_ci90_t)}</td></tr>
            ))}
            <tr className="tot"><td>Total (green land)</td><td className="r">{ha(g.area_ha)}</td><td className="r">{num(c.footprints_inside)}</td><td /><td className="r">{t1(c.agbd_mean)}</td><td /><td className="r"><b>{num(c.co2e_t)}</b></td><td className="r">{num(c.co2e_ci90_t)}</td></tr>
          </tbody></table>
          <table className="rt kv" style={{ marginTop: 10 }}><tbody>
            <tr><td>Above-ground biomass</td><td>{num(agbT)} t dry matter</td><td>Carbon</td><td>{num(c.carbon_t)} t C</td></tr>
            <tr><td>CO₂e stock</td><td><b>{num(c.co2e_t)} tCO₂e</b></td><td>Per green hectare</td><td>{t1(c.co2e_per_ha)} tCO₂e/ha</td></tr>
            <tr><td>90% confidence interval</td><td>{num(c.co2e_t - c.co2e_ci90_t)} – {num(c.co2e_t + c.co2e_ci90_t)} tCO₂e</td><td>Relative</td><td>±{c.rel_ci90_pct ?? '—'}%</td></tr>
          </tbody></table>
          {c.notes?.length > 0 && <p className="fine">Processing notes: {c.notes.join(' · ')}</p>}
          <h4>Distribution of GEDI footprint biomass</h4>
          {c.histogram?.some((b) => b.count) ? <Histogram bins={c.histogram} /> : <p className="fine">No L4A footprints fell inside the area; see the method column above.</p>}
          <h4>Carbon pools reported separately (not in the total)</h4>
          <table className="rt"><thead><tr><th>Pool</th><th className="r">Estimate</th><th>Basis</th></tr></thead><tbody>
            <tr><td>Below-ground biomass (indicative)</td><td className="r">{num(c.co2e_t * RS)} tCO₂e</td><td>Root-to-shoot ratio {RS} (IPCC 2006, tropical rainforest)</td></tr>
            <tr><td>Soil organic carbon, 0–30 cm</td><td className="r">{r.soil_co2e_0_30_t ? `${num(r.soil_co2e_0_30_t)} tCO₂e` : '—'}</td><td>SoilGrids 2.0 stock {r.soil?.ocs_0_30_t_ha ?? '—'} t C/ha × project area</td></tr>
            <tr><td>Dead wood and litter</td><td className="r">not estimated</td><td>Requires field measurement</td></tr>
          </tbody></table>
        </Sec>

        <Sec n={6} title="Uncertainty and confidence">
          <p>The 90% confidence interval of ±{c.rel_ci90_pct ?? '—'}% reflects both the spread of footprint biomass within each class and GEDI's own per-footprint model error. The confidence score combines three components:</p>
          <table className="rt"><thead><tr><th>Component</th><th className="r">Weight</th><th>Evidence</th><th className="r">Score</th><th style={{ width: 120 }} /></tr></thead><tbody>
            {conf.parts.map((x) => <tr key={x.label}><td>{x.label}</td><td className="r">{x.weight}%</td><td className="fine">{x.detail}</td><td className="r"><b>{x.value}</b></td><td><span className="mbar"><i style={{ width: x.value + '%' }} /></span></td></tr>)}
            <tr className="tot"><td>Overall</td><td className="r">100%</td><td>{conf.tier}</td><td className="r"><b>{conf.score}</b></td><td><span className="mbar"><i style={{ width: conf.score + '%' }} /></span></td></tr>
          </tbody></table>
        </Sec>
      </div>

      <div className="rpt-page">
        <Sec n={7} title="Machine-learning cross-check">
          {r.ml?.ok ? (
            <>
              <p>A Random Forest regression ({r.ml.hyper.trees} trees, minimum leaf {r.ml.hyper.min_leaf}) was trained in Earth Engine on {num(r.ml.n_train)} GEDI footprints in the {r.ml.training_region}, using {r.ml.features.length} features per pixel from Sentinel-2, Sentinel-1, terrain, canopy height and Dynamic World. It was evaluated on {num(r.ml.n_test)} footprints withheld from training, then applied to every green pixel. The reported carbon stock remains the GEDI estimate; the model is an independent wall-to-wall check.</p>
              <div className="ml-grid">
                <div>
                  <table className="rt kv"><tbody>
                    <tr><td>R² (held-out)</td><td><b>{r.ml.metrics.r2}</b></td></tr>
                    <tr><td>RMSE</td><td>{r.ml.metrics.rmse} Mg/ha ({r.ml.metrics.rel_rmse_pct}%)</td></tr>
                    <tr><td>Bias</td><td>{r.ml.metrics.bias} Mg/ha</td></tr>
                    <tr><td>Mean measured AGBD</td><td>{r.ml.metrics.mean_obs} Mg/ha</td></tr>
                    <tr><td>Model CO₂e</td><td>{num(r.ml.co2e_t)} tCO₂e</td></tr>
                    <tr><td>Difference vs GEDI</td><td>{c.co2e_t ? `${r.ml.co2e_t >= c.co2e_t ? '+' : ''}${Math.round((100 * (r.ml.co2e_t - c.co2e_t)) / c.co2e_t)}%` : '—'}</td></tr>
                  </tbody></table>
                  <h4>Most important features</h4>
                  {r.ml.importance.slice(0, 8).map((f) => <div key={f.key} className="fi"><span>{f.label}</span><i><b style={{ width: `${(100 * f.value) / r.ml.importance[0].value}%` }} /></i><em>{f.value}%</em></div>)}
                </div>
                <figure className="rc-fig"><Scatter pts={r.ml.scatter} /><figcaption>Predicted vs measured biomass, held-out footprints <span>(1:1 dashed)</span></figcaption></figure>
              </div>
            </>
          ) : <p className="fine">{r.ml?.reason || 'The machine-learning cross-check was not part of this run.'}</p>}
                  {r.cnn?.ok && (
            <>
              <h3 className="rpt-h3">Convolutional network (U-Net) cross-check</h3>
              <p className="fine" style={{ marginTop: 0 }}>A multi-task U-Net ({r.cnn.architecture ? `${(r.cnn.architecture.params / 1e6).toFixed(2)} M parameters, ${r.cnn.architecture.conv_layers} convolution layers` : 'encoder–decoder'}) trained by NusaCarbon on Sentinel-2 and Sentinel-1 patches, with Dynamic World labels and GEDI L4A biomass as targets, was run on the area at {(r.cnn.variant || '').replace('_', ' ').toUpperCase()} precision ({r.cnn.mode}).</p>
              <table className="rt kv"><tbody>
                <tr><td>Pixel agreement with Dynamic World</td><td><b>{r.cnn.agreement_dw_pct}%</b> · mean softmax confidence {r.cnn.mean_confidence != null ? Math.round(r.cnn.mean_confidence * 100) + '%' : '—'}</td></tr>
                <tr><td>CNN biomass on green land</td><td>{r.cnn.agbd_mean} Mg/ha → {num(r.cnn.co2e_t)} tCO₂e{c.co2e_t ? ` (${r.cnn.co2e_t >= c.co2e_t ? '+' : ''}${Math.round((100 * (r.cnn.co2e_t - c.co2e_t)) / c.co2e_t)}% vs GEDI estimate)` : ''}</td></tr>
                {r.cnn.gedi_check && <tr><td>Against GEDI footprints in the area</td><td>RMSE {r.cnn.gedi_check.rmse} Mg/ha · bias {r.cnn.gedi_check.bias} · n = {r.cnn.gedi_check.n}</td></tr>}
                {r.cnn.test_metrics && <tr><td>Held-out region test (Papua)</td><td>OA {Math.round((r.cnn.test_metrics.overall_accuracy || 0) * 1000) / 10}% · mIoU {r.cnn.test_metrics.miou} · κ {r.cnn.test_metrics.kappa} · biomass RMSE {r.cnn.test_metrics.agbd_rmse} Mg/ha, R² {r.cnn.test_metrics.agbd_r2}</td></tr>}
              </tbody></table>
              {r.cnn.quantization?.length > 0 && (
                <table className="rt" style={{ marginTop: 8 }}><thead><tr><th>Precision</th><th className="r">Size (MB)</th><th className="r">CPU latency (ms)</th><th className="r">mIoU</th><th className="r">Biomass RMSE</th><th className="r">ΔCO₂e vs FP32</th></tr></thead><tbody>
                  {r.cnn.quantization.map((q) => <tr key={q.variant}><td>{q.variant.replace('_', ' ')} <span className="fine">· {q.dtype}</span></td><td className="r">{q.size_mb}</td><td className="r">{q.latency_ms_1thread ?? '—'}</td><td className="r">{q.miou}</td><td className="r">{q.agbd_rmse}</td><td className="r">{q.d_co2e_pct != null ? `${q.d_co2e_pct}%` : '—'}</td></tr>)}
                </tbody></table>
              )}
              {r.cnn.simulated && <p className="fine">Simulated values (development mode).</p>}
            </>
          )}
          {r.trees?.ok && (
            <>
              <h3 className="rpt-h3">Individual trees: crown to carbon (1 m canopy height, crown allometry)</h3>
              <p className="fine" style={{ marginTop: 0 }}>{r.trees.method}. {r.trees.caveat}</p>
              <table className="rt kv"><tbody>
                <tr><td>Canopy-dominant trees per ha</td><td><b>{r.trees.trees_per_ha}</b> ± {r.trees.trees_per_ha_ci90} (90%, {r.trees.plots} plots of 1 ha)</td></tr>
                <tr><td>Trees on tree cover ({ha(r.trees.tree_cover_ha)} ha)</td><td>{num(r.trees.trees_total)} ± {num(r.trees.trees_total_ci90)}</td></tr>
                <tr><td>Mean tree-top height (measured)</td><td>{r.trees.mean_top_height_m} m</td></tr>
                {r.trees.mean_crown_diameter_m != null && <>
                  <tr><td>Mean crown diameter (measured)</td><td>{r.trees.mean_crown_diameter_m} m</td></tr>
                  <tr><td>Mean stem diameter at 1.3 m (from crown × height)</td><td>{r.trees.mean_stem_diameter_cm} cm · Jucker {r.trees.stem_methods_mean_cm?.jucker2017} · FORMIND inverted {r.trees.stem_methods_mean_cm?.formind_inverse} cm</td></tr>
                  <tr><td>Mean crown length / clear-stem height (modelled)</td><td>{r.trees.mean_crown_length_m} m / {r.trees.mean_bole_height_m} m</td></tr>
                </>}
                <tr><td>Bottom-up AGB (Chave 2014, ρ = {r.trees.allometry.rho})</td><td><b>{r.trees.agb_chave_mg_ha}</b> ± {r.trees.agb_chave_ci90} Mg/ha</td></tr>
                {r.trees.agb_methods_mg_ha && <tr><td>Same crowns, other biomass methods</td><td>FORMIND geometric {r.trees.agb_methods_mg_ha.formind_geometric} · Jucker 2017 (H × CD) {r.trees.agb_methods_mg_ha.jucker2017_direct} Mg/ha</td></tr>}
                {r.trees.bgb_mg_ha != null && <tr><td>Roots (below-ground)</td><td>{r.trees.bgb_mg_ha} Mg/ha · {r.trees.allometry.roots}</td></tr>}
                {r.trees.carbon_mg_ha != null && <tr><td>Carbon, above + below ground</td><td><b>{r.trees.carbon_mg_ha}</b> ± {r.trees.carbon_ci90} Mg C/ha · {r.trees.co2e_t_ha} t CO₂e/ha</td></tr>}
                <tr><td>GEDI mean AGBD (reported basis)</td><td>{c.agbd_mean} Mg/ha{c.agbd_mean ? ` · difference ${Math.round((100 * (r.trees.agb_chave_mg_ha - c.agbd_mean)) / c.agbd_mean)}%` : ''}</td></tr>
              </tbody></table>
              <p className="fine">Crown diameter CD = 2√(crown area / π). Stem: {r.trees.allometry.h_to_d}. {r.trees.allometry.crown_length || ''}; clear-stem height = H − CL. Biomass: {r.trees.allometry.equation}. {r.trees.allometry.roots || ''}. Carbon = 0.47 × (AGB + roots).</p>
            </>
          )}
        </Sec>

        <Sec n={8} title="Disturbance and time series">
          <div className={'verdict-box ' + (d.verdict || '')}><b>{d.title || 'Not assessed'}</b><p>{d.message}</p></div>
          <table className="rt"><thead><tr><th>Indicator</th><th className="r">{d.baseline?.label || 'Baseline'}</th><th className="r">{d.recent?.label || 'Recent'}</th><th className="r">Change</th></tr></thead><tbody>
            <tr><td>NDVI, all pixels</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent_raw?.toFixed(3) ?? '—'}</td><td className="r">{d.delta_ndvi_raw ?? '—'}</td></tr>
            <tr><td>NDVI, cloud-masked</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent?.toFixed(3) ?? '—'}</td><td className="r">{d.delta_ndvi ?? '—'}</td></tr>
            <tr><td>Radar VH backscatter (dB)</td><td className="r">{d.vh_base?.toFixed(2) ?? '—'}</td><td className="r">{d.vh_recent?.toFixed(2) ?? '—'}</td><td className="r">{d.delta_vh_db ?? '—'}</td></tr>
            <tr><td>Scenes (S2 / S1)</td><td className="r">{d.scenes ? `${d.scenes.s2_base} / ${d.scenes.s1_base}` : '—'}</td><td className="r">{d.scenes ? `${d.scenes.s2_recent} / ${d.scenes.s1_recent}` : '—'}</td><td /></tr>
            <tr><td>Recorded tree-cover loss, last 3 years</td><td className="r" colSpan={3}>{ha(d.forest_loss_recent_ha)} ha ({d.forest_loss_recent_pct ?? '—'}%)</td></tr>
            <tr><td>Active-fire detections, 12 months</td><td className="r" colSpan={3}>{d.fire_pixel_days_12m ?? '—'} pixel-days</td></tr>
          </tbody></table>
          <p className="fine">{d.rule}. Windows: {d.baseline?.start} → {d.baseline?.end} and {d.recent?.start} → {d.recent?.end}.</p>
          {r.change && (
            <>
              <h3 className="rpt-h3">Before / after change map: which parts were affected</h3>
              <p className="fine" style={{ marginTop: 0 }}>{r.change.windows.basis === 'event' ? `Around ${r.change.windows.event?.title || 'the event'}. ` : 'Same season, previous year versus now. '}
                Before {r.change.windows.before.start} → {r.change.windows.before.end}; after {r.change.windows.after.start} → {r.change.windows.after.end}. {r.change.headline}.</p>
              <table className="rt"><thead><tr><th>Change class</th><th className="r">Area (ha)</th><th className="r">Share of area</th><th className="r">Carbon stock in it (tCO₂e)</th><th className="r">± 90%</th></tr></thead><tbody>
                {r.change.classes.map((x) => (
                  <tr key={x.key}><td><span className="sw" style={{ background: x.color, display: 'inline-block', width: 9, height: 9, borderRadius: 2, marginRight: 7 }} />{x.label}{x.affected ? '' : ' (not counted as affected)'}</td>
                    <td className="r">{ha(x.area_ha)}</td><td className="r">{x.pct}%</td><td className="r">{x.affected ? num(x.co2e_t) : '—'}</td><td className="r">{x.affected ? num(x.co2e_ci90_t) : '—'}</td></tr>
                ))}
                <tr><td><b>Affected in total</b></td><td className="r"><b>{ha(r.change.affected.area_ha)}</b></td><td className="r"><b>{r.change.affected.pct_of_area}%</b></td><td className="r"><b>{num(r.change.affected.co2e_t)}</b></td><td className="r">{num(r.change.affected.co2e_ci90_t)}</td></tr>
              </tbody></table>
              <p className="fine">{r.change.method} Thresholds: dNBR &gt; {r.change.thresholds.dnbr}, MNDWI &gt; {r.change.thresholds.mndwi}, VV &lt; {r.change.thresholds.vv_after} dB, dNDVI &lt; {r.change.thresholds.ndvi_stress} (stress) / &lt; {r.change.thresholds.ndvi_loss} (canopy loss). Scenes S2 before/after: {r.change.scenes?.s2_before ?? '—'} / {r.change.scenes?.s2_after ?? '—'}.</p>
            </>
          )}
          {rows.length > 1 && (
            <div className="chart-grid">
              <Line rows={rows} k="ndvi" label="NDVI, cloud-masked" unit="index" fmt={(v) => v.toFixed(2)} />
              <Line rows={rows} k="vh_db" label="Radar VH backscatter" unit="dB" color="#5b4bb7" fmt={(v) => v.toFixed(1)} />
              <Bars rows={rows} k="rain_mm" label="Monthly rainfall, CHIRPS" unit="mm" />
              {loss.length > 0 ? <Bars rows={loss} k="ha" label="Tree-cover loss by year, Hansen" unit="ha" color="#c0392b" /> : <Line rows={rows} k="temp_c" label="Air temperature, ERA5-Land" unit="°C" color="#b7791f" fmt={(v) => v.toFixed(1)} />}
            </div>
          )}
        </Sec>
      </div>

      <div className="rpt-page">
        <Sec n={9} title="Soil, structure and terrain">
          <div className="ml-grid">
            <table className="rt"><thead><tr><th>Soil depth</th><th className="r">Organic carbon (g/kg)</th></tr></thead><tbody>
              {(r.soil?.soc_profile || []).map((x) => <tr key={x.depth}><td>{x.depth}</td><td className="r">{x.soc_g_kg ?? '—'}</td></tr>)}
            </tbody></table>
            <table className="rt kv"><tbody>
              <tr><td>SOC stock 0–30 cm</td><td>{r.soil?.ocs_0_30_t_ha ?? '—'} t C/ha</td></tr>
              <tr><td>Clay / sand (0–5 cm)</td><td>{r.soil?.clay_pct ?? '—'}% / {r.soil?.sand_pct ?? '—'}%</td></tr>
              <tr><td>pH (H₂O)</td><td>{r.soil?.ph ?? '—'}</td></tr>
              <tr><td>Canopy height</td><td>{r.canopy ? `${r.canopy.mean_m} m mean · ${r.canopy.p90_m} m p90` : '—'}</td></tr>
              <tr><td>Elevation</td><td>{r.terrain?.elev_min != null ? `${Math.round(r.terrain.elev_min)}–${Math.round(r.terrain.elev_max)} m (mean ${Math.round(r.terrain.elev_mean)} m)` : '—'}</td></tr>
              <tr><td>Slope</td><td>{r.terrain?.slope_mean != null ? `${r.terrain.slope_mean}° mean, ${r.terrain.slope_max}° max` : '—'}</td></tr>
            </tbody></table>
          </div>
          <p className="fine">{r.soil?.source} · {r.canopy?.source || 'ETH Global Canopy Height 2020'} · {r.terrain?.source}</p>
        </Sec>

        <Sec n={10} title="Standards alignment and gaps">
          <p>Reference standard: <b>{p.standard || 'none selected'}</b>. The table shows what this screening provides and what a validation and verification body would additionally expect before credits can be issued.</p>
          <table className="rt"><thead><tr><th>Requirement</th><th>This report</th><th>Status</th><th>Needed for verification</th></tr></thead><tbody>
            {[
              ['Eligible area delineation', `Satellite land cover; ${g.units ?? '—'} green units mapped`, 'part', 'Ground-truthed boundaries and land-eligibility evidence'],
              ['Carbon pools', 'Above-ground live biomass', 'part', 'Below-ground, dead wood, litter and soil as the methodology requires'],
              ['Field measurement', 'None; remote sensing only', 'gap', 'Permanent sample plots per stratum with allometric equations'],
              ['Uncertainty', `90% CI ±${c.rel_ci90_pct ?? '—'}%`, 'done', 'Deductions per the standard where uncertainty exceeds its threshold'],
              ['Baseline and additionality', 'Not assessed', 'gap', 'Baseline scenario, additionality and regulatory surplus tests'],
              ['Leakage', 'Not assessed', 'gap', 'Activity-shifting and market leakage analysis'],
              ['Non-permanence risk', `Disturbance screening: ${d.title || '—'}`, 'part', 'Risk assessment and buffer-pool contribution'],
              ['Monitoring and provenance', 'Repeatable run with dataset IDs and parameters logged', 'done', 'Monitoring plan and periodic verification'],
            ].map(([a, b, s, e]) => <tr key={a}><td>{a}</td><td>{b}</td><td><span className={'tg ' + s}>{s === 'done' ? 'Provided' : s === 'part' ? 'Partial' : 'Not covered'}</span></td><td className="fine">{e}</td></tr>)}
          </tbody></table>
        </Sec>

        <Sec n={11} title="Limitations">
          <ul className="rpt-list fine-list">
            <li>GEDI samples the area in narrow tracks; classes with few footprints rely on neighbouring footprints or the 1 km L4B grid, which smooths local variation.</li>
            <li>Land cover comes from automated classification; mixed pixels at edges and young plantations can be misclassified.</li>
            <li>GEDI L4A biomass models are calibrated regionally, not on plots inside this project; local bias is possible until field data are added.</li>
            <li>Disturbance screening is rule-based and flags candidates for review; it does not quantify emissions from a disturbance.</li>
            <li>Plantation reference maps date from 2019–2023 and do not capture later land-use change.</li>
            <li>This is a screening estimate of carbon stock, not of emission reductions or removals, and is not a substitute for validation and verification.</li>
          </ul>
        </Sec>

        <Sec n={12} title="Provenance and sign-off">
          <table className="rt"><thead><tr><th>Dataset</th><th>Asset ID</th><th>Use</th></tr></thead><tbody>
            {(prov.datasets || []).map((x) => <tr key={x.name}><td>{x.name}</td><td className="mono">{x.id}</td><td className="fine">{x.use}</td></tr>)}
          </tbody></table>
          {prov.thresholds && <p className="fine">Thresholds: natural forest probability ≥ {prov.thresholds.natural_forest_probability}, commodity probability ≥ {prov.thresholds.commodity_probability}. {prov.thresholds.note}</p>}
          <table className="rt kv" style={{ marginTop: 10 }}><tbody>
            <tr><td>Run ID</td><td className="mono">{run.id}</td><td>Computed</td><td>{dateLong(run.created_at)} · {prov.seconds}s</td></tr>
            <tr><td>Compute</td><td>{prov.engine || 'Google Earth Engine'} · project {prov.ee_project}</td><td>Software</td><td>{prov.code_version} · earthengine-api {prov.earthengine_api}</td></tr>
            <tr><td>Data mode</td><td colSpan={3}>{r.simulated ? 'SIMULATED (development) — not valid for any decision' : 'Live Earth Engine data'}</td></tr>
          </tbody></table>
          <div className="sign">
            {['Prepared by', 'Reviewed by', 'Approved by'].map((x, i) => (
              <div key={x}><span>{x}</span><b>{i === 0 ? `${user?.name || ''}` : ''}</b><i /><small>Name · signature · date</small></div>
            ))}
          </div>
          {prov.references?.length > 0 && (
            <>
              <h3 className="rpt-h3">References</h3>
              <ol className="rpt-refs">{prov.references.map((x) => <li key={x}>{x}</li>)}</ol>
            </>
          )}
          <p className="fine" style={{ marginTop: 18 }}>{prov.method?.status} © {new Date().getFullYear()} NusaCarbon Private Technologies. Confidential: prepared for the named recipient; do not distribute without permission.</p>
        </Sec>
      </div>
    </div>
  )
}
