/* One tree drawn the way FORMIND models it: a cylindrical stem and a cylindrical crown, with roots below.
   Solid mint = measured from the 1 m canopy height map; dashed amber = modelled from those measurements. */
export default function TreeAnatomy({ t }) {
  if (!t) return null
  const H = t.inputs.height_m, CD = t.inputs.crown_diameter_m, CL = t.crown_length_m, bole = t.bole_height_m, D = t.stem_diameter_cm
  const W = 460, top = 40, ground = 340
  const s = (ground - top) / Math.max(H, 12)                 // px per metre (height)
  const cw = Math.min(CD * s, 220)                            // crown width in px (same scale, capped)
  const cx = 190, xr = cx + cw / 2 + 16                          // right-hand dimension lines sit just right of the crown
  const stemW = Math.max(5, Math.min(26, (D / 100) * s * 4))  // stem drawn 4x wide so it stays visible
  const yTop = ground - H * s, yCrownBase = ground - bole * s, yBH = ground - 1.3 * s
  const hMeasured = t.inputs.height_source === 'measured'
  const rootD = Math.min(30, 12 + Math.sqrt(t.bgb_kg) * 0.4)
  const ink = 'var(--ink)', mint = 'var(--brand)', amber = 'var(--amber)', faint = 'var(--faint)'
  const dim = (x1, y1, x2, y2, color, dashed) => (
    <g stroke={color} strokeWidth="1.2" strokeDasharray={dashed ? '4 3' : undefined}>
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {x1 === x2
        ? <><line x1={x1 - 5} y1={y1} x2={x1 + 5} y2={y1} /><line x1={x2 - 5} y1={y2} x2={x2 + 5} y2={y2} /></>
        : <><line x1={x1} y1={y1 - 5} x2={x1} y2={y1 + 5} /><line x1={x2} y1={y2 - 5} x2={x2} y2={y2 + 5} /></>}
    </g>
  )
  const label = (x, y, txt, sub, color, anchor = 'start') => (
    <g>
      <text x={x} y={y} fontSize="12.5" fontWeight="600" fill={color} textAnchor={anchor}>{txt}</text>
      {sub && <text x={x} y={y + 14} fontSize="10.5" fill={faint} textAnchor={anchor}>{sub}</text>}
    </g>
  )
  return (
    <svg viewBox={`0 0 ${W} 430`} className="tree-anat" role="img" aria-label={`Tree ${H} m tall, crown ${CD} m wide, stem ${D} cm`}>
      <defs>
        <linearGradient id="crownfill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#3ee0a1" stopOpacity=".34" /><stop offset="1" stopColor="#3ee0a1" stopOpacity=".12" /></linearGradient>
      </defs>
      {/* ground and soil */}
      <rect x="0" y={ground} width={W} height={392 - ground} fill="rgba(140,110,70,.10)" />
      <line x1="0" y1={ground} x2={W} y2={ground} stroke="var(--line-2)" />
      {/* roots (modelled) */}
      <g stroke={amber} strokeWidth="1.4" fill="none" strokeDasharray="4 3" opacity=".9">
        {[-1, -0.55, -0.15, 0.15, 0.55, 1].map((k) => (
          <path key={k} d={`M${cx} ${ground} Q ${cx + k * cw * 0.25} ${ground + rootD * 0.5} ${cx + k * cw * 0.45} ${ground + rootD * (0.6 + 0.4 * (1 - Math.abs(k)))}`} />
        ))}
      </g>
      {/* stem */}
      <rect x={cx - stemW / 2} y={yCrownBase} width={stemW} height={ground - yCrownBase} rx="2" fill="rgba(160,130,95,.55)" stroke="rgba(200,170,130,.7)" />
      {/* crown (FORMIND cylinder) */}
      <rect x={cx - cw / 2} y={yTop} width={cw} height={yCrownBase - yTop} rx={Math.min(18, cw / 4)} fill="url(#crownfill)" stroke={mint} strokeWidth="1.6" />
      {/* breast height marker */}
      <line x1={cx - stemW / 2 - 8} y1={yBH} x2={cx + stemW / 2 + 8} y2={yBH} stroke={amber} strokeWidth="1.4" />
      {label(cx - stemW / 2 - 12, yBH - 18, `Stem Ø ${D} cm`, 'at 1.3 m height', amber, 'end')}

      {/* crown diameter (measured) */}
      {dim(cx - cw / 2, yTop - 12, cx + cw / 2, yTop - 12, mint)}
      {label(cx, yTop - 18, `Crown Ø ${CD} m`, null, mint, 'middle')}
      {/* height (measured or modelled) */}
      {dim(24, yTop, 24, ground, hMeasured ? mint : amber, !hMeasured)}
      {label(32, yCrownBase + 24, `Height ${H} m`, hMeasured ? 'measured, 1 m map' : 'modelled (FORMIND)', hMeasured ? mint : amber)}
      {/* crown length and bole (modelled) */}
      {dim(xr, yTop, xr, yCrownBase, amber, true)}
      {label(xr + 10, (yTop + yCrownBase) / 2, `Crown length ${CL} m`, 'CL = cl₀ × H', amber)}
      {dim(xr, yCrownBase, xr, ground, amber, true)}
      {label(xr + 10, (yCrownBase + ground) / 2, `Clear stem ${bole} m`, 'H − CL', amber)}
      {label(cx, ground + rootD + 14, `Roots ${Math.round(t.bgb_kg).toLocaleString()} kg`, t.bgb_method, amber, 'middle')}
      <g fontSize="10.5" fill={faint}>
        <rect x="12" y="410" width="10" height="3" fill={mint} /><text x="27" y="415">measured from satellite</text>
        <rect x="160" y="410" width="10" height="3" fill={amber} /><text x="175" y="415">modelled from the measurements · stem drawn 4× wide</text>
      </g>
    </svg>
  )
}
