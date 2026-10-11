import { useEffect, useState } from 'react'
import { get } from '../../api'
import { Spinner } from '../ui'

/* The U-Net, drawn as a U: encoder down the left, bottleneck at the bottom, decoder up the right,
   skip connections across. Block height = spatial size, width = channels. */
function UDiagram({ arch, live }) {
  const st = arch?.stages || []
  if (st.length < 11) return null
  const enc = st.slice(1, 5), bot = st[5], dec = st.slice(6, 9), heads = st.slice(9)   // dec: Decoder 3 (deep) → Decoder 1 (top)
  const W = 980, H = 360
  const bw = (c) => 10 + Math.log2(Math.max(c, 1)) * 4.5
  const bh = (s) => 24 + Math.log2(Math.max(s, 1)) * 12
  const yOf = (i) => 24 + i * 52
  const xs = [64, 168, 272, 376], xb = 482, xd = [588, 688, 788]
  const pos = [
    ...enc.map((s, i) => ({ s, x: xs[i], y: yOf(i), kind: 'enc' })),
    { s: bot, x: xb, y: yOf(3) + 26, kind: 'bot' },
    ...dec.map((s, i) => ({ s, x: xd[i], y: yOf(2 - i), kind: 'dec' })),
  ]
  const centre = (b) => [b.x + bw(b.s.shape[0]) * 0.85, b.y + bh(b.s.shape[1]) / 2]
  const blk = (b, k) => {
    const [c, sz] = [b.s.shape[0], b.s.shape[1]]
    const w = bw(c), h = bh(sz)
    return (
      <g key={k} className={'cnn-blk ' + b.kind} style={{ animationDelay: `${k * 0.12}s` }}>
        {[0, 1, 2].map((j) => <rect key={j} x={b.x + j * (w * 0.35)} y={b.y - j * 3} width={w} height={h} rx={3} opacity={1 - j * 0.25} />)}
        <text x={b.x + w * 0.85} y={b.y + h + 14} textAnchor="middle" className="t1">{b.s.name}</text>
        <text x={b.x + w * 0.85} y={b.y + h + 27} textAnchor="middle" className="t2">{c} × {sz}²</text>
      </g>
    )
  }
  const pts = pos.map(centre)
  const top = pos[pos.length - 1]
  const [tx, ty] = [top.x + bw(top.s.shape[0]) * 1.7, top.y + bh(top.s.shape[1]) / 2]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={'cnn-svg' + (live ? ' live' : '')}>
      <defs><marker id="cnna" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" className="cnn-arrowhead" /></marker></defs>
      {[0, 1, 2].map((i) => {
        const e = pos[i], d = pos[7 - i]
        const y = e.y + 10
        return (
          <g key={'sk' + i}>
            <line x1={e.x + bw(e.s.shape[0]) * 1.75} y1={y} x2={d.x - 4} y2={y} className="cnn-skip" markerEnd="url(#cnna)" />
            <text x={(e.x + d.x) / 2 + 30} y={y - 5} className="cnn-skt" textAnchor="middle">skip connection · concat</text>
          </g>
        )
      })}
      <polyline points={pts.map((q) => q.join(',')).join(' ')} className="cnn-flow" />
      <g className="cnn-in"><rect x={18} y={yOf(0)} width={22} height={bh(128)} rx={3} /><text x={29} y={yOf(0) + bh(128) + 14} textAnchor="middle" className="t2">input</text><text x={29} y={yOf(0) + bh(128) + 27} textAnchor="middle" className="t2">14 × 128²</text></g>
      <line x1={42} y1={yOf(0) + bh(128) / 2} x2={62} y2={yOf(0) + bh(128) / 2} className="cnn-skip solid" markerEnd="url(#cnna)" />
      {pos.map(blk)}
      {heads.map((h, i) => (
        <g key={h.name} className="cnn-head" transform={`translate(${876}, ${yOf(0) - 6 + i * 82})`}>
          <rect width={96} height={62} rx={8} />
          <text x={48} y={22} textAnchor="middle" className="t1">{i === 0 ? 'Land cover' : 'Biomass'}</text>
          <text x={48} y={37} textAnchor="middle" className="t2">{i === 0 ? '9 classes · softmax' : 'Mg/ha · softplus'}</text>
          <text x={48} y={51} textAnchor="middle" className="t2">Conv 1×1</text>
        </g>
      ))}
      <line x1={tx} y1={ty} x2={874} y2={yOf(0) + 24} className="cnn-skip solid" markerEnd="url(#cnna)" />
      <line x1={tx} y1={ty} x2={874} y2={yOf(0) + 106} className="cnn-skip solid" markerEnd="url(#cnna)" />
      <text x={W / 2} y={H - 8} textAnchor="middle" className="t2">Each block: 2 × (Conv 3×3 → BatchNorm → ReLU) · MaxPool ×2 going down · nearest upsample ×2 going up · Conv-BN-ReLU fused for INT8</text>
    </svg>
  )
}

