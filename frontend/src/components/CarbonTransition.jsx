import { useEffect, useRef } from 'react'

/* The carbon hand-off between the live map and the analysis page.
   'launch' (home): carbon particles drift in from the whole screen, spiral into the event and a ring closes over the map.
   'arrive' (analysis page): the ring opens from the centre and the carbon disperses, revealing the map.
   Only the home page asks for it, so re-analysing inside the analysis page stays instant. */
const MINT = [62, 224, 161], LEAF = [159, 242, 207]

export default function CarbonTransition({ mode = 'launch', x, y, color = '#3ee0a1', duration, onDone }) {
  const cv = useRef(null)
  const done = useRef(onDone)
  done.current = onDone
  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    const T = reduce ? 200 : duration || (mode === 'launch' ? 1500 : 1100)
    const c = cv.current, ctx = c.getContext('2d')
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const W = window.innerWidth, H = window.innerHeight
    c.width = W * dpr; c.height = H * dpr; ctx.scale(dpr, dpr)
    const cx = x ?? W / 2, cy = y ?? H / 2
    const R = Math.hypot(Math.max(cx, W - cx), Math.max(cy, H - cy))
    const N = reduce ? 0 : Math.round(Math.min(620, (W * H) / 3600))
    const ps = Array.from({ length: N }, () => {
      const a = Math.random() * Math.PI * 2, r = R * (0.35 + Math.random() * 0.75)
      return { a, r, s: 1 + Math.random() * 2.6, spin: (Math.random() < 0.5 ? -1 : 1) * (0.6 + Math.random() * 1.4), d: Math.random() * 0.35, c: Math.random() < 0.7 ? MINT : LEAF }
    })
    const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2)
    let raf, t0
    const step = (now) => {
      t0 ??= now
      const k = Math.min(1, (now - t0) / T)
      ctx.clearRect(0, 0, W, H)
      // the veil: closes onto the event (launch) or opens from the centre (arrive)
      const v = mode === 'launch' ? ease(Math.max(0, (k - 0.45) / 0.55)) : 1 - ease(Math.min(1, k / 0.8))
      if (v > 0) {
        const hole = mode === 'launch' ? R * (1 - v) : R * (1 - v)
        const g = ctx.createRadialGradient(cx, cy, Math.max(0, hole * 0.6), cx, cy, Math.max(1, hole + 40))
        g.addColorStop(0, 'rgba(4,16,11,0)'); g.addColorStop(1, `rgba(4,16,11,${Math.min(1, 0.25 + v)})`)
        ctx.fillStyle = mode === 'launch' && v > 0.98 ? '#04100b' : g
        ctx.fillRect(0, 0, W, H)
      }
      // ring at the event
      const rr = mode === 'launch' ? 26 + 220 * (1 - ease(k)) : 26 + R * ease(k)
      ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2)
      ctx.strokeStyle = color; ctx.globalAlpha = mode === 'launch' ? 0.25 + 0.6 * k : 0.85 * (1 - k); ctx.lineWidth = 1.5; ctx.stroke()
      ctx.globalAlpha = 1
      // carbon particles
      ctx.globalCompositeOperation = 'lighter'
      for (const p of ps) {
        const q = Math.min(1, Math.max(0, (k - p.d) / (1 - p.d)))
        const e = ease(q)
        const r = mode === 'launch' ? p.r * (1 - e) : p.r * e
        const a = p.a + p.spin * (mode === 'launch' ? e : 1 - e) * 2.2
        const px = cx + Math.cos(a) * r, py = cy + Math.sin(a) * r * 0.82
        const alpha = mode === 'launch' ? Math.min(1, q * 3) * (1 - Math.max(0, (q - 0.85) / 0.15)) : (1 - q) * 0.9
        if (alpha <= 0) continue
        ctx.fillStyle = `rgba(${p.c[0]},${p.c[1]},${p.c[2]},${alpha})`
        ctx.beginPath(); ctx.arc(px, py, p.s, 0, Math.PI * 2); ctx.fill()
      }
      ctx.globalCompositeOperation = 'source-over'
      // a soft core of collected carbon
      const core = mode === 'launch' ? ease(k) : 1 - ease(k)
      if (core > 0.02) {
        const g2 = ctx.createRadialGradient(cx, cy, 0, cx, cy, 70)
        g2.addColorStop(0, `rgba(159,242,207,${0.55 * core})`); g2.addColorStop(1, 'rgba(62,224,161,0)')
        ctx.fillStyle = g2; ctx.fillRect(cx - 70, cy - 70, 140, 140)
      }
      if (k < 1) raf = requestAnimationFrame(step)
      else done.current?.()
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [])
  return <canvas ref={cv} className={'carbon-tx ' + mode} aria-hidden="true" />
}
