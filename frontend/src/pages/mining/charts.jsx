/* Small SVG charts for the data-mining console. */

export const TYPE_COLOR = { earthquake: '#ffb347', fire: '#ff5a3c', volcano: '#ff3d7f', flood: '#4aa3ff', storm: '#b48cff', landslide: '#c89b6d' }
export const CLUSTER = ['#2f8cff', '#ff5d4d', '#ffcc33', '#2ee6c8', '#c77dff', '#ff9a3c', '#7ee05a', '#ff6fb5', '#55d0ff', '#e8e85a', '#9aa4ff', '#ffb0a0']
export const clusterColor = (c) => (c == null || c < 0 ? 'rgba(170,190,185,.45)' : CLUSTER[c % CLUSTER.length])
export function ramp(t) { // blue -> cyan -> yellow -> red
  const s = [[47, 140, 255], [46, 230, 200], [255, 204, 51], [255, 80, 60]]
  const x = Math.max(0, Math.min(1, t)) * (s.length - 1), i = Math.min(s.length - 2, Math.floor(x)), f = x - i
  const c = s[i].map((v, k) => Math.round(v + (s[i + 1][k] - v) * f))
  return `rgb(${c[0]},${c[1]},${c[2]})`
}

/* Gutenberg-Richter: log10 cumulative N(>=M) vs M with the fitted line and the magnitude of completeness. */
export function GRChart({ gr }) {
  if (!gr) return <div className="mc-empty">Needs at least 20 earthquakes</div>
  const W = 300, H = 150, P = 30
  const xs = gr.bins, ys = gr.cumulative.map((n) => (n > 0 ? Math.log10(n) : null))
  const x0 = xs[0], x1 = xs[xs.length - 1], ymax = Math.max(1, ...ys.filter((v) => v != null))
  const X = (m) => P + ((m - x0) / Math.max(0.1, x1 - x0)) * (W - P - 8), Y = (v) => H - 20 - (v / ymax) * (H - 32)
  const line = xs.map((m, i) => (ys[i] != null ? `${X(m)},${Y(ys[i])}` : null)).filter(Boolean)
  const area = `M${X(x0)},${Y(0)} L${line.join(' L')} L${X(x1)},${Y(0)} Z`
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mchart">
      <defs><linearGradient id="grg" x1="0" x2="1"><stop offset="0" stopColor="#2f8cff" /><stop offset=".45" stopColor="#2ee6c8" /><stop offset=".75" stopColor="#ffcc33" /><stop offset="1" stopColor="#ff5a3c" /></linearGradient></defs>
      {[0, 1, 2, 3, 4].filter((v) => v <= ymax).map((v) => <g key={v}><line x1={P} x2={W} y1={Y(v)} y2={Y(v)} className="g" /><text x={P - 4} y={Y(v) + 3} textAnchor="end">{v === 0 ? 1 : `10${['', '', '²', '³', '⁴'][v] || v}`}</text></g>)}
      <path d={area} fill="url(#grg)" opacity=".35" />
      <polyline points={line.join(' ')} fill="none" stroke="url(#grg)" strokeWidth="2" />
      {gr.fit && <polyline points={gr.fit.map((f) => `${X(f.m)},${Y(Math.log10(Math.max(1e-3, f.n)))}`).join(' ')} fill="none" stroke="#fff" strokeDasharray="4 3" strokeWidth="1.2" opacity=".8" />}
      <line x1={X(gr.mc)} x2={X(gr.mc)} y1={10} y2={H - 20} stroke="#ffcc33" strokeDasharray="2 3" />
      <text x={X(gr.mc) + 4} y={18} className="hl">Mc {gr.mc}</text>
      {xs.filter((_, i) => i % 5 === 0).map((m) => <text key={m} x={X(m)} y={H - 6} textAnchor="middle">{m.toFixed(1)}</text>)}
    </svg>
  )
}

export function HBars({ rows, label = (r) => r.label, color = () => '#2ee6c8', fmt = (v) => v }) {
  const mx = Math.max(1, ...rows.map((r) => r.n))
  return (
    <div className="hbars">
      {rows.map((r, i) => <div key={i}><span>{label(r)}</span><i><b style={{ width: `${(100 * r.n) / mx}%`, background: color(r, i) }} /></i><em>{fmt(r.n)}</em></div>)}
    </div>
  )
}

export function Timeline({ rows, types }) {
  if (!rows.length) return <div className="mc-empty">No dated events</div>
  const W = 300, H = 92
  const mx = Math.max(1, ...rows.map((r) => r.total))
  const bw = W / rows.length
  return (
    <svg viewBox={`0 0 ${W} ${H + 14}`} className="mchart">
      {rows.map((r, i) => {
        let y = H
        return types.map((t) => {
          const h = ((r[t] || 0) / mx) * (H - 6)
          y -= h
          return h > 0 ? <rect key={t + i} x={i * bw + 0.3} y={y} width={Math.max(0.6, bw - 0.6)} height={h} fill={TYPE_COLOR[t]} opacity=".88"><title>{`${r.month} · ${t}: ${r[t]}`}</title></rect> : null
        })
      })}
      <text x="0" y={H + 12}>{rows[0].month}</text><text x={W} y={H + 12} textAnchor="end">{rows[rows.length - 1].month}</text>
    </svg>
  )
}

/* Client-side Gutenberg-Richter for a selection (same estimator as the server). */
export function grOf(mags, dm = 0.1) {
  mags = mags.filter((m) => m != null)
  if (mags.length < 20) return null
  const lo = Math.floor(Math.min(...mags) / dm) * dm, hi = Math.ceil(Math.max(...mags) / dm) * dm
  const nb = Math.round((hi - lo) / dm) + 1
  const hist = new Array(nb).fill(0)
  for (const m of mags) hist[Math.min(nb - 1, Math.round((m - lo) / dm))]++
  const bins = hist.map((_, i) => +(lo + i * dm).toFixed(2))
  const cumulative = hist.map((_, i) => hist.slice(i).reduce((a, b) => a + b, 0))
  const mc = +(bins[hist.indexOf(Math.max(...hist))] + 0.2).toFixed(2)
  const above = mags.filter((m) => m >= mc - 1e-9)
  const out = { bins, counts: hist, cumulative, mc, n_above_mc: above.length }
  if (above.length >= 20) {
    const mean = above.reduce((a, b) => a + b, 0) / above.length
    const b = Math.LOG10E / (mean - (mc - dm / 2))
    const v = above.reduce((a, m) => a + (m - mean) ** 2, 0) / (above.length * (above.length - 1))
    const a = Math.log10(above.length) + b * mc
    Object.assign(out, { b: +b.toFixed(3), b_sd: +(2.3 * b * b * Math.sqrt(v)).toFixed(3), a: +a.toFixed(3), fit: bins.filter((m) => m >= mc).map((m) => ({ m, n: 10 ** (a - b * m) })) })
  }
  return out
}

export function pearson(xs, ys) {
  const n = xs.length
  if (n < 5) return null
  const mx = xs.reduce((a, b) => a + b, 0) / n, my = ys.reduce((a, b) => a + b, 0) / n
  let sxy = 0, sxx = 0, syy = 0
  for (let i = 0; i < n; i++) { sxy += (xs[i] - mx) * (ys[i] - my); sxx += (xs[i] - mx) ** 2; syy += (ys[i] - my) ** 2 }
  return sxx && syy ? sxy / Math.sqrt(sxx * syy) : null
}
