import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { ShieldCheck, ShieldAlert, Copy } from 'lucide-react'
import SealRings from '../components/SealRings'
import { Brand, PolygonThumb } from '../components/ui'
import { coord, dateLong, ha, num } from '../format'

/* Public page behind the QR code on every report: recomputes the run's SHA-256 seal on the server
   and says whether the report's numbers are exactly those that were issued. No login needed. */
export default function Verify() {
  const { rid, h } = useParams()
  const [d, setD] = useState(null)
  const [stage, setStage] = useState(0)          // 0 checking · 1 rings grown · 2 verdict
  useEffect(() => {
    document.title = 'Verify a NusaCarbon report'
    fetch(`/api/verify/${encodeURIComponent(rid)}/${encodeURIComponent(h)}`).then((r) => r.json()).then(setD)
      .catch(() => setD({ ok: false, status: 'unknown' }))
  }, [rid, h])
  useEffect(() => {
    if (!d) return
    const t1 = setTimeout(() => setStage(1), 200), t2 = setTimeout(() => setStage(2), 1900)
    return () => { clearTimeout(t1); clearTimeout(t2) }
  }, [d])
  const ok = d?.ok
  const shown = d?.hash || h

  return (
    <div className="vf">
      <div className="vf-top"><Brand size={24} white /><span>Report verification</span></div>
      <div className={'vf-card' + (stage === 2 ? (ok ? ' ok' : ' bad') : '')}>
        <div className="vf-seal">
          <SealRings hash={shown} size={220} dark invalid={stage === 2 && !ok} animate={stage >= 1} />
          {stage === 2 && <div className={'vf-badge ' + (ok ? 'ok' : 'bad')}>{ok ? <ShieldCheck size={30} /> : <ShieldAlert size={30} />}</div>}
        </div>
        {!d || stage < 2 ? (
          <div className="vf-head"><span className="vf-kick">Checking the digital seal</span><h1>Recomputing the fingerprint…</h1>
            <p>SHA-256 of the project boundary, the satellite data, every result and the code version.</p></div>
        ) : ok ? (
          <>
            <div className="vf-head"><span className="vf-kick ok">Authentic</span><h1>{d.project}</h1>
              <p>The numbers in this report are exactly those issued on {dateLong(d.issued)}. Nothing has been changed since.</p></div>
            {d.simulated && <div className="vf-sim">Made with simulated development data: not a real measurement.</div>}
            <div className="vf-grid">
              <div><span>Carbon stock</span><b>{num(d.co2e_t)}</b><small>tCO₂e · ±{d.rel_ci90_pct ?? '—'}% (90%)</small></div>
              <div><span>Project area</span><b>{ha(d.area_ha)}</b><small>ha · {ha(d.green_ha)} ha eligible</small></div>
              <div><span>Confidence</span><b>{d.confidence ?? '—'}%</b><small>{num(d.footprints)} lidar footprints</small></div>
            </div>
            <div className="vf-meta">
              {d.geometry && <div className="vf-map"><PolygonThumb geometry={d.geometry} w={120} h={86} stroke="#3ee0a1" fill="rgba(62,224,161,.12)" /></div>}
              <dl>
                <div><dt>Location</dt><dd>{d.place || (d.centroid ? coord(d.centroid) : '—')}</dd></div>
                <div><dt>Reference standard</dt><dd>{d.standard || '—'}</dd></div>
                <div><dt>Seal</dt><dd className="mono">{d.code}</dd></div>
                <div><dt>Evidence</dt><dd>{d.datasets} datasets · code {d.code_version || '—'}</dd></div>
              </dl>
            </div>
          </>
        ) : (
          <div className="vf-head"><span className="vf-kick bad">{d.status === 'unknown' ? 'Unknown report' : 'Does not match'}</span>
            <h1>{d.status === 'unknown' ? 'No report with this seal' : 'This report has been changed'}</h1>
            <p>{d.status === 'unknown' ? 'The link or QR code does not point to a report issued on NusaCarbon. Check that it was copied in full.'
              : 'The fingerprint on the report differs from the issued analysis. The document may have been edited after it was issued; ask the issuer for the original.'}</p></div>
        )}
        <div className="vf-hash">
          <span>SHA-256</span><code>{shown}</code>
          <button onClick={() => navigator.clipboard?.writeText(shown)} title="Copy"><Copy size={13} /></button>
        </div>
      </div>
      <p className="vf-foot">NusaCarbon Private Technologies · The seal proves the report is unchanged. It is not a credit issuance or an accredited verification.</p>
    </div>
  )
}
