import { useEffect, useMemo, useRef, useState } from 'react'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* Visuals for the fire page, in black, white and orange:
   DotTerrain   the burn scar as a slowly turning mountain of dots (height = burn severity)
   LayerStack   the scan's layers stacked in 3D (before, after, severity, ML, CO2)
   WireTerrain  the machine-learning burned map as a wireframe surface with pins on the hottest cells
   Sankey       where the carbon goes: before -> alive / burned / rotting -> air / ocean / land
   Ruler        a tick scale with a marker, like a camera exposure scale */

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function seeded(seed) { let s = 0; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296) }

/** Read a picture into an N x N height grid with a scoring function on (r, g, b). */
function gridFrom(src, N, score) {
  return new Promise((res) => {
    if (!src) return res(null)
    const im = new Image()
    im.onload = () => {
      const c = document.createElement('canvas'); c.width = N; c.height = N
      const x = c.getContext('2d'); x.drawImage(im, 0, 0, N, N)
      const d = x.getImageData(0, 0, N, N).data
      const g = new Float32Array(N * N)
      for (let i = 0; i < N * N; i++) g[i] = score(d[i * 4], d[i * 4 + 1], d[i * 4 + 2], d[i * 4 + 3])
      res(blur(g, N, 2))
    }
    im.onerror = () => res(null)
    im.src = src
  })
}
function blur(g, N, passes = 1) {
  let a = g
  for (let p = 0; p < passes; p++) {
    const b = new Float32Array(N * N)
    for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
      let s = 0, n = 0
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { const X = x + dx, Y = y + dy; if (X >= 0 && Y >= 0 && X < N && Y < N) { s += a[Y * N + X]; n++ } }
      b[y * N + x] = s / n
    }
    a = b
  }
  return a
}
function synthetic(N, seed, bumps = 7) {
  const r = seeded(seed), g = new Float32Array(N * N)
  const B = Array.from({ length: bumps }, () => ({ x: 0.2 + r() * 0.6, y: 0.2 + r() * 0.6, s: 0.05 + r() * 0.12, h: 0.35 + r() * 0.65 }))
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    let v = 0
    for (const b of B) { const dx = x / N - b.x, dy = y / N - b.y; v += b.h * Math.exp(-(dx * dx + dy * dy) / (2 * b.s * b.s)) }
    g[y * N + x] = Math.min(1, v) * (0.85 + 0.15 * r())
  }
  return g
}
// severity picture colours (yellow -> dark red) to 0.25 ... 1
const sevScore = (r, g, b) => (r > 110 && r > b + 50 && r >= g - 10 ? (g > 175 ? 0.3 : g > 125 ? 0.55 : g > 55 ? 0.8 : 1) : 0)
// ML picture: red burned pixels
const mlScore = (r, g, b) => (r > 150 && g < 110 && b < 110 ? 1 : 0)

function useSize(ref) {
  const [s, setS] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setS({ w: e.contentRect.width, h: e.contentRect.height }))
    if (ref.current) ro.observe(ref.current)
    return () => ro.disconnect()
  }, [])
  return s
}

