import { useEffect, useRef } from 'react'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* The particle field: a real random sample of palm locations across Indonesia, drawn as glowing dust on the map,
   with threads fanning out from each province hub to its own palms. Aiming the loupe pulls threads into that circle. */

const GOLD = [255, 196, 102], PINK = [255, 102, 178]
const rgba = ([r, g, b], a) => `rgba(${r},${g},${b},${a})`
const ease = (t) => 1 - (1 - t) ** 3

export default function PalmField({ map, points, provs, focus, reduced = false }) {
  const cv = useRef(null)
  const st = useRef({ pts: [], hubs: [], dirty: true, t0: 0, focus: null })

  // attach the canvas to the map container once
  useEffect(() => {
    if (!map) return
    const c = document.createElement('canvas')
    c.className = 'pl-field'
    ;(map.getContainer().closest('.live-hero') || map.getContainer()).appendChild(c)   // above the vignette, under the panels
    cv.current = c
    const mark = () => { st.current.dirty = true }
    map.on('move', mark); map.on('resize', mark)
    return () => { map.off('move', mark); map.off('resize', mark); c.remove() }
  }, [map])

  // assign every point to its nearest province hub
  useEffect(() => {
    if (!points?.length || !provs?.length) return
    const hubs = provs.map((p) => ({ ...p, n: 0, nNew: 0 }))
    const pts = points.map(([lon, lat, c], i) => {
      let best = 0, bd = Infinity
      for (let k = 0; k < hubs.length; k++) {
        const dx = (lon - hubs[k].lon) * Math.cos((lat * Math.PI) / 180), dy = lat - hubs[k].lat, d = dx * dx + dy * dy
        if (d < bd) { bd = d; best = k }
      }
      hubs[best].n++; if (c === 2) hubs[best].nNew++
      return { lon, lat, c, h: best, ph: (i * 0.6180339) % 1, thread: i % 2 === 0, x: 0, y: 0 }
    })
    st.current = { ...st.current, pts, hubs, dirty: true, t0: performance.now() }
  }, [points, provs])

  useEffect(() => { st.current.focus = focus || null; st.current.dirty = true; st.current.tf = performance.now() }, [focus?.lon, focus?.lat, focus?.km])

  // the animation loop
  useEffect(() => {
    if (!map) return
    let raf, last = 0
    const draw = (now) => {
      raf = frame(draw, cv.current)
      if (now - last < 33) return                       // ~30 fps is plenty for dust
      last = now
      const c = cv.current, S = st.current
      if (!c || !S.pts.length) return
      const W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, dpr = maxDpr()
      if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) {
        c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); c.style.width = W + 'px'; c.style.height = H + 'px'; S.dirty = true
      }
      if (S.dirty) {
        for (const p of S.pts) { const q = map.project([p.lon, p.lat]); p.x = q.x; p.y = q.y }
        for (const h of S.hubs) { const q = map.project([h.lon, h.lat]); h.x = q.x; h.y = q.y }
        if (S.focus) {
          const q = map.project([S.focus.lon, S.focus.lat]), e = map.project([S.focus.lon + S.focus.km / (111.32 * Math.cos((S.focus.lat * Math.PI) / 180)), S.focus.lat])
          S.fx = q.x; S.fy = q.y; S.fr = Math.abs(e.x - q.x)
          // the 60 sampled palms nearest to the aim point
          const near = S.pts.map((p) => [p, (p.lon - S.focus.lon) ** 2 + (p.lat - S.focus.lat) ** 2]).sort((a, b) => a[1] - b[1]).slice(0, 60).map((x) => x[0])
          S.near = near
        }
        // keep labels and bright dust off the page's own text
        const box = map.getContainer().getBoundingClientRect()
        S.avoid = ['.pl-hero-t', '.pl-hudbar'].map((q) => document.querySelector(q)?.getBoundingClientRect()).filter((r) => r && r.width)
          .map((r) => [r.left - box.left - 12, r.top - box.top - 12, r.right - box.left + 12, r.bottom - box.top + 12])
        S.hide = ['.pl-instrument', '.pl-bottom'].map((q) => document.querySelector(q)?.getBoundingClientRect()).filter((r) => r && r.width)
          .map((r) => [r.left - box.left, r.top - box.top, r.right - box.left, r.bottom - box.top])
        for (const h of S.hubs) h.hid = S.hide.some(([a, b, c2, d]) => h.x > a && h.x < c2 && h.y > b && h.y < d)
        const ir = document.querySelector('.pl-iris')?.getBoundingClientRect()
        S.sink = ir && ir.width ? [ir.left - box.left + ir.width / 2, ir.top - box.top + ir.height / 2] : null
        S.dirty = false
      }
      const inAvoid = (x, y) => (S.avoid || []).some(([a, b, c2, d]) => x > a && x < c2 && y > b && y < d)
      const inHide = (x, y) => (S.hide || []).some(([a, b, c2, d]) => x > a && x < c2 && y > b && y < d)
      const ctx = c.getContext('2d')
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, W, H)
      ctx.globalCompositeOperation = 'lighter'
      const t = (now - S.t0) / 1000
      const grow = reduced ? 1 : ease(Math.min(1, t / 2.6))
      const dim = S.focus ? 0.32 : 1
      const time = reduced ? 0 : now / 1000

      // threads from each hub to its palms
      for (const col of [1, 2]) {
        ctx.beginPath()
        for (const p of S.pts) {
          if (!p.thread || p.c !== col || S.hubs[p.h].hid) continue
          const h = S.hubs[p.h], px = h.x + (p.x - h.x) * grow, py = h.y + (p.y - h.y) * grow
          const d = Math.hypot(px - h.x, py - h.y)
          ctx.moveTo(h.x, h.y); ctx.quadraticCurveTo((h.x + px) / 2, Math.min(h.y, py) - d * 0.38, px, py)
        }
        ctx.strokeStyle = rgba(col === 2 ? PINK : GOLD, (col === 2 ? 0.11 : 0.075) * dim)
        ctx.lineWidth = 0.6
        ctx.stroke()
      }
      // every province hub sends a bundle of threads into the loupe on the right: all the palm data flows into the instrument
      if (S.sink && !S.focus) {
        const [sx, sy] = S.sink, maxN0 = Math.max(1, ...S.hubs.map((h) => h.n))
        ctx.beginPath()
        const pulses = []
        S.hubs.forEach((h, hi) => {
          if (!h.n || h.hid) return
          const k = 3 + Math.round(13 * Math.sqrt(h.n / maxN0))
          const mx = (h.x + sx) / 2, my = Math.min(h.y, sy) - 90 - 40 * Math.sin(hi * 1.3)
          const nx = -(sy - h.y), ny = sx - h.x, nl = Math.hypot(nx, ny) || 1
          for (let j = 0; j < k; j++) {
            const off = (j - (k - 1) / 2) * 7
            const cx = mx + (nx / nl) * off, cy = my + (ny / nl) * off
            const ex = h.x + (sx - h.x) * grow, ey = h.y + (sy - h.y) * grow
            ctx.moveTo(h.x, h.y); ctx.quadraticCurveTo(cx, cy, ex, ey)
            if (!reduced && j % 3 === 0) {
              const u = (time * 0.12 + hi * 0.173 + j * 0.071) % 1
              pulses.push([(1 - u) ** 2 * h.x + 2 * (1 - u) * u * cx + u * u * ex, (1 - u) ** 2 * h.y + 2 * (1 - u) * u * cy + u * u * ey])
            }
          }
        })
        ctx.strokeStyle = rgba(GOLD, 0.11 * grow); ctx.lineWidth = 0.75; ctx.stroke()
        ctx.fillStyle = rgba([255, 230, 180], 0.8 * grow)
        for (const [x, y] of pulses) ctx.fillRect(x - 1, y - 1, 2, 2)
      }
      // pulses running along a few threads
      if (!reduced) {
        for (let i = 0; i < S.pts.length; i += 9) {
          const p = S.pts[i]
          if (!p.thread || S.hubs[p.h].hid) continue
          const h = S.hubs[p.h], u = (time * 0.22 + p.ph) % 1
          const cx = (h.x + p.x) / 2, cy = Math.min(h.y, p.y) - Math.hypot(p.x - h.x, p.y - h.y) * 0.38
          const x = (1 - u) ** 2 * h.x + 2 * (1 - u) * u * cx + u * u * p.x, y = (1 - u) ** 2 * h.y + 2 * (1 - u) * u * cy + u * u * p.y
          ctx.fillStyle = rgba(p.c === 2 ? PINK : GOLD, 0.55 * dim * grow)
          ctx.fillRect(x - 0.9, y - 0.9, 1.8, 1.8)
        }
      }
      // the dust itself, twinkling in four phase groups
      for (const col of [1, 2]) {
        for (let g = 0; g < 4; g++) {
          const a = (0.45 + 0.55 * Math.sin(time * 1.6 + g * 1.57) ** 2) * dim * grow
          ctx.fillStyle = rgba(col === 2 ? PINK : GOLD, col === 2 ? a : a * 0.85)
          for (const p of S.pts) {
            if (p.c !== col || ((p.ph * 4) | 0) !== g) continue
            const h = S.hubs[p.h], x = h.x + (p.x - h.x) * grow, y = h.y + (p.y - h.y) * grow
            if (x < -4 || y < -4 || x > W + 4 || y > H + 4 || (!S.focus && p.thread && inAvoid(x, y)) || inHide(x, y)) continue
            const s = col === 2 ? 1.9 : 1.5
            ctx.fillRect(x - s / 2, y - s / 2, s, s)
          }
        }
      }
      // hubs
      ctx.globalCompositeOperation = 'source-over'
      const maxN = Math.max(1, ...S.hubs.map((h) => h.n))
      S.hubs.forEach((h, i) => {
        if (!h.n || h.hid) return
        const r = 2.5 + 9 * Math.sqrt(h.n / maxN)
        ctx.strokeStyle = rgba(GOLD, 0.75 * dim); ctx.lineWidth = 1
        ctx.beginPath(); ctx.arc(h.x, h.y, r, 0, Math.PI * 2); ctx.stroke()
        ctx.fillStyle = rgba([255, 240, 210], 0.95 * dim); ctx.beginPath(); ctx.arc(h.x, h.y, 1.6, 0, Math.PI * 2); ctx.fill()
        if (i < 9 && !S.focus && !inAvoid(h.x + r + 40, h.y)) {
          ctx.font = '500 9.5px "IBM Plex Mono", ui-monospace, monospace'
          ctx.fillStyle = rgba([255, 226, 170], 0.85 * grow)
          ctx.fillText(h.name.toUpperCase(), h.x + r + 5, h.y - 2)
          ctx.fillStyle = rgba(GOLD, 0.6 * grow)
          ctx.fillText(`${h.n} pts${h.nNew ? ` · ${h.nNew} new` : ''}`, h.x + r + 5, h.y + 9)
        }
      })
      // aim: threads pulled into the circle, a rotating scan ring
      if (S.focus && S.fx != null) {
        const k = reduced ? 1 : ease(Math.min(1, (now - (S.tf || now)) / 1200))
        ctx.globalCompositeOperation = 'lighter'
        ctx.beginPath()
        for (const p of S.near || []) {
          const px = S.fx + (p.x - S.fx) * k, py = S.fy + (p.y - S.fy) * k, d = Math.hypot(px - S.fx, py - S.fy)
          ctx.moveTo(S.fx, S.fy); ctx.quadraticCurveTo((S.fx + px) / 2, Math.min(S.fy, py) - d * 0.3, px, py)
        }
        ctx.strokeStyle = rgba(GOLD, 0.22); ctx.lineWidth = 0.7; ctx.stroke()
        for (const p of S.near || []) { ctx.fillStyle = rgba(p.c === 2 ? PINK : GOLD, 0.95); ctx.fillRect(p.x - 1.3, p.y - 1.3, 2.6, 2.6) }
        ctx.globalCompositeOperation = 'source-over'
        const R = Math.max(14, S.fr), rot = time * 0.6
        ctx.strokeStyle = rgba(GOLD, 0.9); ctx.lineWidth = 1.2
        for (let q = 0; q < 4; q++) { ctx.beginPath(); ctx.arc(S.fx, S.fy, R + 9, rot + (q * Math.PI) / 2, rot + (q * Math.PI) / 2 + 0.9); ctx.stroke() }
        ctx.strokeStyle = rgba(GOLD, 0.45); ctx.lineWidth = 1
        for (let q = 0; q < 72; q++) {
          const a = (q / 72) * Math.PI * 2, l = q % 6 === 0 ? 7 : 3
          ctx.beginPath(); ctx.moveTo(S.fx + Math.cos(a) * (R + 14), S.fy + Math.sin(a) * (R + 14)); ctx.lineTo(S.fx + Math.cos(a) * (R + 14 + l), S.fy + Math.sin(a) * (R + 14 + l)); ctx.stroke()
        }
        ctx.font = '500 10px "IBM Plex Mono", ui-monospace, monospace'; ctx.fillStyle = rgba([255, 226, 170], 0.95)
        ctx.fillText(`AIM ${S.focus.lat.toFixed(3)}, ${S.focus.lon.toFixed(3)}`, S.fx + R + 26, S.fy - 6)
        ctx.fillStyle = rgba(GOLD, 0.7); ctx.fillText(`R ${S.focus.km} KM · ${(S.near || []).length} NEAREST SAMPLED PALMS`, S.fx + R + 26, S.fy + 8)
      }
    }
    raf = frame(draw, cv.current)
    return () => cancelFrame(raf)
  }, [map, reduced])

  return null
}
