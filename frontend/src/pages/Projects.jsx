import { useEffect, useMemo, useState } from 'react'
import { ConfirmDialog } from '../components/Select'
import { useNavigate } from 'react-router-dom'
import { Plus, Search, Trash2, LayoutGrid, List } from 'lucide-react'
import { del, get } from '../api'
import { useToast } from '../toast'
import { ago, ha, tonnes, TIER_CLASS } from '../format'
import { PolygonThumb, Seg } from '../components/ui'
import ProjectCard from '../components/ProjectCard'
import NewProjectModal from '../components/NewProjectModal'

export default function Projects() {
  const [ps, setPs] = useState(null)
  const [q, setQ] = useState('')
  const [view, setView] = useState('grid')
  const [showNew, setShowNew] = useState(false)
  const [confirm, setConfirm] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const nav = useNavigate()
  const toast = useToast()
  const load = () => get('/api/projects').then(setPs)
  useEffect(() => { load() }, [])
  const shown = useMemo(() => (ps || []).filter((p) => (p.name + p.ecosystem + (p.case_id || '')).toLowerCase().includes(q.toLowerCase())), [ps, q])
  const remove = (p, e) => { e?.stopPropagation(); setConfirm(p) }
  const doRemove = async () => {
    setDeleting(true)
    try { await del(`/api/projects/${confirm.id}`); toast('Project deleted'); setConfirm(null); load() }
    catch (err) { toast(err.message, { error: true }) } finally { setDeleting(false) }
  }
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Projects</h1><p>Your past research, each with every analysis run and its full provenance.</p></div>
        <button className="btn btn-primary" onClick={() => setShowNew(true)}><Plus size={16} /> New project</button>
      </div>
      <div style={{ display: 'flex', gap: 12, marginBottom: 18, alignItems: 'center' }}>
        <div style={{ position: 'relative', flex: 1, maxWidth: 360 }}>
          <Search size={15} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--faint)' }} />
          <input className="input input-sm" style={{ paddingLeft: 34 }} placeholder="Search projects" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div style={{ marginLeft: 'auto' }}><Seg value={view} onChange={setView} options={[{ value: 'grid', icon: <LayoutGrid size={14} />, label: '' }, { value: 'list', icon: <List size={14} />, label: '' }]} /></div>
      </div>
      {ps && ps.length === 0 && <div className="card empty"><h3>No projects yet</h3><p>Start a new project to analyse an area.</p><button className="btn btn-primary" onClick={() => setShowNew(true)}><Plus size={16} /> New project</button></div>}
      {view === 'grid' ? (
        <div className="grid-cards">{shown.map((p) => <ProjectCard key={p.id} p={p} onClick={() => nav(`/analyze/${p.id}`)} onDelete={remove} />)}</div>
      ) : shown.length > 0 && (
        <div className="card" style={{ padding: '6px 10px' }}>
          <table className="table">
            <thead><tr><th></th><th>Name</th><th>Ecosystem</th><th className="r">Area (ha)</th><th className="r">tCO₂e</th><th>Confidence</th><th>Updated</th><th></th></tr></thead>
            <tbody>{shown.map((p) => (
              <tr key={p.id} className="click" onClick={() => nav(`/analyze/${p.id}`)}>
                <td style={{ width: 60 }}><PolygonThumb geometry={p.geometry} w={48} h={32} /></td>
                <td><b>{p.name}</b></td><td>{p.ecosystem}</td>
                <td className="r num">{ha(p.area_ha)}</td><td className="r num">{tonnes(p.summary?.co2e_t)}</td>
                <td>{p.summary?.tier ? <span className={'pill ' + TIER_CLASS[p.summary.tier]}>{p.summary.confidence}% {p.summary.tier}</span> : <span className="faint">—</span>}</td>
                <td className="faint">{ago(p.updated_at)}</td>
                <td><button className="icon-btn" onClick={(e) => remove(p, e)} title="Delete"><Trash2 size={15} /></button></td>
              </tr>))}</tbody>
          </table>
        </div>
      )}
      {showNew && <NewProjectModal onClose={() => setShowNew(false)} />}
      {confirm && (
        <ConfirmDialog kicker="Delete project" title={`Delete ${confirm.name}?`} busy={deleting} onConfirm={doRemove} onClose={() => !deleting && setConfirm(null)}
          message={<>Every analysis run, report and its provenance are removed from your database. <b>This cannot be undone.</b></>}
          detail={<><PolygonThumb geometry={confirm.geometry} w={56} h={40} /><div><b>{confirm.name}</b><span>{confirm.ecosystem}{confirm.area_ha ? ` · ${ha(confirm.area_ha)} ha` : ''}{confirm.summary?.co2e_t ? ` · ${tonnes(confirm.summary.co2e_t)} tCO₂e` : ''}</span></div></>} />
      )}
    </div>
  )
}