/** The burn scar as a mountain of dots. */
export function DotTerrain({ src, seed = 'fire', scanning = false, N = 78 }) {
  const wrap = useRef(null), cv = useRef(null)
  const { w, h } = useSize(wrap)
  const [grid, setGrid] = useState(null)
  const stats = useRef({ peak: 0, mean: 0 })
  useEffect(() => { let on = true; gridFrom(src, N, sevScore).then((g) => on && setGrid(g && g.some((v) => v > 0.02) ? g : synthetic(N, seed))); return () => { on = false } }, [src, seed])
  useEffect(() => {
    const c = cv.current
    if (!c || !w || !grid) return
    const ctx = c.getContext('2d'), dpr = maxDpr()
    c.width = w * dpr; c.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    let mx = 0, sum = 0; for (const v of grid) { mx = Math.max(mx, v); sum += v }
    stats.current = { peak: mx, mean: sum / grid.length }
    const norm = mx > 0 ? 1 / mx : 1
    let raf
    const t0 = performance.now()
    const draw = (t) => {
      const el = t - t0
      const grow = reduced() ? 1 : Math.min(1, el / 1800)
      const ease = 1 - Math.pow(1 - grow, 3)
      const ang = reduced() ? 0.6 : 0.6 + el * 0.00009
      const ca = Math.cos(ang), sa = Math.sin(ang), pitch = 0.95, cp = Math.cos(pitch), sp = Math.sin(pitch)
      const S = Math.min(w, h * 1.5) * 0.78, cx = w / 2, cy = h * 0.6
      ctx.clearRect(0, 0, w, h)
      const scanZ = scanning ? Math.sin(el / 700) * 0.5 : 99
      for (let j = 0; j < N; j++) {
        for (let i = 0; i < N; i++) {
          const v = grid[j * N + i] * norm
          if (v < 0.03 && (i + j) % 2) continue
          const x0 = i / (N - 1) - 0.5, z0 = j / (N - 1) - 0.5
          const y0 = v * 0.34 * ease
          const x = x0 * ca - z0 * sa, z = x0 * sa + z0 * ca
          const yy = y0 * cp - z * sp, zz = y0 * sp + z * cp
          const f = 1.6 / (1.6 + zz)
          const px = cx + x * S * f, py = cy - yy * S * f
          const near = Math.abs(z0 - scanZ) < 0.03
          const a = v < 0.03 ? 0.18 : 0.35 + 0.65 * v
          const R = 255, G = Math.round(255 - 150 * v), B = Math.round(255 - 230 * v)
          ctx.fillStyle = near ? 'rgba(255,190,140,.95)' : `rgba(${R},${G},${B},${a})`
          const sz = v < 0.03 ? 1 : 1.2 + v * 0.9
          ctx.fillRect(px, py, sz, sz)
        }
      }
      raf = frame(draw, cv.current)
    }
    raf = frame(draw, cv.current)
    return () => cancelFrame(raf)
  }, [w, h, grid, scanning])
  return <div ref={wrap} className="vz-terrain"><canvas ref={cv} /></div>
}

/** The scan's layers stacked in 3D, labelled along their edge. layers: [{ key, label, sub, src, tone }] */
export function LayerStack({ layers }) {
  const [hover, setHover] = useState(false)
  const n = layers.length
  return (
    <div className={'vz-stack' + (hover ? ' open' : '')} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      <div className="vz-stage">
        {layers.map((l, i) => (
          <div key={l.key} className={'vz-layer ' + (l.tone || '')} style={{ '--i': n - 1 - i, backgroundImage: l.src ? `url(${l.src})` : undefined }}>
            {!l.src && <div className="vz-ph" />}
            <span className="vz-lab">{l.label}</span>
            <span className="vz-sub">{l.sub}</span>
          </div>
        ))}
        {[0.28, 0.5, 0.71].map((p, k) => <i key={k} className="vz-pin" style={{ left: `${p * 100}%`, top: `${(1 - p) * 70 + 15}%`, '--n': n }} />)}
      </div>
    </div>
  )
}

