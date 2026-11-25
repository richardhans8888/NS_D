import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, FileDown, Sparkles, X } from 'lucide-react'
import { get, post } from '../../api'
import { useToast } from '../../toast'
import { num } from '../../format'
import { Spinner } from '../../components/ui'
import SpecialMap from './SpecialMap'
import { haBig, haS, tcS, co2S, errText, Kpi, toDetail } from './FireLab'
import { palmReport } from './report'
import ReportPreview from './ReportPreview'
import './palm.css'
import PalmField from './palmfield'
import { PC, Loupe, Iris, LeafDot, Frond, Honeycomb, Dumbbells, TreeRings, Venn, ScanLog, classSlices, haShort } from './palmviz'

/* Palm trees: a live detector for oil palm in Indonesia. Aim the loupe anywhere; it looks at the real satellite picture,
   rings the land by what grows there, and shows how sure the palm model is. Carbon comes after, as a second step. */
const SAND = PC.sand, CLEAR = '#b56bff'
const SAMPLE = { lon: 101.30, lat: 0.95, name: 'Sample estate, Kandis, Riau' }   // a plantation you can see crowns in
const pct = (x) => (x == null ? '—' : `${(100 * x).toFixed(x < 0.1 ? 1 : 0)}%`)
const ZOOMS = [{ value: 17.58, label: '150 m' }, { value: 16.58, label: '300 m' }, { value: 15.58, label: '600 m' }]   // loupe width at the equator

