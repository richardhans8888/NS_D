import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, Cloud, CloudFog, Combine, GitBranch, Leaf, Loader2, Mountain, Sprout, TreePine, Waves, Wind } from 'lucide-react'
import { num } from '../../format'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* How the machine sees the fire.
   1. Live scan: the fire's own satellite picture; a window slides over it and six feature layers build up behind it.
   2. The six layers and the satellite bands become one stack of numbers per pixel; four models predict from it.
   3. The carbon calculation, line by line, and the five places the carbon ends up.
   4. The 8 steps in detail.
   The live scan and the step previews are computed in the browser from the scan's picture (a small copy);
   the models, areas and tonnes come from Earth Engine. */

export const CONV_STEPS = [
  { k: 'input', t: 'The satellite picture', d: 'Sentinel-2 after the fire: every 30 m pixel has blue, green, red, near-infrared and two short-wave infrared values, plus Sentinel-1 radar.', s: 3 },
  { k: 'signal', t: 'The burn signal', d: 'Burned leaves stop reflecting near-infrared and start reflecting short-wave infrared. The change before → after (dNBR) lights up the burn.', s: 4 },
  { k: 'conv', t: 'A 3×3 window slides over every pixel', d: 'This is convolution, the core of a convolutional neural network: nine weights multiply nine neighbouring pixels and add up to one new pixel.', s: 5 },
  { k: 'maps', t: 'Six filters → six feature layers', d: 'Different weights find different things: averages find burn patches, Sobel finds edges, texture finds patchy burning, Laplacian finds spots.', s: 5 },
  { k: 'context', t: 'Wider windows add context', d: 'A 7×7 window sees 210 × 210 m at once, so a pixel knows whether it sits inside a whole burn scar or is a lone dark roof.', s: 4 },
  { k: 'labels', t: 'Teaching from NASA hotspots', d: 'Pixels where satellites saw fire become "burned" examples; pixels far from any fire become "not burned". 70 % teach, 30 % are kept for the test.', s: 5 },
  { k: 'vote', t: 'Four models predict', d: 'A random forest, gradient boosting, a single tree and a plain burn-ratio rule each map the burn from the same 20 numbers per pixel.', s: 7 },
  { k: 'result', t: 'Burned or not, every pixel', d: 'Probability above one half = burned. The map is checked against the test pixels the model never saw, then turned into carbon.', s: 4 },
]

// ================================================================ image maths (real convolution, in the browser)
const G = 56       // grid of the live scan
const SZ = 112     // grid of the step previews
const box = (n) => new Array(n * n).fill(1 / (n * n))
const SOBX = [-1, 0, 1, -2, 0, 2, -1, 0, 1], SOBY = [-1, -2, -1, 0, 0, 0, 1, 2, 1], LAP = [-1, -1, -1, -1, 8, -1, -1, -1, -1]
export const FILTERS = [
  { k: 'avg', name: 'Average', size: '3×3', finds: 'burn patches', w: box(3), lab: Array(9).fill('1/9') },
  { k: 'sx', name: 'Sobel X', size: '3×3', finds: 'left / right edges', w: SOBX },
  { k: 'sy', name: 'Sobel Y', size: '3×3', finds: 'top / bottom edges', w: SOBY },
  { k: 'lap', name: 'Laplacian', size: '3×3', finds: 'small hot spots', w: LAP },
  { k: 'tex', name: 'Texture σ', size: '3×3', finds: 'patchy burning', w: null },
  { k: 'ctx', name: 'Context', size: '7×7', finds: 'the whole scar', w: box(7), lab: Array(9).fill('1/49') },
]

export function conv(g, k, n = SZ) {
  const m = Math.round(Math.sqrt(k.length)), h = (m - 1) / 2, o = new Float32Array(n * n)
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    let s = 0
    for (let j = 0; j < m; j++) for (let i = 0; i < m; i++) {
      const X = Math.min(n - 1, Math.max(0, x + i - h)), Y = Math.min(n - 1, Math.max(0, y + j - h))
      s += g[Y * n + X] * k[j * m + i]
    }
    o[y * n + x] = s
  }
  return o
}
function texture(g, n, m = 3) {
  const a = conv(g, box(m), n), b = conv(g.map((v) => v * v), box(m), n), o = new Float32Array(n * n)
  for (let i = 0; i < o.length; i++) o[i] = Math.sqrt(Math.max(0, b[i] - a[i] * a[i]))
  return o
}
function layers(g, n) {
  return {
    avg: conv(g, box(3), n), sx: conv(g, SOBX, n).map(Math.abs), sy: conv(g, SOBY, n).map(Math.abs),
    lap: conv(g, LAP, n).map(Math.abs), tex: texture(g, n), ctx: conv(g, box(7), n),
  }
}
function resample(src, from, to) {
  const o = new Float32Array(to * to)
  for (let y = 0; y < to; y++) for (let x = 0; x < to; x++) {
    let s = 0, c = 0
    const x0 = Math.floor((x * from) / to), x1 = Math.max(x0 + 1, Math.floor(((x + 1) * from) / to))
    const y0 = Math.floor((y * from) / to), y1 = Math.max(y0 + 1, Math.floor(((y + 1) * from) / to))
    for (let j = y0; j < y1; j++) for (let i = x0; i < x1; i++) { s += src[j * from + i]; c++ }
    o[y * to + x] = s / c
  }
  return o
}
function stats(m) {
  let lo = Infinity, hi = -Infinity, s = 0
  for (const v of m) { lo = Math.min(lo, v); hi = Math.max(hi, v); s += v }
  const mean = s / m.length
  let strong = 0; for (const v of m) if (v > lo + 0.5 * (hi - lo)) strong++
  const bins = new Array(16).fill(0)
  for (const v of m) bins[Math.min(15, Math.floor(((v - lo) / (hi - lo || 1)) * 16))]++
  return { lo, hi, mean, strong: strong / m.length, bins }
}
function pearson(a, b) {
  let ma = 0, mb = 0; for (let i = 0; i < a.length; i++) { ma += a[i]; mb += b[i] }
  ma /= a.length; mb /= b.length
  let c = 0, va = 0, vb = 0
  for (let i = 0; i < a.length; i++) { const x = a[i] - ma, y = b[i] - mb; c += x * y; va += x * x; vb += y * y }
  return c / Math.sqrt(va * vb || 1)
}

