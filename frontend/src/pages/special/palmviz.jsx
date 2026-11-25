import { useEffect, useMemo, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { STYLE } from '../live/LiveMap'
import { num } from '../../format'
import { maxDpr } from '../../perf.js'

/* Palm detection visuals. Nothing here is a box: a round loupe on the real satellite picture, an iris of rings
   around it, a palm frond of provinces, a honeycomb of the detection chain, tree rings of planting age. */

export const PC = {                       // validated categorical set (dark surface), always direct-labelled
  industrial: '#c27a28', smallholder: '#4590cc', fresh: '#c8639c', forest: '#3f8f3f',
  sand: '#d9bc85', other: 'rgba(233,240,236,.16)', ink: '#f3eee2',
}
const TAU = Math.PI * 2
const pol = (cx, cy, r, a) => [cx + r * Math.cos(a), cy + r * Math.sin(a)]
function arc(cx, cy, r0, r1, a0, a1) {
  const big = a1 - a0 > Math.PI ? 1 : 0
  const [x0, y0] = pol(cx, cy, r1, a0), [x1, y1] = pol(cx, cy, r1, a1), [x2, y2] = pol(cx, cy, r0, a1), [x3, y3] = pol(cx, cy, r0, a0)
  return `M${x0},${y0} A${r1},${r1} 0 ${big} 1 ${x1},${y1} L${x2},${y2} A${r0},${r0} 0 ${big} 0 ${x3},${y3} Z`
}
const leaf = (L, W) => `M0,0 Q${L * 0.42},${-W} ${L},0 Q${L * 0.42},${W} 0,0 Z`
export const haShort = (h) => (h == null ? '—' : h >= 1e6 ? `${(h / 1e6).toFixed(2)}M ha` : h >= 1e4 ? `${num(h / 1e3, 0)}k ha` : h >= 1e3 ? `${num(h / 1e3, 1)}k ha` : `${num(h)} ha`)

/** Slices of the land in a circle (or of Indonesia): typed palm, new palm, other palm, forest, other land. */
export function classSlices(r) {
  if (!r) return []
  const ind = r.industrial_ha || 0, sm = r.smallholder_ha || 0, nw = r.new_ha || 0
  const untyped = Math.max(0, (r.palm_ha || 0) - ind - sm - nw)
  const land = Math.max(r.land_ha || 0, (r.palm_ha || 0) + (r.forest_ha || 0))
  return [
    { id: 'ind', label: 'Industrial estates', ha: ind, c: PC.industrial },
    { id: 'sm', label: 'Smallholder farms', ha: sm, c: PC.smallholder },
    { id: 'new', label: 'New since 2019', ha: nw, c: PC.fresh },
    { id: 'un', label: 'Palm, type unknown', ha: untyped, c: PC.sand },
    { id: 'for', label: 'Forest', ha: r.forest_ha || 0, c: PC.forest },
    { id: 'oth', label: 'Other land', ha: Math.max(0, land - (r.palm_ha || 0) - (r.forest_ha || 0)), c: PC.other },
  ].filter((s) => s.ha > 0)
}

/* ------------------------------------------------------------------ the loupe: real imagery, close enough to see crowns */
export function Loupe({ lon, lat, palmUrl, zoom = 16.3, size = 192, scanning = false, grid = false, overlay = true }) {
  const el = useRef(null)
  const map = useRef(null)
  const [ready, setReady] = useState(false)
  useEffect(() => {
    const st = JSON.parse(JSON.stringify(STYLE))
    st.layers = st.layers.filter((l) => l.id !== 'labels')
    st.sources.imagery.maxzoom = 17                     // deeper Esri tiles are missing in much of rural Indonesia: stretch z17 instead
    st.layers.find((l) => l.id === 'imagery').paint = { 'raster-brightness-max': 0.95, 'raster-saturation': -0.05, 'raster-contrast': 0.12 }
    const m = new maplibregl.Map({ container: el.current, pixelRatio: maxDpr(), style: st, center: [lon, lat], zoom, attributionControl: false, dragRotate: false,
      pitchWithRotate: false, fadeDuration: 0, preserveDrawingBuffer: true })
    m.touchZoomRotate.disableRotation()
    map.current = m
    m.on('load', () => setReady(true))
    return () => m.remove()
  }, [])
  useEffect(() => { map.current?.flyTo({ center: [lon, lat], zoom, duration: 1600, essential: true }) }, [lon, lat, zoom])
  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    if (m.getLayer('palm')) { m.removeLayer('palm'); m.removeSource('palm') }
    if (palmUrl) {
      m.addSource('palm', { type: 'raster', tiles: [palmUrl], tileSize: 256 })
      m.addLayer({ id: 'palm', type: 'raster', source: 'palm', paint: { 'raster-opacity': overlay ? 0.42 : 0, 'raster-opacity-transition': { duration: 400 } } })
    }
  }, [ready, palmUrl])
  useEffect(() => { if (ready && map.current?.getLayer('palm')) map.current.setPaintProperty('palm', 'raster-opacity', overlay ? 0.42 : 0) }, [ready, overlay])

  // metres per pixel at this zoom: the 9 m triangular planting grid drawn to scale
  const mpp = (156543.03 * Math.cos((lat * Math.PI) / 180)) / 2 ** zoom
  const sp = 9 / mpp
  const across = Math.round((size * mpp) / 10) * 10
  return (
    <div className={'pl-loupe' + (scanning ? ' scanning' : '')} style={{ width: size, height: size }}>
      <div ref={el} className="pl-loupe-map" />
      {grid && sp > 3 && (
        <svg className="pl-lattice" viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
          <defs>
            <pattern id="tri9" width={sp} height={sp * 0.866 * 2} patternUnits="userSpaceOnUse">
              <circle cx={0} cy={0} r={1.1} /><circle cx={sp} cy={0} r={1.1} /><circle cx={sp / 2} cy={sp * 0.866} r={1.1} />
              <circle cx={0} cy={sp * 1.732} r={1.1} /><circle cx={sp} cy={sp * 1.732} r={1.1} />
            </pattern>
          </defs>
          <rect width={size} height={size} fill="url(#tri9)" />
        </svg>
      )}
      <span className="pl-sweep" />
      <svg className="pl-reticle" viewBox="0 0 100 100" aria-hidden="true">
        <path d="M50 8 V20 M50 80 V92 M8 50 H20 M80 50 H92" />
        <circle cx="50" cy="50" r="2.2" />
      </svg>
      <span className="pl-across">{across >= 1000 ? `${(across / 1000).toFixed(1)} km` : `${across} m`} across</span>
    </div>
  )
}

