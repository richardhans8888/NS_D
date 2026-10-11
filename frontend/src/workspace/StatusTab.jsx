import { useEffect, useState } from 'react'
import { RefreshCw, ArrowUpRight, ShieldCheck, AlertTriangle, Eye, HelpCircle } from 'lucide-react'
import { get } from '../api'
import { ago, num } from '../format'
import { Spinner } from '../components/ui'
import { HAZARD, HazardIcon } from '../components/hazards'
import { HAZARD_INFO } from '../components/hazardInfo'

const LV = { ok: ['Clear', ShieldCheck], watch: ['Watch', Eye], warning: ['Warning', AlertTriangle], unknown: ['No data', HelpCircle] }

/* Current status of the project area: what is happening there now and how it disturbs carbon and its measurement. */
export default function StatusTab({ projectId, geometry, onGuide }) {
  const [d, setD] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const [open, setOpen] = useState(null)
  const load = async (refresh = false) => {
    setBusy(true); setErr(null)
    try { setD(await get(`/api/projects/${projectId}/status${refresh ? '?refresh=1' : ''}`)) }
    catch (e) { setErr(e.hint || e.message) } finally { setBusy(false) }
  }
  useEffect(() => { if (geometry) load() }, [projectId, JSON.stringify(geometry?.coordinates?.[0]?.[0] || null)])

  if (!geometry) return <div className="hint" style={{ padding: 8 }}>Draw, upload or auto-detect a project area to see its current status.</div>
  const [olabel, OIc] = LV[d?.overall || 'unknown']
  return (
    <>
      <div className={'st-hero ' + (d?.overall || 'unknown')}>
        <div className="ic">{busy && !d ? <Spinner /> : <OIc size={22} />}</div>
        <div><span>Current status</span><b>{d ? olabel : 'Checking…'}</b>
          <small>{d ? `Checked ${ago(d.checked_at)}${d.cached ? ' · cached' : ''} · ${num(d.area_ha)} ha` : 'Live feeds, weather, fire, rain, flood, greenness and forest alerts'}</small></div>
        <button className="icon-btn" title="Check again" onClick={() => load(true)} disabled={busy}><RefreshCw size={15} className={busy ? 'spinning' : ''} /></button>
      </div>
      {err && <div className="error-text">{err}</div>}
      {d?.signals.map((s) => {
        const [lab, Ic] = LV[s.level]
        const h = HAZARD_INFO[s.hazard]
        return (
          <div key={s.key} className={'st-card ' + s.level}>
            <div className="st-top">
              <span className="hz" style={{ '--c': HAZARD[s.hazard]?.color || '#9fb3a9' }}>{s.hazard ? <HazardIcon type={s.hazard} size={16} /> : null}</span>
              <div className="t"><b>{s.label}</b><small>{s.source}</small></div>
              <span className={'st-lv ' + s.level}><Ic size={12} /> {lab}</span>
            </div>
            {s.value != null && <div className="st-val"><b className="num">{typeof s.value === 'number' ? num(s.value, Math.abs(s.value) < 10 && s.value % 1 ? 1 : 0) : s.value}</b><span>{s.unit}</span></div>}
            <p className="st-det">{s.detail}</p>
            {s.events?.length > 0 && (
              <div className="st-ev">
                {s.events.slice(0, 6).map((e) => (
                  <div key={e.id} className={e.inside_radius ? 'in' : ''}><HazardIcon type={e.type} size={13} /><span>{e.title}<small>{e.place || e.source} · {e.magnitude || ''}</small></span><em>{e.distance_km} km</em></div>
                ))}
              </div>
            )}
            {h && (
              <>
                <button className="st-why" onClick={() => setOpen(open === s.key ? null : s.key)}>{open === s.key ? 'Hide' : 'How this disturbs carbon and its measurement'}</button>
                {open === s.key && (
                  <div className="st-info"><p><b>Carbon.</b> {h.carbon}</p><p><b>Measurement.</b> {h.measure}</p>
                    <button className="btn-plain" style={{ fontSize: 12 }} onClick={() => onGuide?.(s.hazard)}>Open hazard guide <ArrowUpRight size={11} /></button></div>
                )}
              </>
            )}
          </div>
        )
      })}
      {d && <div className="src">Screening signals from public data, not a field survey. Levels: warning means act or verify before relying on a carbon figure for this period; watch means monitor.</div>}
    </>
  )
}