// ---------------------------------------------------------------- the fire's picture
const loadImg = (src) => new Promise((res) => {
  if (!src) return res(null)
  const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src
})
function rgba(im, n) {
  const c = document.createElement('canvas'); c.width = n; c.height = n
  const x = c.getContext('2d'); x.drawImage(im, 0, 0, n, n)
  return x.getImageData(0, 0, n, n).data
}
const lum = (d, i) => (0.3 * d[i * 4] + 0.59 * d[i * 4 + 1] + 0.11 * d[i * 4 + 2]) / 255
function synth(seed, n) {
  let s = 0; for (const c of String(seed)) s = (s * 31 + c.charCodeAt(0)) >>> 0
  const r = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296)
  const B = Array.from({ length: 9 }, () => ({ x: 0.2 + r() * 0.6, y: 0.2 + r() * 0.6, s: 0.04 + r() * 0.09, h: 0.45 + r() * 0.55 }))
  const g = new Float32Array(n * n)
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    let v = 0; for (const b of B) { const dx = x / n - b.x, dy = y / n - b.y; v += b.h * Math.exp(-(dx * dx + dy * dy) / (2 * b.s * b.s)) }
    g[y * n + x] = Math.min(1, v + 0.06 * r())
  }
  return g
}
/** A picture for the screen when there is none from the satellite: forest green, burn scar dark, fire front orange. */
function synthPicture(g, n) {
  const c = document.createElement('canvas'); c.width = n; c.height = n
  const x = c.getContext('2d'), id = x.createImageData(n, n)
  let s = 7; const r = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296)
  for (let i = 0; i < n * n; i++) {
    const v = g[i], k = i * 4, nz = 0.85 + 0.3 * r()
    let col = [34 * nz, 66 * nz, 38 * nz]
    if (v > 0.55) col = [38 * nz, 30 * nz, 26 * nz]
    else if (v > 0.38) col = [120 * nz, 70 * nz, 40 * nz]
    else if (v > 0.25) col = [70 * nz, 72 * nz, 40 * nz]
    id.data[k] = col[0]; id.data[k + 1] = col[1]; id.data[k + 2] = col[2]; id.data[k + 3] = 255
  }
  x.putImageData(id, 0, 0)
  return c.toDataURL()
}
/** The burn signal on an n×n grid, from the best picture there is: Earth Engine's dNBR, else severity + darkening. */
async function burnSignal({ signal, severity, after, before }, n, seed) {
  const [s, sv, af, bf] = await Promise.all([loadImg(signal), loadImg(severity), loadImg(after), loadImg(before)])
  const g = new Float32Array(n * n)
  try {
    if (s) { const d = rgba(s, n); for (let i = 0; i < n * n; i++) g[i] = lum(d, i) }
    else {
      const ds = sv && rgba(sv, n), da = af && rgba(af, n), db = bf && rgba(bf, n)
      for (let i = 0; i < n * n; i++) {
        let v = 0
        if (ds) { const r = ds[i * 4], gg = ds[i * 4 + 1], b = ds[i * 4 + 2]; if (r > 110 && r > b + 50) v = gg > 175 ? 0.35 : gg > 125 ? 0.6 : gg > 55 ? 0.82 : 1 }
        if (da && db) v = Math.max(v, Math.min(1, Math.max(0, 3.2 * (lum(db, i) - lum(da, i)))))
        g[i] = v
      }
    }
  } catch { return { g: synth(seed, n), synthetic: true } }
  if (!g.some((v) => v > 0.05)) return { g: synth(seed, n), synthetic: true }
  return { g: conv(g, box(3), n), synthetic: false }
}

// ---------------------------------------------------------------- painting
const PAL = { fire: [[0, 0, 0], [58, 20, 5], [255, 106, 61], [255, 230, 214]], mono: [[0, 0, 0], [90, 90, 90], [255, 255, 255]], ember: [[0, 0, 0], [122, 42, 16], [255, 159, 112]] }
function colour(t, P) {
  t = Math.max(0, Math.min(1, t)) * (P.length - 1)
  const a = Math.floor(t), b = Math.min(P.length - 1, a + 1), f = t - a
  return [0, 1, 2].map((c) => P[a][c] + (P[b][c] - P[a][c]) * f)
}
function paint(cv, g, pal = 'fire', gamma = 1) {
  if (!cv || !g) return
  const n = Math.round(Math.sqrt(g.length)), ctx = cv.getContext('2d'); cv.width = n; cv.height = n
  let lo = Infinity, hi = -Infinity
  for (const v of g) { if (v < lo) lo = v; if (v > hi) hi = v }
  const P = PAL[pal], id = ctx.createImageData(n, n)
  for (let i = 0; i < g.length; i++) {
    const c = colour(Math.pow((g[i] - lo) / (hi - lo || 1), gamma), P)
    id.data[i * 4] = c[0]; id.data[i * 4 + 1] = c[1]; id.data[i * 4 + 2] = c[2]; id.data[i * 4 + 3] = 255
  }
  ctx.putImageData(id, 0, 0)
}
const urlOf = (g, pal, gamma) => { const c = document.createElement('canvas'); paint(c, g, pal, gamma); return c.toDataURL() }
const PAL_OF = { avg: 'fire', sx: 'mono', sy: 'mono', lap: 'mono', tex: 'ember', ctx: 'fire' }
const GAMMA_OF = { avg: 1, sx: 0.6, sy: 0.6, lap: 0.5, tex: 0.7, ctx: 1 }

