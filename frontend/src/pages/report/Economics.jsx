import { ha, num } from '../../format'

/* Section 9 of the verification report: economic assessment and risk mitigation.
   Everything is derived from this run (stock, uncertainty, observed loss, disaster emissions) and three published carbon prices.
   The Monte Carlo draws are seeded, so the same run always prints the same numbers. */

const Page = ({ children, cls = '' }) => <div className={'rv-page ' + cls}>{children}</div>
const H1 = ({ n, children }) => <h2 className="rv-h1" id={`s${n}`}><span>{n}</span>{children}</h2>
const H2 = ({ n, children }) => <h3 className="rv-h2"><span>{n}</span>{children}</h3>
const Cap = ({ children }) => <div className="rv-cap">{children}</div>

export const FX = 18100                                    // Rp per US$, JISDOR early November 2026
export const PRICES = [
  { key: 'tax', label: 'Indonesia carbon tax (floor)', idr: 30000, src: 'UU 7/2021 (HPP): at least Rp 30 per kg CO₂e', use: 'Floor: what a tonne costs a taxed emitter' },
  { key: 'idx', label: 'IDXCarbon market price', idr: 58800, src: 'OJK, 12 Aug 2024: Rp 58,800 per unit (1 tCO₂e)', use: 'Market: what a credit sells for in Indonesia' },
  { key: 'scc', label: 'Social cost of carbon', idr: 190 * FX, src: 'US EPA 2023: US$ 190 per tCO₂ (2020 US$, 2% discount)', use: 'Damage: harm to society per tonne emitted' },
]
const MID = (PRICES[0].idr + PRICES[1].idr) / 2
export const rp = (v) => (v == null || !isFinite(v) ? '—' : Math.abs(v) >= 1e12 ? `Rp ${(v / 1e12).toFixed(2)} T` : Math.abs(v) >= 1e9 ? `Rp ${num(v / 1e9, 2)} bn` : Math.abs(v) >= 1e6 ? `Rp ${num(v / 1e6, 1)} m` : `Rp ${num(v)}`)
const usd = (v) => (v == null || !isFinite(v) ? '—' : v >= 1e6 ? `US$ ${num(v / 1e6, 2)} m` : `US$ ${num(v)}`)
const pc = (v, d = 1) => (v == null || !isFinite(v) ? '—' : `${(100 * v).toFixed(d)}%`)

/* ---------------------------------------------------------------- seeded random numbers */
function rng(seed) {
  let a = seed >>> 0
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}
const normal = (u) => { const a = Math.max(1e-12, u()), b = u(); return Math.sqrt(-2 * Math.log(a)) * Math.cos(2 * Math.PI * b) }
const quant = (xs, q) => xs[Math.min(xs.length - 1, Math.max(0, Math.floor(q * (xs.length - 1))))]

/* ---------------------------------------------------------------- the numbers */
export function economics({ r, c, g, d, cons, ghg, flow, runId }) {
  const stock = c.co2e_t || 0, ci = c.co2e_ci90_t || 0, area = g.area_ha || r.area_ha || 1
  // observed yearly loss rate: recorded tree-cover loss of the last 3 years, else the 10-year mean
  const loss = (d.forest_loss_by_year || []).filter((x) => x.year >= 2001)
  const recent = d.forest_loss_recent_ha != null ? d.forest_loss_recent_ha / 3 : null
  const tenY = loss.length ? loss.slice(-10).reduce((a, x) => a + (x.ha || 0), 0) / Math.min(10, loss.length) : null
  const lossHaYr = recent ?? tenY ?? 0
  const pObs = Math.min(0.5, lossHaYr / area)
  const pBase = pObs > 0 ? pObs : 0.005                       // 0.5% a year when nothing was recorded (stated as an assumption)
  const event = r.change?.affected?.co2e_t || 0, eventShare = stock ? event / stock : 0

  // emissions schedule of this disaster: year 1, then exponential decay over years 2-30
  const k = flow?.decay?.k_per_year || 0.1
  const sched = ghg ? (() => {
    const w = Array.from({ length: 29 }, (_, i) => Math.exp(-k * i) - Math.exp(-k * (i + 1)))
    const sw = w.reduce((a, b) => a + b, 0) || 1
    return [ghg.y1, ...w.map((x) => (ghg.decayLater * x) / sw)]
  })() : null
  const pv = (rate, price) => (sched ? sched.reduce((a, e, t) => a + (e * price) / (1 + rate) ** t, 0) : 0)

  // Monte Carlo: yearly value at risk = stock x loss fraction x price
  const u = rng(parseInt(String(runId || 'nc').replace(/[^0-9a-f]/gi, '').slice(0, 8) || '1', 16) || 7)
  const N = 4000, draws = []
  for (let i = 0; i < N; i++) {
    const S = Math.max(0, stock + (ci / 1.645) * normal(u))
    const L = Math.min(0.9, pBase * Math.exp(0.8 * normal(u)))     // log-normal around the observed rate
    const P = PRICES[0].idr + (PRICES[1].idr - PRICES[0].idr) * u()  // between the two Indonesian prices
    draws.push(S * L * P)
  }
  draws.sort((a, b) => a - b)
  const mean = draws.reduce((a, b) => a + b, 0) / N
  const mc = { n: N, mean, p5: quant(draws, 0.05), p50: quant(draws, 0.5), p95: quant(draws, 0.95), p99: quant(draws, 0.99), draws }
  const eal = stock * pBase * MID                                       // deterministic expected annual loss
  const tenYear = Array.from({ length: 10 }, (_, t) => eal / 1.05 ** (t + 1)).reduce((a, b) => a + b, 0)

  // sensitivity of the expected annual loss
  const base = eal
  const tornado = [
    { name: 'Carbon price', lo: stock * pBase * PRICES[0].idr, hi: stock * pBase * PRICES[1].idr, note: 'Rp 30,000 to 58,800' },
    { name: 'Yearly loss rate', lo: stock * pBase * 0.5 * MID, hi: stock * pBase * 2 * MID, note: '0.5x to 2x the observed rate' },
    { name: 'Carbon stock', lo: Math.max(0, stock - ci) * pBase * MID, hi: (stock + ci) * pBase * MID, note: '90% interval of Section 4.5' },
    { name: 'Severe year (like 2015)', lo: base, hi: stock * Math.max(pBase, eventShare || pBase * 5) * MID, note: eventShare ? 'this run\'s event repeated' : '5x the observed rate' },
  ].sort((a, b) => Math.abs(b.hi - b.lo) - Math.abs(a.hi - a.lo))

  // scenarios for a single bad year
  const scen = [
    { name: 'Normal year', share: pBase, why: pObs > 0 ? 'observed tree-cover loss rate' : 'assumed 0.5% a year' },
    { name: 'This run\'s event, repeated', share: eventShare, why: event ? 'affected stock / total stock (Section 5.2)' : 'no event in this run' },
    { name: 'Severe year', share: Math.min(0.9, Math.max(eventShare * 2, pBase * 10)), why: 'twice the event, or 10x the normal rate' },
  ]
  return { stock, ci, area, cons, pObs, pBase, lossHaYr, event, eventShare, sched, pv, mc, eal, tenYear, tornado, scen, k }
}

