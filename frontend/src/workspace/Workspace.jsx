import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Pencil, Sparkles, Upload, Layers, Save, ChevronRight, X, LocateFixed } from 'lucide-react'
import { LAND_ACCEPT, readLandFile } from '../lib/landfile'
import turfArea from '@turf/area'
import { get, patch, post } from '../api'
import { useAuth } from '../auth'
import { useToast } from '../toast'
import { Seg } from '../components/ui'
import { tonnes } from '../format'
import MapView from './MapView'
import Controls from './Controls'
import Results from './Results'
import DataTab from './DataTab'
import Progress from './Progress'
import SaveModal from './SaveModal'
import SearchBox from './SearchBox'
import ScanHud from './ScanHud'
import ChangeCard from './ChangeCard'
import CnnCard from './CnnCard'
import { bbox as geomBox } from './MapView'
import StatusTab from './StatusTab'
import DisasterPanel, { DisasterButton, useDisasters, regionFor, circle } from './Disasters'
import HazardGuide from '../components/HazardGuide'
import AILiveModal from '../components/ai/AILive'
import CarbonTransition from '../components/CarbonTransition'
import CarbonFlow from './CarbonFlow'
import { drawFlow, clearFlow, fitFlow } from '../components/flow/flowLayers'

export default function Workspace() {
  const { id } = useParams()
  const loc = useLocation()
  const nav = useNavigate()
  const toast = useToast()
  const { system } = useAuth()
  const fileRef = useRef(null)
  const mapRef = useRef(null)

  const [project, setProject] = useState(null)
  const [geometry, setGeometry] = useState(null)
  const [fitKey, setFitKey] = useState(0)
  const [detection, setDetection] = useState(null)
  const [detecting, setDetecting] = useState(false)
  const [activeClass, setActiveClass] = useState(null)
  const [selectedPatch, setSelectedPatch] = useState(null)
  const [drawing, setDrawing] = useState(false)
  const [tab, setTab] = useState('controls')
  const [settings, setSettings] = useState({ ecosystem: 'Forest', standard: '', params: null })
  const [run, setRun] = useState(null)         // latest run {results, provenance, params}
  const [job, setJob] = useState(null)
  const [layers, setLayers] = useState([])
  const [showLayers, setShowLayers] = useState(false)
  const [showSave, setShowSave] = useState(false)
  const [name, setName] = useState('')
  const [reveal, setReveal] = useState(0)
  const [types, setTypes] = useState(null)
  const [typesBusy, setTypesBusy] = useState(false)
  const [hud, setHud] = useState(false)
  const [ai, setAi] = useState(null)          // null | tab name
  const [guide, setGuide] = useState(null)
  const [mapObj, setMapObj] = useState(null)
  const [change, setChange] = useState(null)
  const [changeBusy, setChangeBusy] = useState(false)
  const [changeErr, setChangeErr] = useState(null)
  const [changeReveal, setChangeReveal] = useState(0)
  const [selChange, setSelChange] = useState(null)
  const [changeOn, setChangeOn] = useState(true)
  const chgSeq = useRef(0)
  const [cnnInfo, setCnnInfo] = useState(null)
  const [cnn, setCnn] = useState(null)
  const [cnnBusy, setCnnBusy] = useState(false)
  const [cnnErr, setCnnErr] = useState(null)
  const [cnnOn, setCnnOn] = useState(false)
  const cnnSeq = useRef(0)
  const [flow, setFlow] = useState(null)
  const [flowBusy, setFlowBusy] = useState(false)
  const [flowErr, setFlowErr] = useState(null)
  const [flowHour, setFlowHour] = useState(4)          // index into the frames: 1, 3, 6, 12, 24, 48, 72 h
  const [flowPlay, setFlowPlay] = useState(false)
  const [flowView, setFlowView] = useState('hours')
  const [flowOn, setFlowOn] = useState(true)
  const [flowScen, setFlowScen] = useState({})
  const flowSeq = useRef(0)
  const flowFitted = useRef(null)
  const cnnInfoRef = useRef(null)
  useEffect(() => { get('/api/cnn').then((s) => { cnnInfoRef.current = s; setCnnInfo(s) }).catch(() => {}) }, [])
  // arriving from the live map: the carbon hand-off finishes here (only then; re-analysing on this page is instant)
  const [intro, setIntro] = useState(() => loc.state?.intro || null)
  useEffect(() => { if (loc.state?.intro) nav(loc.pathname, { replace: true, state: null }) }, [])
  const [dz, setDz] = useState(() => { try { return localStorage.getItem('nc-dz') === '1' } catch { return false } })
  const [dzRegion, setDzRegion] = useState('indonesia')
  const [zoneId, setZoneId] = useState(null)   // the disaster whose impact zone is the current project area
  const feed = useDisasters(dzRegion)

  const load = useCallback(async () => {
    const p = await get(`/api/projects/${id}`)
    setProject(p); setName(p.name)
    setSettings({ ecosystem: p.ecosystem, standard: p.standard, params: p.settings?.params || null })
    if (p.geometry) { setGeometry(p.geometry); setFitKey((k) => k + 1) }
    if (p.latest) { setRun(p.latest); setTab('results'); if (p.latest.results?.landcover) setDetection(p.latest.results.landcover); if (p.latest.results?.change) setChange(p.latest.results.change) }
    return p
  }, [id])

  useEffect(() => {
    setDetection(null); setRun(null); setLayers([]); setSelectedPatch(null); setActiveClass(null); setTab('controls'); setChange(null); setChangeErr(null); setCnn(null); setCnnErr(null)
    load().then((p) => {
      if (!p.latest && p.geometry) { detect(p.geometry); detectChange(p.geometry, p.settings?.event); detectCnn(p.geometry) }
      if (!p.geometry && loc.state?.start === 'upload') setTimeout(() => fileRef.current?.click(), 400)
      if (!p.geometry && loc.state?.start === 'draw') setDrawing(true)
    }).catch(() => { toast('Project not found', { error: true }); nav('/projects') })
  }, [id])

  // map layers from Earth Engine once there is a run
  useEffect(() => {
    if (!run || system?.simulated) return
    get(`/api/projects/${id}/layers`).then((r) => setLayers((ls) => [...r.layers.map((l) => ({ ...l, on: l.key === 'landcover', opacity: l.key === 'landcover' ? 0.55 : 0.9 })), ...ls.filter((l) => l.key.startsWith('chg-'))]))
      .catch((e) => toast('Map layers: ' + (e.hint || e.message), { error: true }))
  }, [run?.id])

  // ---- carbon flow: how much of the affected carbon leaves, and where the wind takes it
  const flowChange = change || run?.results?.change
  useEffect(() => {
    if (!flowChange || !geometry) { setFlow(null); return }
    const seq = ++flowSeq.current
    const slim = { windows: flowChange.windows, indices: flowChange.indices,
      patches: (flowChange.patches || []).map(({ geometry: _g, ...p }) => p) }
    setFlowBusy(true); setFlowErr(null)
    post('/api/carbonflow', { geometry, change: slim, event: project?.settings?.event || flowChange.windows?.event || null, scenario: flowScen })
      .then((r) => { if (seq === flowSeq.current) { setFlow(r); if (r.transport && flowView === 'hours') setFlowHour((h) => Math.min(h, r.transport.frames.length - 1)); if (!r.transport) setFlowView('years') } })
      .catch((e) => { if (seq === flowSeq.current) setFlowErr(e.hint || e.message) })
      .finally(() => { if (seq === flowSeq.current) setFlowBusy(false) })
  }, [flowChange, geometry, flowScen])
  useEffect(() => {
    if (!mapObj) return
    if (!flow?.ok || !flowOn) { clearFlow(mapObj); return }
    const draw = () => drawFlow(mapObj, flow, { hourIndex: flowHour, view: flowView })
    if (mapObj.getSource('area')) draw(); else mapObj.once('nc-ready', draw)      // drawn as soon as the map is ready, not after every tile
  }, [mapObj, flow, flowHour, flowView, flowOn])
  useEffect(() => () => { if (mapObj) clearFlow(mapObj) }, [mapObj])
  useEffect(() => {
    if (!flow?.ok || !mapObj || flowFitted.current === flow) return
    flowFitted.current = flow
    // Keep the camera on the project area: the full wind path can run hundreds of km and zoomed the map out until the
    // area was a dot. Only frame the path when it stays close (under ~40 km across); 'Fit' on the flow card shows all of it.
    const b = flow.bounds
    if ((flow.transport || flow.drift) && b && (b[2] - b[0]) < 0.4 && (b[3] - b[1]) < 0.4) fitFlow(mapObj, flow, { top: 90, bottom: 70, left: 520, right: 80 })
  }, [flow, mapObj])
  useEffect(() => {
    if (!flowPlay || !flow?.transport) return
    const n = flow.transport.frames.length
    const t = setInterval(() => setFlowHour((h) => { if (h >= n - 1) { setFlowPlay(false); return h } return h + 1 }), 1100)
    return () => clearInterval(t)
  }, [flowPlay, flow])
  const flowCard = (full) => (geometry || full) && (flow || flowBusy || flowErr) && (
    <CarbonFlow full={full} flow={flow} busy={flowBusy} error={flowErr} hourIndex={flowHour} setHourIndex={setFlowHour}
      playing={flowPlay} setPlaying={setFlowPlay} view={flowView} setView={setFlowView} on={flowOn} setOn={setFlowOn}
      scenario={flowScen} setScenario={setFlowScen} onFit={() => fitFlow(mapObj, flow, { top: 90, bottom: 70, left: 520, right: 80 })}
      onFocusPatch={focusChange} />
  )

  const persistGeometry = async (g) => {
    try { const p = await patch(`/api/projects/${id}`, { geometry: g }); setProject((x) => ({ ...x, ...p })) }
    catch (e) { toast(e.message, { error: true }) }
  }

  const detectTypes = async (g, d) => {
    const units = (d.patches || []).filter((p) => p.green).map((p) => ({ id: p.id, geometry: p.geometry, class: p.class, area_ha: p.area_ha }))
    if (!units.length) { setTypes(null); return }
    setTypesBusy(true)
    try { setTypes(await post('/api/detect/types', { geometry: g, units })) }
    catch (e) { toast('Plantation type: ' + (e.hint || e.message), { error: true }) }
    finally { setTypesBusy(false) }
  }

  const detectCnn = async (g) => {
    const seq = ++cnnSeq.current
    let info = cnnInfoRef.current
    if (!info) { try { info = await get('/api/cnn'); cnnInfoRef.current = info; setCnnInfo(info) } catch { return } }
    if (!info.trained) return
    setCnnBusy(true); setCnnErr(null)
    try { const r = await post('/api/detect/cnn', { geometry: g }); if (seq === cnnSeq.current) setCnn(r) }
    catch (e) { if (seq === cnnSeq.current) setCnnErr(e.hint || e.message) }
    finally { if (seq === cnnSeq.current) setCnnBusy(false) }
  }

  const detectChange = async (g, event) => {
    const seq = ++chgSeq.current
    setChangeBusy(true); setChangeErr(null); setSelChange(null)
    try {
      const c = await post('/api/detect/change', { geometry: g, event: event ?? project?.settings?.event ?? null })
      if (seq !== chgSeq.current) return
      setChange(c); setChangeReveal((k) => k + 1)
      const t = c.tiles || {}
      const fmt = (w) => `${w.start} → ${w.end}`
      setLayers((ls) => [...ls.filter((l) => !l.key.startsWith('chg-')),
        ...(t.change ? [{ key: 'chg-change', label: 'Change map (before → after)', group: 'Change', url: t.change, on: false, opacity: 0.8 }] : []),
        ...(t.before ? [{ key: 'chg-before', label: `True colour · before (${fmt(c.windows.before)})`, group: 'Change', url: t.before, on: false, opacity: 1 }] : []),
        ...(t.after ? [{ key: 'chg-after', label: `True colour · after (${fmt(c.windows.after)})`, group: 'Change', url: t.after, on: false, opacity: 1 }] : [])])
    } catch (e) { if (seq === chgSeq.current) setChangeErr(e.hint || e.message) }
    finally { if (seq === chgSeq.current) setChangeBusy(false) }
  }
  const toggleChgLayer = (k) => setLayers((ls) => ls.map((l) => {
    if (l.key === k) return { ...l, on: !l.on }
    if (k !== 'chg-change' && (l.key === 'chg-before' || l.key === 'chg-after') && l.key !== k) return { ...l, on: false }   // one photo at a time
    return l
  }))
  const focusChange = (p) => {
    const pp = typeof p === 'string' ? change?.patches?.find((x) => x.id === p) : p
    if (!pp) return
    setSelChange(pp.id); setChangeOn(true)
    mapRef.current?.fitBounds(geomBox(pp.geometry), { padding: { top: 120, bottom: 120, left: 520, right: 120 }, maxZoom: 16, duration: 900 })
  }

  const detect = async (g) => {
    setDetecting(true); setHud(true); setTypes(null)
    try {
      const d = await post('/api/detect', { geometry: g })
      setDetection(d); setActiveClass(null); setSelectedPatch(null); setReveal((k) => k + 1)
      detectTypes(g, d)
    } catch (e) { toast('Detection failed: ' + (e.hint || e.message), { error: true }); setHud(false) }
    finally { setDetecting(false) }
  }
  useEffect(() => {
    if (!hud || detecting || typesBusy || changeBusy || cnnBusy) return
    const t = setTimeout(() => setHud(false), 9000)
    return () => clearTimeout(t)
  }, [hud, detecting, typesBusy, changeBusy, cnnBusy])
  const shownTypes = types || (!run?.stale ? run?.results?.plantation : null)
  const unitTypes = shownTypes?.units ? Object.fromEntries(shownTypes.units.map((u) => [u.id, u])) : null

  const setArea = (g, { save = true, redetect = true } = {}) => {
    const a = turfArea(g) / 1e4
    if (a > 300000) { toast(`That area is ${Math.round(a).toLocaleString()} ha. Zoom in and outline an area under 300,000 ha.`, { error: true }); return }
    if (a < 0.05) { toast('That area is too small (under 0.05 ha).', { error: true }); return }
    setZoneId(null); setGeometry(g); setFitKey((k) => k + 1); setRun((r) => (r ? { ...r, stale: true } : r)); setTab('controls')
    if (save) persistGeometry(g)
    if (redetect) { detect(g); detectChange(g); detectCnn(g) }
    else { setChange(null); setCnn(null) }
  }

  const onDrawDone = (g) => { setDrawing(false); setSelectedPatch(null); setArea(g) }

  const onAuto = async () => {
    const m = mapRef.current
    if (!m) return
    const b = m.getBounds()
    const g = { type: 'Polygon', coordinates: [[[b.getWest(), b.getSouth()], [b.getEast(), b.getSouth()], [b.getEast(), b.getNorth()], [b.getWest(), b.getNorth()], [b.getWest(), b.getSouth()]]] }
    const haArea = turfArea(g) / 1e4
    if (haArea > 60000) return toast(`The view covers ${Math.round(haArea).toLocaleString()} ha. Zoom in to under 60,000 ha to auto-detect.`, { error: true })
    setTab('controls')
    await detect(g)
    setDetection((d) => (d ? { ...d, auto: true } : d))
    toast('Regions detected in view. Pick a patch, or use the whole view.')
  }

  const onUpload = async (e) => {
    const f = e.target.files?.[0]
    e.target.value = ''
    if (!f) return
    try {
      const r = await readLandFile(f)
      setSelectedPatch(null); setArea(r.geometry)
      toast(`Loaded ${f.name} · ${Math.round(r.ha).toLocaleString()} ha`)
    } catch (err) { toast('Could not read the file: ' + err.message, { error: true }) }
  }

  const pickPatch = (pid) => {
    const p = detection?.patches?.find((x) => x.id === pid)
    if (!p) return
    setSelectedPatch(pid); setActiveClass(p.class)
    setGeometry(p.geometry); setFitKey((k) => k + 1); persistGeometry(p.geometry); setRun((r) => (r ? { ...r, stale: true } : r)); detectChange(p.geometry); detectCnn(p.geometry)
  }

  const useWhole = () => { if (detection?.auto) { const b = mapRef.current.getBounds(); setArea({ type: 'Polygon', coordinates: [[[b.getWest(), b.getSouth()], [b.getEast(), b.getSouth()], [b.getEast(), b.getNorth()], [b.getWest(), b.getNorth()], [b.getWest(), b.getSouth()]]] }, { redetect: false }); setDetection((d) => ({ ...d, auto: false })) } setSelectedPatch(null) }

  const runAnalysis = async () => {
    if (!geometry) return toast('Draw, auto-detect or upload a project area first.', { error: true })
    try {
      await patch(`/api/projects/${id}`, { ecosystem: settings.ecosystem, standard: settings.standard, settings: settings.params ? { params: settings.params } : undefined })
      const j = await post(`/api/projects/${id}/runs`, { geometry, params: settings.params || undefined })
      if (j.mode === 'deferred') {
        // serverless hosting: this request does the work (up to 5 min); progress is read from the database
        post(`/api/jobs/${j.id}/execute`).catch(() => {})
        setJob({ ...j, status: 'running' })
      } else setJob(j)
    } catch (e) { toast(e.hint || e.message, { error: true }) }
  }

  useEffect(() => {
    if (!job || !['running', 'queued'].includes(job.status)) return
    const t = setTimeout(async () => {
      try {
        const j = await get(`/api/jobs/${job.id}`)
        setJob(j.status === 'queued' ? { ...j, status: 'running' } : j)
        if (j.status === 'done') {
          const p = await load()
          setTab('results'); setJob(null)
          toast(`Analysis complete · ${tonnes(p.summary?.co2e_t)} tCO₂e ± ${p.summary?.rel_ci90_pct}%`)
        }
      } catch (e) { setJob({ ...job, status: 'error', error: e.message }) }
    }, 900)
    return () => clearTimeout(t)
  }, [job])

  const saveProject = async (newName) => {
    const p = await patch(`/api/projects/${id}`, { name: newName, ecosystem: settings.ecosystem, standard: settings.standard, settings: settings.params ? { params: settings.params } : undefined })
    setProject((x) => ({ ...x, ...p })); setName(p.name); setShowSave(false)
    toast('Project saved')
  }

  const renameBlur = async () => {
    if (name.trim() && name !== project?.name) { const p = await patch(`/api/projects/${id}`, { name: name.trim() }); setProject((x) => ({ ...x, ...p })) }
  }

  useEffect(() => { if (geometry) setDzRegion(regionFor(geometry)) }, [geometry])
  const [dzFrame, setDzFrame] = useState(false)   // frame the map on the events only when the user opens the panel
  const toggleDz = (v) => { setDz(v); setDzFrame(v); try { localStorage.setItem('nc-dz', v ? '1' : '0') } catch { /* private mode */ } }
  const dzNear = (() => {
    if (!geometry || !feed.data) return null
    const pts = (geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates).flatMap((p) => p[0])
    const c = [pts.reduce((a, p) => a + p[0], 0) / pts.length, pts.reduce((a, p) => a + p[1], 0) / pts.length]
    return feed.data.events.filter((e) => Math.hypot((e.lon - c[0]) * 111 * Math.cos(c[1] * Math.PI / 180), (e.lat - c[1]) * 111) <= 150).length
  })()
  const useZone = (e) => {
    const g = circle(e.lon, e.lat, e.radius_km)
    setDrawing(false); setSelectedPatch(null); setArea(g); setZoneId(e.id)
    toast(`Project area set to the ${e.radius_km} km impact zone of ${e.title}`)
  }

  const legendLayer = layers.filter((l) => l.on && l.legend).slice(-1)[0]
  if (!project) return null
  const hasResults = !!run?.results

  return (
    <div className="ws">
      <div className="ws-top">
        <div className="crumb">
          <Link to="/projects" className="faint" style={{ fontSize: 14 }}>Projects</Link>
          <ChevronRight size={14} color="#7f988b" />
          <input value={name} onChange={(e) => setName(e.target.value)} onBlur={renameBlur} onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} />
          {project.case_id && <span className={'tag ' + project.case_id[0]}>{project.case_id}</span>}
        </div>
        <div className="center">
          <Seg value="analysis" onChange={(v) => v === 'projects' ? nav('/projects') : v === 'report' ? nav(`/reports/${id}`) : null}
            options={[{ value: 'analysis', label: 'Analysis' }, { value: 'projects', label: 'Projects' }, { value: 'report', label: 'Report', disabled: !hasResults }]} />
        </div>
        <div className="right">
          <button className="btn btn-ghost btn-sm btn-square" onClick={() => setShowSave(true)}><Save size={14} /> Save project</button>
        </div>
      </div>

      <div className="ws-body">
        <MapView geometry={geometry} patches={detection?.patches} activeClass={activeClass} selectedPatch={selectedPatch}
          drawing={drawing} onDrawDone={onDrawDone} onDrawCancel={() => setDrawing(false)} onPatchClick={pickPatch}
          eeLayers={layers} fitKey={fitKey} padRight={dz ? 460 : 60} fitBoost={zoneId ? 0 : project?.settings?.event ? 0.8 : 0} onReady={(m) => { mapRef.current = m; setMapObj(m) }}
          scanning={detecting} reveal={reveal} unitTypes={unitTypes}
          changes={change?.patches} changeReveal={changeReveal} changeOn={changeOn} selectedChange={selChange} onChangeClick={focusChange}
          imageOverlays={cnnOn ? cnn?.overlays : null} />

        <div className="panel">
          <div className="panel-tabs">
            <Seg full value={tab} onChange={setTab} options={[
              { value: 'controls', label: 'Controls' },
              { value: 'results', label: 'Results', disabled: !hasResults },
              { value: 'data', label: 'Data', disabled: !hasResults },
              { value: 'status', label: 'Status', disabled: !geometry },
            ]} />
          </div>
          <div className="panel-body" key={tab}>
            {tab === 'controls' && (
              <Controls project={project} geometry={geometry} detection={detection} detecting={detecting}
                activeClass={activeClass} setActiveClass={setActiveClass} selectedPatch={selectedPatch} pickPatch={pickPatch}
                useWhole={useWhole} settings={settings} setSettings={setSettings} system={system}
                onRun={runAnalysis} running={job?.status === 'running'} stale={run?.stale}
                onClear={() => { setZoneId(null); setGeometry(null); setDetection(null); setSelectedPatch(null); setChange(null); chgSeq.current++; setChangeBusy(false); setCnn(null); cnnSeq.current++; setCnnBusy(false) }}
                onRedetect={() => { if (geometry) { detect(geometry); detectChange(geometry); detectCnn(geometry) } }}
                types={shownTypes} typesBusy={typesBusy} unitTypes={unitTypes} onExplain={() => setAi('detect')}
                changeCard={geometry && <><ChangeCard change={change} busy={changeBusy} error={changeErr} onFocus={focusChange} selected={selChange}
                  layers={layers} onToggleLayer={toggleChgLayer} />{flowCard(false)}</>}
                cnnCard={geometry && <CnnCard cnn={cnn} info={cnnInfo} busy={cnnBusy} error={cnnErr} on={cnnOn} onToggle={() => setCnnOn((v) => !v)} onExplain={() => setAi('cnn')} />} />
            )}
            {tab === 'results' && hasResults && <Results project={project} run={run} settings={settings} onData={() => setTab('data')} onAI={(t) => setAi(t)}
              changeCard={<><ChangeCard full change={change || run?.results?.change} busy={changeBusy && !run?.results?.change} onFocus={focusChange} selected={selChange} layers={layers} onToggleLayer={toggleChgLayer} />{flowCard(true)}</>}
              cnnCard={(cnn || run?.results?.cnn) && <CnnCard full cnn={{ ...(run?.results?.cnn || {}), ...(cnn || {}) }} on={cnnOn} onToggle={() => setCnnOn((v) => !v)} onExplain={() => setAi('cnn')} />} />}
            {tab === 'data' && hasResults && <DataTab project={project} run={run} />}
            {tab === 'status' && <StatusTab projectId={id} geometry={geometry} onGuide={setGuide} />}
          </div>
        </div>

        <SearchBox map={mapRef} hint={!geometry && !drawing && !detection} />

        <div className="map-tools">
          <DisasterButton on={dz} count={feed.data?.events?.length} near={dzNear > 0} onClick={() => toggleDz(!dz)} />
          <button className={'btn' + (drawing ? ' on' : '')} onClick={() => setDrawing((d) => !d)}><Pencil size={14} /> {drawing ? 'Drawing…' : 'Draw'}</button>
          <button className="btn" onClick={onAuto} disabled={detecting}><Sparkles size={14} /> Auto</button>
          <button className="btn" onClick={() => fileRef.current?.click()}><Upload size={14} /> Upload</button>
          <input ref={fileRef} type="file" accept={LAND_ACCEPT} hidden onChange={onUpload} />
        </div>

        {dz && <DisasterPanel map={mapObj} feed={feed} region={dzRegion} setRegion={setDzRegion} geometry={geometry} drawing={drawing} frame={dzFrame || !geometry}
          plumeElsewhere={!!(flow?.ok && flow.transport && flowOn && flowView === 'hours')}
          onClose={() => toggleDz(false)} onGuide={setGuide} onUseZone={useZone} focusId={zoneId} onStatus={geometry ? () => setTab('status') : null} />}

        {geometry && !drawing && <button className="nc-home" onClick={() => setFitKey((k) => k + 1)} title="Zoom back to the analysed area"><LocateFixed size={15} /> My area</button>}

        {drawing && <div className="draw-hint">{mapRef.current && mapRef.current.getZoom() < 9 ? 'Search or zoom to your site first, then click to add points' : 'Click to add points · click the first point or double-click to finish · Esc to cancel'}</div>}

        {layers.length > 0 && (
          <div className="map-layers">
            <button className="btn" style={{ borderRadius: 12, padding: '9px 13px', fontSize: 13 }} onClick={() => setShowLayers((s) => !s)}><Layers size={14} /> Layers</button>
            {showLayers && (
              <div className="layers-pop">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}><b style={{ fontSize: 14 }}>Earth Engine layers</b><button className="icon-btn" onClick={() => setShowLayers(false)}><X size={15} /></button></div>
                {[...new Set(layers.map((l) => l.group))].map((g) => (
                  <div key={g}><div className="g">{g}</div>
                    {layers.filter((l) => l.group === g).map((l) => (
                      <label key={l.key} title={l.error || ''} style={l.error ? { opacity: .5 } : undefined}>
                        <input type="checkbox" checked={!!l.on} disabled={!l.url} onChange={(e) => setLayers((ls) => ls.map((x) => (x.key === l.key ? { ...x, on: e.target.checked } : x)))} />
                        <span style={{ flex: 1 }}>{l.label}</span>
                        {l.on && <input type="range" min="0.1" max="1" step="0.05" value={l.opacity} style={{ width: 60 }} onChange={(e) => setLayers((ls) => ls.map((x) => (x.key === l.key ? { ...x, opacity: +e.target.value } : x)))} />}
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        {legendLayer && (
          <div className="legend">
            <b>{legendLayer.label}</b>
            <div className="bar" style={{ background: `linear-gradient(90deg, ${legendLayer.legend.palette.join(',')})` }} />
            <div style={{ display: 'flex', justifyContent: 'space-between' }} className="muted"><span>{legendLayer.legend.min}</span><span>{legendLayer.legend.unit}</span><span>{legendLayer.legend.max}</span></div>
          </div>
        )}

        {hud && (detecting || detection) && !job && <ScanHud detecting={detecting} detection={detection} types={types} typesBusy={typesBusy} change={change} changeBusy={changeBusy} cnn={cnn} cnnBusy={cnnBusy} onExplain={() => setAi('detect')} onClose={() => setHud(false)} />}
        {job && <Progress job={job} onClose={() => setJob(null)} onAI={() => setAi('run')} />}
      </div>
      {guide && <HazardGuide initial={guide} counts={feed.data?.summary?.by_type || {}} onClose={() => setGuide(null)} />}
      {intro && <CarbonTransition mode="arrive" color={intro.color} onDone={() => setIntro(null)} />}
      {ai && <AILiveModal initial={ai} onClose={() => setAi(null)} job={job} run={run?.stale ? null : run} detection={detection} types={shownTypes} cnn={cnn} />}
      {showSave && <SaveModal project={project} run={run} settings={settings} name={name} geometry={geometry} onSave={saveProject} onClose={() => setShowSave(false)} />}
    </div>
  )
}
