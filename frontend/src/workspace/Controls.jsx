import { useState } from 'react'
import Select from '../components/Select'
import { Cpu, Play, RotateCcw, Layers3, SlidersHorizontal, ChevronDown, MapPin, Check, PenLine, FlaskConical, Sparkles, AlertTriangle, Landmark, Leaf } from 'lucide-react'
import turfArea from '@turf/area'
import { PolygonThumb, Spinner } from '../components/ui'
import { coord, ha } from '../format'

function vertexCount(g) {
  if (!g) return 0
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
  return polys.reduce((n, p) => n + p[0].length - 1, 0)
}
function centre(g) {
  const polys = g.type === 'Polygon' ? [g.coordinates] : g.coordinates
  const pts = polys.flatMap((p) => p[0].slice(0, -1))
  return [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length]
}
const WINDOWS = [['landcover', 'Land cover'], ['baseline', 'Baseline'], ['recent', 'Recent / during'], ['series', 'Time series']]

export default function Controls({ project, geometry, detection, detecting, activeClass, setActiveClass, selectedPatch, pickPatch,
  useWhole, settings, setSettings, system, onRun, running, stale, onClear, onRedetect, types, typesBusy, unitTypes, onExplain, changeCard, cnnCard }) {
  const [adv, setAdv] = useState(false)
  const standards = system?.standards || []
  const params = settings.params || system?.defaults || {}
  const setWin = (k, f, v) => setSettings((s) => ({ ...s, params: { ...(s.params || system.defaults), [k]: { ...(s.params || system.defaults)[k], [f]: v, label: 'Custom' } } }))
  const caseInfo = project.settings?.case
  const areaHa = geometry ? turfArea(geometry) / 1e4 : 0
  const patchesOfClass = (detection?.patches || []).filter((p) => p.class === activeClass)
  const land = project.settings?.land
  const gr = detection?.green

  return (
    <>
      {caseInfo && (
        <div className="pcard2" style={{ background: caseInfo.type === 'A' ? 'var(--blue-soft)' : 'var(--red-soft)' }}>
          <h4><FlaskConical />Stress-test case {caseInfo.id}</h4>
          <div className="hint" style={{ color: 'var(--ink-2)' }}>
            {caseInfo.type === 'A'
              ? <>Type A: {caseInfo.mechanism}. Biomass did not change, so a trustworthy model should give the same carbon before and during the event. Any drop is a false alarm.</>
              : <>Type B: {caseInfo.mechanism}. Carbon was genuinely lost, so the estimate must move.</>}
          </div>
          {caseInfo.flags?.warnings?.map((w, i) => <div key={i} className="hint" style={{ color: 'var(--amber)', marginTop: 6 }}><AlertTriangle size={11} style={{ verticalAlign: -1 }} /> {w}</div>)}
        </div>
      )}

      {land && (
        <div className="pcard2">
          <h4><Landmark />Land details</h4>
          <div className="kv" style={{ marginTop: 10, background: 'var(--elev-2)', fontSize: 12 }}>
            {land.owner && <><span>Owner</span><b>{land.owner}</b></>}
            {land.certType && <><span>Title</span><b>{land.certType.split('·')[0].trim()}{land.certificate ? ` · ${land.certificate}` : ''}</b></>}
            {(land.village || land.district) && <><span>Village</span><b>{[land.village, land.district].filter(Boolean).join(', ')}</b></>}
            {(land.regency || land.province) && <><span>Region</span><b>{[land.regency, land.province].filter(Boolean).join(', ')}</b></>}
            {land.area_ha != null && <><span>Area on file</span><b>{ha(land.area_ha)} ha</b></>}
            {land.file && <><span>Boundary file</span><b style={{ fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis' }}>{land.file}</b></>}
          </div>
        </div>
      )}

      <div className="pcard2">
        <div className="head"><h4><MapPin />Project area</h4>{geometry && <button className="btn-plain" style={{ fontSize: 12 }} onClick={onClear}>Clear</button>}</div>
        {!geometry ? (
          <div className="hint">Use <b>Draw</b> to outline the area, <b>Auto</b> to detect forest, vegetation and water in the current view, or <b>Upload</b> a GeoJSON / KML boundary.</div>
        ) : (
          <>
            <div className="area-card" style={{ marginTop: 12 }}>
              <div className="shape"><PolygonThumb geometry={geometry} w={76} h={56} /></div>
              <div>
                <div className="big num">{ha(areaHa)}<small>HA</small> <span className="faint" style={{ fontSize: 12, fontWeight: 500 }}>· {vertexCount(geometry)} pts</span></div>
                <div className="loc"><MapPin size={11} />{coord(centre(geometry))}</div>
                <div className="tags"><span className="tag">{settings.ecosystem}</span>{settings.standard && <span className="tag">{settings.standard.split('·')[0].replace('Verra ', '').trim()}</span>}</div>
              </div>
            </div>
            <div className="ready"><Sparkles />{stale ? 'Area changed. Run the analysis again to update results.' : project.status === 'analysed' ? 'Analysed. See Results and Data.' : 'Preview ready. Run the analysis to estimate carbon.'}</div>
          </>
        )}
      </div>

      {(detecting || detection) && (
        <div className="pcard2">
          <div className="head"><h4><Layers3 />Detected regions</h4>
            {detection && !detecting && <button className="btn-plain" style={{ fontSize: 12 }} onClick={onRedetect}><PenLine size={11} style={{ verticalAlign: -1 }} /> Refine</button>}
          </div>
          {detecting && <div className="hint" style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 10 }}><Spinner /> The Dynamic World network is scanning the Sentinel-2 imagery…</div>}
          {detection && !detecting && (
            <>
              <div className="chips">
                {detection.classes.filter((c) => c.area_ha > 0).map((c) => (
                  <button key={c.key} className={'chip' + (activeClass === c.key ? ' on' : '')} onClick={() => setActiveClass(activeClass === c.key ? null : c.key)}>
                    <span className="swatch" style={{ background: c.color }} />{c.label} <span className="sub num">{ha(c.area_ha)} ha{c.patches ? ` · ${c.patches}` : ''}</span>
                  </button>
                ))}
              </div>
              {gr && (
                <div className="green-sum">
                  <Leaf size={15} />
                  <div><b>Only green areas are analysed</b><br />
                    <span className="num">{ha(gr.area_ha)} ha</span> of {ha(detection.total_ha)} ha ({gr.pct}%) in <b>{gr.units}</b> separate area{gr.units === 1 ? '' : 's'}. Built-up land and water ({ha(gr.excluded_ha)} ha) are left out.</div>
                </div>
              )}
              {activeClass && patchesOfClass.length > 0 && (
                <div className="patches">
                  <span className="lbl">{['forest', 'mangrove', 'vegetated'].includes(activeClass) ? 'GREEN AREAS' : 'EXCLUDED'}</span>
                  {patchesOfClass.slice(0, 14).map((p) => (
                    <button key={p.id} className={'chip chip-sm brand' + (selectedPatch === p.id ? ' on' : '')} onClick={() => pickPatch(p.id)}>
                      {selectedPatch === p.id && <Check size={12} />}{ha(p.area_ha)} ha
                    </button>
                  ))}
                  {patchesOfClass.length > 14 && <span className="faint" style={{ fontSize: 12 }}>+{patchesOfClass.length - 14} more on the map</span>}
                </div>
              )}
              <div className="dt-box">
                <div className="dt-head"><span>Detected type</span>{typesBusy && <Spinner />}</div>
                {selectedPatch && unitTypes?.[selectedPatch] && (
                  <div className="dt-sel"><span className="sw" style={{ background: unitTypes[selectedPatch].color }} />Selected area: <b>{unitTypes[selectedPatch].label}</b> <span className="faint">· {Math.round(unitTypes[selectedPatch].share * 100)}% of its pixels</span></div>
                )}
                {!types && !typesBusy && <div className="faint" style={{ fontSize: 12 }}>Not classified yet.</div>}
                {types?.types?.slice(0, 6).map((t) => (
                  <div key={t.key} className="dt-row"><span className="sw" style={{ background: t.color }} /><span className="l">{t.label}</span>
                    <span className="num faint">{ha(t.area_ha)} ha</span><b className="num">{t.pct}%</b>
                    <span className="conf" title="Model confidence">{t.confidence != null ? Math.round(t.confidence * 100) + '%' : '—'}</span></div>
                ))}
              </div>
              <button className="ai-explain" onClick={onExplain}><Cpu size={13} /> How did the AI detect this?</button>
              {(selectedPatch || detection.auto) && <button className="btn-plain" style={{ fontSize: 12, marginTop: 8 }} onClick={useWhole}>{detection.auto ? 'Use the whole view as the project area' : 'Use the whole drawn area instead'}</button>}
              {detection.patches_note && <div className="src">{detection.patches_note}</div>}
              <div className="src">{detection.source}{detection.ndvi != null && ` · mean NDVI ${detection.ndvi}`}</div>
            </>
          )}
        </div>
      )}

      {changeCard}
      {cnnCard}

      <div className="pcard2">
        <div className="collapse-head" onClick={() => setAdv(!adv)}>
          <h4><SlidersHorizontal />Advanced settings</h4>
          <ChevronDown size={16} color="#7f988b" style={{ transform: adv ? 'rotate(180deg)' : '', transition: '.2s' }} />
        </div>
        <div className="hint">Date windows for land cover, the disturbance check and the time series.</div>
        {adv && WINDOWS.map(([k, label]) => params[k] && (
          <div key={k} style={{ marginTop: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 5 }}>{label} <span className="faint" style={{ fontWeight: 400 }}>· {params[k].label}</span></div>
            <div className="grid2">
              <input type="date" className="input input-sm" value={params[k].start} onChange={(e) => setWin(k, 'start', e.target.value)} />
              <input type="date" className="input input-sm" value={params[k].end} onChange={(e) => setWin(k, 'end', e.target.value)} />
            </div>
          </div>
        ))}
      </div>

      <div className="pcard2">
        <h4><Layers3 />Methodology</h4>
        <div className="grid2" style={{ marginTop: 12 }}>
          <div className="field" style={{ margin: 0 }}><label>Ecosystem</label>
            <Select size="sm" value={settings.ecosystem} onChange={(v) => setSettings((s) => ({ ...s, ecosystem: v }))}
              options={(system?.ecosystems || []).map((x) => ({ value: x, label: x }))} /></div>
          <div className="field" style={{ margin: 0 }}><label>Standard</label>
            <Select size="sm" value={settings.standard} onChange={(v) => setSettings((s) => ({ ...s, standard: v }))} menuWidth={340}
              options={[{ value: '', label: 'None' }, ...standards.map((s) => ({ value: s.label, label: s.label, badge: s.fits.includes(settings.ecosystem) ? 'fits' : null }))]} /></div>
        </div>
        <div className="src">Screening against a reference standard. Not a verified methodology application.</div>
      </div>

      <div className="run-row">
        <button className="btn btn-primary btn-block" style={{ flex: 1 }} disabled={!geometry || running} onClick={onRun} title={detecting ? 'The map preview is still loading; the analysis does not need it' : undefined}>
          {running ? <><Spinner /> Running…</> : <><Play size={15} fill="#fff" /> Run Analysis</>}
        </button>
        <button className="btn btn-ghost btn-square" title="Reset windows to defaults" onClick={() => setSettings((s) => ({ ...s, params: null }))} style={{ background: 'var(--elev-2)', width: 46 }}><RotateCcw size={16} /></button>
      </div>
    </>
  )
}
