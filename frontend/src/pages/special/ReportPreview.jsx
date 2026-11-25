import { useEffect } from 'react'
import { Download, FileText, Lock, X } from 'lucide-react'
import { Spinner } from '../../components/ui'

/* Review the PDF report before downloading it. p: { loading, url, name, pages, error } */
export default function ReportPreview({ p, onClose }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  const download = () => {
    const a = document.createElement('a')
    a.href = p.url; a.download = p.name || 'NusaCarbon-report.pdf'
    document.body.appendChild(a); a.click(); a.remove()
  }
  return (
    <div className="rp-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="rp">
        <div className="rp-head">
          <div className="rp-t"><FileText size={18} /><div><b>Report preview</b><span>{p.loading ? 'Building the report…' : p.error ? 'Could not build the report' : `${p.name} · ${p.pages || ''} pages`}</span></div></div>
          <span className="rp-conf"><Lock size={12} /> Strictly confidential</span>
          <div className="rp-actions">
            <button className="btn btn-primary fire" onClick={download} disabled={!p.url}><Download size={15} /> Download PDF</button>
            <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
          </div>
        </div>
        <div className="rp-body">
          {p.loading && <div className="rp-wait"><Spinner /> Laying out the pages, charts and satellite pictures…</div>}
          {p.error && <div className="rp-wait">{p.error}</div>}
          {p.url && <iframe title="Report preview" src={`${p.url}#view=FitH&toolbar=1`} />}
        </div>
      </div>
    </div>
  )
}
