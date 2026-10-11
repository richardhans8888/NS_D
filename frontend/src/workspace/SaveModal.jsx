import { useState } from 'react'
import { Sparkles, Save } from 'lucide-react'
import turfArea from '@turf/area'
import { Modal } from '../components/ui'
import { ha, num } from '../format'

async function placeName(lon, lat) {
  try {
    const r = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&zoom=8&lat=${lat}&lon=${lon}`, { headers: { 'Accept-Language': 'en' } })
    const j = await r.json()
    const a = j.address || {}
    return a.county || a.city || a.regency || a.state || a.region || ''
  } catch { return '' }
}

export default function SaveModal({ project, run, settings, name, geometry, onSave, onClose }) {
  const [n, setN] = useState(name)
  const [busy, setBusy] = useState(false)
  const s = run?.results
  const area = s?.area_ha ?? (geometry ? turfArea(geometry) / 1e4 : null)
  const auto = async () => {
    const c = s?.centroid || project.centroid
    const place = c ? await placeName(c[0], c[1]) : ''
    const std = (settings.standard || '').split('·')[0].replace('Verra ', '').trim()
    const parts = [[place, settings.ecosystem].filter(Boolean).join(' '), std, area ? `${ha(area)} ha` : '', s ? `${num(s.carbon.co2e_t)} tCO₂e` : ''].filter(Boolean)
    setN(parts.join(' · '))
  }
  return (
    <Modal title="Save project" sub="Saves the area, methodology and settings to your project database. Every analysis run is already kept with full provenance." onClose={onClose}
      foot={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" disabled={busy || !n.trim()} onClick={async () => { setBusy(true); await onSave(n.trim()); setBusy(false) }}><Save size={14} /> {busy ? 'Saving…' : 'Save project'}</button></>}>
      <div className="kv">
        <span>Ecosystem</span><b>{settings.ecosystem}</b>
        <span>Methodology</span><b>{settings.standard || '—'}</b>
        <span>Area</span><b>{area ? `${ha(area)} ha` : '—'}</b>
        <span>Carbon estimate</span><b>{s ? `${num(s.carbon.co2e_t)} ± ${num(s.carbon.co2e_ci90_t)} tCO₂e` : 'Not analysed yet'}</b>
        <span>Confidence</span><b>{s ? `${s.confidence.score}% · ${s.confidence.tier}` : '—'}</b>
      </div>
      <div className="field" style={{ marginTop: 18 }}>
        <label style={{ display: 'flex', justifyContent: 'space-between' }}>Project name <button className="btn-plain" style={{ fontSize: 12, padding: 0 }} onClick={auto}><Sparkles size={12} style={{ verticalAlign: -1 }} /> Auto-generate</button></label>
        <input className="input" value={n} onChange={(e) => setN(e.target.value)} autoFocus />
        <span className="faint" style={{ fontSize: 12 }}>Auto-generate builds a name from the location, ecosystem, standard and estimate.</span>
      </div>
    </Modal>
  )
}