/* ------------------------------------------------------------------ the iris: a brass instrument around the loupe.
   Inner ring = what grows in the circle (read against the bezel's 0–100 scale); upper leaflets = how sure the palm model is. */
export function Iris({ slices = [], hist = null, threshold = 0.6, size = 420, loupe, busy }) {
  const c = size / 2, RL = size * 0.25, r0 = RL + 10, r1 = RL + 17, bz = RL + 23
  const tot = slices.reduce((q, x) => q + x.ha, 0) || 1
  const gap = slices.length > 1 ? 0.018 : 0
  let a = -Math.PI / 2
  const arcs = slices.map((x) => {
    const span = (TAU * x.ha) / tot
    const out = { ...x, a0: a + gap / 2, a1: a + Math.max(span - gap / 2, gap * 0.6) }
    a += span
    return out
  })
  const A0 = (-150 * Math.PI) / 180, A1 = (-30 * Math.PI) / 180
  const bins = hist || Array.from({ length: 10 }, (_, i) => ({ lo: i / 10, share: 0 }))
  const maxS = Math.max(0.0001, ...bins.map((x) => x.share))
  const fb = bz + 17, fmax = size / 2 - fb - 16
  const angOf = (i) => A0 + ((A1 - A0) * (i + 0.5)) / bins.length
  const thrA = A0 + (A1 - A0) * threshold
  const ticks = useMemo(() => Array.from({ length: 100 }, (_, i) => i), [])
  const P = (r, t) => pol(c, c, r, t)
  return (
    <div className={'pl-iris' + (busy ? ' busy' : '')} style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} className="pl-iris-svg">
        <defs>
          <path id="capArc" d={`M${P(fb + fmax + 7, A0 - 0.06).join(',')} A${fb + fmax + 7},${fb + fmax + 7} 0 0 1 ${P(fb + fmax + 7, thrA - 0.07).join(',')}`} />
          <linearGradient id="brassLeaf" x1="0" x2="1"><stop offset="0" stopColor="#e9d3a0" /><stop offset=".7" stopColor="#b8935a" /><stop offset="1" stopColor="#8a6a3d" /></linearGradient>
          <radialGradient id="irisHalo"><stop offset="48%" stopColor="#c9a86a" stopOpacity=".09" /><stop offset="100%" stopColor="#c9a86a" stopOpacity="0" /></radialGradient>
        </defs>
        <circle cx={c} cy={c} r={size / 2} fill="url(#irisHalo)" />
        <circle cx={c} cy={c} r={RL + 4} className="pl-hair" />
        {arcs.map((x) => <path key={x.id} d={arc(c, c, r0, r1, x.a0, x.a1)} fill={x.c} className="pl-arc"><title>{`${x.label}: ${haShort(x.ha)} (${((100 * x.ha) / tot).toFixed(0)}%)`}</title></path>)}
        <circle cx={c} cy={c} r={bz} className="pl-hair" />
        {ticks.map((i) => {
          const t = -Math.PI / 2 + (i / 100) * TAU, maj = i % 10 === 0, mid = i % 5 === 0
          const [x0, y0] = P(bz + 1.5, t), [x1, y1] = P(bz + (maj ? 9 : mid ? 6 : 3.5), t)
          return <line key={i} x1={x0} y1={y0} x2={x1} y2={y1} className={'pl-tick' + (maj ? ' maj' : '')} />
        })}
        {[25, 50, 75].map((v) => { const [x, y] = P(bz + 19, -Math.PI / 2 + (v / 100) * TAU); return <text key={v} x={x} y={y + 4} className="pl-bz-n">{v}</text> })}
        {bins.map((x, i) => {
          const ang = angOf(i), k = Math.sqrt(x.share / maxS), L = 5 + (fmax - 5) * k
          const [px, py] = P(fb, ang)
          const on = x.lo + 0.05 >= threshold
          return (
            <g key={i} transform={`translate(${px} ${py}) rotate(${(ang * 180) / Math.PI})`} className={'pl-frond' + (on ? ' on' : '')}>
              <path d={leaf(L, 3.5 + 4.5 * k)} style={{ transform: `scaleX(${hist ? 1 : 0.15})`, transitionDelay: `${i * 50}ms` }} />
              <title>{`Palm probability ${x.lo.toFixed(1)} to ${(x.lo + 0.1).toFixed(1)}: ${(100 * x.share).toFixed(1)}% of the vegetated land`}</title>
            </g>
          )
        })}
        <line x1={P(fb - 3, thrA)[0]} y1={P(fb - 3, thrA)[1]} x2={P(fb + fmax + 2, thrA)[0]} y2={P(fb + fmax + 2, thrA)[1]} className="pl-thr" />
        <path d={`M${P(fb - 9, thrA).join(',')} L${P(fb - 3, thrA + 0.035).join(',')} L${P(fb - 3, thrA - 0.035).join(',')} Z`} className="pl-thr-pt" />
        <text className="pl-cap"><textPath href="#capArc" startOffset="50%">how sure the palm model is</textPath></text>
        {(() => { const [x, y] = P(fb + fmax + 7, thrA); return <text x={x + 4} y={y + 4} className="pl-thr-t">{threshold} counts as palm</text> })()}
      </svg>
      <div className="pl-iris-core" style={{ width: RL * 2, height: RL * 2 }}>{loupe}</div>
    </div>
  )
}

