import { useEffect, useRef, useState } from 'react'
import { frame, cancelFrame, maxDpr, isEco } from '../../perf.js'

/* Small visual pieces for the fire-intelligence section: embers, count-up numbers, a radar, a before/after slider. */

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Glowing embers drifting up behind a section. */
export function Embers({ density = 70, className = '' }) {
  const ref = useRef(null)
  useEffect(() => {
    const cv = ref.current
    if (!cv || reduced() || isEco()) return
    const ctx = cv.getContext('2d')
    let W = 0, H = 0, raf
    const dpr = maxDpr()
    const size = () => { W = cv.clientWidth; H = cv.clientHeight; cv.width = W * dpr; cv.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0) }
    size()
    const ro = new ResizeObserver(size); ro.observe(cv)
    const P = Array.from({ length: density }, () => spawn(true))
    function spawn(any) {
      return { x: Math.random() * W, y: any ? Math.random() * H : H + 10, r: 0.6 + Math.random() * 2.2, vy: 0.25 + Math.random() * 0.9,
        vx: (Math.random() - 0.5) * 0.3, life: 0, max: 260 + Math.random() * 400, hue: 12 + Math.random() * 32, wob: Math.random() * 6.28 }
    }
    const tick = () => {
      ctx.clearRect(0, 0, W, H)
      ctx.globalCompositeOperation = 'lighter'
      for (let i = 0; i < P.length; i++) {
        const p = P[i]
        p.life++; p.y -= p.vy; p.wob += 0.03; p.x += p.vx + Math.sin(p.wob) * 0.25
        const a = Math.max(0, Math.min(1, p.life / 40) * (1 - p.life / p.max))
        if (p.y < -10 || p.life > p.max) { P[i] = spawn(false); continue }
        const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, p.r * 5)
        g.addColorStop(0, `hsla(${p.hue}, 100%, 70%, ${a})`)
        g.addColorStop(0.4, `hsla(${p.hue}, 100%, 55%, ${a * 0.35})`)
        g.addColorStop(1, `hsla(${p.hue}, 100%, 50%, 0)`)
        ctx.fillStyle = g
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 5, 0, 6.283); ctx.fill()
      }
      raf = frame(tick, ref.current)
    }
    raf = frame(tick, ref.current)
    return () => { cancelFrame(raf); ro.disconnect() }
  }, [density])
  return <canvas ref={ref} className={'fx-embers ' + className} aria-hidden="true" />
}

/** A number that counts up when it appears. */
export function CountUp({ value, format = (v) => Math.round(v).toLocaleString('en-US'), ms = 1400 }) {
  const [v, setV] = useState(reduced() ? value : 0)
  const from = useRef(0)
  useEffect(() => {
    if (value == null || Number.isNaN(value)) return
    if (reduced()) { setV(value); return }
    const a = from.current, t0 = performance.now()
    let raf
    const step = (t) => {
      const k = Math.min(1, (t - t0) / ms)
      const e = 1 - Math.pow(1 - k, 3)
      setV(a + (value - a) * e)
      if (k < 1) raf = frame(step); else from.current = value
    }
    raf = frame(step)
    return () => cancelFrame(raf)
  }, [value])
  if (value == null || Number.isNaN(value)) return <>—</>
  return <>{format(v)}</>
}

/** A radar dish: rotating sweep, rings, blips, and the progress in the middle. */
export function Radar({ pct = 0, done = false, label = 'scanning' }) {
  return (
    <div className={'fx-radar' + (done ? ' done' : '')}>
      <div className="fx-radar-sweep" />
      <div className="fx-radar-rings"><i /><i /><i /></div>
      {[0, 1, 2, 3, 4].map((i) => <span key={i} className="fx-blip" style={{ '--d': `${i * 0.7}s`, left: `${22 + ((i * 37) % 56)}%`, top: `${18 + ((i * 53) % 60)}%` }} />)}
      <div className="fx-radar-mid"><b>{Math.round(pct)}<small>%</small></b><span>{done ? 'complete' : label}</span></div>
      <svg className="fx-radar-ring" viewBox="0 0 100 100"><circle cx="50" cy="50" r="47" /><circle cx="50" cy="50" r="47" className="p" style={{ strokeDashoffset: 295.3 * (1 - pct / 100) }} /></svg>
    </div>
  )
}

/** Before / after pictures with a draggable divider. */
export function Compare({ before, after, labels = ['Before', 'After'] }) {
  const [x, setX] = useState(50)
  const ref = useRef(null)
  const drag = (e) => {
    const r = ref.current.getBoundingClientRect()
    const cx = (e.touches ? e.touches[0].clientX : e.clientX) - r.left
    setX(Math.max(0, Math.min(100, (100 * cx) / r.width)))
  }
  const start = (e) => {
    drag(e)
    const mv = (ev) => drag(ev), up = () => { window.removeEventListener('mousemove', mv); window.removeEventListener('mouseup', up); window.removeEventListener('touchmove', mv); window.removeEventListener('touchend', up) }
    window.addEventListener('mousemove', mv); window.addEventListener('mouseup', up); window.addEventListener('touchmove', mv); window.addEventListener('touchend', up)
  }
  return (
    <div className="fx-compare" ref={ref} onMouseDown={start} onTouchStart={start}>
      <img src={after} alt={labels[1]} draggable={false} />
      <div className="fx-compare-top" style={{ clipPath: `inset(0 ${100 - x}% 0 0)` }}><img src={before} alt={labels[0]} draggable={false} /></div>
      <div className="fx-compare-bar" style={{ left: `${x}%` }}><span>⟷</span></div>
      <em className="l">{labels[0]}</em><em className="r">{labels[1]}</em>
    </div>
  )
}

/** Ring chart. parts: [{ v, color, label }] */
export function Donut({ parts, size = 150, stroke = 16, center }) {
  const tot = parts.reduce((a, p) => a + p.v, 0) || 1
  const R = (size - stroke) / 2, C = 2 * Math.PI * R
  let off = 0
  return (
    <div className="fx-donut" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`}>
        <circle cx={size / 2} cy={size / 2} r={R} fill="none" stroke="rgba(255,255,255,.06)" strokeWidth={stroke} />
        {parts.map((p, i) => {
          const len = (C * p.v) / tot
          const el = <circle key={i} cx={size / 2} cy={size / 2} r={R} fill="none" stroke={p.color} strokeWidth={stroke} strokeDasharray={`${Math.max(0, len - 2)} ${C}`} strokeDashoffset={-off} transform={`rotate(-90 ${size / 2} ${size / 2})`} className="fx-donut-arc" style={{ animationDelay: `${i * 0.15}s` }} />
          off += len
          return el
        })}
      </svg>
      {center && <div className="fx-donut-mid">{center}</div>}
    </div>
  )
}