function Map2({ g, pal, src, label, sub, gamma }) {
  const ref = useRef(null)
  useEffect(() => { if (!src && g) paint(ref.current, g, pal, gamma) }, [g, pal, src, gamma])
  return (
    <figure className="cw-map">
      {src ? <img src={src} alt={label} /> : <canvas ref={ref} />}
      <figcaption><b>{label}</b>{sub && <span>{sub}</span>}</figcaption>
    </figure>
  )
}
function Hist({ bins, mark }) {
  const hi = Math.max(1, ...bins)
  return <div className="cw-hist">{bins.map((b, i) => <i key={i} className={mark != null && i >= mark ? 'on' : ''} style={{ height: `${8 + (92 * Math.sqrt(b)) / Math.sqrt(hi)}%` }} />)}</div>
}
const f3 = (v) => (v == null ? '—' : Math.abs(v) >= 100 ? num(v) : v.toFixed(Math.abs(v) >= 10 ? 1 : 3))
const tc = (t) => (t == null ? '—' : t >= 1e6 ? `${num(t / 1e6, 2)} Mt` : t >= 1e3 ? `${num(t / 1e3, 1)} kt` : `${num(t)} t`)
const haF = (h) => (h == null ? '—' : num(h))

// ================================================================ 1. live scan
function LiveScan({ g, picture, running, done, pct, idx, secs }) {
  const L = useMemo(() => (g ? layers(g, G) : null), [g])
  const hi = useMemo(() => (L ? Object.fromEntries(Object.entries(L).map(([k, m]) => [k, Math.max(1e-6, ...m)])) : null), [L])
  const outs = useRef({})
  const [cur, setCur] = useState({ p: 0, fi: 0 })
  useEffect(() => {
    if (!L) return
    const ctxs = Object.fromEntries(FILTERS.map((f) => {
      const cv = outs.current[f.k]; if (!cv) return [f.k, null]
      cv.width = G; cv.height = G
      const c = cv.getContext('2d'); c.fillStyle = '#000'; c.fillRect(0, 0, G, G)
      return [f.k, c]
    }))
    let p = 0, hold = 0, raf, last = 0
    const t0 = performance.now()
    const tick = (t) => {
      if (t - last > 16) {
        last = t
        if (hold > 0) { hold--; if (hold === 0) { p = 0; for (const c of Object.values(ctxs)) if (c) { c.fillStyle = 'rgba(0,0,0,.82)'; c.fillRect(0, 0, G, G) } } }
        else {
          for (let rep = 0; rep < 6 && p < G * G; rep++, p++) {
            const x = p % G, y = Math.floor(p / G)
            for (const f of FILTERS) {
              const c = ctxs[f.k]; if (!c) continue
              const v = Math.pow(L[f.k][p] / hi[f.k], GAMMA_OF[f.k]), col = colour(v, PAL[PAL_OF[f.k]])
              c.fillStyle = `rgb(${col[0] | 0},${col[1] | 0},${col[2] | 0})`; c.fillRect(x, y, 1, 1)
            }
          }
          if (p >= G * G) hold = 90
        }
        setCur({ p: Math.min(p, G * G - 1), fi: Math.floor(Math.max(0, t - t0) / 2400) % FILTERS.length })
      }
      raf = frame(tick)
    }
    raf = frame(tick)
    return () => cancelFrame(raf)
  }, [L, hi])
  const f = FILTERS[cur.fi], cx = cur.p % G, cy = Math.floor(cur.p / G)
  const at = (x, y) => (g ? g[Math.min(G - 1, Math.max(0, y)) * G + Math.min(G - 1, Math.max(0, x))] : 0)
  const cells = []; for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) cells.push(at(cx + i, cy + j))
  const out = L ? L[f.k][cur.p] : 0
  const span = f.k === 'ctx' ? 7 : 3
  const win = { left: `${((cx - (span - 1) / 2) / G) * 100}%`, top: `${((cy - (span - 1) / 2) / G) * 100}%`, width: `${(span / G) * 100}%`, height: `${(span / G) * 100}%` }
  const rowsDone = Math.floor(cur.p / G)
  return (
    <div className="cw-top">
      <div className="cw-live">
        <div className="cw-pane">
          <span className="cw-cap">INPUT · THE FIRE FROM SPACE <em>{G} × {G} CELLS</em></span>
          <div className="cw-img in">
            {picture && <img src={picture} alt="The fire from space" />}
            <i className="cw-done" style={{ height: `${(rowsDone / G) * 100}%` }} />
            <i className="cw-line" style={{ top: `${(cy / G) * 100}%` }} />
            <i className="cw-win" style={win} />
          </div>
          <div className="cw-xy"><span>ROW <b>{String(cy + 1).padStart(2, '0')}</b> / {G}</span><span>COL <b>{String(cx + 1).padStart(2, '0')}</b></span><span>SCANNED <b>{Math.round((100 * cur.p) / (G * G))}%</b></span></div>
        </div>
        <div className="cw-math">
          <span className="cw-cap">FILTER {cur.fi + 1} OF 6 · <em>{f.name.toUpperCase()} {f.size}</em></span>
          <div className="cw-grid">
            {cells.map((v, n) => <div key={n}><b>{f.w ? (f.lab ? f.lab[n] : f.w[n] > 0 ? '+' + f.w[n] : f.w[n]) : 'x'}</b><small>× {v.toFixed(2)}</small></div>)}
          </div>
          <div className="cw-sum">{f.w ? 'Σ' : 'σ'} = <b>{out.toFixed(3)}</b></div>
          <p>{f.k === 'tex' ? 'Spread (standard deviation) of the nine pixels: high where burned and unburned are mixed.'
            : f.k === 'ctx' ? '49 pixels × 1/49, the centre nine shown. A wide window sees the whole scar, not one pixel.'
              : 'Nine pixels × nine weights, added up, written into one cell of the layer. Then one step right.'} Finds <em>{f.finds}</em>.</p>
        </div>
        <div className="cw-outs">
          <span className="cw-cap">OUTPUT · 6 FEATURE LAYERS BUILDING <em>{num(G * G * 6)} CELLS</em></span>
          <div className="cw-six">
            {FILTERS.map((x, i) => (
              <div key={x.k} className={'cw-o' + (i === cur.fi ? ' on' : '')}>
                <div className="cw-oc"><canvas ref={(el) => { outs.current[x.k] = el }} />{i === cur.fi && <i className="cw-dot" style={{ left: `${(cx / G) * 100}%`, top: `${(cy / G) * 100}%`, width: `${100 / G}%`, height: `${100 / G}%` }} />}</div>
                <span><b>{String(i + 1).padStart(2, '0')}</b> {x.name} <em>{x.size}</em></span>
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="cw-status">
        <span className="p2-tag">CONVOLUTION + 4 MODELS</span>
        <b className="cw-pct">{done ? '100' : Math.round(pct)}<small>%</small></b>
        <span className="cw-t">{done ? 'MODELS TRAINED' : running ? CONV_STEPS[Math.max(0, idx)]?.t.toUpperCase() : 'READY'} · {Math.round(secs)} S</span>
        <div className="cw-bar"><i style={{ width: `${done ? 100 : pct}%` }} /></div>
        <ol>{CONV_STEPS.map((s, i) => <li key={i} className={done ? 'ok' : !running ? 'wait' : i < idx ? 'ok' : i === idx ? 'run' : 'wait'}><span>{String(i + 1).padStart(2, '0')}</span>{s.t}</li>)}</ol>
      </div>
    </div>
  )
}

// ================================================================ 2. six layers into one, four models
const BANDS = [['Sentinel-2 after', 'blue · green · red · NIR · SWIR 1 · SWIR 2'], ['Change before → after', 'dNBR · dNDVI · dNDMI'], ['Before the fire', 'NBR · NDVI'], ['Sentinel-1 radar', 'VV · VH · ΔVV · ΔVH']]
function Fusion({ urls, F, centre }) {
  return (
    <div className="cw-fuse">
      <span className="cw-cap">6 LAYERS + THE SATELLITE BANDS → ONE STACK <em>20 NUMBERS PER PIXEL</em></span>
      <div className="cw-fuse-b">
        <div className="fs-scene">
          <div className="fs-stack">
            {FILTERS.map((f, i) => <div key={f.k} className="fs-l" style={{ '--i': i, backgroundImage: urls?.[f.k] ? `url(${urls[f.k]})` : 'none' }}><span>{f.name}</span></div>)}
            <div className="fs-l fs-m" style={{ '--i': 0 }}><span>1 stack</span></div>
          </div>
        </div>
        <div className="fs-vec">
          <span className="cw-cap">ONE PIXEL AT THE FIRE CENTRE</span>
          {FILTERS.map((f) => {
            const v = centre?.[f.k], hi = F?.[f.k] ? Math.max(1e-6, ...F[f.k]) : 1
            return <div key={f.k} className="fs-r"><span>{f.name} {f.size}</span><i><em style={{ width: `${v != null ? (100 * v) / hi : 0}%` }} /></i><b>{v != null ? v.toFixed(3) : '—'}</b></div>
          })}
          {BANDS.map(([x, y]) => <div key={x} className="fs-r band"><span>{x}</span><small>{y}</small></div>)}
        </div>
      </div>
    </div>
  )
}

const MODEL_IC = { rf: TreePine, gbt: GitBranch, cart: GitBranch, rule: Combine }
const MODEL_WAIT = [
  { id: 'rf', name: 'Random forest', detail: '80 trees, each on a random part of the pixels and features' },
  { id: 'gbt', name: 'Gradient boosting', detail: "60 small trees, each one fixing the last one's mistakes" },
  { id: 'cart', name: 'Single decision tree', detail: 'one tree, at most 64 leaves' },
  { id: 'rule', name: 'Burn-ratio rule (no learning)', detail: 'dNBR above 0.1, the USGS rule' },
]
function Models({ r, running, pct }) {
  const ms = r?.models || (r ? [{ id: 'rf', name: 'Random forest', detail: '80 trees', accuracy: r.accuracy, kappa: r.kappa, burned_ha: r.burned_ha, lost_tc: r.carbon?.lost_tc }] : MODEL_WAIT)
  const max = Math.max(1, ...ms.map((m) => m.lost_tc || 0)) * 1.08
  const E = r?.ensemble
  return (
    <div className="cw-models">
      <span className="cw-cap">{ms.length} MODELS PREDICT THE BURN, THEN THE CARBON <em>SAME TRAINING PIXELS</em></span>
      {ms.map((m, i) => {
        const Ic = MODEL_IC[m.id] || TreePine
        const prog = r ? 100 : running ? Math.max(0, Math.min(100, ((pct - 30 - i * 9) / 55) * 100)) : 0
        return (
          <div key={m.id} className={'cw-m' + (m.id === 'rule' ? ' rule' : '') + (r ? ' ok' : running && prog > 0 && prog < 100 ? ' run' : '')} style={{ '--i': i }}>
            <div className="cw-m-h"><Ic size={15} /><b>{m.name}</b><small>{m.detail}</small></div>
            {r ? (
              <div className="cw-m-r">
                <div className="cw-m-n"><span>ACCURACY</span><b>{m.accuracy != null ? `${(100 * m.accuracy).toFixed(1)}%` : '—'}</b></div>
                <div className="cw-m-n"><span>KAPPA</span><b>{m.kappa != null ? m.kappa.toFixed(2) : '—'}</b></div>
                <div className="cw-m-n"><span>BURNED</span><b>{haF(m.burned_ha)} <small>HA</small></b></div>
                <div className="cw-m-bar"><span>CARBON KILLED</span><i><em style={{ width: `${(100 * (m.lost_tc || 0)) / max}%` }} />{E && <u style={{ left: `${(100 * E.lost_tc) / max}%` }} />}</i><b>{tc(m.lost_tc)} C</b></div>
              </div>
            ) : (
              <div className="cw-m-train"><i><em style={{ width: `${prog}%` }} /></i><span>{prog >= 100 ? 'predicting…' : prog > 0 ? `training · ${Math.round(prog)}%` : 'waiting for the stack'}</span></div>
            )}
          </div>
        )
      })}
      <div className="cw-ens">
        {E ? (
          <>
            <div><span>AVERAGE OF {E.n} LEARNING MODELS</span><b>{tc(E.lost_tc)} C</b><small>{tc(E.lost_co2e)} CO₂ · carbon killed</small></div>
            <div><span>RANGE</span><b>{tc(E.min_tc)} – {tc(E.max_tc)}</b><small>± {E.spread_pct.toFixed(1)}% between models</small></div>
          </>
        ) : <div className="cw-ens-w">The orange line will mark the average of the learning models. The rule is shown for comparison only.</div>}
      </div>
    </div>
  )
}

// ================================================================ 3. the calculation, the five places the carbon goes
function Calc({ r }) {
  const C = r?.carbon
  const rows = C ? (() => {
    const bh = r.burned_ha || 0, before = C.before_tc || 0, lost = C.lost_tc || 0
    const agb = bh ? before / (bh * 0.47) : 0
    return [
      ['Burned area, random forest', `${num(bh / 0.09)} pixels × 0.09 ha`, `${num(bh)} ha`],
      ['× vegetation biomass (GEDI lidar)', 'mean over the burned pixels', `${num(agb, 1)} t/ha`],
      ['× 0.47 carbon in dry wood (IPCC)', `${num(bh)} × ${num(agb, 1)} × 0.47, pixel by pixel`, `${tc(before)} C`, 'before'],
      ['× share of plants killed', `by burn class 10 / 35 / 70 / 95 %, here ${(100 * (C.lost_share || 0)).toFixed(1)}%`, `${tc(lost)} C`, 'lost'],
      ['× 0.26 burned in the fire itself', 'the rest is dead wood that rots later', `${tc(C.burned_now_tc)} C`],
      ['× 44 / 12, carbon → CO₂', 'one tonne of carbon makes 3.67 t CO₂', `${tc(C.burned_now_co2e)} CO₂`, 'now'],
      ['Over 30 years: × 0.98 × 44 / 12', 'as the dead wood rots (fire-study fate curve)', `${tc(r.fates?.air_co2e ?? (lost * 0.98 * 44) / 12)} CO₂`],
    ]
  })() : null
  return (
    <div className="cw-calc">
      <span className="cw-cap">THE CALCULATION <em>RANDOM FOREST MAP · EARTH ENGINE SUMS EVERY 30 M PIXEL</em></span>
      {(rows || Array.from({ length: 7 }, () => null)).map((x, i) => (
        <div key={i} className={'cw-c' + (x ? ' in' : '') + (x?.[3] ? ' k-' + x[3] : '')} style={{ '--i': i }}>
          <span className="n">{String(i + 1).padStart(2, '0')}</span>
          {x ? <><div><b>{x[0]}</b><small>{x[1]}</small></div><em>{x[2]}</em></> : <div className="sk"><i /><i /></div>}
        </div>
      ))}
      {r && <div className="cw-cars">≈ {num(r.carbon?.cars_year)} cars driven for a year · {tc(r.carbon?.before_tc)} C was there before</div>}
    </div>
  )
}
const FATE_IC = { co2: Cloud, smoke: CloudFog, rot: Leaf, char: Mountain, alive: Sprout }
const FATE_COL = { co2: '#ff6a3d', smoke: '#c2410c', rot: '#ffb38a', char: '#6b6b6b', alive: '#e8e8e8' }
const SINK_TXT = { atmosphere: ['Stays in the air', Wind], ocean: ['Taken up by the ocean', Waves], land: ['Taken up by plants on land', TreePine] }
function Fates({ r }) {
  const F = r?.fates
  return (
    <div className="cw-fates">
      <span className="cw-cap">WHERE THE CARBON GOES · 5 POSSIBILITIES <em>SHARE OF THE CARBON THAT WAS THERE</em></span>
      <div className="cw-fbar">{F ? F.rows.map((x) => <i key={x.key} style={{ flex: Math.max(0.004, x.share), background: FATE_COL[x.key] }} title={x.name} />) : <i className="sk" />}</div>
      <div className="cw-fg">
        {(F?.rows || ['co2', 'smoke', 'rot', 'char', 'alive'].map((key) => ({ key }))).map((x, i) => {
          const Ic = FATE_IC[x.key] || Cloud
          return (
            <div key={x.key} className={'cw-f' + (F ? ' in' : '')} style={{ '--i': i, '--c': FATE_COL[x.key] }}>
              <header><Ic size={16} /><span>{String.fromCharCode(65 + i)}</span></header>
              <b>{x.name || '…'}</b>
              <strong>{F ? tc(x.tc) : '—'} <small>C</small></strong>
              <em>{F ? `${(100 * x.share).toFixed(1)}% · ${tc(x.co2e)} CO₂` : ''}</em>
              <small className="when">{x.when || ''}</small>
              {x.how && <code>{x.how}</code>}
            </div>
          )
        })}
      </div>
      {F && (
        <div className="cw-sinks">
          <span>CO₂ REACHING THE AIR WITHIN 30 YEARS · {tc(F.air_co2e)} · THEN, ON TODAY'S GLOBAL AVERAGE (GLOBAL CARBON BUDGET 2023)</span>
          {F.sinks.map((s) => { const [t, Ic] = SINK_TXT[s.key] || [s.key, Cloud]; return <div key={s.key}><Ic size={15} /><b>{Math.round(100 * s.share)}%</b><small>{t}</small><em>{tc(s.co2e)} CO₂</em></div> })}
        </div>
      )}
    </div>
  )
}

// ================================================================ 4. step cards
export default function ConvWalk({ a, r, running, idx, pct, secs, fire }) {
  const st = r?.steps || {}
  const P = a?.pictures || {}
  const [src, setSrc] = useState({ g: null, gl: null, picture: null, synthetic: true })
  useEffect(() => {
    let on = true
    ;(async () => {
      const ins = { signal: st.signal, severity: P.severity, after: P.after, before: P.before }
      const [big, small] = await Promise.all([burnSignal(ins, SZ, fire?.id || 'fire'), burnSignal(ins, G, fire?.id || 'fire')])
      const pic = st.input || P.after || P.severity || P.before || synthPicture(big.g, SZ)
      if (on) setSrc({ g: big.g, gl: big.synthetic ? resample(big.g, SZ, G) : small.g, picture: pic, synthetic: big.synthetic })
    })()
    return () => { on = false }
  }, [st.signal, st.input, P.severity, P.after, P.before, fire?.id])
  const g = src.g
  const F = useMemo(() => (g ? layers(g, SZ) : null), [g])
  const S = useMemo(() => (F ? Object.fromEntries(Object.entries(F).map(([k, m]) => [k, stats(m)])) : null), [F])
  const urls = useMemo(() => (F ? Object.fromEntries(FILTERS.map((f) => [f.k, urlOf(F[f.k], PAL_OF[f.k], GAMMA_OF[f.k])])) : null), [F])
  const centre = useMemo(() => {
    if (!F || !g) return null
    let best = 0; for (let i = 0; i < g.length; i++) if (g[i] > g[best]) best = i
    return Object.fromEntries(FILTERS.map((f) => [f.k, F[f.k][best]]))
  }, [F, g])
  const corr = useMemo(() => (F ? pearson(F.avg, F.ctx) : null), [F])
  const lone = useMemo(() => {
    if (!F || !S) return null
    let n = 0, m = 0
    for (let i = 0; i < F.avg.length; i++) if (F.avg[i] > S.avg.lo + 0.5 * (S.avg.hi - S.avg.lo)) { m++; if (F.ctx[i] < S.ctx.lo + 0.35 * (S.ctx.hi - S.ctx.lo)) n++ }
    return m ? n / m : 0
  }, [F, S])
  const done = !!r
  const state = (i) => (done ? 'ok' : !running ? 'wait' : i < idx ? 'ok' : i === idx ? 'run' : 'wait')
  const pixels = (a?.area_ha || 0) / 0.09
  const cm = r?.confusion, tp = cm?.[1]?.[1] || 0, fp = cm?.[0]?.[1] || 0, fn = cm?.[1]?.[0] || 0
  const prec = tp + fp ? tp / (tp + fp) : null, rec = tp + fn ? tp / (tp + fn) : null, f1 = prec != null && rec != null && prec + rec ? (2 * prec * rec) / (prec + rec) : null
  const cls = r?.classes || {}
  const card = (i, body, data) => (
    <div className={'cw-card ' + state(i)} key={i}>
      <header><span className="n">{String(i + 1).padStart(2, '0')}</span><b>{CONV_STEPS[i].t}</b><span className="ic">{state(i) === 'ok' ? <Check size={12} /> : state(i) === 'run' ? <Loader2 size={12} className="spinning" /> : null}</span></header>
      <div className="cw-body">{body}</div>
      <p>{CONV_STEPS[i].d}</p>
      {data && <div className="cw-data">{data}</div>}
    </div>
  )
  const kv = (rows) => <dl className="cw-kv">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
  const prevNote = src.synthetic ? 'ILLUSTRATIVE PICTURE' : `${SZ} PX PREVIEW OF THE SCAN`
  return (
    <div className="cw">
      <LiveScan g={src.gl} picture={src.picture} running={running} done={done} pct={pct} idx={idx} secs={secs} />
      <div className="cw-mid">
        <Fusion urls={urls} F={F} centre={centre} />
        <Models r={r} running={running} pct={pct} />
      </div>
      <div className="cw-mid b">
        <Calc r={r} />
        <Fates r={r} />
      </div>
      <div className="cw-sub"><span className="cw-cap">THE 8 STEPS IN DETAIL <em>PICTURES: {prevNote} · NUMBERS MARKED EE COME FROM EARTH ENGINE</em></span></div>
      <div className="cw-cards">
        {card(0, <Map2 src={st.input || src.picture} label="RGB" sub="SENTINEL-2" />,
          kv([['Pictures before · EE', a?.images?.pre ?? '—'], ['Pictures after · EE', a?.images?.post ?? '—'], ['Radar passes · EE', a?.images?.radar ?? '—'], ['30 m pixels in the box · EE', num(pixels)]]))}
        {card(1, <Map2 src={st.signal} g={g} label="SIGNAL" sub={(r?.conv?.signal || 'dNBR').toUpperCase()} />,
          kv([['Mean dNBR · EE', a?.dnbr_mean != null ? a.dnbr_mean.toFixed(3) : '—'], ['Colour range', r?.conv ? `${r.conv.range[0]} → ${r.conv.range[1]}` : '−0.1 → 0.6'], ['Burn classes found · EE', (a?.severity || []).filter((x) => x.area_ha > 0).length + ' of 4'], ['Source', String(a?.severity_source).startsWith('sentinel-2') ? 'Sentinel-2' : 'hotspots']]))}
        {card(2, <Map2 g={F?.avg} label="3×3 AVERAGE" sub="CONV OUTPUT" />, (
          <>
            <div className="cw-k3">{Array.from({ length: 9 }, (_, i) => <span key={i}>1/9</span>)}</div>
            {kv([['Stride', '1 pixel = 30 m'], ['Padding', 'same size out'], ['Multiply-adds · EE area', num(pixels * 9)], ['Output min / mean / max', S ? `${f3(S.avg.lo)} / ${f3(S.avg.mean)} / ${f3(S.avg.hi)}` : '—']])}
            {S && <Hist bins={S.avg.bins} mark={8} />}
          </>
        ))}
        {card(3, <div className="cw-quad"><Map2 src={st.edges} g={F?.sx} pal="mono" gamma={0.6} label="SOBEL X" /><Map2 src={st.texture} g={F?.tex} pal="ember" gamma={0.7} label="TEXTURE" /><Map2 g={F?.lap} pal="mono" gamma={0.5} label="LAPLACIAN" /><Map2 g={F?.sy} pal="mono" gamma={0.6} label="SOBEL Y" /></div>, (
          <table className="cw-t6"><thead><tr><th>FILTER</th><th>SIZE</th><th>MEAN</th><th>MAX</th><th>STRONG</th><th /></tr></thead>
            <tbody>{FILTERS.map((x) => <tr key={x.k}><td>{x.name}</td><td>{x.size}</td><td>{S ? f3(S[x.k].mean) : '—'}</td><td>{S ? f3(S[x.k].hi) : '—'}</td><td>{S ? `${(100 * S[x.k].strong).toFixed(0)}%` : '—'}</td><td>{S && <Hist bins={S[x.k].bins} />}</td></tr>)}</tbody>
          </table>
        ))}
        {card(4, <Map2 src={st.smooth} g={F?.ctx} label="7×7 CONTEXT" sub="210 × 210 M" />, (
          <>
            <div className="cw-rf">{[[3, '90 m', '0.81 ha'], [5, '150 m', '2.25 ha'], [7, '210 m', '4.41 ha']].map(([n, m, h]) => <div key={n}><i style={{ width: `${n * 8}px`, height: `${n * 8}px` }} /><b>{n}×{n}</b><small>{m} · {h}</small></div>)}</div>
            {kv([['3×3 vs 7×7 agreement', corr != null ? `r = ${corr.toFixed(2)}` : '—'], ['Bright 3×3 pixels the 7×7 calls isolated', lone != null ? `${(100 * lone).toFixed(1)}%` : '—'], ['Pixels per window', '9 → 25 → 49']])}
          </>
        ))}
        {card(5, st.labels ? <Map2 src={st.labels} label="LABELS" sub="ORANGE BURNED · WHITE NOT" /> : state(5) === 'wait' ? <div className="cw-wait">waiting for the hotspot labels…</div> : <LabelMap g={g} label="LABELS" sub="ORANGE BURNED · WHITE NOT" />, (
          <>
            <div className="cw-bal">
              {[['TRAIN', cls.train], ['TEST', cls.test]].map(([k, c]) => {
                const b = +(c?.['1'] ?? 0), n0 = +(c?.['0'] ?? 0), t = b + n0 || 1
                return <div key={k}><span>{k}</span><i><em style={{ width: `${(100 * b) / t}%` }} /></i><small>{c ? `${num(b)} burned · ${num(n0)} not` : '—'}</small></div>
              })}
            </div>
            {kv([['Burned label · EE', 'hotspot pixel, dNBR > 0.2'], ['Not-burned label · EE', '> 2 km from fire, dNBR < 0.08'], ['Hotspot area · EE', a?.hotspot_ha != null ? `${num(a.hotspot_ha)} ha` : '—'], ['Split', '70 % teach · 30 % test']])}
          </>
        ))}
        {card(6, st.prob ? <Map2 src={st.prob} label="BURN PROBABILITY" sub="FOREST VOTE" /> : <div className="cw-trees">{Array.from({ length: 80 }, (_, i) => <i key={i} className={i < (done ? 80 : (pct / 100) * 80) ? 'on' : ''} />)}</div>, (
          <>
            <div className="cw-acc">{(r?.models || MODEL_WAIT).map((m) => <div key={m.id}><span>{m.name}</span><i><em style={{ width: `${m.accuracy != null ? Math.max(0, (m.accuracy - 0.5) * 200) : 0}%` }} /></i><b>{m.accuracy != null ? `${(100 * m.accuracy).toFixed(1)}%` : '—'}</b></div>)}</div>
            <div className="cw-imp">{(r?.importance || []).slice(0, 5).map((x) => <div key={x.feature}><span>{x.feature}</span><b>{(100 * x.share).toFixed(0)}%</b></div>)}</div>
          </>
        ))}
        {card(7, r?.picture ? <Map2 src={r.picture} label="BURNED" sub="ML MAP" /> : done ? <ResultMap g={g} F={F} label="BURNED" sub="P > 0.5" /> : <div className="cw-wait">waiting for the vote…</div>, (
          <>
            <div className="cw-cm">
              <span /><span>PRED NOT</span><span>PRED BURNED</span>
              <span>TRUE NOT</span><b className="ok">{cm?.[0]?.[0] ?? '—'}</b><b>{cm?.[0]?.[1] ?? '—'}</b>
              <span>TRUE BURNED</span><b>{cm?.[1]?.[0] ?? '—'}</b><b className="ok">{cm?.[1]?.[1] ?? '—'}</b>
            </div>
            {kv([['Precision', prec != null ? `${(100 * prec).toFixed(1)}%` : '—'], ['Recall', rec != null ? `${(100 * rec).toFixed(1)}%` : '—'], ['F1', f1 != null ? f1.toFixed(3) : '—'],
              ['ML / dNBR / hotspots · EE', r?.compare ? `${num(r.compare.ml_ha)} / ${String(a?.severity_source).startsWith('sentinel-2') ? num(r.compare.dnbr_ha) : '—'} / ${num(r.compare.hotspot_ha)} ha` : '—']])}
          </>
        ))}
      </div>
    </div>
  )
}

/** Step 6 preview: sample points on the burn signal, orange where it is strong (burned), white where it is weak. */
function LabelMap({ g, seed = 977, label, sub }) {
  const ref = useRef(null)
  useEffect(() => {
    const cv = ref.current; if (!cv || !g) return
    const S = SZ * 2; cv.width = S; cv.height = S
    const ctx = cv.getContext('2d'), id = ctx.createImageData(S, S)
    for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) { const v = 14 + 40 * g[(y >> 1) * SZ + (x >> 1)], k = (y * S + x) * 4; id.data[k] = id.data[k + 1] = id.data[k + 2] = v; id.data[k + 3] = 255 }
    ctx.putImageData(id, 0, 0)
    let s0 = seed >>> 0; const rnd = () => ((s0 = (s0 * 1664525 + 1013904223) >>> 0) / 4294967296)
    for (let n = 0; n < 700; n++) {
      const x = Math.floor(rnd() * SZ), y = Math.floor(rnd() * SZ), v = g[y * SZ + x]
      if (v > 0.5) { ctx.fillStyle = '#ff6a3d'; ctx.fillRect(x * 2 - 2, y * 2 - 2, 5, 5) }
      else if (v < 0.12 && rnd() < 0.5) { ctx.strokeStyle = '#fff'; ctx.lineWidth = 1; ctx.strokeRect(x * 2 - 2, y * 2 - 2, 4, 4) }
    }
  }, [g, seed])
  return <figure className="cw-map"><canvas ref={ref} /><figcaption><b>{label}</b>{sub && <span>{sub}</span>}</figcaption></figure>
}
/** Step 8 preview: a probability from the context map and the signal, cut at one half, over the grey picture. */
function ResultMap({ g, F, label, sub }) {
  const ref = useRef(null)
  useEffect(() => {
    const cv = ref.current; if (!cv || !g || !F) return
    cv.width = SZ; cv.height = SZ
    const ctx = cv.getContext('2d'), id = ctx.createImageData(SZ, SZ)
    let hi = 0; for (const v of F.ctx) hi = Math.max(hi, v)
    for (let i = 0; i < SZ * SZ; i++) {
      const p = 1 / (1 + Math.exp(-10 * (0.65 * F.ctx[i] / (hi || 1) + 0.35 * g[i] - 0.42)))
      const k = i * 4, grey = 20 + 50 * g[i]
      if (p > 0.5) { const t = (p - 0.5) * 2; id.data[k] = 200 + 55 * t; id.data[k + 1] = 70 + 40 * t; id.data[k + 2] = 30 + 20 * t }
      else { id.data[k] = id.data[k + 1] = id.data[k + 2] = grey }
      id.data[k + 3] = 255
    }
    ctx.putImageData(id, 0, 0)
  }, [g, F])
  return <figure className="cw-map"><canvas ref={ref} /><figcaption><b>{label}</b>{sub && <span>{sub}</span>}</figcaption></figure>
}
