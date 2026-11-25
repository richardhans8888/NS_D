import { useEffect, useRef, useState } from 'react'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'

/* Calendar for the Fire carbon page: click one day, or two days for a range (up to a year). */
const pad = (n) => String(n).padStart(2, '0')
export const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const parse = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
const fmt = (s, year = true) => parse(s).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) })
const WD = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']
const FIRST_YEAR = 2015

export function rangeText(r) {
  if (!r) return ''
  if (r.label) return r.label
  if (r.start === r.end) return fmt(r.start)
  return `${fmt(r.start, r.start.slice(0, 4) !== r.end.slice(0, 4))} – ${fmt(r.end)}`
}

export default function FireCalendar({ value, onChange }) {
  const today = new Date()
  const todayS = ymd(today)
  const [open, setOpen] = useState(false)
  const [view, setView] = useState(() => { const d = parse(value?.end || todayS); return new Date(d.getFullYear(), d.getMonth(), 1) })
  const [a, setA] = useState(value?.start || null)
  const [b, setB] = useState(value?.end || null)
  const [hover, setHover] = useState(null)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    setA(value?.start || null); setB(value?.end || null)
    const h = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    const k = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', h); document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', h); document.removeEventListener('keydown', k) }
  }, [open])

  const click = (s) => {
    if (!a || (a && b)) { setA(s); setB(null); return }
    if (s < a) { setB(a); setA(s) } else setB(s)
  }
  const hi = b || (a && hover ? (hover > a ? hover : a) : null)
  const lo2 = b ? a : (a && hover && hover < a ? hover : a)
  const inRange = (s) => lo2 && hi && s >= lo2 && s <= hi
  const span = a ? Math.round((parse(b || a) - parse(a)) / 86400000) + 1 : 0
  const err = !a ? 'Click a day, or two days for a range' : span > 366 ? 'One year at most' : ''

  const pick = (r) => { onChange(r); setOpen(false) }
  const back = (n, label) => pick({ start: ymd(new Date(today.getFullYear(), today.getMonth(), today.getDate() - n + 1)), end: todayS, label })
  const y = view.getFullYear(), mo = view.getMonth()
  const first = (new Date(y, mo, 1).getDay() + 6) % 7
  const nd = new Date(y, mo + 1, 0).getDate()
  const cells = [...Array(first).fill(null), ...Array.from({ length: nd }, (_, i) => ymd(new Date(y, mo, i + 1)))]
  const canPrev = y > FIRST_YEAR || mo > 0
  const canNext = new Date(y, mo + 1, 1) <= today

  return (
    <div className="fc" ref={ref}>
      <button className={'hz-btn fc-btn' + (open ? ' on' : '')} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <CalendarDays size={15} /> {rangeText(value) || 'Pick dates'}
      </button>
      {open && (
        <div className="fc-pop" role="dialog" aria-label="Choose a day or a date range">
          <div className="fc-quick">
            <button onClick={() => pick({ start: todayS, end: todayS, label: 'Today' })}>Today</button>
            <button onClick={() => back(7, 'Last 7 days')}>Last 7 days</button>
            <button onClick={() => back(30, 'Last 30 days')}>Last 30 days</button>
            <button onClick={() => back(90, 'Last 90 days')}>Last 90 days</button>
            <button onClick={() => pick({ start: `${today.getFullYear()}-01-01`, end: todayS, label: `All of ${today.getFullYear()}` })}>All {today.getFullYear()}</button>
          </div>
          <div className="fc-head">
            <button className="icon-btn" disabled={!canPrev} onClick={() => setView(new Date(y, mo - 1, 1))} aria-label="Previous month"><ChevronLeft size={16} /></button>
            <b>{view.toLocaleDateString('en-GB', { month: 'long', year: 'numeric' })}</b>
            <button className="icon-btn" disabled={!canNext} onClick={() => setView(new Date(y, mo + 1, 1))} aria-label="Next month"><ChevronRight size={16} /></button>
          </div>
          <div className="fc-months">
            {['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D'].map((l, i) => (
              <button key={i} className={i === mo ? 'on' : ''} disabled={new Date(y, i, 1) > today} onClick={() => setView(new Date(y, i, 1))} title={new Date(y, i, 1).toLocaleDateString('en-GB', { month: 'long' })}>{l}</button>
            ))}
          </div>
          <div className="fc-grid" onMouseLeave={() => setHover(null)}>
            {WD.map((w) => <span key={w} className="fc-wd">{w}</span>)}
            {cells.map((s, i) => s === null ? <span key={'x' + i} /> : (
              <button key={s} disabled={s > todayS}
                className={'fc-day' + (inRange(s) ? ' in' : '') + (s === a || s === b ? ' end' : '') + (s === todayS ? ' today' : '')}
                onClick={() => click(s)} onMouseEnter={() => setHover(s)}>{Number(s.slice(8))}</button>
            ))}
          </div>
          <div className="fc-foot">
            <span className={err && a ? 'tr-err' : 'faint'}>{a ? (err || (b && b !== a ? `${rangeText({ start: a, end: b })} · ${span} days` : `${fmt(a)} · one day`)) : err}</span>
            <button className="btn btn-primary" disabled={!a || !!err} onClick={() => pick({ start: a, end: b || a })}>Show fires</button>
          </div>
        </div>
      )}
    </div>
  )
}