function PalmIcon({ size = 14 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M13 8c0-2.76-2.46-5-5.5-5S2 5.24 2 8h2l1-1 1 1h4" /><path d="M13 7.14A5.82 5.82 0 0 1 16.5 6c3.04 0 5.5 2.24 5.5 5h-3l-1-1-1 1h-3" /><path d="M5.89 9.71c-2.15 2.15-2.3 5.47-.35 7.43l4.24-4.25.7-.7.71-.71 2.12-2.12c-1.95-1.96-5.27-1.8-7.42.35" /><path d="M11 15.5c.5 2.5-.17 4.5-1 6.5h4c2-5.5-.5-12-1-14" /></svg>
}

function fly(m, lon, lat, km) {
  if (!m) return
  const w = m.getContainer().clientWidth, h = m.getContainer().clientHeight
  m.flyTo({ center: [lon, lat], zoom: Math.max(7, 12.3 - Math.log2(Math.max(1, km))),
    padding: { left: Math.min(140, w * 0.08), right: Math.min(500, w * 0.36), top: 60, bottom: Math.min(250, h * 0.28) }, duration: 1400, essential: true })
}

export default function PalmLab() {
  const toast = useToast()
  const mapRef = useRef(null)
  const detailRef = useRef(null)
  const [layers, setLayers] = useState(null)
  const [nat, setNat] = useState(null)
  const [natErr, setNatErr] = useState(null)
  const [show, setShow] = useState({ palm: true, cleared: false, labels: true })
  const [radius, setRadius] = useState(10)
  const [zoom, setZoom] = useState(16.58)
  const [grid, setGrid] = useState(false)
  const [lensPalm, setLensPalm] = useState(true)
  const [pt, setPt] = useState(null)          // { lon, lat, km, name? }
  const [res, setRes] = useState(null)
  const [sig, setSig] = useState(null)        // { data } | { error }
  const [sampleSig, setSampleSig] = useState(null)
  const [an, setAn] = useState(null)          // { key, loading, data, error }
  const [pdfBusy, setPdfBusy] = useState(false)
  const [preview, setPreview] = useState(null)
  const [fitKey, setFitKey] = useState(0)
  const [mapObj, setMapObj] = useState(null)
  const [pts, setPts] = useState(null)
  const [field, setField] = useState(true)
  const reqId = useRef(0)
  const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

  useEffect(() => {
    get('/api/special/palm/layers').then(setLayers).catch((e) => toast('Palm map: ' + errText(e), { error: true }))
    get('/api/special/palm/national').then(setNat).catch((e) => setNatErr(errText(e)))
    post('/api/special/palm/signals', { lon: SAMPLE.lon, lat: SAMPLE.lat, radius_km: 5 }).then(setSampleSig).catch(() => {})
    get('/api/special/palm/points').then(setPts).catch(() => {})
  }, [])

  const key = pt ? `${pt.lon.toFixed(4)},${pt.lat.toFixed(4)},${pt.km}` : null
  const detect = async (lon, lat, km = radius, name = '') => {
    const me = ++reqId.current
    setPt({ lon, lat, km, name }); setRes(null); setSig(null)
    fly(mapRef.current, lon, lat, km)
    const body = { lon, lat, radius_km: km }
    post('/api/special/palm/signals', body).then((d) => { if (me === reqId.current) setSig({ data: d }) })
      .catch((e) => { if (me === reqId.current) setSig({ error: errText(e) }) })
    try {
      const d = await post('/api/special/palm/detect', body)
      if (me === reqId.current) setRes(d)
    } catch (e) { if (me === reqId.current) { toast(errText(e), { error: true }); setPt(null) } }
  }
  useEffect(() => { if (pt) detect(pt.lon, pt.lat, radius, pt.name) }, [radius])
  const clear = () => { reqId.current++; setPt(null); setRes(null); setSig(null); setFitKey((k) => k + 1) }

  const analyse = async () => {
    if (!pt) return
    const k = key
    setAn({ key: k, loading: true })
    toDetail(detailRef)
    try {
      const d = await post('/api/special/palm/analyze', { lon: pt.lon, lat: pt.lat, radius_km: pt.km })
      if (pt.name && !d.place) d.place = pt.name
      setAn((x) => (x?.key === k ? { key: k, data: d } : x))
    } catch (e) { setAn((x) => (x?.key === k ? { key: k, error: errText(e) } : x)) }
  }
  const cur = an?.key === key ? an : null
  const a = cur?.data
  const pdf = async () => {
    if (!a) return
    setPdfBusy(true); setPreview({ loading: true })
    try { setPreview(await palmReport(a)) } catch (e) { setPreview({ error: e.message || 'Could not build the report' }) } finally { setPdfBusy(false) }
  }

  const rasters = useMemo(() => [
    { id: 'cleared', url: layers?.cleared, opacity: show.cleared ? 0.95 : 0, visible: show.cleared },
    { id: 'palm', url: layers?.palm, opacity: show.palm ? 0.7 : 0, visible: show.palm },
  ], [layers, show.palm, show.cleared])

  const head = haBig(nat?.palm_ha ?? null)
  const provs = nat?.provinces || []
  const year = layers?.year || nat?.year
  const s = sig?.data
  const busy = !!pt && !res

  // Indonesia, before anything is clicked: the iris shows the national split, the loupe a sample estate
  const natSlices = nat ? classSlices({ palm_ha: nat.palm_ha, land_ha: nat.palm_ha, industrial_ha: Math.min(nat.industrial_2019_ha, nat.palm_ha),
    smallholder_ha: Math.min(nat.smallholder_2019_ha, Math.max(0, nat.palm_ha - nat.industrial_2019_ha)), new_ha: nat.new_ha, forest_ha: 0 }) : []
  const slices = pt ? classSlices(res) : natSlices
  const sigOf = (id) => s?.signals?.find((x) => x.id === id)
  const fmtSig = (x, dB) => (x == null ? '—' : dB ? `${x.toFixed(1)} dB` : x.toFixed(2))
  const sure = s?.prob_hist ? s.prob_hist.filter((b) => b.lo >= 0.6 - 1e-9).reduce((q, b) => q + b.share, 0) : null
  const unsure = s?.prob_hist ? s.prob_hist.filter((b) => b.lo >= 0.4 - 1e-9 && b.lo < 0.6 - 1e-9).reduce((q, b) => q + b.share, 0) : null

  const log = pt ? [
    { k: 'aim', t: `aim ${pt.lat.toFixed(3)}, ${pt.lon.toFixed(3)} · circle ${pt.km} km` },
    ...(res ? [
      { k: 'land', t: `${haShort(res.land_ha)} of land in the circle` },
      { k: 'palm', t: `palm model ${res.year}, p ≥ 0.6 → ${haShort(res.palm_ha)} palm (${pct(res.palm_share)})` },
      { k: 'type', t: `2019 map: ${haShort(res.industrial_ha)} industrial · ${haShort(res.smallholder_ha)} smallholder` },
      { k: 'new', t: `${haShort(res.new_ha)} new, on forest cleared 2019 or later` },
    ] : []),
    ...(s ? [
      { k: 'rad', t: `radar VH−VV ${fmtSig(sigOf('vhvv')?.palm, 1)} over palms · ${fmtSig(sigOf('vhvv')?.other, 1)} elsewhere` },
      { k: 'sure', t: `${pct(unsure)} of the vegetation sits in the unsure zone (p 0.4–0.6)`, dim: true },
    ] : sig?.error ? [{ k: 'serr', t: 'satellite signals unavailable here', dim: true }] : []),
  ] : []

  const steps = [
    { title: 'Optical', value: s ? `${fmtSig(sigOf('ndvi')?.palm)} vs ${fmtSig(sigOf('ndvi')?.other)}` : null, note: 'Sentinel-2, 12 months, clouds removed. Greenness, palms vs the rest', on: !!s },
    { title: 'Radar', value: s ? `${fmtSig(sigOf('vhvv')?.palm, 1)}` : null, note: 'Sentinel-1 sees through cloud and haze. VH−VV over palms', on: !!s },
    { title: 'Texture', value: s ? `${fmtSig(sigOf('tex')?.palm)} vs ${fmtSig(sigOf('tex')?.other)}` : null, note: 'Crowns on a 9 m grid make an even canopy', on: !!s },
    { title: 'Palm model', value: sure != null ? `${pct(sure)} ≥ 0.6` : null, note: 'A palm probability for every 10 m pixel; share of vegetation above 0.6 (Forest Data Partnership)', on: !!s },
    { title: 'Threshold', value: res ? haShort(res.palm_ha) : null, note: 'Pixels at p ≥ 0.6 count as oil palm', on: !!res },
    { title: 'Type', value: res ? `${pct(res.industrial_ha / Math.max(1, res.palm_ha))} estate` : null, note: '2019 map (Descals et al.) splits industrial from smallholder', on: !!res },
    { title: 'New', value: res ? haShort(res.new_ha) : null, note: 'Palm on forest cleared 2019 or later (Hansen)', on: !!res },
  ]

  return (
    <div className="live special palm-lab">
      <section className={'live-hero' + (pt ? ' ev-on' : '')}>
        <SpecialMap rasters={rasters} ring={pt ? { lon: pt.lon, lat: pt.lat, km: pt.km } : null} labels={show.labels} fitKey={fitKey} tone="palm" padBottom={240}
          onMap={(m) => { mapRef.current = m; setMapObj(m) }} accent={SAND} clickable onClick={(ll) => detect(ll.lng, ll.lat)} />
        {field && <PalmField map={mapObj} points={pts?.points} provs={provs} focus={pt} reduced={reduced} />}
        <div className="live-shade" />
        <div className="pl-vignette" />

        <header className="live-top pl-top">
          <span className="pl-mark"><PalmIcon size={16} /> Palm detector</span>
          <span className="pl-hint">Click anywhere on the map to aim the loupe</span>
          <Tabs label="Circle" value={radius} onChange={setRadius} options={[{ value: 5, label: '5 km' }, { value: 10, label: '10 km' }, { value: 20, label: '20 km' }]} />
        </header>

        {nat && (
          <div className="pl-hudbar">
            <Hud label="Palm area" value={haShort(nat.palm_ha)} spark={provs.slice(0, 16).map((p) => p.palm_ha)} />
            <Hud label="Planted since 2019" value={haShort(nat.new_ha)} spark={provs.slice(0, 16).map((p) => p.new_ha)} pink />
            <Hud label="Estate / smallholder" value={`${pct(nat.industrial_2019_ha / Math.max(1, nat.industrial_2019_ha + nat.smallholder_2019_ha))} / ${pct(nat.smallholder_2019_ha / Math.max(1, nat.industrial_2019_ha + nat.smallholder_2019_ha))}`}
              split={nat.industrial_2019_ha / Math.max(1, nat.industrial_2019_ha + nat.smallholder_2019_ha)} />
            <Hud label="Palm model" value={`FDP ${year || ''}, p ≥ 0.6`} cls="opt" />
            <Hud label="Palms drawn" value={pts ? num(pts.points.length) : '…'} live={!!pts} note={pts ? `${num(pts.points.filter((x) => x[2] === 2).length)} new` : ''} />
          </div>
        )}

        <div className="live-main pl-main">
          <div className="live-now pl-hero-t">
            <p className="pl-kicker">Oil palm across Indonesia, read from space{year ? ` in ${year}` : ''}</p>
            {natErr ? <div className="live-na"><b>Numbers not available</b><span>{natErr}</span></div>
              : !nat ? <div className="live-loading"><Spinner /> Measuring every oil palm plantation in Indonesia from satellite maps. The first time takes a minute or two, then it is instant.</div>
                : (
                  <>
                    <div className="pl-giant"><span>{head.v}</span><em>{head.u}</em></div>
                    <p className="pl-sub">of land carries oil palm. <b className="fresh">{haS(nat.new_ha)}</b> of it was planted since 2019, and the most grows in <b>{provs[0]?.name || '—'}</b>.</p>
                  </>
                )}
          </div>
        </div>

        <aside className="pl-instrument">
          <div className="pl-status"><i className={busy ? 'busy' : ''} />{busy ? 'Scanning' : pt ? 'Locked' : 'Idle'}<span>loupe · Esri imagery · palm model {year || ''}</span></div>
          <div className="pl-ihead">
            {pt ? (
              <>
                <div>
                  <span className="pl-eyebrow">Looking at</span>
                  <h3>{res?.place || pt.name || `${pt.lat.toFixed(3)}, ${pt.lon.toFixed(3)}`}</h3>
                </div>
                <button className="icon-btn" onClick={clear} aria-label="Close"><X size={16} /></button>
              </>
            ) : (
              <div>
                <span className="pl-eyebrow">Through the loupe</span>
                <h3>{SAMPLE.name}</h3>
              </div>
            )}
          </div>

          <Iris size={400} slices={slices} hist={pt ? s?.prob_hist || null : sampleSig?.prob_hist || null} threshold={s?.threshold || 0.6} busy={busy}
            loupe={<Loupe lon={pt ? pt.lon : SAMPLE.lon} lat={pt ? pt.lat : SAMPLE.lat} zoom={zoom} size={200} palmUrl={layers?.palm} scanning={busy || (!!pt && !sig)} grid={grid} overlay={lensPalm} />} />

          <div className="pl-lens-ctl">
            <Tabs label="Lens" value={zoom} onChange={setZoom} options={ZOOMS} />
            <span className="pl-sep" />
            <button className={'pl-tab' + (lensPalm ? ' on' : '')} aria-pressed={lensPalm} onClick={() => setLensPalm(!lensPalm)} title="Show the palm map inside the loupe">Palm</button>
            <button className={'pl-tab' + (grid ? ' on' : '')} aria-pressed={grid} onClick={() => setGrid(!grid)} title="The 9 m triangular planting grid, drawn to scale">9 m grid</button>
          </div>

          {pt ? (
            res ? (
              <>
                <div className="pl-read">
                  <span className="num">{haBig(res.palm_ha).v}</span><span className="u">{haBig(res.palm_ha).u}</span>
                  <span className="of">oil palm · {pct(res.palm_share)} of the land</span>
                </div>
                <ul className="pl-key">
                  {slices.map((x) => <li key={x.id}><LeafDot c={x.c} />{x.label}<b className="num">{haShort(x.ha)}</b></li>)}
                </ul>
              </>
            ) : <div className="pl-read pending"><Spinner /> Reading the land in a {pt.km} km circle…</div>
          ) : (
            <ul className="pl-key">
              <li className="cap">Inner ring: all of Indonesia's palm, by type</li>
              {natSlices.map((x) => <li key={x.id}><LeafDot c={x.c} />{x.label}<b className="num">{haShort(x.ha)}</b></li>)}
            </ul>
          )}

          {pt && <ScanLog key={key} lines={log} />}
          {pt && res && (
            <div className="pl-actions">
              <button className="btn btn-primary palm" onClick={() => toDetail(detailRef)}>How it was detected <ArrowDown size={14} /></button>
              <button className="btn btn-ghost" onClick={analyse} disabled={cur?.loading}><Sparkles size={14} /> {a ? 'Carbon ready' : cur?.loading ? 'Carbon…' : 'Then: carbon'}</button>
            </div>
          )}
          {(res?.simulated || s?.simulated) && <p className="faint sp-note">Simulated numbers (development mode).</p>}
        </aside>

        <div className="live-bottom pl-bottom">
          <div className="pl-chips">
            <span className="pl-chips-t">Each leaflet is a province. Longer means more palm, <i>a pink tip is palm planted since 2019</i>.</span>
            <div className="lt-layers">
              <button className={'lt-chip palm' + (field ? ' on' : '')} onClick={() => setField(!field)} disabled={!pts}>Palm dust</button>
              {[['palm', 'Palm on the map'], ['cleared', 'Forest cleared for palm'], ['labels', 'Place names']].map(([k, l]) => (
                <button key={k} className={'lt-chip palm' + (show[k] ? ' on' : '')} onClick={() => setShow({ ...show, [k]: !show[k] })} disabled={k !== 'labels' && !layers?.[k]}>{l}</button>
              ))}
            </div>
          </div>
          {provs.length > 0 ? <Frond provs={provs} active={pt?.name} onPick={(p) => detect(p.lon, p.lat, radius, p.name)} />
            : <div className="faint" style={{ padding: 20 }}>{nat ? 'Province breakdown unavailable. Click the map to check any area.' : 'Loading provinces…'}</div>}
        </div>
        {provs.length > 0 && (
          <div className="pl-ticker" aria-hidden="true">
            <div>{[0, 1].map((k) => <span key={k}>{provs.map((p) => <em key={p.name + k}><b>{p.name.toUpperCase()}</b> {haShort(p.palm_ha)} <i>+{haShort(p.new_ha)} new</i></em>)}</span>)}</div>
          </div>
        )}
      </section>

      <section className="page sp-detail pl-detail" ref={detailRef}>
        {!pt || !res ? (
          <div className="sp-empty palm"><PalmIcon size={22} /><div><b>Aim the loupe at an area on the map</b><span>How the palms were found, how old they are, and how sure the detector is appear here.</span></div></div>
        ) : (
          <>
            <div className="spd-head">
              <div>
                <p className="pl-kicker">How the palms were found in</p>
                <h2 className="pl-title">{res.place || pt.name || 'Checked area'}</h2>
                <p className="pl-meta">A {pt.km} km circle around {pt.lat.toFixed(3)}, {pt.lon.toFixed(3)}, read with the {res.year} palm model{s ? `; satellite signals from the central ${s.core_km} km` : ''}.</p>
              </div>
            </div>

            <h3 className="pl-h">The detection chain</h3>
            <p className="pl-lede">Seven steps run from raw satellite pictures to the palms on the map. The numbers in each cell are for this circle.</p>
            <div className="pl-fig" data-fig="fig 1 / detection chain / live"><Honeycomb steps={steps} /></div>

            <div className="pl-two">
              <div>
                <h3 className="pl-h">What makes a palm stand out</h3>
                <p className="pl-lede">Each line is one signal. The sand dot is the palms, the grey dot the other vegetated land in the centre of the circle. The further apart, the easier the palm is to tell.</p>
                {s ? <div className="pl-fig" data-fig={`fig 2 / signals / central ${s.core_km} km`}><Dumbbells signals={s.signals} /></div> : sig?.error ? <div className="live-na"><b>Signals not available</b><span>{sig.error}</span></div> : <div className="live-loading"><Spinner /> Reading radar and optical signals…</div>}
              </div>
              <div>
                <h3 className="pl-h">Do two palm maps agree?</h3>
                <p className="pl-lede">Circle sizes are true to area. Where the 2019 map and today's model overlap, the palm is confirmed twice.</p>
                <div className="pl-fig" data-fig="fig 3 / map agreement / area-true"><Venn agree={res.agree} /></div>
              </div>
            </div>

            <h3 className="pl-h">How old the palms are</h3>
            <p className="pl-lede">Like rings in a trunk, the oldest palms sit at the core and the youngest at the bark. Age comes from the year the forest under them was cleared (Hansen), a stand-in for the planting year. On the right: how often our own detector found palms of that age.</p>
            <div className="pl-fig" data-fig="fig 4 / palm age / stippled rings, area-true"><TreeRings bands={res.age_bands || []} /></div>

            <div className="pl-study pl-fig" data-fig="palmsight / 5,308 validation points">
              <h3 className="pl-h">How good is palm detection?</h3>
              <p className="pl-lede">Our own detector, PalmSight, tested on 5,308 checked points across Indonesia.</p>
              <div className="pl-study-row">
                <span><b>91.0%</b> of points classed right</span>
                <span><b>0.86</b> palm F1</span>
                <span><b>0.74</b> industrial F1</span>
                <span className="warn"><b>0.55</b> smallholder F1, the hard case</span>
                <span className="warn"><b>37%</b> of palms under 3 years found</span>
              </div>
            </div>

            <div className="pl-carbon">
              <div className="pl-carbon-h">
                <h3 className="pl-h">Then: the carbon in these palms</h3>
                <div className="spd-actions">
                  <button className="btn btn-primary palm" onClick={analyse} disabled={cur?.loading}><Sparkles size={15} /> {a ? 'Analyse again' : cur?.loading ? 'Analysing…' : 'Analyse carbon'}</button>
                  <button className="btn btn-ghost" onClick={pdf} disabled={!a || pdfBusy} title={a ? '' : 'Analyse the carbon first'}><FileDown size={15} /> {pdfBusy ? 'Making the PDF…' : 'Preview the report'}</button>
                </div>
              </div>
              {!cur && <p className="pl-lede">Once the palms are found, we measure their biomass and height from satellite (GEDI, ETH canopy height), compare it with our palm study, and count the carbon lost from forest cleared to plant them. About half a minute.</p>}
              {cur?.loading && <div className="live-loading"><Spinner /> Measuring biomass, canopy height and carbon of the palm trees in this circle…</div>}
              {cur?.error && <div className="live-na"><b>Analysis failed</b><span>{cur.error}</span></div>}
              {a && (
                <>
                  <div className="spd-kpis pl-kpis">
                    <Kpi label="Carbon in the palms now" value={tcS(a.carbon_now_tc)} note={co2S(a.carbon_now_co2e)} c={SAND} big />
                    <Kpi label="Average over a rotation" value={`${tcS(a.carbon_avg_tc.satellite)} – ${tcS(a.carbon_avg_tc.field)}`} note="21–40 t C/ha, our palm study" big />
                    <Kpi label="Young palms absorb" value={`${tcS(a.young_uptake_tc_yr)} / yr`} note={`${haS(a.new_ha)} new × ${a.palm_uptake} t C/ha/yr`} c={PC.fresh} big />
                    <Kpi label="Carbon debt" value={tcS(a.carbon_debt_tc)} note={`${haS(a.cleared_ha)} of forest cleared for these palms`} />
                    <Kpi label="Palm biomass" value={a.palm_agb_mg_ha != null ? `${num(a.palm_agb_mg_ha)} Mg/ha` : '—'} note="GEDI L4B" />
                    <Kpi label="Palm canopy height" value={a.palm_height_m != null ? `${num(a.palm_height_m, 1)} m` : '—'} note="ETH canopy height" />
                  </div>
                  {Object.values(a.pictures || {}).some(Boolean) && (
                    <div className="spd-pics two">
                      {[['satellite', 'Satellite, last 12 months', 'Sentinel-2'], ['palms', 'Palm trees highlighted', 'sand = palms, pink = new since 2019']].map(([k, l, n]) => a.pictures[k] && (
                        <figure key={k}><img src={a.pictures[k]} alt={l} /><figcaption><b>{l}</b><span>{n}</span></figcaption></figure>
                      ))}
                    </div>
                  )}
                  {a.cleared_by_year?.length > 0 && (
                    <div className="pl-ybars-wrap">
                      <h4>Forest cleared that became palm, per year</h4>
                      <YearBars rows={a.cleared_by_year} />
                    </div>
                  )}
                  <div className="spd-method"><b>How the carbon was measured</b><p>{a.method}</p>{a.sources?.length > 0 && <p className="faint">{a.sources.join(' · ')}</p>}</div>
                </>
              )}
            </div>

            <div className="spd-method"><b>How the palms were detected</b>
              <p>Palm now: Forest Data Partnership palm model ({res.year}), each 10 m pixel with probability ≥ 0.6, or palm in the 2019 global oil palm map where the newer model has no data. Type (industrial or smallholder) comes from the 2019 map (Descals et al.). New since 2019: palm now that was not palm in 2019 and stands on land whose tree cover was lost in 2019 or later (Hansen). Signals are medians over the last 12 months in the central {s?.core_km ?? Math.min(pt.km, 5)} km: Sentinel-1 radar (VH−VV, and its spread in 60 m windows) and Sentinel-2 with Cloud Score+ (NDVI, NDMI, and near-infrared spread as canopy texture), over palms vs the other vegetated land (ESA WorldCover). The detection rates by age and the accuracy figures come from our own validation of PalmSight, not of the live model.</p>
              {s?.sources?.length > 0 && <p className="faint">{s.sources.join(' · ')}</p>}
            </div>
          </>
        )}
      </section>
      {preview && <ReportPreview p={preview} onClose={() => { if (preview.url) URL.revokeObjectURL(preview.url); setPreview(null) }} />}
    </div>
  )
}

function Hud({ label, value, note, spark, pink, split, live, cls = '' }) {
  const max = spark ? Math.max(1, ...spark) : 1
  return (
    <div className={'pl-hud ' + cls}>
      <span className="pl-hud-l">{live && <i className="dot" />}{label}</span>
      <b>{value}</b>
      {spark && <span className={'pl-spark' + (pink ? ' pink' : '')}>{spark.map((v, i) => <i key={i} style={{ height: `${Math.max(6, (100 * v) / max)}%` }} />)}</span>}
      {split != null && <span className="pl-split"><i style={{ width: `${100 * split}%` }} /></span>}
      {note && <small>{note}</small>}
    </div>
  )
}

function Tabs({ label, value, onChange, options }) {
  return (
    <span className="pl-tabs" role="group" aria-label={label}>
      <span className="pl-tabs-l">{label}</span>
      {options.map((o) => <button key={o.value} className={'pl-tab' + (value === o.value ? ' on' : '')} aria-pressed={value === o.value} onClick={() => onChange(o.value)}>{o.label}</button>)}
    </span>
  )
}

function YearBars({ rows }) {
  const max = Math.max(1, ...rows.map((r) => r.ha))
  return (
    <>
      <div className="sp-ybars" style={{ height: 90 }}>
        {rows.map((r) => <span key={r.year} title={`${r.year}: ${haS(r.ha)}`}><i style={{ height: `${Math.max(3, (100 * r.ha) / max)}%`, background: r.year >= 2019 ? PC.fresh : 'rgba(201,168,106,.75)' }} /></span>)}
      </div>
      <div className="sp-yax"><span>{rows[0].year}</span><span>{rows[rows.length - 1].year}</span></div>
    </>
  )
}
