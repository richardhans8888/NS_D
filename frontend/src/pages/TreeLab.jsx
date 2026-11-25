import { useEffect, useMemo, useRef, useState } from 'react'
import { Flame, Wind, CloudFog, TreeDeciduous, FlaskConical, Sigma } from 'lucide-react'
import { get, post } from '../api'
import { Seg, Spinner } from '../components/ui'
import TreeAnatomy from '../components/trees/TreeAnatomy'

const AGB_LABEL = { chave2014: 'Chave 2014 (main)', formind_geometric: 'FORMIND geometric', jucker2017_direct: 'Jucker 2017, H × CD', komiyama2005: 'Komiyama 2005 (mangrove)' }
const D_LABEL = { jucker2017: 'Jucker 2017', formind_inverse: 'FORMIND inverted', ml: 'Trained model' }
const kg = (v) => (v == null ? '—' : v >= 1000 ? `${(v / 1000).toFixed(2)} t` : `${Math.round(v)} kg`)

function Slider({ label, value, min, max, step, unit, onChange, disabled }) {
  return (
    <div className={'tl-slider' + (disabled ? ' off' : '')}>
      <div className="tl-sl-head"><span>{label}</span><b className="num">{value}<em>{unit}</em></b></div>
      <input type="range" min={min} max={max} step={step} value={value} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )
}

/* Cumulative CO2e reaching the air after the tree dies: fire vs windthrow. */
function FateChart({ fire, wind }) {
  if (!fire?.curve || !wind?.curve) return null
  const W = 520, H = 200, L = 44, B = 26, T = 22, R = 14
  const a = fire.curve.curve, b = wind.curve.curve
  const ymax = Math.max(...a.map((p) => p.co2e_t), ...b.map((p) => p.co2e_t), 0.01) * 1.08
  const X = (yr) => L + (yr / 30) * (W - L - R), Y = (v) => T + (1 - v / ymax) * (H - T - B)
  const path = (pts) => pts.map((p, i) => `${i ? 'L' : 'M'}${X(p.year).toFixed(1)} ${Y(p.co2e_t).toFixed(1)}`).join(' ')
  const ticks = [0, ymax / 2, ymax].map((v) => +v.toFixed(2))
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="tl-chart" role="img" aria-label="Cumulative CO2 released after the tree dies">
      {ticks.map((v) => <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="var(--line)" /><text x={L - 6} y={Y(v) + 4} textAnchor="end" fontSize="10.5" fill="var(--faint)">{v}</text></g>)}
      {[0, 5, 10, 15, 20, 25, 30].map((yr) => <text key={yr} x={X(yr)} y={H - 8} textAnchor="middle" fontSize="10.5" fill="var(--faint)">{yr}</text>)}
      <text x={W - R} y={H - 8} textAnchor="end" fontSize="10.5" fill="var(--faint)" dx="-2" dy="-12">years after the event</text>
      <path d={path(a)} fill="none" stroke="var(--red)" strokeWidth="2" />
      <path d={path(b)} fill="none" stroke="var(--blue)" strokeWidth="2" />
      <g fontSize="11.5">
        <rect x={L + 64} y={T - 8} width="12" height="3" fill="var(--red)" /><text x={L + 80} y={T - 3} fill="var(--red)">fire</text>
        <rect x={L + 118} y={T - 8} width="12" height="3" fill="var(--blue)" /><text x={L + 134} y={T - 3} fill="var(--blue)">windthrow, flood, landslide</text>
      </g>
      <text x={L} y={T - 3} fontSize="10.5" fill="var(--faint)">t CO₂e</text>
    </svg>
  )
}

