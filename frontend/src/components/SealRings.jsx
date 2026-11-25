/* Tree-ring fingerprint of a report's digital seal.
   Every SHA-256 seal draws a different cross-section of a tree: ring count, gaps, thickness and colour all come
   from the hash, so two reports never look alike and a changed number gives a different "tree". */

function rng(hex) {
  let a = 0x811c9dc5                                 // FNV-1a over the whole hash: change one character, get another tree
  for (let i = 0; i < hex.length; i++) a = Math.imul(a ^ hex.charCodeAt(i), 16777619) >>> 0
  return () => {                                     // mulberry32
    a = (a + 0x6D2B79F5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const pt = (r, a) => [100 + r * Math.cos(a), 100 + r * Math.sin(a)]
function arc(r, a0, a1) {
  const [x0, y0] = pt(r, a0), [x1, y1] = pt(r, a1)
  return `M${x0.toFixed(2)} ${y0.toFixed(2)}A${r} ${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`
}

export function ringsFor(hash) {
  const h = (hash || '0'.repeat(64)).toLowerCase()
  const r = rng(h)
  const out = []
  let radius = 16
  for (let i = 0; radius < 90; i++) {
    const w = 1.4 + r() * 3.6                         // ring thickness: wet and dry years
    radius += w / 2 + 1.6 + r() * 2.4
    if (radius > 90) break
    const n = 1 + Math.floor(r() * 4)                 // arcs per ring
    let a = r() * Math.PI * 2
    const gap = 0.12 + r() * 0.35
    const span = (Math.PI * 2 - gap * n) / n
    for (let k = 0; k < n; k++) {
      const len = span * (0.55 + r() * 0.45)
      out.push({ d: arc(radius, a, a + len), w, ring: i, len: radius * len, tone: Math.floor(r() * 4) })
      a += span + gap
    }
    radius += w / 2
  }
  return out
}

export default function SealRings({ hash, size = 64, dark = false, invalid = false, animate = false, className = '' }) {
  const arcs = ringsFor(hash)
  const tones = invalid ? ['#5a6b64', '#7d8c85', '#45534d', '#9aa8a2']
    : dark ? ['#3ee0a1', '#9cf5d0', '#2bb07f', '#e6fff4'] : ['#0f6b4a', '#1f8a5c', '#3fbf86', '#9bc53d']
  return (
    <svg viewBox="0 0 200 200" width={size} height={size} className={'seal-rings ' + (animate ? 'grow ' : '') + className} aria-label="Seal fingerprint">
      <circle cx="100" cy="100" r="96" fill="none" stroke={dark ? 'rgba(62,224,161,.25)' : 'rgba(15,107,74,.25)'} strokeWidth="1.2" />
      {arcs.map((a, i) => (
        <path key={i} d={a.d} fill="none" stroke={tones[a.tone]} strokeWidth={a.w} strokeLinecap="round"
          style={animate ? { strokeDasharray: a.len, strokeDashoffset: a.len, animationDelay: `${0.08 * a.ring}s` } : undefined} />
      ))}
      <circle cx="100" cy="100" r="9" fill={tones[0]} className="seal-pith" />
      <circle cx="100" cy="100" r="4" fill={dark ? '#06120d' : '#fff'} />
    </svg>
  )
}