const p = (v) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`)
const f = (v, d = 2) => (v == null ? '—' : Number(v).toFixed(d))

export default function CnnView({ cnn }) {
  const [s, setS] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => { get('/api/cnn').then(setS).catch((e) => setErr(e.message)) }, [])
  if (err) return <div className="ai-lead">Could not read the CNN status: {err}</div>
  if (!s) return <div className="ai-lead"><Spinner /> Loading the network…</div>
  const a = s.architecture, m = s.metrics, t = m?.test || m?.val, q = s.quantization?.rows || []
  const maxSize = Math.max(...q.map((r) => r.size_mb || 0), 1), maxLat = Math.max(...q.map((r) => r.latency_ms_1thread || 0), 1)
  return (
    <div className="cnn">
      <p className="ai-lead">A <b>U-Net convolutional network</b> we train ourselves on Indonesian satellite patches. It reads 14 bands per 10 m pixel
        (10 Sentinel-2 bands, NDVI, NDWI and Sentinel-1 radar, which sees through cloud and smoke) and predicts two things for every pixel at once:
        the land-cover class (taught by Dynamic World labels) and above-ground biomass (taught by GEDI lidar footprints). Accuracy is measured on
        regions it never saw. The same network is then <b>quantized</b> (FP32 → FP16 → INT8) to measure what precision costs in accuracy and in tonnes of CO₂e.</p>
      <div className="cnn-stats">
        <div><b>{(a.params / 1e6).toFixed(2)}M</b><span>parameters</span></div>
        <div><b>{a.conv_layers}</b><span>convolution layers</span></div>
        <div><b>14 → 9 + 1</b><span>bands in → classes + biomass out</span></div>
        <div><b>{s.trained ? (s.variant || 'fp32').replace('_', ' ').toUpperCase() : '—'}</b><span>{s.trained ? 'precision used in the app' : 'not trained yet'}</span></div>
      </div>
      <UDiagram arch={a} live={!!cnn} />

      {!s.trained && (
        <div className="cnn-todo">
          <b>The network is built but not trained on your machine yet.</b>
          <ol>
            {!s.torch_installed && <li><code>bash setup-ml.sh</code> installs PyTorch 2.9.1 (uses the Apple GPU when available).</li>}
            <li><code>bash train-cnn.sh</code> downloads ~420 labelled patches from Earth Engine, trains for 40 epochs, tests on Papua (unseen) and runs the quantization study.</li>
            <li>Restart the app. The CNN then runs after every detection and in every analysis.</li>
          </ol>
        </div>
      )}

      {cnn && (
        <div className="cnn-now">
          <h4>On this area {cnn.simulated && <em>simulated</em>}</h4>
          <div className="cnn-kpis">
            <div><span>Agrees with Dynamic World</span><b>{cnn.agreement_dw_pct ?? '—'}%</b></div>
            <div><span>Mean confidence</span><b>{p(cnn.mean_confidence)}</b></div>
            <div><span>Biomass on green</span><b>{cnn.agbd_mean ?? '—'} <em>Mg/ha</em></b></div>
            <div><span>Inference</span><b>{cnn.timing?.inference_ms_per_tile} <em>ms / tile</em></b></div>
          </div>
        </div>
      )}

      {t && (
        <div className="cnn-grid">
          <div className="cnn-card">
            <h4>Accuracy on unseen land {s.simulated && <em>simulated</em>}</h4>
            <div className="cnn-kpis">
              <div><span>Overall accuracy</span><b>{p(t.overall_accuracy)}</b></div>
              <div><span>Mean IoU</span><b>{p(t.miou)}</b></div>
              <div><span>Cohen's κ</span><b>{f(t.kappa, 3)}</b></div>
              <div><span>Biomass RMSE</span><b>{f(t.agbd_rmse, 1)} <em>Mg/ha</em></b></div>
              <div><span>Biomass R²</span><b>{f(t.agbd_r2, 2)}</b></div>
              <div><span>GEDI pixels tested</span><b>{t.agbd_n?.toLocaleString() ?? '—'}</b></div>
            </div>
            <h5>F1 per class</h5>
            {(t.per_class || []).filter((c) => c.f1 != null).map((c, i) => (
              <div key={c.class} className="cnn-f1"><span>{c.class.replace(/_/g, ' ')}</span><i><b style={{ width: `${c.f1 * 100}%`, background: s.class_colors?.[s.classes.indexOf(c.class)] }} /></i><em>{f(c.f1, 2)}</em></div>
            ))}
          </div>
          {q.length > 0 && (
            <div className="cnn-card">
              <h4>Quantization study {s.simulated && <em>simulated</em>}</h4>
              <table className="cnn-q">
                <thead><tr><th>Variant</th><th>Size</th><th>Latency</th><th>mIoU</th><th>RMSE</th><th>ΔCO₂e</th></tr></thead>
                <tbody>{q.map((r) => (
                  <tr key={r.variant} className={r.variant === s.variant ? 'on' : ''}>
                    <td><b>{r.variant.replace('_', ' ')}</b><small>{r.dtype}</small></td>
                    <td><i className="bar"><b style={{ width: `${(100 * r.size_mb) / maxSize}%` }} /></i>{f(r.size_mb, 1)} MB{r.size_x && r.size_x !== 1 ? <small>{r.size_x}× smaller</small> : null}</td>
                    <td><i className="bar lat"><b style={{ width: `${(100 * (r.latency_ms_1thread || 0)) / maxLat}%` }} /></i>{r.latency_ms_1thread != null ? `${f(r.latency_ms_1thread, 1)} ms` : '—'}{r.device && r.device !== 'cpu' ? <small>{r.device.toUpperCase()}</small> : r.speedup_x && r.speedup_x !== 1 ? <small>{r.speedup_x}× faster</small> : null}</td>
                    <td>{f(r.miou, 3)}{r.d_miou ? <small className={r.d_miou < 0 ? 'neg' : ''}>{r.d_miou > 0 ? '+' : ''}{f(r.d_miou, 3)}</small> : null}</td>
                    <td>{f(r.agbd_rmse, 1)}</td>
                    <td>{r.d_co2e_pct != null ? `${r.d_co2e_pct > 0 ? '+' : ''}${f(r.d_co2e_pct, 2)}%` : '—'}</td>
                  </tr>
                ))}</tbody>
              </table>
              <p className="cnn-note">Latency: one 128 × 128 patch on one CPU thread (median of 20). ΔCO₂e: change in the carbon the variant assigns to 1,000 ha of predicted tree cover, versus FP32. Dynamic INT8 leaves a convolutional network almost unchanged because PyTorch only converts Linear layers that way; static INT8 converts every convolution.</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
