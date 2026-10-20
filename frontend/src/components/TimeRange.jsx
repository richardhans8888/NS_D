import { useEffect, useRef, useState } from 'react'
import { CalendarDays, ChevronLeft, ChevronRight, Radio } from 'lucide-react'

/* Choose which disasters the home map shows: live (now) or any window of up to a year. */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const FIRST = '2015-01-01'
const pad = (n) => String(n).padStart(2, '0')
export const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const parse = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d) }
const days = (a, b) => Math.round((parse(b) - parse(a)) / 86400000) + 1
const fmt = (s, year = true) => parse(s).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) })

export function rangeLabel(r) {
  if (!r) return 'Live · now'
  if (r.label) return r.label
  const sameYear = r.start.slice(0, 4) === r.end.slice(0, 4)
  return `${fmt(r.start, !sameYear)} – ${fmt(r.end)}`
}

export default function TimeRange({ value, onChange }) {
  const today = new Date()
  const todayS = ymd(today)
  const [open, setOpen] = useState(false)
  const [year, setYear] = useState(value ? Number(value.start.slice(0, 4)) : today.getFullYear())
  const [from, setFrom] = useState(value?.start || ymd(new Date(today.getFullYear(), today.getMonth(), 1)))
  const [to, setTo] = useState(value?.end || todayS)
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const h = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    const k = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', h); document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', h); document.removeEventListener('keydown', k) }
  }, [open])

  const pick = (r) => { onChange(r); setOpen(false) }
  const back = (n, label) => pick({ start: ymd(new Date(today.getFullYear(), today.getMonth(), today.getDate() - n + 1)), end: todayS, label })
  const month = (m) => {
    const s = new Date(year, m, 1), e = new Date(year, m + 1, 0)
    const end = e > today ? todayS : ymd(e)
    pick({ start: ymd(s), end, label: `${s.toLocaleDateString('en-GB', { month: 'long' })} ${year}${end === todayS && e > today ? ' (so far)' : ''}` })
  }
  const n = from && to ? days(from, to) : 0
  const err = !from || !to ? 'Pick both dates' : from > to ? 'Start must be before end' : n > 366 ? 'One year at most' : ''
  const isMonth = (m) => value && value.start === ymd(new Date(year, m, 1)) && (value.end === ymd(new Date(year, m + 1, 0)) || value.end === todayS)

  return (
    <div className="tr" ref={ref}>
      <button className={'hz-btn tr-btn' + (value ? ' on' : '')} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <CalendarDays size={15} /> {rangeLabel(value)}
      </button>
      {open && (
        <div className="tr-pop" role="dialog" aria-label="Choose a time window">
          <div className="tr-quick">
            <button className={!value ? 'on' : ''} onClick={() => pick(null)}><Radio size={13} /> Live</button>
            <button onClick={() => back(30, 'Last 30 days')}>Last 30 days</button>
            <button onClick={() => back(90, 'Last 90 days')}>Last 90 days</button>
            <button onClick={() => pick({ start: `${today.getFullYear()}-01-01`, end: todayS, label: `${today.getFullYear()} so far` })}>This year</button>
          </div>
          <div className="tr-year">
            <button className="icon-btn" onClick={() => setYear((y) => y - 1)} disabled={year <= 2015} aria-label="Previous year"><ChevronLeft size={15} /></button>
            <b>{year}</b>
            <button className="icon-btn" onClick={() => setYear((y) => y + 1)} disabled={year >= today.getFullYear()} aria-label="Next year"><ChevronRight size={15} /></button>
          </div>
          <div className="tr-months">
            {MONTHS.map((m, i) => (
              <button key={m} className={isMonth(i) ? 'on' : ''} disabled={new Date(year, i, 1) > today} onClick={() => month(i)}>{m}</button>
            ))}
          </div>
          <div className="tr-custom">
            <span>Custom</span>
            <input type="date" value={from} min={FIRST} max={todayS} onChange={(e) => setFrom(e.target.value)} aria-label="From" />
            <i>→</i>
            <input type="date" value={to} min={FIRST} max={todayS} onChange={(e) => setTo(e.target.value)} aria-label="To" />
          </div>
          <div className="tr-foot">
            <span className={err ? 'tr-err' : 'faint'}>{err || `${n} day${n === 1 ? '' : 's'}`}</span>
            <button className="btn btn-primary" disabled={!!err} onClick={() => pick({ start: from, end: to > todayS ? todayS : to })}>Show</button>
          </div>
        </div>
      )}
    </div>
  )
}
