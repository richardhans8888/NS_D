import { Brain, Eye, EyeOff } from 'lucide-react'
import { Spinner } from '../components/ui'
import { num } from '../format'
import { co2 } from './ChangeCard'

/* U-Net CNN cross-check: its land cover vs Dynamic World, its biomass vs GEDI, and how fast it ran. */
export default function CnnCard({ cnn, info, busy, error, on, onToggle, onExplain, full = false }) {
  if (!cnn && !busy && !error && !info) return null
  const notTrained = info && !info.trained && !cnn
  const cls = (cnn?.classes || []).filter((c) => c.pct > 0.2)
  const q = cnn?.quantization || info?.quantization?.rows
  const qs = q?.find((r) => r.variant === (cnn?.variant || info?.variant))
  return (
    <div className="pcard2 cnn-card2">
      <div className="head"><h4><Brain />CNN cross-check <span className="cnn-tag">U-Net</span></h4>{busy && <Spinner />}</div>
      {notTrained && (
        <div className="chg-busy">The convolutional network is installed in the app but not trained on your machine yet. Run <code>bash setup-ml.sh</code>, then <code>bash train-cnn.sh</code>. <button className="btn-plain" onClick={onExplain}>See the network →</button></div>
      )}
      {busy && !cnn && <div className="chg-busy">Running the U-Net on every 10 m pixel: 14 bands in, land cover and biomass out…</div>}
      {error && !cnn && <div className="chg-busy">CNN unavailable: {error}</div>}
      {cnn && (
        <>
          <div className="stackbar" style={{ marginTop: 10 }}>{cls.map((c) => <i key={c.key} style={{ width: c.pct + '%', background: c.color }} title={`${c.label} ${c.pct}%`} />)}</div>
          <div className="cnn-legend">{cls.slice(0, full ? 9 : 5).map((c) => <span key={c.key}><i style={{ background: c.color }} />{c.label} <b>{c.pct}%</b></span>)}</div>
          <div className="chg-kpi">
            <div><span>Agrees with Dynamic World</span><b className="num" style={{ color: 'var(--brand)' }}>{cnn.agreement_dw_pct ?? '—'}<em>%</em></b><small>pixel by pixel · confidence {cnn.mean_confidence != null ? Math.round(cnn.mean_confidence * 100) + '%' : '—'}</small></div>
            <div><span>CNN biomass on green</span><b className="num" style={{ color: 'var(--brand)' }}>{cnn.agbd_mean ?? '—'} <em>Mg/ha</em></b><small>{cnn.co2e_t != null ? `${co2(cnn.co2e_t)} CO₂e` : ''}{cnn.gedi_check ? ` · vs GEDI RMSE ${cnn.gedi_check.rmse}` : ''}</small></div>
          </div>
          <div className="cnn-meta">
            <span>{(cnn.variant || '').replace('_', ' ').toUpperCase()}</span>
            <span>{cnn.timing?.inference_ms_per_tile} ms / 256² tile</span>
            <span>{cnn.mode}</span>
            {qs?.size_x > 1 && <span>{qs.size_x}× smaller than FP32</span>}
            {cnn.architecture && <span>{(cnn.architecture.params / 1e6).toFixed(1)}M params · {cnn.architecture.conv_layers} conv</span>}
          </div>
          {full && cnn.test_metrics && (
            <div className="cnn-meta"><span>Unseen-region test: OA {Math.round((cnn.test_metrics.overall_accuracy || 0) * 100)}%</span><span>mIoU {cnn.test_metrics.miou}</span><span>κ {cnn.test_metrics.kappa}</span><span>RMSE {cnn.test_metrics.agbd_rmse} Mg/ha</span></div>
          )}
          <div className="chg-views">
            {cnn.overlays?.length > 0 && <button className={on ? 'on' : ''} onClick={onToggle}>{on ? <Eye size={12} /> : <EyeOff size={12} />} CNN map</button>}
            <button onClick={onExplain}><Brain size={12} /> How the CNN works</button>
          </div>
          <div className="src">Multi-task U-Net (Ronneberger et al. 2015) trained by NusaCarbon on Sentinel-2/1 · labels Dynamic World, biomass GEDI L4A · {num(cnn.pixels)} pixels{cnn.simulated ? ' · simulated' : ''}</div>
        </>
      )}
    </div>
  )
}
