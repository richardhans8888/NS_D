import { useEffect, useMemo, useState } from 'react'

const DW_COLORS = { water: '#419bdf', trees: '#397d49', grass: '#88b053', flooded_vegetation: '#7a87c6', crops: '#e49635',
  shrub_and_scrub: '#dfc35a', built: '#c4281b', bare: '#a59b8f', snow_and_ice: '#b39fe1' }

/* Illustration: a patch of 10 m pixels being scored by the segmentation network, drawn from this area's average probabilities. */
function PixelScan({ probs }) {
  const C = 22, R = 12
  const cells = useMemo(() => {
    let seed = 7
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647 }
    const ps = probs.filter((p) => p.p > 0)
    const tot = ps.reduce((s, p) => s + p.p, 0) || 1
    return Array.from({ length: C * R }, (_, i) => {
      // spatially clustered: blend a random draw with the left/top neighbour's class
      let r = rnd() * tot, k = ps[0]?.key
      for (const p of ps) { r -= p.p; if (r <= 0) { k = p.key; break } }
      return { i, k }
    }).map((c, i, a) => (i % C > 0 && rnd() < 0.55 ? { ...c, k: a[i - 1].k } : i >= C && rnd() < 0.35 ? { ...c, k: a[i - C].k } : c))
  }, [probs])
  const [col, setCol] = useState(0)
  const [run, setRun] = useState(0)
  useEffect(() => {
    setCol(0)
    const t = setInterval(() => setCol((x) => { if (x >= C) { clearInterval(t); return C } return x + 1 }), 120)
    return () => clearInterval(t)
  }, [run])
  const focus = cells[Math.min(col, C - 1) + C * 5]
  const fp = probs.map((p) => ({ ...p, v: p.key === focus?.k ? 0.55 + (p.p || 0) * 0.4 : (p.p || 0) * 0.45 }))
  const fs = fp.reduce((s, p) => s + p.v, 0) || 1
  return (
    <div className="px-wrap">
      <div className="px-grid" style={{ gridTemplateColumns: `repeat(${C}, 1fr)` }}>
        {cells.map((c) => {
          const x = c.i % C
          const done = x < col
          return <i key={c.i} className={done ? 'on' : x === col ? 'scan' : ''} style={{ background: done ? DW_COLORS[c.k] : undefined }} />
        })}
        {col < C && <span className="px-beam" style={{ left: `${(col / C) * 100}%` }} />}
      </div>
      <div className="px-soft">
        <h6>Softmax for the pixel under the scan line {col >= C && <button className="px-replay" onClick={() => setRun((x) => x + 1)}>Replay scan</button>}</h6>
        {fp.map((p) => <div key={p.key} className={p.key === focus?.k ? 'top' : ''}><span>{p.label}</span><i><b style={{ width: `${(100 * p.v) / fs}%`, background: DW_COLORS[p.key] }} /></i><em>{((100 * p.v) / fs).toFixed(0)}%</em></div>)}
        <p className="ai-note">Illustration drawn from this area's average class probabilities. The network outputs one such vector for every 10 m pixel of every Sentinel-2 scene.</p>
      </div>
    </div>
  )
}

export default function DetectionView({ detection, types }) {
  const m = detection?.model
  if (!detection) return <div className="ai-empty">Draw, upload or auto-detect an area: the green-area detection runs immediately and its internals appear here.</div>
  const probs = m?.probs?.filter((p) => p.key !== 'snow_and_ice') || []
  const mx = Math.max(0.01, ...probs.map((p) => p.p || 0))
  return (
    <div className="dv">
      <div className="rf-kpis">
        <div><span>Scenes scored</span><b>{m?.images ?? detection.n_dynamic_world ?? '—'}</b><small>Sentinel-2 images in the window</small></div>
        <div><span>Model confidence</span><b>{m?.top1 != null ? Math.round(m.top1 * 100) + '%' : '—'}</b><small>mean top-1 softmax probability</small></div>
        <div><span>Green probability</span><b>{m?.green_prob != null ? Math.round(m.green_prob * 100) + '%' : '—'}</b><small>trees + grass + crops + shrub + flooded veg.</small></div>
        <div><span>Green units</span><b>{detection.green?.units ?? '—'}</b><small>{detection.green ? `${Math.round(detection.green.area_ha).toLocaleString()} ha of ${Math.round(detection.total_ha).toLocaleString()} ha` : ''}</small></div>
      </div>
      <div className="rf-grid two">
        <div className="rf-card"><h6>{m?.name || 'Dynamic World'} · {m?.type || 'segmentation network'}</h6>{probs.length > 0 && <PixelScan probs={probs} />}</div>
        <div className="rf-card"><h6>Average class probability over the area</h6>
          {probs.map((p) => (
            <div key={p.key} className={'imp' + (p.green ? ' g' : '')}><span>{p.label}{p.green && <small> green</small>}</span><i><b style={{ width: `${(100 * (p.p || 0)) / mx}%`, background: DW_COLORS[p.key] }} /></i><em>{p.p != null ? Math.round(p.p * 100) + '%' : '—'}</em></div>
          ))}
          <h6 style={{ marginTop: 16 }}>Pipeline</h6>
          <ol className="rf-steps">{(m?.steps || []).map((s, i) => <li key={i}>{s}</li>)}</ol>
          <small className="faint">{m?.paper}</small>
        </div>
      </div>
      <div className="rf-card" style={{ marginTop: 14 }}>
        <h6>Detected vegetation and plantation type</h6>
        {!types ? <p className="ai-note">Classifying plantation type…</p> : (
          <>
            <div className="ty-bar">{types.types.map((t) => <i key={t.key} style={{ width: t.pct + '%', background: t.color }} title={t.label} />)}</div>
            <table className="ty-table"><tbody>
              <tr><td>Type</td><td>Area</td><td>Share</td><td>Model confidence</td><td>Decided by</td></tr>
              {types.types.map((t) => (
                <tr key={t.key}><td><span className="sw" style={{ background: t.color }} />{t.label}</td><td>{Math.round(t.area_ha).toLocaleString()} ha</td><td>{t.pct}%</td>
                  <td>{t.confidence != null ? <span className="conf"><i style={{ '--w': t.confidence * 100 + '%' }} />{Math.round(t.confidence * 100)}%</span> : '—'}</td><td className="faint">{t.basis}</td></tr>
              ))}
            </tbody></table>
            <p className="ai-note">{types.rule} Models used: {types.models_used.join(', ') || 'none'}{types.models_missing?.length ? ` · not available here: ${types.models_missing.join(', ')}` : ''}.</p>
          </>
        )}
      </div>
    </div>
  )
}
