import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText } from 'lucide-react'
import { get } from '../api'
import { ago, ha, tonnes, TIER_CLASS } from '../format'
import { PolygonThumb } from '../components/ui'

export default function Reports() {
  const [ps, setPs] = useState(null)
  const nav = useNavigate()
  useEffect(() => { get('/api/projects').then((x) => setPs(x.filter((p) => p.status === 'analysed'))) }, [])
  return (
    <div className="page">
      <div className="page-head"><div><h1>Reports</h1><p>A printable screening report for every analysed project. Save as PDF from the report page.</p></div></div>
      {ps && ps.length === 0 && <div className="card empty"><FileText size={36} color="#7f988b" /><h3>No reports yet</h3><p>Run an analysis on a project and its report appears here.</p></div>}
      {ps && ps.length > 0 && (
        <div className="card" style={{ padding: '6px 10px' }}>
          <table className="table">
            <thead><tr><th></th><th>Project</th><th className="r">Area (ha)</th><th className="r">tCO₂e</th><th className="r">± 90%</th><th>Confidence</th><th>Disturbance</th><th>Updated</th></tr></thead>
            <tbody>{ps.map((p) => (
              <tr key={p.id} className="click" onClick={() => nav(`/reports/${p.id}`)}>
                <td style={{ width: 60 }}><PolygonThumb geometry={p.geometry} w={48} h={32} /></td>
                <td><b>{p.name}</b><div className="faint" style={{ fontSize: 12 }}>{p.ecosystem} · {p.standard || 'No standard'}</div></td>
                <td className="r num">{ha(p.area_ha)}</td><td className="r num">{tonnes(p.summary.co2e_t)}</td>
                <td className="r num faint">{p.summary.rel_ci90_pct != null ? p.summary.rel_ci90_pct + '%' : '—'}</td>
                <td><span className={'pill ' + TIER_CLASS[p.summary.tier]}>{p.summary.confidence}% {p.summary.tier}</span></td>
                <td style={{ fontSize: 12 }}>{p.summary.verdict_title}</td>
                <td className="faint">{ago(p.updated_at)}</td>
              </tr>))}</tbody>
          </table>
        </div>
      )}
    </div>
  )
}