export default function TreeLab() {
  const [cd, setCd] = useState(8)
  const [h, setH] = useState(30)
  const [hKnown, setHKnown] = useState(true)
  const [ftype, setFtype] = useState('mixed')
  const [dm, setDm] = useState('auto')
  const [dnbr, setDnbr] = useState(0.44)
  const [tol, setTol] = useState(3)
  const [res, setRes] = useState(null)
  const [ref, setRef] = useState(null)
  const [err, setErr] = useState(null)
  const timer = useRef()

  useEffect(() => { get('/api/allometry').then(setRef).catch((e) => setErr(e.message)) }, [])
  useEffect(() => {
    clearTimeout(timer.current)
    timer.current = setTimeout(() => {
      post('/api/allometry/tree', { cd, h: hKnown ? h : null, ftype, d_method: dm, dnbr, tolerance: tol })
        .then((r) => { setRes(r); setErr(null) }).catch((e) => setErr(e.message))
    }, 180)
    return () => clearTimeout(timer.current)
  }, [cd, h, hKnown, ftype, dm, dnbr, tol])

  const t = res?.tree
  const types = ref?.functional_types || {}
  const methods = useMemo(() => ['auto', 'jucker2017', 'formind_inverse', ...(ref?.ml ? ['ml'] : [])], [ref])
  const agb = t ? Object.entries(t.agb_candidates_kg) : []
  const agbMax = Math.max(...agb.map(([, v]) => v), 1)
  const u = res?.uncertainty
  const mc = ref?.model_comparison
  const bench = ref?.segmentation_bench

  const rows = t ? [
    ['Crown diameter', `${t.inputs.crown_diameter_m} m`, 'Segmented crown on the 1 m canopy height map', true],
    ['Tree height', `${t.inputs.height_m} m`, t.inputs.height_source === 'measured' ? 'Top of the crown, 1 m map (Tolan et al. 2024)' : 'FORMIND H–D from the crown-derived stem', t.inputs.height_source === 'measured'],
    ['Crown area', `${t.crown_area_m2} m²`, 'π/4 × CD²', true],
    ['Stem diameter (1.3 m)', `${t.stem_diameter_cm} cm`, `${D_LABEL[t.stem_method] || t.stem_method}${Object.keys(t.stem_candidates_cm).length > 1 ? ' · ' + Object.entries(t.stem_candidates_cm).filter(([k]) => k !== t.stem_method).map(([k, v]) => `${D_LABEL[k] || k} ${v}`).join(' · ') : ''}`, false],
    ['Crown length', `${t.crown_length_m} m`, `FORMIND: CL = ${types[ftype]?.cl0 ?? '0.35'} × H`, false],
    ['Clear-stem (bole) height', `${t.bole_height_m} m`, 'H − crown length', false],
    ['Basal area', `${t.basal_area_m2} m²`, 'π/4 × D²', false],
    ['Above-ground biomass', kg(t.agb_kg), AGB_LABEL[t.agb_method], false],
    ['Roots (below-ground)', kg(t.bgb_kg), t.bgb_method, false],
    ['Carbon', kg(t.carbon_kg), '0.47 × (AGB + roots)', false],
    ['CO₂ equivalent', `${t.co2e_t} t`, 'carbon × 44/12', false],
  ] : []

  return (
    <div className="page tl">
      <div className="page-head">
        <div>
          <div className="eyebrow">Tree lab</div>
          <h1>From crown to carbon</h1>
          <p style={{ maxWidth: 760, lineHeight: 1.5 }}>A satellite sees a tree's crown and its height. From those two numbers this lab rebuilds the rest:
            stem diameter, crown length, clear-stem height, biomass, roots and carbon, and what a disaster does to that carbon.
            It is the same code that runs on every crown the analysis segments.</p>
        </div>
      </div>
      {err && <div className="tl-err">{err}</div>}

      <div className="tl-grid">
        <div className="card card-pad tl-in">
          <h3><TreeDeciduous size={17} /> The tree</h3>
          <Slider label="Crown diameter" value={cd} min={1} max={30} step={0.5} unit=" m" onChange={setCd} />
          <div className="tl-row">
            <span className="muted" style={{ fontSize: 12 }}>Height</span>
            <Seg value={hKnown ? 'm' : 'u'} onChange={(v) => setHKnown(v === 'm')} options={[{ value: 'm', label: 'Measured' }, { value: 'u', label: 'Unknown' }]} />
          </div>
          <Slider label="Tree height" value={h} min={3} max={65} step={0.5} unit=" m" onChange={setH} disabled={!hKnown} />
          <div className="field" style={{ marginTop: 6 }}>
            <label>Functional type (sets wood density and crown length)</label>
            <select className="select select-sm" value={ftype} onChange={(e) => setFtype(e.target.value)}>
              {Object.entries(types).map(([k, v]) => <option key={k} value={k}>{v.label} · ρ {v.rho}</option>)}
            </select>
          </div>
          <div className="field">
            <label>Stem-diameter model</label>
            <select className="select select-sm" value={dm} onChange={(e) => setDm(e.target.value)}>
              {methods.map((m) => <option key={m} value={m}>{m === 'auto' ? `Automatic${ref?.ml ? ' (trained model)' : ' (Jucker 2017)'}` : D_LABEL[m]}</option>)}
            </select>
          </div>
          <TreeAnatomy t={t} />
        </div>

        <div className="tl-out">
          <div className="card card-pad">
            <h3><Sigma size={17} /> The whole tree {!t && <Spinner />}</h3>
            <table className="tl-tbl">
              <thead><tr><th>Quantity</th><th>Value</th><th>How</th></tr></thead>
              <tbody>{rows.map(([k, v, how, meas]) => (
                <tr key={k}><td><i className={'tl-dot ' + (meas ? 'm' : 'x')} />{k}</td><td className="num"><b>{v}</b></td><td className="muted">{how}</td></tr>
              ))}</tbody>
            </table>
            {u && <p className="tl-note">90 % range from {u.n.toLocaleString()} Monte Carlo runs: stem {u.stem_diameter_cm[0]}–{u.stem_diameter_cm[2]} cm, carbon {kg(u.carbon_kg[0])}–{kg(u.carbon_kg[2])}. {u.note}</p>}
          </div>

          <div className="card card-pad">
            <h3>Three ways to weigh the same tree</h3>
            <p className="tl-note" style={{ marginTop: 4 }}>Same crown, same height, three published biomass methods. The spread ({t?.agb_spread}×) is part of the result, not noise to hide.</p>
            <div className="tl-bars">{agb.map(([k, v]) => (
              <div key={k} className={'tl-bar' + (k === t.agb_method ? ' on' : '')}>
                <span>{AGB_LABEL[k] || k}</span><i><b style={{ width: `${(100 * v) / agbMax}%` }} /></i><em className="num">{kg(v)}</em>
              </div>
            ))}</div>
          </div>

          {res?.fate && (
            <div className="card card-pad">
              <h3>If a disaster hits this tree</h3>
              <div className="tl-fates">
                <div><Flame size={16} color="var(--red)" /><b>Fire</b><span>dies with p = {res.fate.fire.p_die} · {res.fate.fire.co2e_now_t} t CO₂e within days, {res.fate.fire.co2e_committed_t} t committed</span></div>
                <div><Wind size={16} color="var(--blue)" /><b>Windthrow, flood, landslide</b><span>dies · 0 t now, {res.fate.windthrow.co2e_committed_t} t released as the wood rots (half-life {res.fate.windthrow.curve.half_life_years} yr)</span></div>
                <div><CloudFog size={16} color="var(--muted)" /><b>Ash, haze, cloud</b><span>nothing released; the satellite view changed, not the tree</span></div>
              </div>
              <div className="tl-row" style={{ marginTop: 10 }}>
                <Slider label="Burn severity (dNBR)" value={dnbr} min={0.1} max={0.9} step={0.02} unit="" onChange={setDnbr} />
                <div className="field" style={{ minWidth: 190, marginBottom: 0 }}>
                  <label>Fire tolerance (FORMIND class)</label>
                  <select className="select select-sm" value={tol} onChange={(e) => setTol(Number(e.target.value))}>
                    <option value={1}>1 · always dies</option><option value={2}>2 · low</option><option value={3}>3 · medium</option><option value={4}>4 · resistant</option>
                  </select>
                </div>
              </div>
              <FateChart fire={res.fate.fire} wind={res.fate.windthrow} />
              <div className="src">Fire mortality: FORMIND fire module (Busing &amp; Solomon 2006), severity from dNBR (0.10 → 0, 0.66 → 1, our proposed link). Burned share: IPCC combustion factor 0.32. Decay: FORMIND carbon cycle (Sato et al. 2007) at AET 1,300 mm (wet tropical lowland; the carbon flow uses the site's own climate); soil turnover assumed.</div>
            </div>
          )}
        </div>
      </div>

      <div className="tl-grid2">
        <div className="card card-pad">
          <h3>The equations</h3>
          <table className="tl-tbl eq"><tbody>{(ref?.equations || []).map((e, i) => (
            <tr key={i}><td>{e.step}</td><td><code>{e.eq}</code></td><td className="muted">{e.src}</td></tr>
          ))}</tbody></table>
        </div>
        <div className="card card-pad">
          <h3><FlaskConical size={17} /> Evidence</h3>
          <h5 className="tl-h5">Crown segmentation, synthetic forests with known trees</h5>
          {bench ? (
            <table className="tl-tbl"><thead><tr><th>Trees/ha</th><th>Precision</th><th>Recall</th><th>F1</th><th>Crown Ø MAE</th><th>Bias</th></tr></thead>
              <tbody>{bench.rows.map((r) => <tr key={r.trees_per_ha}><td>{r.trees_per_ha}</td><td>{r.precision}</td><td>{r.recall}</td><td><b>{r.f1}</b></td><td>{r.cd_mae_m} m</td><td>{r.cd_bias_m} m</td></tr>)}</tbody></table>
          ) : <p className="tl-note">Run <code>make train-allometry</code> to produce the benchmark.</p>}
          <p className="tl-note">Checks the Dalponte &amp; Coomes (2016) implementation, not field accuracy: validate against crowns on NusaCarbon drone lidar.</p>

          <h5 className="tl-h5">Crown + height → stem diameter on measured trees (Bueno et al. 2022 design)</h5>
          {mc ? (
            <>
              <table className="tl-tbl"><thead><tr><th>Model</th><th>R²</th><th>RMSE</th><th>MAE</th><th>MAPE</th><th>Biomass bias</th></tr></thead>
                <tbody>{mc.rows.map((r) => (
                  <tr key={r.model} className={r.model === ref?.ml?.name ? 'on' : ''}><td>{r.model}</td><td>{r.test.r2}</td><td>{r.test.rmse_cm} cm</td><td>{r.test.mae_cm} cm</td><td>{r.test.mape_pct} %</td><td>{r.test.agb_bias_pct > 0 ? '+' : ''}{r.test.agb_bias_pct} %</td></tr>
                ))}</tbody></table>
              <p className="tl-note">Test set: {mc.n_test.toLocaleString()} trees in {mc.test_cells} held-out site cells ({mc.region}). {mc.data}. Highlighted: the model the app uses.</p>
            </>
          ) : (
            <p className="tl-note">Not trained yet. Download <a href="https://zenodo.org/records/6637599" target="_blank" rel="noreferrer">Tallo.csv</a> (49 MB, 498,838 measured trees) into your Downloads folder, then run <code>make train-allometry</code>. It compares regression, ANN, SVM and random forest against the published Jucker and FORMIND equations, on sites the models never saw.</p>
          )}
        </div>
      </div>
    </div>
  )
}
