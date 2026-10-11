import { useEffect, useRef, useState } from 'react'
import { Search, PenTool } from 'lucide-react'

export default function SearchBox({ map, hint }) {
  const [q, setQ] = useState('')
  const [res, setRes] = useState([])
  const t = useRef(null)
  useEffect(() => {
    clearTimeout(t.current)
    if (q.trim().length < 3) { setRes([]); return }
    t.current = setTimeout(async () => {
      try {
        const r = await fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=6&q=${encodeURIComponent(q)}`, { headers: { 'Accept-Language': 'en' } })
        setRes(await r.json())
      } catch { setRes([]) }
    }, 350)
  }, [q])
  const go = (x) => {
    const b = x.boundingbox.map(Number)
    map.current?.fitBounds([[b[2], b[0]], [b[3], b[1]]], { padding: { left: 480, top: 60, right: 60, bottom: 60 }, maxZoom: 15, duration: 1200 })
    setRes([]); setQ(x.display_name.split(',').slice(0, 2).join(','))
  }
  return (
    <div className="map-search">
      <div className="box"><Search size={16} color="#7f988b" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search location (e.g. Raja Ampat, Jakarta)…" onKeyDown={(e) => e.key === 'Enter' && res[0] && go(res[0])} />
      </div>
      {res.length > 0 && <div className="results">{res.map((x) => <div key={x.place_id} onClick={() => go(x)}>{x.display_name}</div>)}</div>}
      {hint && res.length === 0 && (
        <div className="map-hint"><PenTool size={16} color="#8ea79b" style={{ marginTop: 2 }} />
          <div>Draw or upload a project area to begin<small>Use Draw, Auto-detect, or Upload in the top-right corner.</small></div></div>
      )}
    </div>
  )
}