/** The ML burned map as a wireframe surface with pins on the hottest cells. */
export function WireTerrain({ src, seed = 'ml', N = 44, unit = 'burned' }) {
  const wrap = useRef(null), cv = useRef(null)
  const { w, h } = useSize(wrap)
  const [grid, setGrid] = useState(null)
  useEffect(() => { let on = true; gridFrom(src, N, mlScore).then((g) => on && setGrid(g && g.some((v) => v > 0.02) ? blur(g, N, 1) : synthetic(N, seed, 9))); return () => { on = false } }, [src, seed])
  const pins = useMemo(() => {
    if (!grid) return []
    const out = []
    for (let j = 2; j < N - 2; j++) for (let i = 2; i < N - 2; i++) {
      const v = grid[j * N + i]
      let peak = v > 0.25
      for (let dy = -2; dy <= 2 && peak; dy++) for (let dx = -2; dx <= 2; dx++) if ((dx || dy) && grid[(j + dy) * N + i + dx] > v) { peak = false; break }
      if (peak) out.push({ i, j, v })
    }
    return out.sort((a, b) => b.v - a.v).slice(0, 6)
  }, [grid])
  useEffect(() => {
    const c = cv.current
    if (!c || !w || !grid) return
    const ctx = c.getContext('2d'), dpr = maxDpr()
    c.width = w * dpr; c.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    let raf
    const t0 = performance.now()
    const P = (i, j, y, ang) => {
      const x0 = i / (N - 1) - 0.5, z0 = j / (N - 1) - 0.5
      const ca = Math.cos(ang), sa = Math.sin(ang), pitch = 0.62
      const x = x0 * ca - z0 * sa, z = x0 * sa + z0 * ca
      const yy = y * Math.cos(pitch) - z * Math.sin(pitch), zz = y * Math.sin(pitch) + z * Math.cos(pitch)
      const f = 1.7 / (1.7 + zz), S = Math.min(w * 0.95, h * 1.9)
      return [w / 2 + x * S * f, h * 0.62 - yy * S * f]
    }
    const draw = (t) => {
      const el = t - t0
      const grow = reduced() ? 1 : Math.min(1, el / 1600), e = 1 - Math.pow(1 - grow, 3)
      const ang = reduced() ? -0.35 : -0.35 + Math.sin(el / 6000) * 0.22
      ctx.clearRect(0, 0, w, h)
      // the box
      ctx.strokeStyle = 'rgba(255,255,255,.12)'; ctx.lineWidth = 1
      const corners = [[0, 0], [N - 1, 0], [N - 1, N - 1], [0, N - 1]]
      ctx.beginPath(); corners.forEach(([i, j], k) => { const [x, y] = P(i, j, 0, ang); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y) }); ctx.closePath(); ctx.stroke()
      for (const [i, j] of corners) { const [x0, y0] = P(i, j, 0, ang), [x1, y1] = P(i, j, 0.42, ang); ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke() }
      // the surface: rows and columns
      for (const dir of [0, 1]) {
        for (let a = 0; a < N; a += 1) {
          ctx.beginPath()
          for (let b = 0; b < N; b++) {
            const i = dir ? a : b, j = dir ? b : a
            const v = grid[j * N + i]
            const [x, y] = P(i, j, v * 0.3 * e, ang)
            b ? ctx.lineTo(x, y) : ctx.moveTo(x, y)
          }
          const hot = dir ? grid[Math.floor(N / 2) * N + a] : grid[a * N + Math.floor(N / 2)]
          ctx.strokeStyle = `rgba(255,${Math.round(255 - 120 * hot)},${Math.round(255 - 200 * hot)},${0.16 + 0.3 * hot})`
          ctx.lineWidth = 0.7
          ctx.stroke()
        }
      }
      // pins
      ctx.font = '10px "JetBrains Mono", monospace'
      pins.forEach((p, k) => {
        const [x0, y0] = P(p.i, p.j, p.v * 0.3 * e, ang), [x1, y1] = P(p.i, p.j, p.v * 0.3 * e + 0.12 + (k % 3) * 0.05, ang)
        ctx.strokeStyle = 'rgba(255,255,255,.85)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke()
        ctx.fillStyle = k === 0 ? '#ff6a3d' : '#fff'; ctx.beginPath(); ctx.arc(x1, y1, 3.5, 0, 6.283); ctx.fill()
        ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.fillText(`${Math.round(p.v * 100)}% ${unit}`, x1 + 7, y1 + 3)
      })
      raf = frame(draw, cv.current)
    }
    raf = frame(draw, cv.current)
    return () => cancelFrame(raf)
  }, [w, h, grid, pins])
  return <div ref={wrap} className="vz-wire"><canvas ref={cv} /></div>
}

