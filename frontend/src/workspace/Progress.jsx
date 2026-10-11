import { Check, X, AlertCircle } from 'lucide-react'
import { Spinner } from '../components/ui'

export default function Progress({ job, onClose, onAI }) {
  const done = job.steps.filter((s) => s.status === 'done').length
  return (
    <div className="progress-card">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h3>{job.status === 'error' ? 'Analysis stopped' : 'Running analysis'}</h3>
        <span className="faint num" style={{ fontSize: 13 }}>{Math.round(job.elapsed || 0)}s</span>
      </div>
      <div className="meter" style={{ marginTop: 12, height: 5 }}><i style={{ width: `${(100 * done) / job.steps.length}%`, transition: 'width .4s' }} /></div>
      <ul className="steps">
        {job.steps.map((s) => (
          <li key={s.key} className={s.status}>
            <span className="ic">{s.status === 'done' ? <Check size={15} color="#3ee0a1" /> : s.status === 'running' ? <Spinner /> : s.status === 'error' ? <AlertCircle size={15} /> : <span style={{ width: 6, height: 6, borderRadius: 3, background: 'var(--elev-3)' }} />}</span>
            <span>{s.label}{s.detail && <span className="det">{s.detail}</span>}</span>
          </li>
        ))}
      </ul>
      {job.status === 'error' && (
        <>
          <div className="error-text" style={{ marginTop: 16 }}><b>{job.hint || 'Earth Engine returned an error.'}</b><br /><span style={{ opacity: .8 }}>{(job.error || '').slice(0, 300)}</span></div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}><X size={14} /> Close</button>
        </>
      )}
      {job.status === 'running' && <div className="faint" style={{ fontSize: 12, marginTop: 16 }}>Earth Engine is processing the imagery. Large areas take a minute or two.</div>}
      {onAI && <button className="sh-btn" style={{ marginTop: 12 }} onClick={onAI}>Watch the models work live →</button>}
    </div>
  )
}