/** Small leaf-shaped legend glyph. */
export const LeafDot = ({ c }) => <svg width="14" height="10" viewBox="0 0 14 10" aria-hidden="true"><path d="M1 5 Q6 -1 13 5 Q6 11 1 5Z" fill={c} /></svg>

/* ------------------------------------------------------------------ provinces as one palm frond (longest leaflets at the base) */
export function Frond({ provs = [], onPick, active }) {
  const el = useRef(null)
  const [W, setW] = useState(1000)
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setW(Math.max(420, e.contentRect.width)))
    ro.observe(el.current)
    return () => ro.disconnect()
  }, [])
  const H = 212
  const n = Math.min(provs.length, Math.max(6, Math.floor(W / 74)))
  const P = (t) => {                                  // the rachis: a quadratic curve rising gently to the tip
    const x0 = 16, y0 = H * 0.53, cx = W * 0.5, cy = H * 0.43, x1 = W - 10, y1 = H * 0.5
    const u = 1 - t
    return [u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1,
      Math.atan2(2 * u * (cy - y0) + 2 * t * (y1 - cy), 2 * u * (cx - x0) + 2 * t * (x1 - cx))]
  }
  const max = Math.max(1, ...provs.map((p) => p.palm_ha))
  const items = provs.slice(0, n).map((p, i) => {
    const t = 0.05 + (0.9 * i) / Math.max(1, n - 1)
    const [x, y, tan] = P(t)
    const up = i % 2 === 0
    const ang = tan + (up ? -1 : 1) * (58 * Math.PI) / 180
    const L = 20 + 50 * Math.sqrt(p.palm_ha / max)
    return { p, x, y, ang, L, up, tip: [x + L * Math.cos(ang), y + L * Math.sin(ang)], f: Math.min(1, p.new_ha / Math.max(1, p.palm_ha)) }
  })
  const fill = Array.from({ length: Math.floor(W / 9) }, (_, i) => {      // the frond's own small leaflets, for the shape
    const t = 0.02 + (0.97 * i) / Math.floor(W / 9)
    const [x, y, tan] = P(t)
    const up = i % 2 === 0
    return { x, y, ang: tan + (up ? -1 : 1) * ((50 + 14 * t) * Math.PI) / 180, L: 26 * (1 - 0.55 * t) + 4 * Math.sin(i * 2.3) }
  })
  const spine = Array.from({ length: 41 }, (_, i) => P(i / 40)).map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join('')
  return (
    <div ref={el} className="pl-frond-wrap">
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="pl-frond-svg">
        <defs>
          {items.map((it, i) => (
            <linearGradient key={i} id={`lf${i}`} x1="0" x2="1" y1="0" y2="0" gradientUnits="objectBoundingBox">
              <stop offset={0} stopColor="#e9d3a0" stopOpacity=".95" /><stop offset={Math.max(0, 1 - it.f - 0.02)} stopColor="#b8935a" stopOpacity=".55" />
              <stop offset={Math.max(0, 1 - it.f)} stopColor={PC.fresh} /><stop offset={1} stopColor={PC.fresh} />
            </linearGradient>
          ))}
        </defs>
        {fill.map((f, i) => <path key={i} d={leaf(f.L, 2.2)} transform={`translate(${f.x.toFixed(1)} ${f.y.toFixed(1)}) rotate(${((f.ang * 180) / Math.PI).toFixed(1)})`} className="pl-fill" />)}
        <path d={spine} className="pl-rachis" />
        {items.map((it, i) => (
          <g key={it.p.name} className={'pl-leaflet' + (active === it.p.name ? ' on' : '')} onClick={() => onPick?.(it.p)} role="button" tabIndex={0}
            onKeyDown={(e) => { if (e.key === 'Enter') onPick?.(it.p) }}>
            <path d={leaf(it.L, 8 + it.L / 9)} transform={`translate(${it.x} ${it.y}) rotate(${(it.ang * 180) / Math.PI})`} fill={`url(#lf${i})`} className="pl-leaf" />
            <line x1={it.x} y1={it.y} x2={it.tip[0]} y2={it.tip[1]} className="pl-midrib" />
            <text x={it.tip[0]} y={it.up ? it.tip[1] - 19 : it.tip[1] + 15} className="pl-leaf-n">{it.p.name}</text>
            <text x={it.tip[0]} y={it.up ? it.tip[1] - 6 : it.tip[1] + 28} className="pl-leaf-v">{haShort(it.p.palm_ha)}{it.p.new_ha > 0 ? <tspan className="nw"> +{haShort(it.p.new_ha)}</tspan> : null}</text>
            <circle cx={it.x} cy={it.y} r={22} className="pl-hit" />
          </g>
        ))}
      </svg>
    </div>
  )
}