/** Where the carbon goes. cols: [[{id,label,v}], ...]; links: [{from,to,v,hot}] */
export function Sankey({ cols, links, fmt, height = 300 }) {
  const W = 1000, nodeW = 10, pad = 14, LBL = 34          // every node keeps room for its two text lines, even when tiny or zero
  const pos = {}
  const colX = cols.map((_, i) => 40 + (i * (W - 260)) / (cols.length - 1))
  let H = height
  cols.forEach((col, ci) => {
    const tot = col.reduce((a, n) => a + n.v, 0) || 1
    const avail = height - pad * (col.length - 1) - 30
    let y = 15
    col.forEach((n) => { const hh = Math.max(3, (avail * n.v) / tot); pos[n.id] = { x: colX[ci], y, h: hh, out: 0, in: 0, n }; y += Math.max(hh, LBL) + pad })
    H = Math.max(H, y + 10)
  })
  return (
    <svg className="vz-sankey" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid meet">
      <defs>
        <linearGradient id="skHot" x1="0" x2="1"><stop offset="0" stopColor="#ff6a3d" stopOpacity=".15" /><stop offset="1" stopColor="#ff6a3d" stopOpacity=".55" /></linearGradient>
        <linearGradient id="skCool" x1="0" x2="1"><stop offset="0" stopColor="#fff" stopOpacity=".08" /><stop offset="1" stopColor="#fff" stopOpacity=".28" /></linearGradient>
      </defs>
      {links.map((l, k) => {
        const a = pos[l.from], b = pos[l.to]
        if (!a || !b || l.v <= 0) return null
        const ha = (a.h * l.v) / a.n.v, hb = (b.h * l.v) / b.n.v
        const y0 = a.y + a.out, y1 = b.y + b.in
        a.out += ha; b.in += hb
        const x0 = a.x + nodeW, x1 = b.x, mx = (x0 + x1) / 2
        const d = `M${x0},${y0} C${mx},${y0} ${mx},${y1} ${x1},${y1} L${x1},${y1 + hb} C${mx},${y1 + hb} ${mx},${y0 + ha} ${x0},${y0 + ha} Z`
        return <path key={k} d={d} fill={l.hot ? 'url(#skHot)' : 'url(#skCool)'} className="vz-sk-link" style={{ animationDelay: `${k * 0.08}s` }} />
      })}
      {Object.values(pos).map((p) => (
        <g key={p.n.id}>
          <rect x={p.x} y={p.y} width={nodeW} height={p.h} fill={p.n.hot ? '#ff6a3d' : '#fff'} opacity={p.n.hot ? 1 : 0.85} />
          <text x={p.x + nodeW + 8} y={p.y + Math.min(p.h / 2, 12) + 4} className="vz-sk-t">{p.n.label}</text>
          <text x={p.x + nodeW + 8} y={p.y + Math.min(p.h / 2, 12) + 18} className="vz-sk-v">{fmt(p.n.v)}</text>
        </g>
      ))}
    </svg>
  )
}

/** Tick scale with a marker. */
export function Ruler({ value, min = 0, max = 1, marks = [], n = 40 }) {
  const k = value == null ? null : Math.max(0, Math.min(1, (value - min) / (max - min)))
  return (
    <div className="vz-ruler">
      <div className="vz-ticks">{Array.from({ length: n + 1 }, (_, i) => <i key={i} className={i % 5 === 0 ? 'l' : ''} />)}</div>
      {marks.map((m) => <span key={m} className="vz-mark" style={{ left: `${(100 * (m - min)) / (max - min)}%` }} />)}
      {k != null && <b className="vz-pos" style={{ left: `${k * 100}%` }} />}
    </div>
  )
}
