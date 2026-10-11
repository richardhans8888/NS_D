import { useEffect, useState } from 'react'
import { X, ArrowUpRight, Leaf, Ruler, Radar } from 'lucide-react'
import { HAZARD, HazardIcon } from './hazards'
import { HAZARD_INFO, GUIDE_ORDER } from './hazardInfo'

/* "How disasters disrupt carbon": one card per hazard with its carbon effect, measurement impact and how we detect it. */
export default function HazardGuide({ counts = {}, onClose, initial }) {
  const [sel, setSel] = useState(HAZARD_INFO[initial] ? initial : GUIDE_ORDER[0])
  useEffect(() => { const k = (e) => e.key === 'Escape' && onClose(); window.addEventListener('keydown', k); return () => window.removeEventListener('keydown', k) }, [onClose])
  const h = HAZARD_INFO[sel]
  return (
    <div className="hg-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="hg">
        <aside>
          <h2>How disasters disrupt carbon</h2>
          <p>Each hazard changes the carbon in a landscape and the way that carbon can be measured.</p>
          {GUIDE_ORDER.map((k) => (
            <button key={k} className={sel === k ? 'on' : ''} onClick={() => setSel(k)} style={{ '--c': HAZARD[k]?.color }}>
              <span className="ic"><HazardIcon type={k} size={18} /></span>
              <span className="t"><b>{HAZARD_INFO[k].title}</b><small>{HAZARD_INFO[k].sub}</small></span>
              {counts[k] ? <em>{counts[k]} live</em> : null}
            </button>
          ))}
        </aside>
        <section style={{ '--c': HAZARD[sel]?.color }}>
          <button className="hg-x" onClick={onClose} aria-label="Close"><X size={18} /></button>
          <div className="hg-head"><span className="ic"><HazardIcon type={sel} size={30} /></span><div><h3>{h.title}</h3><span>{h.sub}</span></div>
            {counts[sel] ? <span className="live"><i />{counts[sel]} active now</span> : <span className="live off">none active now</span>}</div>
          <div className="hg-block"><h6><Leaf size={13} /> How it affects the carbon</h6><p>{h.carbon}</p></div>
          <div className="hg-block"><h6><Ruler size={13} /> Impact on measurement</h6><p>{h.measure}</p></div>
          <div className="hg-block det"><h6><Radar size={13} /> How NusaCarbon tracks it</h6><p>{h.detect}</p></div>
          {h.sources.length > 0 && <div className="hg-src">{h.sources.map(([l, u]) => <a key={u} href={u} target="_blank" rel="noreferrer">{l} <ArrowUpRight size={11} /></a>)}</div>}
        </section>
      </div>
    </div>
  )
}

/* Compact version for an event's detail panel. */
export function HazardNote({ type }) {
  const [open, setOpen] = useState(false)
  const h = HAZARD_INFO[type]
  if (!h) return null
  return (
    <div className={'hnote' + (open ? ' open' : '')}>
      <button onClick={() => setOpen((o) => !o)}>Why this matters for carbon <span>{open ? '−' : '+'}</span></button>
      {open && (<><p><b>Carbon.</b> {h.carbon}</p><p><b>Measurement.</b> {h.measure}</p></>)}
    </div>
  )
}
