import { Trash2 } from 'lucide-react'
import { PolygonThumb } from './ui'
import { ago, coord, ha, tonnes, TIER_CLASS } from '../format'

export default function ProjectCard({ p, onClick, onDelete }) {
  const s = p.summary || {}
  return (
    <div className="card pcard" onClick={onClick}>
      <div className="thumb">
        <div className="badge" style={{ display: 'flex', gap: 6 }}>
          {p.case_id && <span className={'tag ' + p.case_id[0]}>{p.case_id}</span>}
          <span className={'pill ' + (p.status === 'analysed' ? 'ok' : '')} style={{ background: 'rgba(8,19,14,.75)' }}>
            <span className="dot" />{p.status === 'analysed' ? 'Analysed' : 'Draft'}
          </span>
        </div>
        {onDelete && <button className="pc-del" title="Delete project" onClick={(e) => { e.stopPropagation(); onDelete(p, e) }}><Trash2 size={14} /></button>}
        {p.geometry ? <PolygonThumb geometry={p.geometry} w={200} h={100} /> : <span className="faint" style={{ fontSize: 12 }}>No area yet</span>}
      </div>
      <div className="body">
        <h3 title={p.name}>{p.name}</h3>
        <div className="sub">{p.ecosystem}{p.centroid ? ` · ${coord(p.centroid)}` : ''} · {ago(p.updated_at)}</div>
        <div className="pkpis">
          <div><b className="num">{ha(p.area_ha)}</b>ha</div>
          <div><b className="num">{s.co2e_t != null ? tonnes(s.co2e_t) : '—'}</b>tCO₂e</div>
          <div><b className={'num'} style={{ color: s.tier ? undefined : 'var(--faint)' }}>{s.confidence != null ? s.confidence + '%' : '—'}</b>
            {s.tier ? <span className={'pill ' + TIER_CLASS[s.tier]} style={{ padding: '0 6px', fontSize: 10 }}>{s.tier}</span> : 'confidence'}</div>
        </div>
      </div>
    </div>
  )
}
