import { ArrowRight, GitCompareArrows, Eye, EyeOff } from 'lucide-react'
import { Spinner } from '../components/ui'
import { num } from '../format'

const d = (s) => (s ? new Date(s + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: '2-digit' }) : '—')
// the window's end date is exclusive: show the day before it. Done in UTC so a UTC+7 clock does not shift it back a second day.
const prev = (s) => { if (!s) return s; const x = new Date(s + 'T00:00:00Z'); x.setUTCDate(x.getUTCDate() - 1); return x.toISOString().slice(0, 10) }
export function co2(t) {
  if (t == null) return '—'
  if (t >= 1e6) return `${(t / 1e6).toFixed(2)} Mt`
  if (t >= 1e3) return `${(t / 1e3).toFixed(t >= 1e5 ? 0 : 1)} kt`
  return `${num(t)} t`
}
const hha = (v) => (v >= 100 ? num(v) : v >= 10 ? v.toFixed(1) : v.toFixed(2))

/* Before / after change summary: which parts of the area were affected, by what, and how much carbon sits there. */
export default function ChangeCard({ change, busy, error, onFocus, selected, layers = [], onToggleLayer, full = false }) {
  if (!change && !busy && !error) return null
  const w = change?.windows
  const a = change?.affected
  const shown = (change?.classes || []).filter((c) => c.area_ha > 0)
  const maxHa = Math.max(1, ...shown.map((c) => c.area_ha))
  const lay = (k) => layers.find((l) => l.key === k)
  const patches = (change?.patches || []).filter((p) => p.affected).slice(0, full ? 12 : 6)
  return (
    <div className="pcard2 chg-card">
      <div className="head"><h4><GitCompareArrows />What changed</h4>{busy && <Spinner />}</div>
      {busy && !change && <div className="chg-busy">Comparing before and after: optical (dNDVI, dNBR, water index), radar and forest alerts…</div>}
      {error && !change && <div className="chg-busy">Change detection unavailable: {error}</div>}
      {change && (
        <>
          <div className="chg-win">
            <span className="chg-basis">{w.basis === 'event' ? `Around ${w.event?.title || 'the event'}` : w.basis === 'custom' ? 'Custom windows' : 'Same season · last year vs now'}</span>
            <div className="chg-dates">
              <div><small>Before</small><b>{d(w.before.start)} – {d(prev(w.before.end))}</b></div>
              <ArrowRight size={14} />
              <div><small>After</small><b>{d(w.after.start)} – {d(prev(w.after.end))}</b></div>
            </div>
            {w.note && <div className="src" style={{ marginTop: 8 }}>{w.note}</div>}
          </div>
          <div className="chg-kpi">
            <div><span>Affected land</span><b className="num">{hha(a.area_ha)} <em>ha</em></b><small>{a.pct_of_area}% of the area{a.pct_of_green != null ? ` · ${a.pct_of_green}% of green` : ''}</small></div>
            <div><span>Carbon in affected parts</span><b className="num">{co2(a.co2e_t)} <em>CO₂e</em></b><small>± {co2(a.co2e_ci90_t)} (90%) · stock exposed</small></div>
          </div>
          {change.event_zone && (
            <div className="src" style={{ marginTop: 10 }}>
              <b>{hha(change.event_zone.inside_ha)} ha</b> of the outlined changes lie inside the volcano’s {change.event_zone.name}.
              {' '}<b>{hha(change.event_zone.outside_ha)} ha</b> lie outside it: season, farming or clearing, not the volcano.
            </div>
          )}
          {shown.length > 0 ? (
            <div className="chg-rows">
              {shown.map((c) => (
                <div key={c.key} className={'chg-row' + (c.affected ? '' : ' muted')} style={{ '--c': c.color }}>
                  <i />
                  <span className="l">{c.label}</span>
                  <span className="bar"><b style={{ width: `${(100 * c.area_ha) / maxHa}%` }} /></span>
                  <span className="num v">{hha(c.area_ha)} ha</span>
                  <span className="num faint v2">{c.affected ? co2(c.co2e_t) : 'gain'}</span>
                </div>
              ))}
            </div>
          ) : <div className="chg-busy">{change.scenes && !change.scenes.s2_after && !change.scenes.s1_after
            ? 'No satellite images in the after window yet, so nothing can be compared. Try again once Sentinel-1/2 have passed.'
            : 'No change above the thresholds between the two windows.'}</div>}
          {patches.length > 0 && (
            <div className="chg-list">
              <div className="dt-head"><span>Largest affected parts</span><span className="faint">{change.n_patches} mapped</span></div>
              {patches.map((p) => (
                <button key={p.id} className={'chg-p' + (selected === p.id ? ' on' : '')} style={{ '--c': p.color }} onClick={() => onFocus?.(p)}>
                  <i /><span>{p.label}</span><span className="num">{hha(p.area_ha)} ha</span><span className="num faint">{co2(p.co2e_t)} CO₂e</span>
                </button>
              ))}
            </div>
          )}
          {(lay('chg-change') || lay('chg-before')) && (
            <div className="chg-views">
              {[['chg-change', 'Change map'], ['chg-before', 'Before'], ['chg-after', 'After']].map(([k, l]) => lay(k)?.url && (
                <button key={k} className={lay(k).on ? 'on' : ''} onClick={() => onToggleLayer?.(k)}>{lay(k).on ? <Eye size={12} /> : <EyeOff size={12} />} {l}</button>
              ))}
            </div>
          )}
          <div className="src">{full ? change.method : 'Sentinel-2 dNDVI/dNBR/MNDWI · Sentinel-1 water · Dynamic World · RADD'} · scenes before {change.scenes?.s2_before ?? '—'} / after {change.scenes?.s2_after ?? '—'}{change.simulated ? ' · simulated' : ''}</div>
        </>
      )}
    </div>
  )
}