/* ------------------------------------------------------------------ Indonesia as a honeycomb: each cell is 5 % of all the palm */
export function HexWaffle({ shares, cells = 20 }) {
  // shares: [{c, v}] summing to <= 1
  const out = []
  let acc = 0, k = 0
  for (const s of shares) {
    acc += s.v * cells
    while (k < Math.round(acc) && k < cells) out.push(s.c), k++
  }
  while (out.length < cells) out.push(PC.sand)
  const w = 17, h = 19.6
  const cols = cells / 2
  return (
    <svg width={cols * w + w / 2 + 2} height={h * 1.75 + 2} className="pl-waffle" aria-hidden="true">
      {out.map((c, i) => {
        const row = i % 2, col = Math.floor(i / 2)
        const x = col * w + (row ? w / 2 : 0) + 1, y = row * h * 0.75 + 1
        const pts = [[w / 2, 0], [w, h / 4], [w, (3 * h) / 4], [w / 2, h], [0, (3 * h) / 4], [0, h / 4]].map(([a, b]) => `${x + a * 0.9 + w * 0.05},${y + b * 0.9 + h * 0.05}`).join(' ')
        return <polygon key={i} points={pts} fill={c} style={{ animationDelay: `${i * 40}ms` }} />
      })}
    </svg>
  )
}

