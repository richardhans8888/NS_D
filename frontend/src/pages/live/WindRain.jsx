import { useEffect, useRef } from 'react'

/* Animated 10 m wind particles + rain (NOAA GFS grid from the backend).
   Three canvases sit between the map imagery and the markers: a smooth radar-style rain field with
   contour lines (redrawn when the view changes), wind trails (fading), and light rain streaks. */
export default function WindRain({ map, wx, showWind, showRain }) {
  const refs = useRef({})

  useEffect(() => {
    if (!map || !wx?.grid) return
    const G = wx.grid
    const host = map.getCanvasContainer()
    const mk = () => { const c = document.createElement('canvas'); c.className = 'wx-canvas'; return c }
    const blobs = mk(), wind = mk(), drops = mk()
    const after = map.getCanvas().nextSibling
    ;[blobs, wind, drops].forEach((c) => host.insertBefore(c, after))
    refs.current = { blobs, wind, drops }
    const cb = blobs.getContext('2d'), cw = wind.getContext('2d'), cd = drops.getContext('2d')
    let W = 0, H = 0, raf = 0, moving = false, last = 0, visible = true
    // overlays at 1x even on Retina: 4x fewer pixels to fill every frame; the soft field looks the same
    const dpr = 1
    const FPS = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 12 : 30

    const resize = () => {
      const r = map.getContainer().getBoundingClientRect()
      W = r.width; H = r.height
      for (const [c, x] of [[blobs, cb], [wind, cw], [drops, cd]]) {
        c.width = W * dpr; c.height = H * dpr; c.style.width = W + 'px'; c.style.height = H + 'px'
        x.setTransform(dpr, 0, 0, dpr, 0, 0)
      }
    }

    const at = (lon, lat) => {
      const fx = (lon - G.lon0) / G.dlon, fy = (lat - G.lat0) / G.dlat
      if (fx < 0 || fy < 0 || fx >= G.nx - 1 || fy >= G.ny - 1) return null
      const i = Math.floor(fx), j = Math.floor(fy), tx = fx - i, ty = fy - j
      const k = (a, b) => b * G.nx + a
      const lerp = (arr) => {
        const a = arr[k(i, j)], b = arr[k(i + 1, j)], c = arr[k(i, j + 1)], d = arr[k(i + 1, j + 1)]
        return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty
      }
      return [lerp(G.u), lerp(G.v)]
    }

    const gridBox = [G.lon0, G.lat0, G.lon0 + G.dlon * (G.nx - 1), G.lat0 + G.dlat * (G.ny - 1)]
    const view = () => {
      const b = map.getBounds()
      return [Math.max(b.getWest(), gridBox[0]), Math.max(b.getSouth(), gridBox[1]), Math.min(b.getEast(), gridBox[2]), Math.min(b.getNorth(), gridBox[3])]
    }

    // ---- wind particles
    let parts = []
    const spawn = (p, box) => {
      p.lon = box[0] + Math.random() * (box[2] - box[0])
      p.lat = box[1] + Math.random() * (box[3] - box[1])
      p.age = 0; p.max = 40 + Math.random() * 70
      return p
    }
    const seed = () => {
      const box = view()
      const n = Math.min(900, Math.round((W * H) / 2200))
      parts = Array.from({ length: n }, () => spawn({}, box))
      parts.forEach((p) => { p.age = Math.random() * p.max })
    }

    // ---- rain: a smooth radar-style field (bilinear + gaussian-like blur), fine contour lines, and light
    // streaks slanted by the local wind. Everything is computed in screen space after each map move.
    const atP = (lon, lat) => {
      const fx = (lon - G.lon0) / G.dlon, fy = (lat - G.lat0) / G.dlat
      if (fx < 0 || fy < 0 || fx > G.nx - 1 || fy > G.ny - 1) return 0
      const i = Math.min(Math.floor(fx), G.nx - 2), j = Math.min(Math.floor(fy), G.ny - 2), tx = fx - i, ty = fy - j
      const k = (a, b) => G.p[b * G.nx + a] || 0
      return (k(i, j) * (1 - tx) + k(i + 1, j) * tx) * (1 - ty) + (k(i, j + 1) * (1 - tx) + k(i + 1, j + 1) * tx) * ty
    }
    const anyRain = G.p.some((v) => v >= 0.15)
    // colour scale (mm/h → rgba): mist teal → cobalt → violet → orchid
    const STOPS = [[0.15, 94, 214, 220, 0], [0.5, 96, 210, 228, 0.13], [2, 92, 162, 255, 0.24], [6, 138, 122, 255, 0.34], [12, 206, 122, 246, 0.42], [25, 255, 196, 250, 0.5]]
    const colour = (p) => {
      if (p < STOPS[0][0]) return null
      for (let k = 1; k < STOPS.length; k++) {
        if (p <= STOPS[k][0]) {
          const a = STOPS[k - 1], b = STOPS[k], t = (p - a[0]) / (b[0] - a[0])
          return [a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t, a[4] + (b[4] - a[4]) * t]
        }
      }
      const z = STOPS[STOPS.length - 1]
      return [z[1], z[2], z[3], z[4]]
    }
    const LEVELS = [[0.5, 'rgba(120,220,235,.45)'], [2, 'rgba(120,175,255,.55)'], [6, 'rgba(170,150,255,.65)'], [12, 'rgba(235,170,255,.75)']]
    const S = 5
    let field = null, fw = 0, fh = 0
    const off = document.createElement('canvas'), co = off.getContext('2d')
    const blur = (a, w, h, r) => {
      if (r < 1) return a
      const t = new Float32Array(a.length)
      for (let y = 0; y < h; y++) {           // horizontal running mean
        let acc = 0
        for (let x = -r; x <= r; x++) acc += a[y * w + Math.min(w - 1, Math.max(0, x))]
        for (let x = 0; x < w; x++) {
          t[y * w + x] = acc / (2 * r + 1)
          acc += a[y * w + Math.min(w - 1, x + r + 1)] - a[y * w + Math.max(0, x - r)]
        }
      }
      const o = new Float32Array(a.length)
      for (let x = 0; x < w; x++) {           // vertical running mean
        let acc = 0
        for (let y = -r; y <= r; y++) acc += t[Math.min(h - 1, Math.max(0, y)) * w + x]
        for (let y = 0; y < h; y++) {
          o[y * w + x] = acc / (2 * r + 1)
          acc += t[Math.min(h - 1, y + r + 1) * w + x] - t[Math.max(0, y - r) * w + x]
        }
      }
      return o
    }
    const buildField = () => {
      fw = Math.ceil(W / S) + 1; fh = Math.ceil(H / S) + 1
      const lons = Array.from({ length: fw }, (_, x) => map.unproject([x * S, H / 2]).lng)
      const lats = Array.from({ length: fh }, (_, y) => map.unproject([W / 2, y * S]).lat)
      let f = new Float32Array(fw * fh)
      for (let y = 0; y < fh; y++) for (let x = 0; x < fw; x++) f[y * fw + x] = atP(lons[x], lats[y])
      const cellPx = Math.abs(map.project([G.lon0 + G.dlon, 0]).x - map.project([G.lon0, 0]).x)
      const r = Math.max(1, Math.min(14, Math.round(cellPx / S / 2.2)))
      f = blur(blur(f, fw, fh, r), fw, fh, r)  // two box passes ≈ gaussian: no grid diamonds
      field = f
    }
    const drawBlobs = () => {
      cb.clearRect(0, 0, W, H)
      if (!anyRain) { field = null; return }
      buildField()
      off.width = fw; off.height = fh
      const img = co.createImageData(fw, fh)
      for (let k = 0; k < field.length; k++) {
        const c = colour(field[k])
        if (!c) continue
        img.data[k * 4] = c[0]; img.data[k * 4 + 1] = c[1]; img.data[k * 4 + 2] = c[2]; img.data[k * 4 + 3] = c[3] * 255
      }
      co.putImageData(img, 0, 0)
      cb.save()
      cb.imageSmoothingEnabled = true; cb.imageSmoothingQuality = 'high'
      cb.drawImage(off, 0, 0, fw * S, fh * S)
      cb.restore()
      // contour lines (marching squares), soft glow then a hairline
      for (const [lv, col] of LEVELS) {
        const path = new Path2D()
        for (let y = 0; y < fh - 1; y++) for (let x = 0; x < fw - 1; x++) {
          const a = field[y * fw + x], b = field[y * fw + x + 1], c = field[(y + 1) * fw + x + 1], d = field[(y + 1) * fw + x]
          const idx = (a >= lv) | ((b >= lv) << 1) | ((c >= lv) << 2) | ((d >= lv) << 3)
          if (idx === 0 || idx === 15) continue
          const X = x * S, Y = y * S
          const e = (p, q) => (lv - p) / ((q - p) || 1e-9)
          const T = [X + S * e(a, b), Y], R = [X + S, Y + S * e(b, c)], B = [X + S * e(d, c), Y + S], L = [X, Y + S * e(a, d)]
          const seg = { 1: [L, T], 2: [T, R], 3: [L, R], 4: [R, B], 5: [L, T, R, B], 6: [T, B], 7: [L, B], 8: [B, L], 9: [T, B], 10: [T, R, B, L], 11: [R, B], 12: [R, L], 13: [T, R], 14: [L, T] }[idx]
          for (let s2 = 0; s2 < seg.length; s2 += 2) { path.moveTo(seg[s2][0], seg[s2][1]); path.lineTo(seg[s2 + 1][0], seg[s2 + 1][1]) }
        }
        cb.lineCap = 'round'
        cb.strokeStyle = col.replace(/[\d.]+\)$/, '0.10)'); cb.lineWidth = 3.2; cb.stroke(path)
        cb.strokeStyle = col; cb.lineWidth = 0.75; cb.stroke(path)
      }
      seedRain()
    }

    // streaks: spawned where it rains (weighted by intensity), slanted with the wind, fading tails
    let rain = [], spots = [], spotSum = 0
    const seedRain = () => {
      spots = []; spotSum = 0
      if (!field) { rain = []; return }
      const step = 3
      for (let y = 0; y < fh; y += step) for (let x = 0; x < fw; x += step) {
        const p = field[y * fw + x]
        if (p >= 0.4) { const w = Math.min(p, 12); spots.push([x * S, y * S, p, w]); spotSum += w }
      }
      const n = spots.length ? Math.min(450, Math.round(spotSum * 1.2)) : 0
      rain = Array.from({ length: n }, () => newDrop(true))
    }
    const newDrop = (init) => {
      let r = Math.random() * spotSum, sp = spots[spots.length - 1]
      for (const q of spots) { r -= q[3]; if (r <= 0) { sp = q; break } }
      const ll = map.unproject([sp[0], sp[1]])
      const s = at(ll.lng, ll.lat) || [0, 0]
      const vx = Math.max(-0.7, Math.min(0.7, s[0] * 0.06))
      return { x: sp[0] + (Math.random() - 0.5) * S * 6, y: sp[1] + (Math.random() - 0.5) * S * 6, vx, vy: 1,
        t: init ? Math.random() * 26 : 0, life: 22 + Math.random() * 12, len: 5 + Math.min(sp[2], 10) * 0.6, a: Math.min(0.5, 0.14 + sp[2] / 22), sp: 5 + Math.random() * 2.4 }
    }
    const RAIN_BUCKETS = [0.18, 0.3, 0.45]
    const BUCKETS = [[2, 'rgba(200,255,232,.18)'], [5, 'rgba(210,255,236,.36)'], [9, 'rgba(225,255,242,.55)'], [99, 'rgba(255,255,255,.8)']]
    const frame = (t = 0) => {
      raf = requestAnimationFrame(frame)
      if (moving || !visible || document.hidden) return
      if (t - last < 1000 / FPS) return
      last = t
      // wind trails
      cw.globalCompositeOperation = 'destination-in'
      cw.fillStyle = 'rgba(0,0,0,0.9)'
      cw.fillRect(0, 0, W, H)
      cw.globalCompositeOperation = 'source-over'
      cw.lineWidth = 1.1
      const paths = BUCKETS.map(() => new Path2D())
      const box = view()
      for (const p of parts) {
        const s = at(p.lon, p.lat)
        if (!s || p.age++ > p.max) { spawn(p, box); continue }
        const a = map.project([p.lon, p.lat])
        const sp = Math.hypot(s[0], s[1])
        const b = map.unproject([a.x + s[0] * 0.33, a.y - s[1] * 0.33])
        p.lon = b.lng; p.lat = b.lat
        const bi = BUCKETS.findIndex(([lim]) => sp < lim)
        paths[bi].moveTo(a.x, a.y); paths[bi].lineTo(a.x + s[0] * 0.33, a.y - s[1] * 0.33)
      }
      BUCKETS.forEach(([, col], i) => { cw.strokeStyle = col; cw.stroke(paths[i]) })
      // rain streaks
      cd.clearRect(0, 0, W, H)
      if (rain.length) {
        const paths = RAIN_BUCKETS.map(() => new Path2D())
        for (const d of rain) {
          d.t++
          if (d.t > d.life) { Object.assign(d, newDrop(false)); continue }
          const k = d.t * d.sp
          const x = d.x + d.vx * k, y = d.y + k
          const fade = Math.sin(Math.PI * d.t / d.life) * d.a
          const bi = fade < 0.12 ? 0 : fade < 0.25 ? 1 : 2
          paths[bi].moveTo(x, y); paths[bi].lineTo(x - d.vx * d.len, y - d.len)
        }
        cd.lineCap = 'round'; cd.lineWidth = 0.8
        RAIN_BUCKETS.forEach((al, i) => { cd.strokeStyle = `rgba(214,232,255,${al})`; cd.stroke(paths[i]) })
      }
    }

    const onStart = () => { moving = true; cw.clearRect(0, 0, W, H); cd.clearRect(0, 0, W, H) }
    const onEnd = () => { moving = false; drawBlobs(); seed() }
    const onResize = () => { resize(); drawBlobs(); seed() }
    resize(); drawBlobs(); seed(); frame()
    // stop animating when the map is scrolled out of view (e.g. reading the event console)
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting && e.intersectionRatio > 0.15 }, { threshold: [0, 0.15, 0.5] })
    io.observe(map.getContainer())
    map.on('movestart', onStart); map.on('moveend', onEnd); map.on('resize', onResize)
    return () => {
      cancelAnimationFrame(raf)
      io.disconnect()
      map.off('movestart', onStart); map.off('moveend', onEnd); map.off('resize', onResize)
      ;[blobs, wind, drops].forEach((c) => c.remove())
    }
  }, [map, wx])

  useEffect(() => {
    const { blobs, wind, drops } = refs.current
    if (wind) wind.style.display = showWind ? '' : 'none'
    if (blobs) blobs.style.display = showRain ? '' : 'none'
    if (drops) drops.style.display = showRain ? '' : 'none'
  }, [showWind, showRain, wx, map])

  return null
}
