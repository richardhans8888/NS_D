import { useEffect, useRef, useState } from 'react'
import Select from './Select'
import { useNavigate } from 'react-router-dom'
import { PenTool, Upload, FlaskConical, FileUp, MapPin, RefreshCw } from 'lucide-react'
import { get, post } from '../api'
import { useAuth } from '../auth'
import { useToast } from '../toast'
import { Modal, PolygonThumb, Spinner } from './ui'
import { LAND_ACCEPT, readLandFile } from '../lib/landfile'
import { coord, ha as fmtHa } from '../format'

const CERTS = ['SHM · Sertifikat Hak Milik', 'HGB · Hak Guna Bangunan', 'HGU · Hak Guna Usaha', 'Hak Pakai',
  'PBPH / IUPHHK · forest concession', 'Perhutanan Sosial · social forestry', 'Girik / Letter C', 'Other']

function centre(g) {
  const pts = (g.type === 'Polygon' ? [g.coordinates] : g.coordinates).flatMap((p) => p[0].slice(0, -1))
  return [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length]
}

export default function NewProjectModal({ onClose, initial = 'upload' }) {
  const { system } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const fileRef = useRef(null)
  const [start, setStart] = useState(initial)
  const [name, setName] = useState('')
  const [eco, setEco] = useState('Forest')
  const [std, setStd] = useState('')
  const [caseId, setCaseId] = useState('A01')
  const [cases, setCases] = useState([])
  const [busy, setBusy] = useState(false)
  const [land, setLand] = useState(null)        // parsed file
  const [reading, setReading] = useState(false)
  const [drag, setDrag] = useState(false)
  const [d, setD] = useState({ owner: '', certType: CERTS[0], certificate: '', village: '', district: '', regency: '', province: '' })
  const standards = system?.standards || []
  useEffect(() => { get('/api/stress-cases').then(setCases).catch(() => {}) }, [])
  useEffect(() => { const s = standards.find((x) => x.fits.includes(eco)); setStd(s ? s.label : '') }, [eco, standards.length])

  const readFile = async (f) => {
    if (!f) return
    setReading(true)
    try {
      const r = await readLandFile(f)
      if (r.ha > 300000) throw new Error(`This land is ${Math.round(r.ha).toLocaleString()} ha. The limit per project is 300,000 ha.`)
      setLand(r)
      setD((x) => ({ ...x, ...Object.fromEntries(Object.entries(r.details).filter(([k]) => k in x)) }))
      if (!name) setName(r.details.name || f.name.replace(/\.(zip|kml|kmz|geojson|json)$/i, ''))
    } catch (e) { toast(e.message, { error: true }) }
    finally { setReading(false) }
  }

  const create = async () => {
    setBusy(true)
    try {
      let p
      if (start === 'case') p = await post(`/api/projects/from-case/${caseId}`)
      else {
        const body = { name: name || 'Untitled land', ecosystem: eco, standard: std }
        if (start === 'upload' && land) {
          body.geometry = land.geometry
          body.settings = { land: { ...d, file: land.fileName, area_ha: Math.round(land.ha * 100) / 100, attributes: land.props } }
        } else if (start === 'upload') {
          body.settings = { land: { ...d } }      // no boundary file yet: keep the details and draw the land on the map
        }
        p = await post('/api/projects', body)
      }
      nav(`/analyze/${p.id}`, { state: { start: start === 'upload' && !land ? 'draw' : start } })
    } catch (e) { toast(e.message, { error: true }); setBusy(false) }
  }

  const set = (k) => (e) => setD({ ...d, [k]: e.target.value })
  const canCreate = true    // upload without a file opens the map in draw mode

  return (
    <Modal title="New project" width={660}
      sub={start === 'upload' ? 'Upload the land boundary and its details. The map opens on your land and finds the green areas to analyse.' : 'Every project keeps its area, settings and every analysis run in your database.'}
      onClose={onClose}
      foot={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !canCreate} onClick={create}>{busy ? 'Creating…' : start === 'upload' ? (land ? 'Create & open my land' : 'Create & draw it on the map') : 'Create project'}</button></>}>
      <div className="option-grid" style={{ marginBottom: 18 }}>
        {[['upload', Upload, 'Upload my land', 'Shapefile, KML/KMZ or GeoJSON'], ['draw', PenTool, 'Draw on map', 'Outline it by hand or auto-detect'], ['case', FlaskConical, 'Stress-test case', 'One of the 28 research cases']].map(([k, Ic, t, s]) => (
          <button key={k} className={'option' + (start === k ? ' on' : '')} onClick={() => setStart(k)}><Ic size={18} /><b>{t}</b><span>{s}</span></button>
        ))}
      </div>

      {start === 'upload' && (
        <>
          {!land ? (
            <div className={'drop' + (drag ? ' over' : '')} onClick={() => fileRef.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
              onDrop={(e) => { e.preventDefault(); setDrag(false); readFile(e.dataTransfer.files?.[0]) }}>
              {reading ? <><Spinner /><b>Reading the boundary…</b></> : <>
                <FileUp size={28} />
                <b>Drop the land boundary here, or click to choose</b>
                <span>Shapefile as .zip (with .shp .dbf .shx .prj) · KML / KMZ from Google Earth · GeoJSON</span>
              </>}
            </div>
          ) : (
            <div className="land-preview">
              <div className="shape"><PolygonThumb geometry={land.geometry} w={120} h={96} /></div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="big num">{fmtHa(land.ha)}<small> HA</small></div>
                <div className="muted" style={{ fontSize: 12, marginTop: 2 }}><MapPin size={11} style={{ verticalAlign: -1 }} /> {coord(centre(land.geometry))} · {land.features} feature{land.features === 1 ? '' : 's'}</div>
                <div className="faint" style={{ fontSize: 12, marginTop: 2, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{land.fileName}{Object.keys(land.details).length ? ' · details read from the file' : ''}</div>
              </div>
              <button className="btn btn-ghost btn-sm" onClick={() => { setLand(null); fileRef.current?.click() }}><RefreshCw size={13} /> Replace</button>
            </div>
          )}
          <input ref={fileRef} type="file" accept={LAND_ACCEPT} hidden onChange={(e) => { readFile(e.target.files?.[0]); e.target.value = '' }} />

          <div className="field" style={{ marginTop: 16 }}><label>Land / project name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Kebun Sawit Blok A, Ketapang" /></div>
          <div className="grid2">
            <div className="field"><label>Owner / company</label><input className="input" value={d.owner} onChange={set('owner')} placeholder="PT …" /></div>
            <div className="field"><label>Land title</label><Select value={d.certType} onChange={(v) => set('certType')({ target: { value: v } })} options={CERTS.map((c) => ({ value: c, label: c }))} /></div>
            <div className="field"><label>Certificate / NIB number</label><input className="input" value={d.certificate} onChange={set('certificate')} placeholder="e.g. 12.34.56.78.1.00123" /></div>
            <div className="field"><label>Village (Desa / Kelurahan)</label><input className="input" value={d.village} onChange={set('village')} /></div>
            <div className="field"><label>Regency (Kabupaten / Kota)</label><input className="input" value={d.regency} onChange={set('regency')} /></div>
            <div className="field"><label>Province</label><input className="input" value={d.province} onChange={set('province')} /></div>
          </div>
        </>
      )}

      {start === 'case' && (
        <div className="field"><label>Case</label>
          <Select value={caseId} onChange={setCaseId} options={['A', 'B'].flatMap((t) => cases.filter((c) => c.type === t).map((c) => ({
            value: c.id, label: `${c.id} · ${c.name}`, group: t === 'A' ? 'Type A · input corrupted, biomass unchanged' : 'Type B · biomass genuinely changed' })))} />
          <span className="faint" style={{ fontSize: 12, marginTop: 4 }}>Creates a 10 × 10 km core area with the case's before/during windows already set.</span>
        </div>
      )}
      {start === 'draw' && (
        <div className="field"><label>Project name</label><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Berau mangrove baseline" autoFocus /></div>
      )}

      {start !== 'case' && (
        <div className="grid2">
          <div className="field"><label>Ecosystem</label><Select value={eco} onChange={setEco} options={(system?.ecosystems || []).map((x) => ({ value: x, label: x }))} /></div>
          <div className="field"><label>Reference standard</label><Select value={std} onChange={setStd} menuWidth={340} options={[{ value: '', label: 'None yet' }, ...standards.map((s) => ({ value: s.label, label: s.label, badge: s.fits.includes(eco) ? 'fits' : null }))]} /></div>
        </div>
      )}
    </Modal>
  )
}