/* ------------------------------------------------------------------ the detection chain as a honeycomb */
export function Honeycomb({ steps }) {
  return (
    <div className="pl-comb" style={{ '--n': steps.length }}>
      {steps.map((s, i) => (
        <div key={i} className={'pl-hex' + (i % 2 ? ' low' : '') + (s.on ? ' on' : '')} style={{ '--i': i, transitionDelay: `${i * 110}ms` }}>
          <div className="pl-hex-in">
            <span className="pl-hex-n">{i + 1}</span>
            <b>{s.title}</b>
            <span className="pl-hex-v num">{s.value ?? '…'}</span>
            <small>{s.note}</small>
          </div>
        </div>
      ))}
    </div>
  )
}

/* ------------------------------------------------------------------ what separates palm from the rest: one dumbbell per signal */
const DOM = { vhvv: [-11, -3], vhsd: [0, 3], ndvi: [0.2, 0.95], ndmi: [-0.1, 0.55], tex: [0, 0.14] }
const VERB = {
  vhvv: (d) => `palms read ${Math.abs(d).toFixed(1)} dB ${d < 0 ? 'lower' : 'higher'}: the radar echo of a crown is different`,
  vhsd: (d) => `${d < 0 ? 'smoother' : 'rougher'} radar texture over palms (even rows)`,
  ndvi: (d) => `${d > 0 ? 'greener' : 'less green'} than the land around`,
  ndmi: (d) => `${d > 0 ? 'wetter' : 'drier'} leaves than the land around`,
  tex: (d) => `${d < 0 ? 'more even' : 'more uneven'} canopy: same-age crowns on a grid`,
}
export function Dumbbells({ signals = [] }) {
  const rows = signals.filter((s) => s.palm != null && s.other != null)
  if (!rows.length) return <p className="faint">No clear satellite pixels in the centre of this circle in the last 12 months.</p>
  const W = 560, L = 0, R = W, rh = 66
  return (
    <svg viewBox={`0 0 ${W} ${rows.length * rh + 6}`} className="pl-dumb" role="img" aria-label="Satellite signals over palms and other land">
      {rows.map((s, i) => {
        const [a, b] = DOM[s.id] || [Math.min(s.palm, s.other) * 1.5, Math.max(s.palm, s.other) * 1.5]
        const x = (v) => L + ((Math.min(b, Math.max(a, v)) - a) / (b - a)) * (R - L)
        const y = i * rh + 34, d = s.palm - s.other
        const fmt = (v) => (s.unit === 'dB' ? `${v.toFixed(1)} dB` : v.toFixed(s.id === 'tex' ? 3 : 2))
        const xp = x(s.palm), xo = x(s.other)
        return (
          <g key={s.id}>
            <text x={0} y={y - 17} className="pl-d-name">{s.name}</text>
            <text x={W} y={y - 17} className="pl-d-verb" textAnchor="end">{VERB[s.id]?.(d) || ''}</text>
            <line x1={L} x2={R} y1={y} y2={y} className="pl-d-track" />
            <line x1={xp} x2={xo} y1={y} y2={y} className="pl-d-gap" />
            <circle cx={xo} cy={y} r={6} className="pl-d-o" /><circle cx={xp} cy={y} r={7} className="pl-d-p" />
            <text x={xp} y={y + 19} className="pl-d-v p" textAnchor={xp < xo ? 'end' : 'start'} dx={xp < xo ? 4 : -4}>palm {fmt(s.palm)}</text>
            <text x={xo} y={y + 19} className="pl-d-v" textAnchor={xp < xo ? 'start' : 'end'} dx={xp < xo ? -4 : 4}>other {fmt(s.other)}</text>
          </g>
        )
      })}
    </svg>
  )
}