/* ---------------------------------------------------------------- figures */
function FlowFigure({ steps }) {
  const W = 660, H = 236, bw = 112, bh = 70, gx = 18
  const pos = steps.map((_, i) => (i < 5 ? [8 + i * (bw + gx), 8] : [8 + (9 - i) * (bw + gx), 150]))
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rc ec-flow">
      <defs><marker id="ecA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="#6b7a73" /></marker></defs>
      {steps.map((s, i) => {
        if (i === steps.length - 1) return null
        const [x, y] = pos[i], [x2, y2] = pos[i + 1]
        if (i === 4) return <path key={'a' + i} d={`M${x + bw / 2} ${y + bh} L${x2 + bw / 2} ${y2}`} stroke="#6b7a73" strokeWidth="1.2" fill="none" markerEnd="url(#ecA)" />
        return i < 4
          ? <line key={'a' + i} x1={x + bw} y1={y + bh / 2} x2={x2 - 2} y2={y2 + bh / 2} stroke="#6b7a73" strokeWidth="1.2" markerEnd="url(#ecA)" />
          : <line key={'a' + i} x1={x} y1={y + bh / 2} x2={x2 + bw + 2} y2={y2 + bh / 2} stroke="#6b7a73" strokeWidth="1.2" markerEnd="url(#ecA)" />
      })}
      {steps.map((s, i) => {
        const [x, y] = pos[i]
        return (
          <g key={i}>
            <rect x={x} y={y} width={bw} height={bh} rx="6" fill={s.econ ? '#fff4e0' : '#f2f7f4'} stroke={s.econ ? '#d08a1a' : '#9db8aa'} />
            <text x={x + 8} y={y + 14} className="ec-n">{s.sec}</text>
            <text x={x + 8} y={y + 29} className="ec-t">{s.title}</text>
            <text x={x + 8} y={y + 46} className="ec-v">{s.value}</text>
            <text x={x + 8} y={y + 60} className="ec-s">{s.sub}</text>
          </g>
        )
      })}
    </svg>
  )
}

function Histo({ draws, marks }) {
  const W = 640, H = 170, P = 34, B = 40
  const hi = draws[Math.floor(draws.length * 0.995)] || 1
  const cnt = Array(B).fill(0)
  draws.forEach((v) => { cnt[Math.min(B - 1, Math.floor((v / hi) * B))]++ })
  const mx = Math.max(...cnt), bw = (W - P - 8) / B
  const X = (v) => P + Math.min(1, v / hi) * (W - P - 8)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rc">
      {[0, 0.5, 1].map((f) => <g key={f}><line x1={P} x2={W} y1={H - 24 - f * (H - 40)} y2={H - 24 - f * (H - 40)} className="g" /><text x={P - 4} y={H - 21 - f * (H - 40)} textAnchor="end">{Math.round(mx * f)}</text></g>)}
      {cnt.map((n, i) => <rect key={i} x={P + i * bw + 0.6} width={bw - 1.2} y={H - 24 - (n / mx) * (H - 40)} height={(n / mx) * (H - 40)} fill="#d08a1a" opacity=".75" />)}
      {marks.map((m) => <g key={m.l}><line x1={X(m.v)} x2={X(m.v)} y1={10} y2={H - 24} stroke={m.c} strokeDasharray="3 2" /><text x={X(m.v) + 3} y={18} fill={m.c}>{m.l}</text></g>)}
      <text x={P} y={H - 6}>Rp 0</text><text x={W} y={H - 6} textAnchor="end">{rp(hi)} per year</text>
    </svg>
  )
}

