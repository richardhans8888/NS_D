import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Check, ChevronDown, ChevronRight, Trash2, X } from 'lucide-react'

/* Custom dropdown that replaces the native <select>.
   options: [{ value, label, hint?, badge?, disabled?, group? }]  (group starts a labelled section) */
export default function Select({ value, onChange, options, size = 'md', variant = '', placeholder = 'Select…', className = '', style, menuWidth, ariaLabel }) {
  const btn = useRef(null)
  const menu = useRef(null)
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState(null)
  const [hi, setHi] = useState(-1)
  const typed = useRef({ s: '', t: 0 })
  const flat = options.filter((o) => !o.disabled)
  const cur = options.find((o) => String(o.value) === String(value))

  const place = () => {
    const r = btn.current.getBoundingClientRect()
    const vh = window.innerHeight
    const want = Math.min(340, options.length * 40 + 16)
    const below = vh - r.bottom - 12, above = r.top - 12
    const up = below < want && above > below
    setPos({ left: Math.min(r.left, window.innerWidth - (menuWidth || r.width) - 8), width: Math.max(r.width, menuWidth || 0), top: up ? undefined : r.bottom + 6,
      bottom: up ? vh - r.top + 6 : undefined, maxHeight: Math.max(160, Math.min(340, up ? above : below)), up })
  }
  useLayoutEffect(() => { if (open) place() }, [open])
  useEffect(() => {
    if (!open) return
    setHi(Math.max(0, flat.findIndex((o) => String(o.value) === String(value))))
    const down = (e) => { if (!btn.current?.contains(e.target) && !menu.current?.contains(e.target)) setOpen(false) }
    const move = (e) => { if (!menu.current?.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', down)
    window.addEventListener('resize', place)
    window.addEventListener('scroll', move, true)
    return () => { document.removeEventListener('mousedown', down); window.removeEventListener('resize', place); window.removeEventListener('scroll', move, true) }
  }, [open])
  useEffect(() => { if (open && hi >= 0) menu.current?.querySelector(`[data-i="${hi}"]`)?.scrollIntoView({ block: 'nearest' }) }, [hi, open])

  const pick = (o) => { if (o.disabled) return; onChange(o.value); setOpen(false); btn.current?.focus() }
  const key = (e) => {
    if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault()
      if (!open) return setOpen(true)
      setHi((h) => (e.key === 'ArrowDown' ? Math.min(flat.length - 1, h + 1) : Math.max(0, h - 1)))
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      if (!open) setOpen(true); else if (flat[hi]) pick(flat[hi])
    } else if (e.key === 'Escape') setOpen(false)
    else if (e.key.length === 1) {
      const t = typed.current, now = Date.now()
      t.s = (now - t.t > 700 ? '' : t.s) + e.key.toLowerCase(); t.t = now
      const i = flat.findIndex((o) => String(o.label).toLowerCase().startsWith(t.s))
      if (i >= 0) { setHi(i); if (!open) onChange(flat[i].value) }
    }
  }

  let fi = -1
  return (
    <>
      <button ref={btn} type="button" className={`csel ${size} ${variant} ${open ? 'open' : ''} ${className}`} style={style} onClick={() => setOpen((o) => !o)} onKeyDown={key}
        aria-haspopup="listbox" aria-expanded={open} aria-label={ariaLabel}>
        <span className={'v' + (cur ? '' : ' ph')}>{cur ? cur.label : placeholder}</span>
        {cur?.badge && <span className={'cbadge ' + (cur.badgeTone || '')}>{cur.badge}</span>}
        <ChevronDown size={size === 'xs' ? 12 : 14} className="chev" />
      </button>
      {open && pos && createPortal(
        <div ref={menu} className={`cmenu ${variant} ${pos.up ? 'up' : ''}`} role="listbox"
          style={{ left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxHeight }}>
          {options.map((o, k) => {
            const head = o.group && (k === 0 || options[k - 1].group !== o.group)
            if (!o.disabled) fi++
            const i = o.disabled ? -1 : fi
            const sel = String(o.value) === String(value)
            return (
              <div key={`${o.value}-${k}`}>
                {head && <div className="cgroup">{o.group}</div>}
                <div data-i={i} role="option" aria-selected={sel} className={'copt' + (sel ? ' sel' : '') + (i === hi ? ' hi' : '') + (o.disabled ? ' dis' : '')}
                  onMouseEnter={() => i >= 0 && setHi(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(o)}>
                  <span className="ck">{sel && <Check size={14} />}</span>
                  <span className="lb">{o.label}{o.hint && <small>{o.hint}</small>}</span>
                  {o.badge && <span className={'cbadge ' + (o.badgeTone || '')}>{o.badge}</span>}
                </div>
              </div>
            )
          })}
        </div>, document.body)}
    </>
  )
}

/* Swipe-to-confirm dialog (replaces window.confirm). Drag the knob to the end to confirm;
   keyboard: focus the knob and press → or Enter twice. */
export function ConfirmDialog({ title, message, detail, kicker = 'Are you sure?', confirmLabel = 'Swipe to delete', cancelLabel = 'Keep it', busy, onConfirm, onClose }) {
  const track = useRef(null)
  const [x, setX] = useState(0)          // knob offset in px
  const [drag, setDrag] = useState(null) // {start, base}
  const [done, setDone] = useState(false)
  const [armed, setArmed] = useState(false)
  const max = () => (track.current ? track.current.clientWidth - 58 : 1)
  const finish = () => { setX(max()); setDone(true); onConfirm() }
  useEffect(() => {
    const k = (e) => { if (e.key === 'Escape' && !busy) onClose() }
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose, busy])
  useEffect(() => { if (!busy && done) { setDone(false); setX(0) } }, [busy])
  const down = (e) => { if (done || busy) return; e.currentTarget.setPointerCapture(e.pointerId); setDrag({ start: e.clientX, base: x }) }
  const move = (e) => { if (!drag) return; setX(Math.max(0, Math.min(max(), drag.base + e.clientX - drag.start))) }
  const up = () => { if (!drag) return; setDrag(null); if (x >= max() * 0.9) finish(); else setX(0) }
  const key = (e) => {
    if (e.key === 'ArrowRight' || e.key === 'End') { e.preventDefault(); finish() }
    if (e.key === 'Enter') { e.preventDefault(); if (armed) finish(); else setArmed(true) }
  }
  const p = Math.min(1, x / max())
  return createPortal(
    <div className="sw-overlay" onMouseDown={(e) => e.target === e.currentTarget && !busy && onClose()}>
      <div className="sw-card" role="alertdialog" aria-modal="true" aria-label={title}>
        <i className="sw-deco l1" /><i className="sw-deco l2" /><i className="sw-deco r1" /><i className="sw-deco r2" /><i className="sw-line" />
        <button className="sw-x" onClick={onClose} disabled={busy} aria-label="Close"><X size={22} /></button>
        <div className="sw-icon"><Trash2 size={30} /></div>
        <span className="sw-kicker">{kicker}</span>
        <h3>{title}</h3>
        {message && <p>{message}</p>}
        {detail && <div className="sw-detail">{detail}</div>}
        <button className="sw-cancel" onClick={onClose} disabled={busy}>{cancelLabel}</button>
        <div ref={track} className={'sw-track' + (done ? ' done' : '')} style={{ '--p': p }}>
          <i className="sw-fill" style={{ width: x + 58 }} />
          <span className="sw-label" style={{ opacity: 1 - p * 1.4 }}>{busy || done ? 'Deleting…' : confirmLabel}</span>
          <button className="sw-knob" style={{ transform: `translateX(${x}px)`, transition: drag ? 'none' : 'transform .35s cubic-bezier(.2,.9,.3,1.2)' }}
            onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key} onBlur={() => setArmed(false)}
            aria-label={armed ? 'Press Enter again to delete' : 'Swipe right, or press the right arrow, to delete'}>
            {busy || done ? <span className="sw-spin" /> : <ChevronRight size={20} />}
          </button>
        </div>
        <small className="sw-hint">{armed ? 'Press Enter again to delete' : 'Drag the circle to the end to confirm · Esc to cancel'}</small>
      </div>
    </div>, document.body)
}
