import { useEffect, useMemo, useState } from 'react'
import { X, Cpu, Network, ScanSearch, TreePine, Boxes, Activity, Brain } from 'lucide-react'
import { SOURCES, MODELS, OUTPUTS, KIND, stateOf } from './models'
import DetectionView from './DetectionView'
import CnnView from './CnnView'

/* ---------- the button that sits in the top bars */
export function AILiveButton({ onClick, busy, label = 'AI Live' }) {
  return (
    <button className={'ai-btn' + (busy ? ' busy' : '')} onClick={onClick} title="See how the machine-learning models work, live">
      <span className="ai-dot" /><Cpu size={14} /> {label}
    </button>
  )
}

/* ---------- pipeline diagram */
const W = 1040, H = 470
function layout() {
  const src = SOURCES.map((s, i) => ({ ...s, x: 14, y: 26 + i * 72, w: 158, h: 54 }))
  const ee = { id: 'ee', x: 226, y: 96, w: 150, h: 278 }
  const mod = MODELS.map((m, i) => ({ ...m, x: 432, y: 14 + i * 56, w: 206, h: 46 }))
  const out = OUTPUTS.map((o, i) => ({ ...o, x: 700, y: 46 + i * 80, w: 176, h: 54 }))
  const db = { id: 'db', x: 930, y: 176, w: 98, h: 118 }
  return { src, ee, mod, out, db }
}
const curve = (x1, y1, x2, y2) => { const m = (x1 + x2) / 2; return `M${x1},${y1} C${m},${y1} ${m},${y2} ${x2},${y2}` }

function Pipeline({ job, run }) {
  const L = useMemo(layout, [])
  const anyRun = job?.status === 'running'
  const st = (steps) => stateOf(steps, job, run)
  const eeState = anyRun ? 'run' : job || run ? 'done' : 'demo'
  const cells = useMemo(() => Array.from({ length: 48 }, (_, i) => ({ i, d: (i * 37) % 23 / 10 })), [])
  const edge = (d, s, key) => <path key={key} d={d} className={'pl-edge ' + s} />
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pl-svg">
      <defs>
        <linearGradient id="plg" x1="0" x2="1"><stop offset="0" stopColor="#3ee0a1" stopOpacity=".05" /><stop offset="1" stopColor="#3ee0a1" stopOpacity=".22" /></linearGradient>
      </defs>
      {L.src.map((s) => edge(curve(s.x + s.w, s.y + s.h / 2, L.ee.x, L.ee.y + 30 + (s.y / H) * (L.ee.h - 60)), st(s.steps), 'e' + s.id))}
      {L.mod.map((m) => edge(curve(L.ee.x + L.ee.w, L.ee.y + 30 + (m.y / H) * (L.ee.h - 60), m.x, m.y + m.h / 2), st(m.steps), 'm' + m.id))}
      {L.out.flatMap((o) => o.from.map((f) => { const m = L.mod.find((x) => x.id === f); return edge(curve(m.x + m.w, m.y + m.h / 2, o.x, o.y + o.h / 2), st(o.steps), o.id + f) }))}
      {L.out.map((o) => edge(curve(o.x + o.w, o.y + o.h / 2, L.db.x, L.db.y + L.db.h / 2), st(['save', ...o.steps]), 'd' + o.id))}

      {L.src.map((s) => (
        <g key={s.id} className={'pl-node src ' + st(s.steps)} transform={`translate(${s.x},${s.y})`}>
          <rect width={s.w} height={s.h} rx="11" />
          <text x="12" y="22" className="t">{s.label}</text>
          <text x="12" y="39" className="s">{s.sub}</text>
        </g>
      ))}
      <g className={'pl-node ee ' + eeState} transform={`translate(${L.ee.x},${L.ee.y})`}>
        <rect width={L.ee.w} height={L.ee.h} rx="14" />
        <text x="14" y="24" className="t">Earth Engine</text>
        <text x="14" y="41" className="s">distributed tile workers</text>
        {cells.map((c) => <rect key={c.i} className="cell" x={14 + (c.i % 6) * 21} y={58 + Math.floor(c.i / 6) * 21} width="16" height="16" rx="3" style={{ animationDelay: `${c.d}s` }} />)}
        <text x="14" y={L.ee.h - 14} className="s">thousands of machines · tileScale 16</text>
      </g>
      {L.mod.map((m) => (
        <g key={m.id} className={'pl-node mod ' + st(m.steps) + (m.id === 'rf' ? ' ours' : '')} transform={`translate(${m.x},${m.y})`}>
          <rect width={m.w} height={m.h} rx="10" />
          <text x="12" y="20" className="t">{m.label}</text>
          <text x="12" y="36" className="s">{m.short}</text>
          <g transform={`translate(${m.w - 46},9)`}><rect className="badge" width="38" height="16" rx="5" /><text x="19" y="12" className="b">{m.kind}</text></g>
        </g>
      ))}
      {L.out.map((o) => (
        <g key={o.id} className={'pl-node out ' + st(o.steps)} transform={`translate(${o.x},${o.y})`}>
          <rect width={o.w} height={o.h} rx="11" />
          <text x="12" y="32" className="t">{o.label}</text>
        </g>
      ))}
      <g className={'pl-node db ' + st(['save'])} transform={`translate(${L.db.x},${L.db.y})`}>
        <rect width={L.db.w} height={L.db.h} rx="14" />
        <ellipse cx={L.db.w / 2} cy="30" rx="26" ry="8" className="cyl" /><path d={`M${L.db.w / 2 - 26},30 v36 a26,8 0 0,0 52,0 v-36`} className="cyl" />
        <text x={L.db.w / 2} y="92" className="t" textAnchor="middle">Cloud DB</text>
        <text x={L.db.w / 2} y="107" className="s" textAnchor="middle">runs + provenance</text>
      </g>
    </svg>
  )
}

