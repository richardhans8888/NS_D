import { useEffect, useRef, useState } from 'react'
import { Check, X, AlertCircle, ChevronUp, ChevronDown, GripHorizontal } from 'lucide-react'
import { Spinner } from '../components/ui'

/* Analysis progress as a small dock at the bottom of the map, so the project area stays visible and editable.
   Click the bar to see every step; drag the bar to move the dock anywhere. */
export default function Progress({ job, onClose, onAI }) {
  const n = job.steps.length
  const done = job.steps.filter((s) => s.status === 'done').length
  const cur = job.steps.find((s) => s.status === 'running') || job.steps.find((s) => s.status === 'pending')
  const err = job.status === 'error'
  const [open, setOpen] = useState(false)
  const [pos, setPos] = useState({ x: 0, y: 0 })
  const moved = useRef(false)
  useEffect(() => { if (err) setOpen(true) }, [err])

  const onDown = (e) => {
    if (e.button !== 0 || e.target.closest('button')) return
    const s = { x: e.clientX, y: e.clientY, ox: pos.x, oy: pos.y }
    moved.current = false
    const move = (ev) => {
      const dx = ev.clientX - s.x, dy = ev.clientY - s.y
      if (Math.abs(dx) + Math.abs(dy) > 3) moved.current = true
      setPos({ x: s.ox + dx, y: s.oy + dy })
    }
    const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up) }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  return (
    <div className={'progress-dock' + (open ? ' open' : '') + (err ? ' err' : '')} style={{ '--dx': `${pos.x}px`, '--dy': `${pos.y}px` }}>
      {open && (
        <div className="pd-body">
          <ul className="steps">
            {job.steps.map((s) => (
              <li key={s.key} className={s.status}>
                <span className="ic">{s.status === 'done' ? <Check size={14} color="#3ee0a1" /> : s.status === 'running' ? <Spinner /> : s.status === 'error' ? <AlertCircle size={14} /> : <span style={{ width: 6, height: 6, borderRadius: 3, background: 'var(--elev-3)' }} />}</span>
                <span>{s.label}{s.detail && <span className="det">{s.detail}</span>}</span>
              </li>
            ))}
          </ul>
          {err && <div className="error-text" style={{ marginTop: 12 }}><b>{job.hint || 'Earth Engine returned an error.'}</b><br /><span style={{ opacity: .8 }}>{(job.error || '').slice(0, 300)}</span></div>}
          {!err && <div className="faint" style={{ fontSize: 11.5, marginTop: 10 }}>Earth Engine is processing the imagery. Large areas take a minute or two. You can keep moving the map.</div>}
          {onAI && <button className="sh-btn" style={{ marginTop: 10 }} onClick={onAI}>Watch the models work live →</button>}
        </div>
      )}
      <div className="pd-bar" onPointerDown={onDown} onClick={() => { if (!moved.current) setOpen((o) => !o) }} title="Click for every step · drag to move">
        <GripHorizontal size={14} className="pd-grip" />
        <span className="pd-ic">{err ? <AlertCircle size={15} color="#ff6b6b" /> : <Spinner />}</span>
        <div className="pd-txt">
          <b>{err ? 'Analysis stopped' : 'Running analysis'} <span className="num">{done}/{n}</span></b>
          <span>{err ? (job.hint || 'Earth Engine returned an error') : cur?.label || 'Finishing'}</span>
        </div>
        <span className="faint num pd-t">{Math.round(job.elapsed || 0)}s</span>
        <button className="pd-btn" onClick={() => setOpen((o) => !o)} aria-label={open ? 'Hide steps' : 'Show steps'}>{open ? <ChevronDown size={15} /> : <ChevronUp size={15} />}</button>
        {err && <button className="pd-btn" onClick={onClose} aria-label="Close"><X size={15} /></button>}
      </div>
      <div className="pd-meter"><i style={{ width: `${(100 * done) / n}%` }} /></div>
    </div>
  )
}
