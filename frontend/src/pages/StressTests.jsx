import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AlertTriangle, ArrowRight } from 'lucide-react'
import { get, post } from '../api'
import { useToast } from '../toast'
import { num } from '../format'
import { Seg } from '../components/ui'

const GROUP = { ash: 'Volcanic ash', haze: 'Smoke haze', tidal: 'Tidal inundation', cloud: 'Monsoon cloud', drought: 'Drought',
  volcanic: 'Volcanic destruction', fire: 'Fire', conversion: 'Land conversion', geohazard: 'Geohazard' }

export default function StressTests() {
  const [cases, setCases] = useState([])
  const [f, setF] = useState('all')
  const [busy, setBusy] = useState(null)
  const nav = useNavigate()
  const loc = useLocation()
  const toast = useToast()
  useEffect(() => { get('/api/stress-cases').then(setCases) }, [])
  useEffect(() => {
    if (loc.state?.open) setTimeout(() => document.getElementById('case-' + loc.state.open)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 200)
  }, [loc.state, cases.length])

  const open = async (c) => {
    setBusy(c.id)
    try { const p = await post(`/api/projects/from-case/${c.id}`); nav(`/analyze/${p.id}`) }
    catch (e) { toast(e.message, { error: true }); setBusy(null) }
  }
  const shown = cases.filter((c) => f === 'all' || c.type === f)
  const groups = [...new Set(shown.map((c) => c.group))]

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Stress-test library</h1>
          <p style={{ maxWidth: 720, lineHeight: 1.5 }}>Twenty-eight Indonesian events. In Type A the satellite view is corrupted but the forest is unchanged, so any change in the carbon estimate is a false alarm. In Type B carbon was genuinely lost, and the estimate must move.</p>
        </div>
      </div>
      <div style={{ marginBottom: 22 }}>
        <Seg value={f} onChange={setF} options={[{ value: 'all', label: `All ${cases.length}` }, { value: 'A', label: 'Type A · false alarm' }, { value: 'B', label: 'Type B · real loss' }]} />
      </div>
      {groups.map((g) => (
        <div key={g} style={{ marginBottom: 30 }}>
          <h3 style={{ fontSize: 15, marginBottom: 12, color: 'var(--ink-2)' }}>{GROUP[g]}</h3>
          <div className="grid-cards">
            {shown.filter((c) => c.group === g).map((c) => (
              <div key={c.id} id={'case-' + c.id} className="card case-card" onClick={() => open(c)}
                style={loc.state?.open === c.id ? { outline: '2px solid var(--brand-2)' } : undefined}>
                <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                  <span className={'tag ' + c.type}>{c.id}</span>
                  <span className="tag">{c.event_kind === 'date' ? c.event : c.event}</span>
                  {c.footprints && <span className="tag" style={{ marginLeft: 'auto' }}>{num(c.footprints.footprints)} GEDI</span>}
                </div>
                <h4>{c.name}</h4>
                <div className="m">{c.mechanism} · {c.lat.toFixed(2)}, {c.lon.toFixed(2)}</div>
                <div className="m">Labels: {c.flags.label_source}</div>
                {c.flags.warnings.map((w, i) => <div key={i} className="warn"><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> {w}</div>)}
                <div style={{ marginTop: 'auto', paddingTop: 6 }}>
                  <span className="btn-plain" style={{ padding: 0, fontSize: 13 }}>{busy === c.id ? 'Opening…' : 'Open as project'} <ArrowRight size={13} style={{ verticalAlign: -2 }} /></span>
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}