/* ---------- parallel execution timeline */
function Timeline({ job, run }) {
  const steps = (job?.steps || run?.results?.execution?.steps || []).filter((s) => s.key !== 'save')
  const [, tick] = useState(0)
  useEffect(() => { if (job?.status !== 'running') return; const t = setInterval(() => tick((x) => x + 1), 250); return () => clearInterval(t) }, [job?.status])
  if (!steps.length) return <div className="ai-empty">Run an analysis and this view shows, live, which step runs on which worker and for how long.</div>
  const now = job?.status === 'running' ? (Date.now() / 1000 - job.started_at) : null
  const end = (s) => (s.seconds != null ? s.start_s + s.seconds : now != null && s.start_s != null ? now : s.start_s)
  const tmax = Math.max(1, ...steps.filter((s) => s.start_s != null).map(end))
  const workers = [...new Set(steps.map((s) => s.worker).filter(Boolean))]
  const hue = (w) => ['#3ee0a1', '#6eb4ff', '#f2c14e', '#ff8a6b', '#c792ea', '#5fd4d0', '#9bc53d'][Math.max(0, workers.indexOf(w)) % 7]
  return (
    <div className="tl">
      <div className="tl-head"><span>Step</span><span>Worker</span><span className="axis">{[0, .25, .5, .75, 1].map((f) => <i key={f} style={{ left: `${f * 100}%` }}>{(tmax * f).toFixed(1)}s</i>)}</span></div>
      {steps.map((s) => (
        <div key={s.key} className={'tl-row ' + s.status}>
          <span className="lbl">{s.label}<small>{s.detail || (s.status === 'pending' ? 'waiting' : s.status === 'running' ? 'running…' : '')}</small></span>
          <span className="wk" style={{ color: s.worker ? hue(s.worker) : undefined }}>{s.worker ? (s.worker.startsWith('ee-worker_') ? 'worker ' + s.worker.slice(10) : 'coordinator') : '—'}</span>
          <span className="lane">{s.start_s != null && <b style={{ left: `${(100 * s.start_s) / tmax}%`, width: `${Math.max(0.6, (100 * (end(s) - s.start_s)) / tmax)}%`, background: hue(s.worker) }} />}</span>
        </div>
      ))}
      <p className="ai-note">Land cover runs first (everything depends on it); then biomass, plantation type, the Random Forest, time series, disturbance and soil run <b>in parallel on {workers.filter((w) => w.startsWith('ee')).length || 6} worker threads</b>, each fanning out across Earth Engine's distributed tile workers. Carbon is computed when all of them return.</p>
    </div>
  )
}

