import { useEffect, useState } from 'react'
import { Leaf } from 'lucide-react'
import { isEco, onEco, setEco } from '../perf'

/** Small leaf button, bottom-left on every page: eco mode = fewer frames, lighter pictures, no decorative effects. */
export default function EcoToggle() {
  const [on, setOn] = useState(isEco())
  useEffect(() => onEco(setOn), [])
  return (
    <button className={'eco-tg' + (on ? ' on' : '')} onClick={() => { setEco(!on); window.dispatchEvent(new Event('resize')) }}
      title={on ? 'Eco mode on: fewer frames and lighter graphics, so the laptop stays cool. Click for full effects.' : 'Turn on eco mode: keeps the laptop cool (fewer frames, lighter graphics).'}>
      <Leaf size={14} /> <span>{on ? 'ECO ON' : 'ECO'}</span>
    </button>
  )
}