function Tornado({ rows, base }) {
  const W = 640, rh = 26, L = 150, H = rows.length * rh + 30
  const lo = Math.min(base, ...rows.map((r) => r.lo)), hi = Math.max(base, ...rows.map((r) => r.hi))
  const X = (v) => L + ((v - lo) / ((hi - lo) || 1)) * (W - L - 90)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rc">
      <line x1={X(base)} x2={X(base)} y1={4} y2={H - 18} stroke="#10201a" strokeWidth="1" />
      <text x={X(base)} y={H - 4} textAnchor="middle">base {rp(base)}</text>
      {rows.map((r, i) => (
        <g key={r.name} transform={`translate(0 ${8 + i * rh})`}>
          <text x={0} y={12} className="ec-tl">{r.name}</text>
          <text x={0} y={22} className="ec-s">{r.note}</text>
          <rect x={X(Math.min(r.lo, base))} width={Math.max(1, X(Math.max(r.lo, base)) - X(Math.min(r.lo, base)))} y={3} height={14} fill="#3b7dd8" opacity=".75" />
          <rect x={X(Math.min(r.hi, base))} width={Math.max(1, X(Math.max(r.hi, base)) - X(Math.min(r.hi, base)))} y={3} height={14} fill="#c0392b" opacity=".75" />
          <text x={X(Math.max(r.hi, r.lo, base)) + 4} y={14}>{rp(r.hi)}</text>
        </g>
      ))}
    </svg>
  )
}

function Heat({ risks }) {
  const S = 34, P = 40, W = P + 5 * S + 6, H = 5 * S + 34
  const col = (l, i) => { const s = l * i; return s >= 15 ? '#f4b6b0' : s >= 8 ? '#fbd9a6' : s >= 4 ? '#f6ecc0' : '#d7eedf' }
  const cell = {}
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="rc ec-heat">
      {[1, 2, 3, 4, 5].map((l) => [1, 2, 3, 4, 5].map((i) => <rect key={`${l}${i}`} x={P + (l - 1) * S} y={(5 - i) * S} width={S - 1.5} height={S - 1.5} fill={col(l, i)} />))}
      {[1, 2, 3, 4, 5].map((v) => <g key={v}><text x={P + (v - 0.5) * S} y={5 * S + 12} textAnchor="middle">{v}</text><text x={P - 6} y={(5 - v + 0.6) * S} textAnchor="end">{v}</text></g>)}
      <text x={P + 2.5 * S} y={H - 4} textAnchor="middle">Likelihood</text>
      <text x={10} y={2.5 * S} transform={`rotate(-90 10 ${2.5 * S})`} textAnchor="middle">Impact</text>
      {risks.map((r) => {
        const kk = `${r.l}${r.i}`, n = (cell[kk] = (cell[kk] || 0) + 1) - 1
        const cx = P + (r.l - 1) * S + 9 + (n % 3) * 8.5, cy = (5 - r.i) * S + 10 + Math.floor(n / 3) * 10
        return <g key={r.id}><circle cx={cx} cy={cy} r="7" fill="#10201a" /><text x={cx} y={cy + 2.6} textAnchor="middle" fill="#fff" className="ec-id">{r.id.replace('E', '')}</text></g>
      })}
    </svg>
  )
}