/* ---------- Random Forest */
function Scatter({ pts }) {
  const S = 260, P = 34
  const mx = Math.max(50, ...pts.flatMap((p) => [p.y, p.p])) * 1.05
  const sx = (v) => P + (v / mx) * (S - P - 8), sy = (v) => S - P - (v / mx) * (S - P - 8)
  const ticks = [0, .25, .5, .75, 1].map((f) => Math.round(mx * f / 10) * 10)
  return (
    <svg viewBox={`0 0 ${S} ${S}`} className="rf-scatter">
      {ticks.map((t) => <g key={t}><line x1={P} x2={S - 8} y1={sy(t)} y2={sy(t)} className="grid" /><text x={P - 5} y={sy(t) + 3} textAnchor="end">{t}</text><text x={sx(t)} y={S - P + 14} textAnchor="middle">{t}</text></g>)}
      <line x1={sx(0)} y1={sy(0)} x2={sx(mx)} y2={sy(mx)} className="one" />
      {pts.map((p, i) => <circle key={i} cx={sx(p.y)} cy={sy(p.p)} r="2.6" style={{ animationDelay: `${i * 4}ms` }} />)}
      <text x={S / 2 + 10} y={S - 4} textAnchor="middle" className="ax">GEDI measured AGBD (Mg/ha)</text>
      <text transform={`translate(10,${S / 2 - 10}) rotate(-90)`} textAnchor="middle" className="ax">Predicted</text>
    </svg>
  )
}

function RandomForest({ run, job }) {
  const ml = run?.results?.ml
  const running = job?.steps?.find((s) => s.key === 'model')?.status === 'running'
  if (running) return <div className="ai-empty"><span className="ai-spin" /> Training 120 decision trees on GEDI footprints in Earth Engine…</div>
  if (!ml) return <div className="ai-empty">Run an analysis: a Random Forest is trained live on the GEDI lidar footprints in and around the project, tested on footprints it never saw, then used to predict biomass on every green pixel.</div>
  if (!ml.ok) return <div className="ai-empty">{ml.reason}</div>
  const m = ml.metrics
  return (
    <div className="rf">
      <div className="rf-kpis">
        <div><span>R² (held-out)</span><b>{m.r2}</b><small>share of biomass variance explained</small></div>
        <div><span>RMSE</span><b>{m.rmse}<em> Mg/ha</em></b><small>{m.rel_rmse_pct}% of mean {m.mean_obs}</small></div>
        <div><span>Bias</span><b>{m.bias > 0 ? '+' : ''}{m.bias}<em> Mg/ha</em></b><small>predicted − measured</small></div>
        <div><span>Footprints</span><b>{ml.n_train}<em> / {ml.n_test}</em></b><small>train / test (never seen)</small></div>
      </div>
      <div className="rf-grid">
        <div className="rf-card"><h6>Predicted vs measured · test set</h6><Scatter pts={ml.scatter} /><p className="ai-note">Each dot is a GEDI footprint held back from training. On the diagonal = perfect prediction.</p></div>
        <div className="rf-card"><h6>What the model looks at · feature importance</h6>
          {ml.importance.map((f, i) => (
            <div key={f.key} className="imp"><span>{f.label}</span><i><b style={{ width: `${(100 * f.value) / ml.importance[0].value}%`, animationDelay: `${i * 40}ms` }} /></i><em>{f.value}%</em></div>
          ))}
        </div>
        <div className="rf-card"><h6>How it was trained</h6>
          <ol className="rf-steps">
            <li><b>Labels</b> · {ml.n_train + ml.n_test} GEDI L4A footprints (quality-filtered) in the {ml.training_region}</li>
            <li><b>Features</b> · {ml.features.length} per pixel: Sentinel-2 bands and indices, Sentinel-1 radar, terrain, canopy height, Dynamic World tree probability ({ml.image_window.start} → {ml.image_window.end})</li>
            <li><b>Sample</b> · stratified by land-cover class, up to {ml.hyper.per_class} per class, 25 m</li>
            <li><b>Split</b> · {Math.round((1 - ml.hyper.test_share) * 100)}/{Math.round(ml.hyper.test_share * 100)} random, seed {ml.hyper.seed}</li>
            <li><b>Train</b> · {ml.hyper.trees} trees, min leaf {ml.hyper.min_leaf}, bagging {ml.hyper.bag}, in Earth Engine</li>
            <li><b>Test</b> · R² {m.r2}, RMSE {m.rmse} Mg/ha on unseen footprints</li>
            <li><b>Predict</b> · biomass on every green pixel → {ml.co2e_t ? `${Math.round(ml.co2e_t).toLocaleString()} tCO₂e` : '—'} (cross-check)</li>
          </ol>
          {ml.classes?.length > 0 && (
            <table className="rf-cls"><tbody>
              <tr><td></td><td>Predicted AGBD</td><td>Area</td></tr>
              {ml.classes.map((c) => <tr key={c.key}><td style={{ textTransform: 'capitalize' }}>{c.key === 'vegetated' ? 'vegetation' : c.key}</td><td>{c.agbd_pred} ± {c.agbd_sd}</td><td>{Math.round(c.area_ha).toLocaleString()} ha</td></tr>)}
            </tbody></table>
          )}
        </div>
      </div>
    </div>
  )
}