/* ------------------------------------------------------------------ planting age as the rings of a tree trunk */
export const AGE = [
  { id: 'a0', label: 'No forest cleared since 2001', sub: 'palms older than about 20 years, or planted on old farmland', c: '#7d5d33', det: '88%', detNote: 'palms over 20 years' },
  { id: 'a1', label: 'Forest cleared 2001–2010', sub: 'roughly 14 to 24 years old', c: '#a98148', det: '88%', detNote: 'palms 11–20 years' },
  { id: 'a2', label: 'Forest cleared 2011–2018', sub: 'roughly 6 to 13 years old', c: '#d9bc85', det: '81–88%', detNote: 'palms 6–20 years' },
  { id: 'a3', label: 'Forest cleared 2019 or later', sub: 'young palms, about 5 years or less', c: PC.fresh, det: '37–69%', detNote: 'palms 0–5 years: the hardest', warn: true },
]
export function TreeRings({ bands = [] }) {
  const by = Object.fromEntries(bands.map((b) => [b.id, b.ha]))
  const tot = AGE.reduce((a, b) => a + (by[b.id] || 0), 0)
  if (!tot) return <p className="faint">No palms in this circle.</p>
  const S = 260, c = S / 2, R = S / 2 - 8
  let cum = 0
  const rings = AGE.map((b, i) => {
    cum += by[b.id] || 0
    return { ...b, ha: by[b.id] || 0, r: R * Math.sqrt(cum / tot), ph: i * 1.7 }
  })
  const wob = (r, ph) => Array.from({ length: 121 }, (_, k) => {
    const t = (k / 120) * TAU
    const rr = r * (1 + 0.02 * Math.sin(5 * t + ph) + 0.011 * Math.sin(11 * t + 2 * ph) + 0.008 * Math.sin(3 * t - ph))
    return `${k ? 'L' : 'M'}${(c + rr * Math.cos(t)).toFixed(1)},${(c + rr * Math.sin(t)).toFixed(1)}`
  }).join('') + 'Z'
  // each band drawn as stippled growth lines: dots placed along wobbly circles, like a trunk cut seen through a scanner
  const dots = (() => {
    const out = []
    let rin = 0
    rings.forEach((b, bi) => {
      const lines = Math.max(1, Math.round((b.r - rin) / 3.6))
      for (let l = 0; l < lines; l++) {
        const r = rin + ((l + 0.5) * (b.r - rin)) / lines
        const n = Math.max(8, Math.round((TAU * r) / 3.3))
        for (let k = 0; k < n; k++) {
          const t = (k / n) * TAU + ((l * 7.3) % 1)
          const rr = r * (1 + 0.02 * Math.sin(5 * t + b.ph) + 0.011 * Math.sin(11 * t + 2 * b.ph) + 0.008 * Math.sin(3 * t - b.ph))
          const j = Math.sin(k * 12.9898 + l * 78.233 + bi) * 43758.5453
          const jit = j - Math.floor(j)
          out.push({ x: c + rr * Math.cos(t), y: c + rr * Math.sin(t), c: b.c, o: 0.45 + 0.55 * jit, s: 0.7 + 0.7 * jit })
        }
      }
      rin = b.r
    })
    return out
  })()
  return (
    <div className="pl-rings">
      <svg viewBox={`0 0 ${S} ${S}`} width={S} height={S} className="pl-rings-svg" role="img" aria-label="Palm area by planting age">
        {[...rings].reverse().map((b) => b.r > 0.5 && <path key={b.id} d={wob(b.r, b.ph)} fill={b.c} className="pl-ring"><title>{`${b.label}: ${haShort(b.ha)}`}</title></path>)}
        <g className="pl-stip">{dots.map((d, i) => <circle key={i} cx={d.x.toFixed(1)} cy={d.y.toFixed(1)} r={d.s.toFixed(2)} fill={d.c} opacity={d.o.toFixed(2)} />)}</g>
        {rings.map((b) => b.r > 0.5 && <path key={'e' + b.id} d={wob(b.r, b.ph)} className="pl-ring-edge" />)}
        <path d={`M${c},${c} L${c + R * 0.98},${c - R * 0.12}`} className="pl-crack" />
        <circle cx={c} cy={c} r={3} className="pl-pith" />
      </svg>
      <ol className="pl-ring-key">
        {[...rings].reverse().map((b) => (
          <li key={b.id} className={b.warn ? 'warn' : ''}>
            <i style={{ background: b.c }} />
            <div><b>{b.label}</b><span>{b.sub}</span></div>
            <em className="num">{haShort(b.ha)}<small>{((100 * b.ha) / tot).toFixed(0)}%</small></em>
            <span className="pl-det" title={`Share of palms our detector found at this age (${b.detNote}), from our own validation`}>found {b.det}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}

/* ------------------------------------------------------------------ do the 2019 map and today's model agree? area-true Venn */
function lens(r1, r2, d) {
  if (d >= r1 + r2) return 0
  if (d <= Math.abs(r1 - r2)) return Math.PI * Math.min(r1, r2) ** 2
  const a = r1 * r1 * Math.acos((d * d + r1 * r1 - r2 * r2) / (2 * d * r1)), b = r2 * r2 * Math.acos((d * d + r2 * r2 - r1 * r1) / (2 * d * r2))
  return a + b - 0.5 * Math.sqrt((-d + r1 + r2) * (d + r1 - r2) * (d - r1 + r2) * (d + r1 + r2))
}
export function Venn({ agree }) {
  if (!agree) return null
  const A = agree.both_ha + agree.only_2019_ha, B = agree.both_ha + agree.only_now_ha
  if (!A && !B) return <p className="faint">Neither map has palms here.</p>
  const W = 560, H = 210, k = Math.sqrt(Math.max(A, B) / Math.PI) / 84
  const r1 = Math.sqrt(A / Math.PI) / k, r2 = Math.sqrt(B / Math.PI) / k
  const target = agree.both_ha / (k * k)
  let lo = Math.abs(r1 - r2), hi = r1 + r2
  for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (lens(r1, r2, m) > target) lo = m; else hi = m }
  const d = (lo + hi) / 2
  const cx = W / 2, cy = H / 2, x1 = cx - d / 2, x2 = cx + d / 2
  const pctAgree = (100 * agree.both_ha) / Math.max(1, agree.both_ha + agree.only_2019_ha + agree.only_now_ha)
  const side = (x, anchor, title, sub, ha, why) => (
    <g className="pl-v-side">
      <text x={x} y={cy - 26} textAnchor={anchor} className="pl-v-cap">{title}</text>
      <text x={x} y={cy - 11} textAnchor={anchor} className="pl-v-s">{sub}</text>
      <text x={x} y={cy + 14} textAnchor={anchor} className="pl-v-ha">only here {haShort(ha)}</text>
      <text x={x} y={cy + 29} textAnchor={anchor} className="pl-v-s">{why}</text>
    </g>
  )
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="pl-venn" role="img" aria-label="Agreement between the 2019 palm map and today's palm model">
      <circle cx={x1} cy={cy} r={Math.max(r1, 0.1)} className="pl-v-a" />
      <circle cx={x2} cy={cy} r={Math.max(r2, 0.1)} className="pl-v-b" />
      <text x={cx} y={cy + 6} className="pl-v-big" textAnchor="middle">{pctAgree.toFixed(0)}%</text>
      <text x={cx} y={cy + 32} className="pl-v-s" textAnchor="middle">both agree · {haShort(agree.both_ha)}</text>
      {side(Math.min(x1 - r1, cx - 92) - 12, 'end', '2019 map', 'Descals et al., dashed', agree.only_2019_ha, 'cut, replanted or missed')}
      {side(Math.max(x2 + r2, cx + 92) + 12, 'start', "Today's model", 'Forest Data Partnership', agree.only_now_ha, 'new, or missed in 2019')}
    </svg>
  )
}

/* ------------------------------------------------------------------ the scan log: lines appear one after another */
export function ScanLog({ lines }) {
  const [n, setN] = useState(0)
  const key = lines.map((l) => l.k).join('|')
  useEffect(() => {
    if (n >= lines.length) return
    const t = setTimeout(() => setN((x) => x + 1), 260)
    return () => clearTimeout(t)
  }, [n, key])
  useEffect(() => { setN((x) => Math.min(x, lines.length)) }, [key])
  return (
    <ol className="pl-log">
      {lines.slice(0, n).map((l) => <li key={l.k} className={l.dim ? 'dim' : ''}><span>›</span>{l.t}</li>)}
      {n < lines.length && <li className="cur"><span>›</span><i /></li>}
    </ol>
  )
}
