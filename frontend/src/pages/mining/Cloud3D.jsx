import { useEffect, useRef, useState } from 'react'

/* Interactive 3D model of the catalogue: x = longitude, y = latitude, z = -depth (or time for surface events).
   Drag to rotate, scroll to zoom, hover a point to inspect it. Pure canvas, no 3D library. */
export default function Cloud3D({ events, colorOf, bbox, highlight, onHover, onPick, zMode = 'depth' }) {
  const cv = useRef(null)
  const st = useRef({ yaw: -0.65, pitch: 0.95, zoom: 1, drag: null, auto: true, hover: -1 })
  const [, force] = useState(0)
  const pts = useRef([])

  useEffect(() => {
    const c = cv.current
    if (!c) return
    const ctx = c.getContext('2d')
    let raf
    const dpr = Math.min(2, window.devicePixelRatio || 1)
    const b = bbox || [94, -11.5, 141.5, 6.5]
    const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2
    const span = Math.max(b[2] - b[0], b[3] - b[1]) || 1
    const deps = events.map((e) => e.depth_km).filter((d) => d != null)
    const ts = events.map((e) => Date.parse(e.time)).filter((x) => !Number.isNaN(x))
    const zmax = zMode === 'depth' ? Math.max(50, ...deps) : 1
    const t0 = Math.min(...ts), t1 = Math.max(...ts)
    const Z = (e) => (zMode === 'depth' ? (e.depth_km != null ? -e.depth_km / zmax : 0) : ts.length ? (Date.parse(e.time) - t0) / Math.max(1, t1 - t0) - 0.5 : 0)
    const P = events.map((e) => [((e.lon - cx) / span) * 2, ((e.lat - cy) / span) * 2, Z(e) * 0.8])
    const corners = []
    const hx = ((b[2] - b[0]) / span), hy = ((b[3] - b[1]) / span)
    const zlo = zMode === 'depth' ? -0.8 : -0.4, zhi = zMode === 'depth' ? 0 : 0.4
    for (const x of [-hx, hx]) for (const y of [-hy, hy]) for (const z of [zlo, zhi]) corners.push([x, y, z])
    const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]]

    const frame = () => {
      raf = requestAnimationFrame(frame)
      const s = st.current
      if (s.auto && !s.drag) s.yaw += 0.0016
      const W = c.clientWidth, H = c.clientHeight
      if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, W, H)
      const cy_ = Math.cos(s.yaw), sy = Math.sin(s.yaw), cp = Math.cos(s.pitch), sp = Math.sin(s.pitch)
      const scale = Math.min(W, H) * 0.42 * s.zoom
      const proj = ([x, y, z]) => {
        const x1 = x * cy_ - y * sy, y1 = x * sy + y * cy_
        const y2 = y1 * cp - z * sp, z2 = y1 * sp + z * cp
        const f = 3.2 / (3.2 + y2)
        return [W / 2 + x1 * scale * f, H / 2 + 20 - z2 * scale * f, y2]
      }
      // floor grid
      ctx.strokeStyle = 'rgba(110,180,255,.10)'; ctx.lineWidth = 1
      for (let i = 0; i <= 8; i++) {
        const u = -hx + (2 * hx * i) / 8, v = -hy + (2 * hy * i) / 8
        let a = proj([u, -hy, zhi]), bb = proj([u, hy, zhi]); ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(bb[0], bb[1]); ctx.stroke()
        a = proj([-hx, v, zhi]); bb = proj([hx, v, zhi]); ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(bb[0], bb[1]); ctx.stroke()
      }
      ctx.strokeStyle = 'rgba(160,255,215,.28)'
      const pc = corners.map(proj)
      for (const [i, j] of EDGES) { ctx.beginPath(); ctx.moveTo(pc[i][0], pc[i][1]); ctx.lineTo(pc[j][0], pc[j][1]); ctx.stroke() }
      // points, far to near
      const pr = P.map((p, i) => [proj(p), i]).sort((a, b2) => b2[0][2] - a[0][2])
      pts.current = pr
      for (const [[x, y, d], i] of pr) {
        const e = events[i]
        const r = Math.max(1.2, ((e.mag ?? 4) - 2.5) * 0.9) * (3.2 / (3.2 + d))
        ctx.fillStyle = colorOf(e)
        ctx.globalAlpha = i === s.hover || e.id === highlight ? 1 : 0.82
        ctx.beginPath(); ctx.arc(x, y, i === s.hover ? r + 2.5 : r, 0, 6.283); ctx.fill()
      }
      ctx.globalAlpha = 1
      const hl = pr.find(([, i]) => i === s.hover || events[i].id === highlight)
      if (hl) {
        const [[x, y]] = hl
        const k = (performance.now() / 900) % 1
        for (const off of [0, 0.5]) {
          const kk = (k + off) % 1
          ctx.strokeStyle = `rgba(255,255,255,${0.7 * (1 - kk)})`; ctx.lineWidth = 1.5
          ctx.beginPath(); ctx.arc(x, y, 6 + kk * 22, 0, 6.283); ctx.stroke()
        }
      }
      // axis labels
      ctx.fillStyle = 'rgba(180,220,205,.55)'; ctx.font = '10px Inter, sans-serif'
      const a1 = proj([hx, -hy, zlo]), a2 = proj([hx, -hy, zhi])
      ctx.fillText(zMode === 'depth' ? `${Math.round(zmax)} km` : 'latest', a1[0] + 6, a1[1])
      ctx.fillText(zMode === 'depth' ? '0 km' : 'earliest', a2[0] + 6, a2[1])
    }
    frame()
    return () => cancelAnimationFrame(raf)
  }, [events, colorOf, bbox, highlight, zMode])

  const pick = (ev) => {
    const r = cv.current.getBoundingClientRect()
    const x = ev.clientX - r.left, y = ev.clientY - r.top
    let best = -1, bd = 100
    for (const [[px, py], i] of pts.current) { const d = (px - x) ** 2 + (py - y) ** 2; if (d < bd) { bd = d; best = i } }
    return best
  }
  return (
    <canvas ref={cv} className="m3d"
      onMouseDown={(e) => { st.current.drag = [e.clientX, e.clientY]; st.current.auto = false }}
      onMouseUp={() => { st.current.drag = null }}
      onMouseLeave={() => { st.current.drag = null; st.current.hover = -1; onHover?.(null) }}
      onMouseMove={(e) => {
        const s = st.current
        if (s.drag) {
          s.yaw += (e.clientX - s.drag[0]) * 0.008
          s.pitch = Math.max(0.15, Math.min(1.5, s.pitch + (e.clientY - s.drag[1]) * 0.006))
          s.drag = [e.clientX, e.clientY]
        } else {
          const i = pick(e)
          if (i !== s.hover) { s.hover = i; onHover?.(i >= 0 ? events[i] : null); force((x) => x + 1) }
        }
      }}
      onClick={(e) => { const i = pick(e); if (i >= 0) onPick?.(events[i]) }}
      onWheel={(e) => { st.current.zoom = Math.max(0.5, Math.min(4, st.current.zoom * (e.deltaY > 0 ? 0.92 : 1.08))) }}
      onDoubleClick={() => { st.current.auto = true }}
    />
  )
}