/* ---------------------------------------------------------------- the section */
export default function EconomicSection({ r, c, g, d, cons, ghg, flow, natural, ev, runId, greenRows, n = '9' }) {
  const E = economics({ r, c, g, d, cons, ghg, flow, runId })
  const hasEvent = !!(ghg && r.change)
  const valueStock = (price) => E.stock * price
  const lvl = (v, a, b, cc) => (v >= cc ? 5 : v >= b ? 4 : v >= a ? 3 : v > 0 ? 2 : 1)
  const fireDays = d.fire_pixel_days_12m || 0, slope = r.terrain?.slope_mean || 0
  const risks = [
    { id: 'E1', name: 'Loss of carbon stock (fire, clearing, storm)', ind: `Observed loss ${pc(E.pObs, 2)} a year; ${fireDays} fire pixel-days in 12 months`, l: lvl(E.pBase, 0.002, 0.01, 0.03), i: lvl(E.stock, 1e4, 1e5, 1e6), owner: 'Proponent', mit: 'Fire patrols, firebreaks, hotspot alerts (M1, M2)' },
    { id: 'E2', name: 'Reversal of issued credits', ind: hasEvent ? `${num(r.change.affected.co2e_t)} tCO₂e in affected land this period` : 'No disturbance this period', l: hasEvent ? 4 : 2, i: lvl(E.event || E.stock * E.pBase, 1e3, 1e4, 1e5), owner: 'Proponent, registry', mit: 'Buffer pool contribution, insurance (M5, M6)' },
    { id: 'E3', name: 'Carbon price falls', ind: 'IDXCarbon price fell 23.6% from Sep 2023 to Aug 2024', l: 3, i: 3, owner: 'Proponent, buyer', mit: 'Forward contracts with a floor price; sell part of the volume early (M7)' },
    { id: 'E4', name: 'Non-anthropogenic claim rejected', ind: natural ? `Event linked: ${ev?.type || 'natural'}; attribution test still open` : 'Change not linked to a natural event', l: natural ? 2 : 4, i: hasEvent ? 4 : 2, owner: 'NusaCarbon, proponent', mit: 'Run the attribution test; keep dated scans as evidence (M4)' },
    { id: 'E5', name: 'Landslide or erosion on steep land', ind: `Mean slope ${slope}°`, l: slope >= 25 ? 4 : slope >= 15 ? 3 : 1, i: 3, owner: 'Proponent', mit: 'Keep cover on slopes; no clearing above 25° (M3)' },
    { id: 'E6', name: 'Land tenure dispute', ind: 'Title evidence status in Section 3.4', l: 3, i: 4, owner: 'Proponent', mit: 'Title and carbon-right documents (Appendix 1 CL)' },
    { id: 'E7', name: 'Haze liability and health costs', ind: `${fireDays} fire pixel-days; 2015 fires cost US$ 16.1 bn (World Bank)`, l: fireDays > 20 ? 4 : fireDays > 0 ? 3 : 1, i: 4, owner: 'Proponent, local government', mit: 'Village fire brigades; peat rewetting where present (M1, M3)' },
    { id: 'E8', name: 'Market access for commodities (EUDR)', ind: 'Deforestation after 31 Dec 2020 bars EU sales', l: (r.plantation?.types || []).length ? 3 : 1, i: 3, owner: 'Proponent, buyer', mit: 'Plot mapping and clearing dates; no new clearing (M4)' },
  ].map((x) => ({ ...x, s: x.l * x.i, res: Math.max(1, Math.round(x.l * x.i * 0.45)) }))
  const measures = [
    { id: 'M1', name: 'Fire prevention: patrols, firebreaks, village fire brigades', cut: 0.5, why: 'cuts fire spread and ignition on the edges' },
    { id: 'M2', name: 'Early warning: NusaCarbon hotspot alerts, response in 24 h', cut: 0.3, why: 'fires caught while small' },
    { id: 'M3', name: 'Rewet peat and protect steep slopes', cut: 0.4, why: 'removes the fuel that burns longest' },
    { id: 'M4', name: 'Evidence and attribution: dated scans, attribution test', cut: 0, why: 'protects the claim, not the stock' },
    { id: 'M5', name: 'Buffer pool contribution', cut: 0, why: 'covers reversals, does not prevent them' },
    { id: 'M6', name: 'Parametric fire insurance on a satellite index', cut: 0, why: 'pays out on a trigger, transfers the loss' },
    { id: 'M7', name: 'Forward sales with a floor price', cut: 0, why: 'protects revenue against price falls' },
  ]
  const buffer = [0.1, 0.15, 0.2].map((b) => ({ b, t: E.cons * b }))
  const sevYear = E.stock * E.scen[2].share

  const flowSteps = [
    { sec: '3.1', title: 'Boundary', value: `${ha(r.area_ha)} ha`, sub: 'validated polygon' },
    { sec: '3.2', title: 'Eligible land', value: `${ha(g.area_ha)} ha`, sub: `${g.pct ?? '—'}% green` },
    { sec: '4', title: 'Carbon stock', value: `${num(E.stock)} t`, sub: 'tCO₂e above-ground' },
    { sec: '5', title: 'Disturbance', value: r.change ? `${ha(r.change.affected.area_ha)} ha` : 'none', sub: 'affected land' },
    { sec: '6', title: 'Emissions', value: ghg ? `${num(ghg.total)} t` : '—', sub: 'tCO₂e over 30 years' },
    { sec: `${n}.2-${n}.3`, title: 'Valuation', value: rp(valueStock(PRICES[1].idr)), sub: 'stock at IDXCarbon price', econ: true },
    { sec: `${n}.4-${n}.6`, title: 'Value at risk', value: `${rp(E.eal)} / yr`, sub: 'expected annual loss', econ: true },
    { sec: `${n}.7-${n}.8`, title: 'Mitigation', value: rp(E.eal * 0.5), sub: 'yearly budget it justifies', econ: true },
    { sec: `${n}.9`, title: 'Monitoring', value: 'Quarterly', sub: 'and after any disaster', econ: true },
  ]

  return (
    <>
      {/* ---------- 9.0 overview and flow */}
      <Page>
        <H1 n={n}>Economic assessment and risk mitigation</H1>
        <p>This section puts a value on the carbon measured in Sections 4 to 6, estimates how much of that value is at risk each year, and sets out the measures and financial instruments that reduce or transfer the risk. It answers four questions: what the carbon is worth, what the disturbance in this period cost, how much value is at risk in a normal and in a bad year, and which mitigation the risk justifies.</p>
        <H2 n={`${n}.1`}>From satellite evidence to an economic decision</H2>
        <p>Figure 3 shows how the report flows. The first five steps (green) are the physical measurement; the last four (amber) turn it into money, risk and action. Each box shows the value this run produced and the section where it is derived.</p>
        <FlowFigure steps={flowSteps} />
        <Cap>Figure 3. Report flow, with the values of this run</Cap>
        <table className="rv-t rv-kv"><tbody>
          <tr><td>Carbon stock valued</td><td>{num(E.stock)} tCO₂e (conservative {num(E.cons)} tCO₂e)</td></tr>
          <tr><td>Disturbance valued</td><td>{hasEvent ? `${num(ghg.y1)} tCO₂e in year 1, ${num(ghg.total)} tCO₂e over 30 years (Section 6)` : 'No disturbance this period'}</td></tr>
          <tr><td>Observed yearly loss rate</td><td>{E.pObs > 0 ? `${pc(E.pObs, 2)} of the eligible area (${ha(E.lossHaYr)} ha a year, Section 5.4)` : 'None recorded; 0.5% a year assumed for the risk estimate'}</td></tr>
          <tr><td>Price basis</td><td>Three reference prices (Table 9.1); exchange rate Rp {num(FX)} per US$</td></tr>
        </tbody></table>
      </Page>

      {/* ---------- 9.2 price basis and stock value */}
      <Page>
        <H2 n={`${n}.2`}>Valuation basis</H2>
        <p>No single price exists for a tonne of forest carbon. Three published references bracket the value: a regulatory floor, the Indonesian market, and the damage to society. Values are indicative and are not an offer to buy or sell credits.</p>
        <Cap>Table 9.1. Reference carbon prices</Cap>
        <table className="rv-t"><thead><tr><th>Reference</th><th className="r">Rp per tCO₂e</th><th className="r">US$ per tCO₂e</th><th>Source</th><th>Used for</th></tr></thead><tbody>
          {PRICES.map((p) => <tr key={p.key}><td>{p.label}</td><td className="r">{num(p.idr)}</td><td className="r">{num(p.idr / FX, 2)}</td><td className="fine">{p.src}</td><td className="fine">{p.use}</td></tr>)}
        </tbody></table>
        <p className="fine">Value V = Q × P, with Q in tCO₂e and P in Rp per tCO₂e. Future emissions are discounted: PV = Σ<sub>t</sub> E<sub>t</sub> · P / (1 + r)<sup>t</sup>, t = 0 … 29 years. Exchange rate Rp {num(FX)} per US$ (JISDOR, November 2026).</p>
        <H2 n={`${n}.3`}>Value of the carbon stock</H2>
        <p>The stock is an asset only while it stays in the forest. Table 9.2 values the reported and the conservative stock at each reference price; Table 9.3 splits the market value by land-cover class.</p>
        <Cap>Table 9.2. Value of the above-ground carbon stock</Cap>
        <table className="rv-t"><thead><tr><th>Price</th><th className="r">Reported stock</th><th className="r">Conservative stock</th><th className="r">Per eligible ha</th><th className="r">90% range</th></tr></thead><tbody>
          {PRICES.map((p) => <tr key={p.key}><td>{p.label}</td><td className="r">{rp(E.stock * p.idr)}</td><td className="r">{rp(E.cons * p.idr)}</td><td className="r">{rp((E.stock * p.idr) / E.area)}</td><td className="r">{rp(Math.max(0, E.stock - E.ci) * p.idr)} – {rp((E.stock + E.ci) * p.idr)}</td></tr>)}
        </tbody></table>
        <Cap>Table 9.3. Market value by land-cover class (IDXCarbon price)</Cap>
        <table className="rv-t"><thead><tr><th>Class</th><th className="r">Area (ha)</th><th className="r">tCO₂e</th><th className="r">Value</th><th className="r">Per ha</th><th className="r">Share</th></tr></thead><tbody>
          {greenRows.map((x) => <tr key={x.key}><td>{x.label}</td><td className="r">{ha(x.area_ha)}</td><td className="r">{num(x.co2e_t)}</td><td className="r">{rp(x.co2e_t * PRICES[1].idr)}</td><td className="r">{rp((x.co2e_t * PRICES[1].idr) / (x.area_ha || 1))}</td><td className="r">{pc(x.co2e_t / (E.stock || 1), 0)}</td></tr>)}
          <tr className="tot"><td>Total</td><td className="r">{ha(g.area_ha)}</td><td className="r">{num(E.stock)}</td><td className="r">{rp(E.stock * PRICES[1].idr)}</td><td className="r">{rp((E.stock * PRICES[1].idr) / E.area)}</td><td className="r">100%</td></tr>
        </tbody></table>
      </Page>

      {/* ---------- 9.4 cost of the disturbance */}
      <Page>
        <H2 n={`${n}.4`}>Economic cost of the disturbance in this period</H2>
        {!hasEvent ? <p>No disturbance was detected between the two observation windows, so no disaster cost is reported for this period. The risk estimates in {n}.5 to {n}.6 still apply.</p> : (
          <>
            <p>The emissions of Section 6 are valued as a cost. The social cost of carbon measures the damage to society; the two Indonesian prices measure what the lost carbon would have earned as credits, or what the emissions would cost a taxed emitter. Emissions spread over 30 years are discounted to today.</p>
            <Cap>Table 9.4. Value of the disaster emissions</Cap>
            <table className="rv-t"><thead><tr><th>Price</th><th className="r">Year 1 ({num(ghg.y1)} t)</th><th className="r">30 years, undiscounted</th><th className="r">PV at 2%</th><th className="r">PV at 5%</th><th className="r">PV at 10%</th></tr></thead><tbody>
              {PRICES.map((p) => <tr key={p.key}><td>{p.label}</td><td className="r">{rp(ghg.y1 * p.idr)}</td><td className="r">{rp(ghg.total * p.idr)}</td><td className="r">{rp(E.pv(0.02, p.idr))}</td><td className="r">{rp(E.pv(0.05, p.idr))}</td><td className="r">{rp(E.pv(0.1, p.idr))}</td></tr>)}
            </tbody></table>
            <Cap>Table 9.5. Emissions by source and their social cost</Cap>
            <table className="rv-t"><thead><tr><th>Source</th><th className="r">tCO₂e</th><th className="r">Social cost</th><th className="r">Share</th></tr></thead><tbody>
              {[['Fire, CO₂', ghg.co2Fire], ['Fire, CH₄ (as CO₂e)', ghg.ch4 * 27], ['Fire, N₂O (as CO₂e)', ghg.n2o * 273], ['Dead wood, year 1', ghg.decay1], ['Dead wood, years 2–30', ghg.decayLater]].map(([l, v]) => (
                <tr key={l}><td>{l}</td><td className="r">{num(v)}</td><td className="r">{rp(v * PRICES[2].idr)}</td><td className="r">{pc(v / (ghg.total || 1), 0)}</td></tr>
              ))}
              <tr className="tot"><td>Total, 30 years</td><td className="r">{num(ghg.total)}</td><td className="r">{rp(ghg.total * PRICES[2].idr)}</td><td className="r">100%</td></tr>
            </tbody></table>
            <p className="fine">{natural ? 'Reported as non-anthropogenic (natural disaster). ' : 'Not yet attributed to a natural event. '}Emissions schedule: year 1 as Section 6; years 2–30 decay with k = {E.k} per year. The PV columns show how much the value depends on when the carbon reaches the air.</p>
            <H2 n={`${n}.4.1`}>Credits at risk of reversal</H2>
            <p>If the area is registered, the stock in the affected land ({num(r.change.affected.co2e_t)} tCO₂e) is the most that would have to be cancelled or covered by the buffer pool. At the market price that is {rp(r.change.affected.co2e_t * PRICES[1].idr)}; {pc(E.eventShare, 1)} of the total stock.</p>
          </>
        )}
      </Page>

      {/* ---------- 9.5 value at risk */}
      <Page>
        <H2 n={`${n}.5`}>Value at risk</H2>
        <p>The expected annual loss (EAL) is the stock multiplied by the yearly share of it that is lost and by a price: EAL = Q × p × P. Here p is the observed tree-cover loss rate ({E.pObs > 0 ? pc(E.pObs, 2) : 'none recorded, 0.5% assumed'}) and P the midpoint of the two Indonesian prices (Rp {num(MID)}).</p>
        <Cap>Table 9.6. Loss scenarios for one year</Cap>
        <table className="rv-t"><thead><tr><th>Scenario</th><th className="r">Share of stock lost</th><th className="r">tCO₂e</th><th className="r">Market value</th><th className="r">Social cost</th><th>Basis</th></tr></thead><tbody>
          {E.scen.map((s) => <tr key={s.name}><td>{s.name}</td><td className="r">{pc(s.share, 2)}</td><td className="r">{num(E.stock * s.share)}</td><td className="r">{rp(E.stock * s.share * MID)}</td><td className="r">{rp(E.stock * s.share * PRICES[2].idr)}</td><td className="fine">{s.why}</td></tr>)}
        </tbody></table>
        <H2 n={`${n}.5.1`}>Monte Carlo simulation</H2>
        <p>{num(E.mc.n)} draws combine the three uncertain inputs: the stock (normal, from the 90% interval of Section 4.5), the yearly loss share (log-normal around the observed rate, σ = 0.8) and the price (uniform between the two Indonesian prices). Figure 4 shows the distribution of the yearly value lost.</p>
        <Histo draws={E.mc.draws} marks={[{ l: 'P50', v: E.mc.p50, c: '#10201a' }, { l: 'mean', v: E.mc.mean, c: '#3b7dd8' }, { l: 'P95', v: E.mc.p95, c: '#c0392b' }]} />
        <Cap>Figure 4. Yearly value lost, {num(E.mc.n)} simulations</Cap>
        <Cap>Table 9.7. Value-at-risk statistics (Rp per year)</Cap>
        <table className="rv-t"><thead><tr><th>Statistic</th><th className="r">Value</th><th className="r">US$</th><th>Meaning</th></tr></thead><tbody>
          {[['Mean (EAL)', E.mc.mean, 'average yearly loss'], ['Median (P50)', E.mc.p50, 'half of the years lose less'], ['P5', E.mc.p5, 'a good year'], ['P95 (VaR 95%)', E.mc.p95, '1 year in 20 loses more'], ['P99 (VaR 99%)', E.mc.p99, '1 year in 100 loses more']].map(([l, v, m]) => (
            <tr key={l}><td>{l}</td><td className="r">{rp(v)}</td><td className="r">{usd(v / FX)}</td><td className="fine">{m}</td></tr>
          ))}
          <tr className="tot"><td>Expected loss over 10 years (PV at 5%)</td><td className="r">{rp(E.tenYear)}</td><td className="r">{usd(E.tenYear / FX)}</td><td className="fine">deterministic EAL, discounted</td></tr>
        </tbody></table>
      </Page>

      {/* ---------- 9.6 sensitivity */}
      <Page>
        <H2 n={`${n}.6`}>Sensitivity analysis</H2>
        <p>Each input is moved across its plausible range while the others stay at their base value. The longest bar is the input that matters most for the yearly loss, and therefore where better data pays off first.</p>
        <Tornado rows={E.tornado} base={E.eal} />
        <Cap>Figure 5. Sensitivity of the expected annual loss (blue: low end, red: high end)</Cap>
        <Cap>Table 9.8. Sensitivity inputs</Cap>
        <table className="rv-t"><thead><tr><th>Input</th><th>Range</th><th className="r">EAL low</th><th className="r">EAL high</th><th className="r">Swing</th></tr></thead><tbody>
          {E.tornado.map((t) => <tr key={t.name}><td>{t.name}</td><td className="fine">{t.note}</td><td className="r">{rp(t.lo)}</td><td className="r">{rp(t.hi)}</td><td className="r">{rp(Math.abs(t.hi - t.lo))}</td></tr>)}
        </tbody></table>
        <p className="fine">The largest swing points to the first improvement: field plots narrow the stock range (Appendix 1, CAR 1); a longer loss record narrows the rate; forward sales narrow the price.</p>
      </Page>

      {/* ---------- 9.7 risk register */}
      <Page>
        <H2 n={`${n}.7`}>Economic risk register</H2>
        <p>Each risk is scored for likelihood and impact on a 1–5 scale. Scores use this run's indicators where they exist (loss rate, fire detections, slope, affected stock) and expert judgement otherwise; the residual score assumes the listed mitigation is in place.</p>
        <div className="ec-reg">
          <Heat risks={risks} />
          <div className="fine">Score = likelihood × impact. Red ≥ 15, amber 8–14, yellow 4–7, green below 4. Numbers in the dots are the risk IDs of Table 9.9.</div>
        </div>
        <Cap>Table 9.9. Economic risk register</Cap>
        <table className="rv-t ec-t"><thead><tr><th>ID</th><th>Risk</th><th>Indicator from this run</th><th className="r">L</th><th className="r">I</th><th className="r">Score</th><th>Owner</th><th>Mitigation</th><th className="r">Residual</th></tr></thead><tbody>
          {risks.map((x) => <tr key={x.id}><td>{x.id}</td><td>{x.name}</td><td className="fine">{x.ind}</td><td className="r">{x.l}</td><td className="r">{x.i}</td><td className="r"><b>{x.s}</b></td><td className="fine">{x.owner}</td><td className="fine">{x.mit}</td><td className="r">{x.res}</td></tr>)}
        </tbody></table>
      </Page>

      {/* ---------- 9.8 mitigation and instruments */}
      <Page>
        <H2 n={`${n}.8`}>Mitigation measures and the budget they justify</H2>
        <p>A measure is worth paying for when it costs less than the loss it avoids. With an expected annual loss of {rp(E.eal)}, a measure that cuts the loss by a share s justifies a yearly budget of up to s × EAL. Table 9.10 gives that break-even budget; actual costs come from quotes and are compared against it.</p>
        <Cap>Table 9.10. Break-even budget per measure</Cap>
        <table className="rv-t"><thead><tr><th>ID</th><th>Measure</th><th className="r">Loss cut (assumed)</th><th className="r">Break-even, per year</th><th className="r">Per eligible ha</th><th>How it works</th></tr></thead><tbody>
          {measures.map((m) => <tr key={m.id}><td>{m.id}</td><td>{m.name}</td><td className="r">{m.cut ? pc(m.cut, 0) : 'transfers'}</td><td className="r">{m.cut ? rp(m.cut * E.eal) : '—'}</td><td className="r">{m.cut ? rp((m.cut * E.eal) / E.area) : '—'}</td><td className="fine">{m.why}</td></tr>)}
        </tbody></table>
        <H2 n={`${n}.8.1`}>Risk transfer and financial instruments</H2>
        <Cap>Table 9.11. Sizing of buffer, insurance and reserve</Cap>
        <table className="rv-t"><thead><tr><th>Instrument</th><th>What it covers</th><th>Trigger or metric</th><th>Size from this run</th></tr></thead><tbody>
          {buffer.map((b) => <tr key={b.b}><td>Buffer pool, {pc(b.b, 0)}</td><td>Reversals of issued credits (E2)</td><td>Share of credits withheld by the standard's risk tool</td><td>{num(b.t)} tCO₂e · {rp(b.t * PRICES[1].idr)}</td></tr>)}
          <tr><td>Parametric fire insurance</td><td>Severe-year loss (E1, E2)</td><td>Burned area from Sentinel-2 dNBR or FIRMS hotspots above a set level</td><td>Limit ≈ severe-year loss: {rp(sevYear * MID)}</td></tr>
          <tr><td>Contingency reserve</td><td>Deductible and response costs</td><td>Kept in cash, topped up yearly</td><td>VaR 95% − EAL: {rp(Math.max(0, E.mc.p95 - E.mc.mean))}</td></tr>
          <tr><td>Forward sale with floor price</td><td>Price fall (E3)</td><td>Floor at the carbon-tax level</td><td>Floor value of conservative stock: {rp(E.cons * PRICES[0].idr)}</td></tr>
        </tbody></table>
        <p className="fine">Most standards hold back part of every issuance in a pooled buffer; the share follows from their non-permanence risk assessment (for example Verra's AFOLU Non-Permanence Risk Tool). The 10–20% rows show the range; the natural-risk indicators of Section 5.4 feed that assessment.</p>
      </Page>

      {/* ---------- 9.9 monitoring */}
      <Page>
        <H2 n={`${n}.9`}>Economic monitoring indicators</H2>
        <p>The risk position changes with every scan. The indicators below are checked at each monitoring event; crossing a threshold triggers the listed action.</p>
        <Cap>Table 9.12. Indicators, thresholds and actions</Cap>
        <table className="rv-t"><thead><tr><th>Indicator</th><th>Now</th><th>Threshold</th><th>Action</th><th>Frequency</th></tr></thead><tbody>
          {[
            ['Yearly loss rate', E.pObs > 0 ? pc(E.pObs, 2) : 'none recorded', '> 1% of eligible area', 'Review E1; raise patrol budget toward the break-even of M1', 'Yearly'],
            ['Active-fire detections', `${fireDays} pixel-days`, 'Any hotspot inside the boundary', 'Response within 24 h (M2); run the before / after comparison', 'Daily alerts'],
            ['Affected stock in a period', hasEvent ? `${num(r.change.affected.co2e_t)} tCO₂e` : '0', `> ${num(E.stock * 0.01)} tCO₂e (1% of stock)`, 'Notify registry; draw on buffer or insurance (M5, M6)', 'Quarterly'],
            ['Carbon price (IDXCarbon)', `Rp ${num(PRICES[1].idr)}`, 'Below the carbon-tax floor', 'Hold sales; use forward contracts (M7)', 'Monthly'],
            ['Stock uncertainty', `±${c.rel_ci90_pct ?? '—'}%`, '> 10%', 'Add field plots; value only the conservative stock', 'Each verification'],
            ['VaR 95% / EAL', E.mc.mean ? `${(E.mc.p95 / E.mc.mean).toFixed(1)}×` : '—', '> 3×', 'Raise the contingency reserve to VaR 95% − EAL', 'Each verification'],
          ].map(([a, b, cc, dd, e]) => <tr key={a}><td>{a}</td><td>{b}</td><td className="fine">{cc}</td><td className="fine">{dd}</td><td>{e}</td></tr>)}
        </tbody></table>
        <H2 n={`${n}.10`}>Limitations</H2>
        <ul className="rv-list">
          <li>Carbon prices change; the values are indicative ranges at the stated prices and are not a valuation of credits, an offer or financial advice.</li>
          <li>The loss rate comes from recorded tree-cover loss, which includes clearing as well as natural loss; it is a proxy, not a measured hazard probability.</li>
          <li>Likelihood and impact scores combine run indicators with judgement; they rank risks for a decision and are not probabilities.</li>
          <li>Loss cuts per measure are assumptions for the break-even calculation; field evidence or quotes should replace them.</li>
          <li>Only above-ground carbon is valued. Soil and peat carbon, timber, crops and health costs are outside these figures.</li>
        </ul>
        <Cap>Table 9.13. Economic references</Cap>
        <table className="rv-t"><tbody>
          {['UU No. 7/2021 on Harmonisation of Tax Regulations (HPP): carbon tax of at least Rp 30 per kg CO₂e.',
            'OJK / IDXCarbon, 12 Aug 2024: Rp 58,800 per carbon unit, 23.6% below the Rp 77,000 close of 26 Sep 2023.',
            'US EPA (2023), Report on the Social Cost of Greenhouse Gases: US$ 190 per tCO₂ (2020 US$, 2% discount rate).',
            'World Bank (2016), The Cost of Fire: the 2015 fires cost Indonesia about US$ 16.1 billion, 1.9% of GDP.',
            'Regulation (EU) 2023/1115 (EUDR): no products from land deforested after 31 Dec 2020; large operators comply from 31 Dec 2026, as amended.',
            'Bank Indonesia JISDOR, November 2026: about Rp 18,100 per US$.'].map((s, i) => <tr key={i}><td className="r" style={{ width: 24 }}>{i + 1}</td><td className="fine">{s}</td></tr>)}
        </tbody></table>
      </Page>
    </>
  )
}