function ModelCards({ job, run }) {
  return (
    <div className="mc-grid">
      {MODELS.map((m) => (
        <div key={m.id} className={'mc ' + stateOf(m.steps, job, run) + (m.id === 'rf' ? ' ours' : '')}>
          <div className="mc-top"><b>{m.label}</b><span className={'mc-kind k-' + m.kind}>{KIND[m.kind]}</span></div>
          <p className="arch">{m.arch}</p>
          <dl><dt>In</dt><dd>{m.input}</dd><dt>Out</dt><dd>{m.output}</dd><dt>Role</dt><dd>{m.use}</dd></dl>
          <small>{m.cite}</small>
        </div>
      ))}
    </div>
  )
}

const TABS = [['pipeline', 'Pipeline', Network], ['run', 'Live execution', Activity], ['detect', 'Green detection', ScanSearch], ['cnn', 'CNN · U-Net', Brain], ['rf', 'Random Forest', TreePine], ['models', 'Models', Boxes]]

export default function AILiveModal({ onClose, job, run, detection, types, cnn, initial = 'pipeline' }) {
  const [tab, setTab] = useState(initial)
  useEffect(() => { const k = (e) => e.key === 'Escape' && onClose(); window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [onClose])
  const running = job?.status === 'running'
  const det = detection || run?.results?.landcover
  const typ = types || run?.results?.plantation
  const status = running ? `Analysis running · ${Math.round(job.elapsed || 0)}s` : run ? 'Showing the latest run' : detection ? 'Showing the latest detection' : 'No run yet · showing the architecture'
  return (
    <div className="ai-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="ai-modal">
        <header>
          <div className="ai-title"><span className={'ai-dot' + (running ? ' on' : '')} /><div><h2>How the AI works <span>live</span></h2><p>{status}</p></div></div>
          <nav>{TABS.map(([k, l, Ic]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}><Ic size={14} /> {l}</button>)}</nav>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </header>
        <div className="ai-body">
          {tab === 'pipeline' && (
            <>
              <p className="ai-lead">Six satellite and lidar sources flow through Google Earth Engine's distributed workers into <b>eight models</b>: seven published, pre-trained models and one Random Forest we <b>train live for every project</b>. Their outputs combine into green units, plantation type, a biomass map and carbon with a 90% confidence interval, saved with full provenance.</p>
              <Pipeline job={job} run={run} />
              <div className="pl-legend"><span><i className="run" />running now</span><span><i className="done" />finished</span><span><i className="idle" />waiting</span><span><i className="ours" />trained by NusaCarbon</span></div>
            </>
          )}
          {tab === 'run' && <Timeline job={job} run={run} />}
          {tab === 'detect' && <DetectionView detection={det} types={typ} />}
          {tab === 'cnn' && <CnnView cnn={cnn || run?.results?.cnn} />}
          {tab === 'rf' && <RandomForest run={running ? null : run} job={job} />}
          {tab === 'models' && <ModelCards job={job} run={run} />}
        </div>
      </div>
    </div>
  )
}
