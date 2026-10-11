import { useEffect } from 'react'
import { X } from 'lucide-react'

export function Modal({ title, sub, onClose, children, foot, width }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose?.()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className="modal" style={width ? { width } : undefined}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        {sub && <p className="sub">{sub}</p>}
        {children}
        {foot && <div className="foot">{foot}</div>}
      </div>
    </div>
  )
}

export function Seg({ value, onChange, options, full }) {
  return (
    <div className={'seg' + (full ? ' full' : '')}>
      {options.map((o) => (
        <button key={o.value} className={value === o.value ? 'on' : ''} disabled={o.disabled} onClick={() => onChange(o.value)}>
          {o.icon}{o.label}
        </button>
      ))}
    </div>
  )
}

export function Spinner() { return <span className="spin" /> }

/** Outline of a polygon geometry as an SVG, fitted into a box. */
export function PolygonThumb({ geometry, w = 120, h = 80, stroke = '#3ee0a1', fill = 'rgba(62,224,161,.14)', strokeWidth = 1.6 }) {
  if (!geometry) return null
  const polys = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.type === 'MultiPolygon' ? geometry.coordinates : []
  const pts = polys.flatMap((p) => p[0])
  if (!pts.length) return null
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const k = Math.cos(((y0 + y1) / 2) * Math.PI / 180)
  const sw = Math.max((x1 - x0) * k, 1e-9), sh = Math.max(y1 - y0, 1e-9)
  const pad = 8, s = Math.min((w - 2 * pad) / sw, (h - 2 * pad) / sh)
  const ox = (w - sw * s) / 2, oy = (h - sh * s) / 2
  const d = polys.map((p) => 'M' + p[0].map(([x, y]) => `${(ox + (x - x0) * k * s).toFixed(1)},${(oy + (y1 - y) * s).toFixed(1)}`).join('L') + 'Z').join(' ')
  return <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`}><path d={d} fill={fill} stroke={stroke} strokeWidth={strokeWidth} strokeLinejoin="round" /></svg>
}

/** NusaCarbon | PRIVATE TECHNOLOGIES lockup. paper = dark logo for the printed report. */
export function Brand({ size = 26, paper = false, white = false }) {
  const src = paper ? '/brand/logo-dark.png' : white ? '/brand/logo-white.png' : '/brand/logo-light.png'
  return (
    <span className="lockup" style={{ '--h': size + 'px' }} aria-label="NusaCarbon Private Technologies">
      <img src={src} alt="NusaCarbon" />
      <span className="lockup-sep" />
      <span className="lockup-tag" style={white ? { color: '#fff' } : undefined}>Private<br />Technologies</span>
    </span>
  )
}

export function StatusPill({ ok, label, warn }) {
  return <span className={'pill ' + (ok ? 'ok' : warn ? 'warn' : 'bad')}><span className="dot" />{label}</span>
}
