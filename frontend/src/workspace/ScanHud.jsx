import { useEffect, useState } from 'react'
import { Check, Cpu, X } from 'lucide-react'
import { Spinner } from '../components/ui'

/* Narrates the detection while the models run, then reports what they found. */
export default function ScanHud({ detecting, detection, types, typesBusy, change, changeBusy, cnn, cnnBusy, onExplain, onClose }) {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (!detecting) return
    setI(0)
    const t = setInterval(() => setI((x) => Math.min(x + 1, 3)), 750)
    return () => clearInterval(t)
  }, [detecting])

  const m = detection?.model
  const g = detection?.green
  const pending = [
    'Collecting Sentinel-2 scenes over the area',
    'Dynamic World network · scoring every 10 m pixel (9-class softmax)',
    'Temporal mode across scenes · grouping into green / not green',
    'Vectorising connected green pixels into units',
  ]
  const fmtT = (t) => (t >= 1e6 ? (t / 1e6).toFixed(2) + ' Mt' : t >= 1e3 ? (t / 1e3).toFixed(1) + ' kt' : Math.round(t) + ' t')
  const lines = detecting
    ? pending.map((l, k) => ({ l, s: k < i ? 'done' : k === i ? 'run' : 'wait' }))
    : [
        { l: `${m?.images ?? detection?.n_dynamic_world ?? '—'} Sentinel-2 scenes scored by Dynamic World`, s: 'done' },
        { l: `Model confidence ${m?.top1 != null ? Math.round(m.top1 * 100) + '%' : '—'} (mean top-1 probability)`, s: 'done' },
        { l: `${g?.units ?? 0} green units detected · ${Math.round(g?.area_ha || 0).toLocaleString()} ha (${g?.pct ?? 0}%)`, s: 'done', b: true },
        typesBusy
          ? { l: 'Classifying plantation type · oil palm CNN, commodity models, natural-forest transformer', s: 'run' }
          : types?.dominant
            ? { l: `Detected: mostly ${types.dominant.label.toLowerCase()} (${types.dominant.pct}%)${types.types.length > 1 ? ` + ${types.types.length - 1} other type${types.types.length > 2 ? 's' : ''}` : ''}`, s: 'done', b: true }
            : null,
        changeBusy
          ? { l: 'Comparing before vs after · dNDVI, dNBR, water index, radar, RADD alerts', s: 'run' }
          : change
            ? { l: change.affected.area_ha > 0
                ? `Changed: ${change.headline} · ${fmtT(change.affected.co2e_t)} CO₂e in affected parts`
                : 'Before vs after: no affected land above the thresholds', s: 'done', b: true, chg: true }
            : null,
        cnnBusy
          ? { l: 'U-Net CNN · 21 convolution layers reading 14 bands per pixel', s: 'run' }
          : cnn
            ? { l: `U-Net CNN (${(cnn.variant || '').replace('_', ' ').toUpperCase()}): agrees with Dynamic World on ${cnn.agreement_dw_pct}% of pixels · ${cnn.timing?.inference_ms_per_tile} ms per tile`, s: 'done', b: true, cnn: true }
            : null,
      ].filter(Boolean)

  return (
    <div className="scan-hud">
      <div className="sh-head"><Cpu size={14} /><b>{detecting ? 'AI detection running' : changeBusy ? 'Comparing before and after' : cnnBusy ? 'CNN running' : 'AI detection complete'}</b>
        {!detecting && !changeBusy && !cnnBusy && <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={14} /></button>}</div>
      <ul>
        {lines.map((x, k) => (
          <li key={k} className={x.s + (x.b ? ' b' : '') + (x.chg ? ' chg' : '') + (x.cnn ? ' cnnl' : '')}>
            <span className="ic">{x.s === 'done' ? <Check size={12} /> : x.s === 'run' ? <Spinner /> : <i />}</span>{x.l}
          </li>
        ))}
      </ul>
      <button className="sh-btn" onClick={onExplain}>How did the AI detect this? →</button>
    </div>
  )
}
