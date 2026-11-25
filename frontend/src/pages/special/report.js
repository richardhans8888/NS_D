/* PDF reports for the Fire carbon and Palm trees pages, built in the browser with jsPDF.
   Every page says STRICTLY CONFIDENTIAL (header label, diagonal watermark, footer). The functions return a blob URL
   for the preview; nothing downloads until the person presses Download. */

const W = 210, H = 297, M = 14
const INK = [16, 30, 24], MUTED = [92, 110, 102], FAINT = [150, 165, 158], LINE = [224, 231, 227], SOFT = [245, 248, 246]
const BRAND = [15, 107, 74], MINT = [62, 224, 161], RED = [196, 0, 29], FIRE = [255, 106, 61], DARK = [8, 19, 14], AMBER = [255, 179, 71]
const SEV_RGB = [[255, 209, 102], [255, 159, 67], [255, 77, 61], [163, 0, 27]]

const n0 = (v) => (v == null || Number.isNaN(v) ? '-' : Math.round(v).toLocaleString('en-US'))
const n1 = (v) => (v == null || Number.isNaN(v) ? '-' : v.toLocaleString('en-US', { maximumFractionDigits: 1 }))
const n2 = (v) => (v == null || Number.isNaN(v) ? '-' : v.toLocaleString('en-US', { maximumFractionDigits: 2 }))
export const tC = (t) => (t == null ? '-' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt C` : t >= 1e3 ? `${n1(t / 1e3)} kt C` : `${n0(t)} t C`)
export const tCO2 = (t) => (t == null ? '-' : t >= 1e6 ? `${(t / 1e6).toFixed(2)} Mt CO2e` : t >= 1e3 ? `${n1(t / 1e3)} kt CO2e` : `${n0(t)} t CO2e`)
export const haT = (h) => (h == null ? '-' : h >= 1e6 ? `${(h / 1e6).toFixed(2)} million ha` : `${n0(h)} ha`)
const pct = (x) => (x == null ? '-' : `${(100 * x).toFixed(1)}%`)
const dateT = (s) => (s ? new Date(s.slice(0, 10) + 'T00:00:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : '-')
const clean = (s) => String(s ?? '').replace(/≥/g, '>=').replace(/≤/g, '<=').replace(/≈/g, '~').replace(/×/g, 'x').replace(/–|—/g, '-')
  .replace(/₂/g, '2').replace(/→/g, '->').replace(/·/g, '·').replace(/[^\x00-\xFF]/g, '')

async function dataUrl(src) {
  try {
    const r = await fetch(src)
    const b = await r.blob()
    return await new Promise((res) => { const f = new FileReader(); f.onload = () => res(f.result); f.readAsDataURL(b) })
  } catch { return null }
}
async function coastline() { try { return (await (await fetch('/geo/indonesia.json')).json()).geometry.coordinates } catch { return [] } }

class Doc {
  constructor(jsPDF, kind, id, accent = FIRE) {
    this.d = new jsPDF({ unit: 'mm', format: 'a4', compress: true })
    this.kind = kind; this.id = id; this.y = 0; this.accent = accent; this.section = ''
  }
  async init() { this.logo = await dataUrl('/brand/mark-white.png'); return this }
  // ---------------------------------------------------------------- page furniture
  watermark() {
    const d = this.d
    d.saveGraphicsState(); d.setGState(new d.GState({ opacity: 0.05 }))
    d.setTextColor(...RED); d.setFont('helvetica', 'bold'); d.setFontSize(56)
    d.text('STRICTLY CONFIDENTIAL', W / 2, H / 2 + 22, { align: 'center', angle: 35 })
    d.restoreGraphicsState()
  }
  chrome() {
    const d = this.d
    this.watermark()
    d.setFillColor(...DARK); d.rect(0, 0, W, 17, 'F')
    d.setFillColor(...this.accent); d.rect(0, 17, W * 0.42, 0.9, 'F'); d.setFillColor(...MINT); d.rect(W * 0.42, 17, W * 0.58, 0.9, 'F')
    if (this.logo) { try { d.addImage(this.logo, 'PNG', M, 4.5, 8, 8) } catch { /* */ } }
    d.setTextColor(255, 255, 255); d.setFont('helvetica', 'bold'); d.setFontSize(10.5); d.text('NusaCarbon', M + 10.5, 9.4)
    d.setFont('helvetica', 'normal'); d.setFontSize(5.8); d.setTextColor(...MINT); d.text('PRIVATE TECHNOLOGIES', M + 10.5, 12.8)
    d.setFont('helvetica', 'normal'); d.setFontSize(7.5); d.setTextColor(190, 210, 200); d.text(clean(this.section.toUpperCase()), W / 2, 10.3, { align: 'center' })
    d.setFillColor(...RED); d.roundedRect(W - M - 47, 4.6, 47, 7.6, 1.4, 1.4, 'F')
    d.setTextColor(255, 255, 255); d.setFont('helvetica', 'bold'); d.setFontSize(7.6); d.text('STRICTLY CONFIDENTIAL', W - M - 23.5, 9.5, { align: 'center' })
    d.setDrawColor(...LINE); d.setLineWidth(0.3); d.line(M, H - 14, W - M, H - 14)
    d.setFont('helvetica', 'bold'); d.setFontSize(6.6); d.setTextColor(...RED); d.text('STRICTLY CONFIDENTIAL', M, H - 9.6)
    d.setFont('helvetica', 'normal'); d.setTextColor(...MUTED)
    d.text('For the named recipient only. Do not copy, forward or publish without written permission from NusaCarbon Private Technologies.', M + 31, H - 9.6)
    d.text(`${this.kind}  ·  ${this.id}`, M, H - 6)
  }
  page(section) { if (section) this.section = section; this.d.addPage(); this.chrome(); this.y = 26 }
  need(h) { if (this.y + h > H - 19) this.page() }
  // ---------------------------------------------------------------- text
  head(no, title, lead) {
    const d = this.d
    d.setFillColor(...this.accent); d.rect(M, this.y, 1.6, 13, 'F')
    d.setFont('helvetica', 'bold'); d.setFontSize(8); d.setTextColor(...this.accent); d.text(no ? `SECTION ${no}` : 'OVERVIEW', M + 5, this.y + 3.5)
    d.setFontSize(17); d.setTextColor(...INK); d.text(clean(title), M + 5, this.y + 11)
    this.y += 17
    if (lead) this.p(lead, 9.2, MUTED)
  }
  h2(t) { const d = this.d; this.need(14); this.y += 2; d.setFont('helvetica', 'bold'); d.setFontSize(11); d.setTextColor(...INK); d.text(clean(t), M, this.y); d.setDrawColor(...this.accent); d.setLineWidth(0.6); d.line(M, this.y + 1.8, M + 12, this.y + 1.8); this.y += 7 }
  p(t, size = 8.8, color = INK, x = M, w = W - 2 * M) {
    const d = this.d; d.setFont('helvetica', 'normal'); d.setFontSize(size); d.setTextColor(...color)
    for (const l of d.splitTextToSize(clean(t), w)) { this.need(5); d.text(l, x, this.y); this.y += size * 0.45 }
    this.y += 1.8
  }
  bullets(items, size = 8.8) {
    const d = this.d
    for (const it of items) {
      d.setFont('helvetica', 'normal'); d.setFontSize(size)
      const ls = d.splitTextToSize(clean(it), W - 2 * M - 6)
      this.need(ls.length * size * 0.45 + 2)
      d.setFillColor(...this.accent); d.circle(M + 1.3, this.y - 1.1, 0.9, 'F')
      d.setTextColor(...INK); d.text(ls, M + 5, this.y); this.y += ls.length * size * 0.45 + 1.6
    }
    this.y += 1
  }
  // ---------------------------------------------------------------- blocks
  kpis(items, cols = 3, h = 20) {
    const d = this.d, gap = 3.5, w = (W - 2 * M - gap * (cols - 1)) / cols
    for (let i = 0; i < items.length; i += cols) {
      this.need(h + gap)
      items.slice(i, i + cols).forEach((it, j) => {
        const x = M + j * (w + gap)
        d.setFillColor(...SOFT); d.setDrawColor(...LINE); d.roundedRect(x, this.y, w, h, 1.8, 1.8, 'FD')
        d.setFillColor(...(it.accent || this.accent)); d.rect(x, this.y + 3, 0.9, h - 6, 'F')
        d.setFont('helvetica', 'normal'); d.setFontSize(6.4); d.setTextColor(...MUTED); d.text(clean(it.label).toUpperCase(), x + 3.6, this.y + 5.3)
        d.setFont('helvetica', 'bold'); d.setFontSize(h > 18 ? 13 : 11); d.setTextColor(...INK); d.text(clean(it.value), x + 3.6, this.y + 12.4)
        if (it.note) { d.setFont('helvetica', 'normal'); d.setFontSize(6.3); d.setTextColor(...MUTED); d.text(d.splitTextToSize(clean(it.note), w - 6)[0], x + 3.6, this.y + 17) }
      })
      this.y += h + gap
    }
  }
  table(head, rows, widths, opt = {}) {
    const d = this.d, total = W - 2 * M
    const ws = widths || head.map(() => total / head.length)
    const fs = opt.size || 7.8, rh = opt.rh || 6.2
    const lh = fs * 0.42
    const row = (cells, bold, fill) => {
      d.setFont('helvetica', bold ? 'bold' : 'normal'); d.setFontSize(fs)
      const lines = cells.map((c, i) => { const all = d.splitTextToSize(clean(c), ws[i] - 3); return opt.wrap ? all : all.slice(0, 1) })
      const n = Math.max(1, ...lines.map((l) => l.length)), h = rh + (n - 1) * lh
      this.need(h + 1)
      if (fill) { d.setFillColor(...fill); d.rect(M, this.y - rh + 1.8, total, h, 'F') }
      let x = M
      lines.forEach((ls, i) => {
        d.setFont('helvetica', bold ? 'bold' : 'normal'); d.setFontSize(fs); d.setTextColor(...INK)
        const right = i > 0 && !opt.left
        d.text(ls, right ? x + ws[i] - 1.5 : x + 1.5, this.y, { align: right ? 'right' : 'left' })
        x += ws[i]
      })
      this.y += h
    }
    row(head, true, [234, 243, 238])
    rows.forEach((r, i) => row(r, r._bold, r._bg || (i % 2 ? [250, 252, 251] : null)))   // (arrays already have a .fill method)
    d.setDrawColor(...LINE); d.line(M, this.y - rh + 1.8, W - M, this.y - rh + 1.8)
    this.y += 2.5
  }
  kv(rows, w1 = 62) { this.table(['Item', 'Value'], rows, [w1, W - 2 * M - w1]) }
  image(src, x, y, w, h, label, note) {
    const d = this.d
    if (src) { try { d.addImage(src, src.startsWith('data:image/jpeg') ? 'JPEG' : 'PNG', x, y, w, h) } catch { d.setFillColor(230, 236, 233); d.rect(x, y, w, h, 'F') } }
    else { d.setFillColor(...SOFT); d.rect(x, y, w, h, 'F'); d.setFont('helvetica', 'normal'); d.setFontSize(7.5); d.setTextColor(...FAINT); d.text('No picture available', x + w / 2, y + h / 2, { align: 'center' }) }
    d.setDrawColor(...LINE); d.rect(x, y, w, h)
    if (label) { d.setFont('helvetica', 'bold'); d.setFontSize(7.6); d.setTextColor(...INK); d.text(clean(label), x, y + h + 4.2) }
    if (note) { d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(...MUTED); d.text(d.splitTextToSize(clean(note), w)[0], x, y + h + 7.6) }
  }
  callout(title, text, color = this.accent) {
    const d = this.d
    d.setFont('helvetica', 'normal'); d.setFontSize(8.2)
    const ls = d.splitTextToSize(clean(text), W - 2 * M - 10)
    const h = 9 + ls.length * 3.8
    this.need(h + 3)
    d.setFillColor(color[0], color[1], color[2]); d.saveGraphicsState(); d.setGState(new d.GState({ opacity: 0.09 })); d.roundedRect(M, this.y, W - 2 * M, h, 2, 2, 'F'); d.restoreGraphicsState()
    d.setFillColor(...color); d.rect(M, this.y, 1.2, h, 'F')
    d.setFont('helvetica', 'bold'); d.setFontSize(8.6); d.setTextColor(...INK); d.text(clean(title), M + 5, this.y + 5.6)
    d.setFont('helvetica', 'normal'); d.setFontSize(8.2); d.setTextColor(...INK); d.text(ls, M + 5, this.y + 10.2)
    this.y += h + 3.5
  }
  bars(rows, color = FIRE, h = 32, unit = '', fmt = n0) {
    const d = this.d, total = W - 2 * M
    this.need(h + 10)
    const max = Math.max(1e-9, ...rows.map((r) => r.v))
    const bw = total / rows.length
    d.setDrawColor(...LINE); for (let g = 0; g <= 4; g++) { const yy = this.y + h - (h * g) / 4; d.line(M, yy, W - M, yy) }
    rows.forEach((r, i) => {
      const bh = (h * r.v) / max, x = M + i * bw
      d.setFillColor(...(r.c || color)); d.rect(x + bw * 0.14, this.y + h - bh, bw * 0.72, Math.max(0.25, bh), 'F')
      const every = Math.ceil(rows.length / 14)
      if (i % every === 0) { d.setFont('helvetica', 'normal'); d.setFontSize(5.8); d.setTextColor(...MUTED); d.text(clean(r.l), x + bw / 2, this.y + h + 3.6, { align: 'center' }) }
    })
    d.setFont('helvetica', 'normal'); d.setFontSize(6.2); d.setTextColor(...MUTED); d.text(`max ${fmt(max)}${unit}`, W - M, this.y - 1.2, { align: 'right' })
    this.y += h + 8
  }
  hbars(rows, color = FIRE, label = 52, fmt = n1, unit = '') {
    const d = this.d, total = W - 2 * M - label - 26
    const max = Math.max(1e-9, ...rows.map((r) => r.v))
    for (const r of rows) {
      this.need(6.5)
      d.setFont('helvetica', 'normal'); d.setFontSize(7.6); d.setTextColor(...INK); d.text(clean(r.l), M, this.y)
      d.setFillColor(238, 242, 240); d.rect(M + label, this.y - 3, total, 3.8, 'F')
      d.setFillColor(...(r.c || color)); d.rect(M + label, this.y - 3, Math.max(0.4, (total * r.v) / max), 3.8, 'F')
      d.setFont('helvetica', 'bold'); d.text(`${fmt(r.v)}${unit}`, W - M, this.y, { align: 'right' })
      this.y += 6
    }
    this.y += 2
  }
  closingPages(a, extra = {}) {
    this.page('Method and parameters')
    this.head(extra.methodNo || '9', 'Method and parameters', 'How every number in this report was produced, step by step, and the values we assumed.')
    this.p(a.method || '', 8.5, INK)
    if (extra.steps) { this.h2('Step by step'); this.bullets(extra.steps, 8.3) }
    if (extra.params) { this.h2('Parameters'); this.table(['Parameter', 'Value', 'Source'], extra.params, [70, 40, W - 2 * M - 110], { left: true }) }
    this.page('Sources, limits and confidentiality')
    this.head(extra.srcNo || '10', 'Sources, limits and confidentiality')
    if (a.sources?.length) { this.h2('Data sources'); this.table(['#', 'Dataset'], a.sources.map((s, i) => [String(i + 1), s]), [12, W - 2 * M - 12], { left: true }) }
    if (extra.refs) { this.h2('Economic references'); this.table(['#', 'Reference'], extra.refs.map((s, i) => [String(i + 1), s]), [12, W - 2 * M - 12], { left: true, size: 7.2, wrap: true }) }
    if (extra.limits) { this.h2('Limitations and uncertainty'); this.bullets(extra.limits, 8.2) }
    if (extra.glossary) { this.h2('Glossary'); this.table(['Term', 'Meaning'], extra.glossary, [38, W - 2 * M - 38], { left: true, size: 7.4 }) }
    this.h2('Confidentiality and disclaimer')
    this.callout('STRICTLY CONFIDENTIAL', 'This report and the analysis in it are the property of NusaCarbon Private Technologies and are provided only to the named recipient. Estimates come from satellite data and published models; they are not a verified carbon credit, an audit or legal advice. Do not copy, forward or publish any part of it without written permission.', RED)
    this.need(26)
    const d = this.d
    d.setDrawColor(...LINE); d.line(M, this.y + 14, M + 60, this.y + 14); d.line(W - M - 60, this.y + 14, W - M, this.y + 14)
    d.setFont('helvetica', 'normal'); d.setFontSize(7.2); d.setTextColor(...MUTED)
    d.text('Prepared by: NusaCarbon Private Technologies', M, this.y + 18.5); d.text('Received by (name, date, signature)', W - M - 60, this.y + 18.5)
    this.y += 24
  }
  // ---------------------------------------------------------------- the storyline of the report, one card per step
  flow(steps) {
    const d = this.d, ch = 25.5, gap = 6, x = M, w = W - 2 * M
    this.need(steps.length * (ch + gap))
    steps.forEach((s, i) => {
      const y = this.y
      const col = s.c || this.accent
      d.setFillColor(...SOFT); d.setDrawColor(...LINE); d.setLineWidth(0.3); d.roundedRect(x + 16, y, w - 16, ch, 2, 2, 'FD')
      d.setFillColor(...col); d.circle(x + 7, y + ch / 2, 6.2, 'F')
      d.setFont('helvetica', 'bold'); d.setFontSize(12); d.setTextColor(255, 255, 255); d.text(String(i + 1), x + 7, y + ch / 2 + 1.6, { align: 'center' })
      d.setFillColor(...col); d.rect(x + 16, y, 1.2, ch, 'F')
      d.setFont('helvetica', 'bold'); d.setFontSize(10.5); d.setTextColor(...INK); d.text(clean(s.title), x + 21, y + 6.4)
      d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(...MUTED); d.text(clean(s.where), x + w - 3, y + 6.2, { align: 'right' })
      d.setFontSize(7.8); d.setTextColor(...INK)
      d.text(d.splitTextToSize(clean(s.ask), w - 16 - 72)[0], x + 21, y + 11.6)
      d.setFontSize(7.2); d.setTextColor(...MUTED)
      d.text(d.splitTextToSize(clean(s.how), w - 16 - 72).slice(0, 2), x + 21, y + 16.4)
      // the number this step produced, on the right
      d.setFillColor(255, 255, 255); d.setDrawColor(...LINE); d.roundedRect(x + w - 66, y + 9, 63, ch - 12, 1.5, 1.5, 'FD')
      d.setFont('helvetica', 'normal'); d.setFontSize(5.9); d.setTextColor(...MUTED); d.text(clean(s.kLabel).toUpperCase(), x + w - 63, y + 13.2)
      d.setFont('helvetica', 'bold'); d.setFontSize(9.6); d.setTextColor(...col); d.text(d.splitTextToSize(clean(s.kValue), 58)[0], x + w - 63, y + 19.4)
      if (i < steps.length - 1) {
        d.setDrawColor(...FAINT); d.setLineWidth(0.6); d.line(x + 7, y + ch / 2 + 6.2, x + 7, y + ch + gap)
        d.setFillColor(...FAINT); d.triangle(x + 5.2, y + ch + gap - 2.4, x + 8.8, y + ch + gap - 2.4, x + 7, y + ch + gap - 0.2, 'F')
      }
      this.y += ch + gap
    })
  }
  riskMatrix(risks) {
    const d = this.d, L = ['Low', 'Medium', 'High'], cs = 24, x0 = M + 22, y0 = this.y + 4
    this.need(3 * cs + 18)
    const tone = (i, j) => { const k = i + j; return k >= 3 ? [255, 214, 214] : k === 2 ? [255, 236, 204] : [226, 244, 234] }
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) {     // i = impact (bottom = low), j = likelihood
      d.setFillColor(...tone(i, j)); d.setDrawColor(255, 255, 255); d.setLineWidth(0.8)
      d.rect(x0 + j * cs, y0 + (2 - i) * cs, cs, cs, 'FD')
    }
    d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(...MUTED)
    L.forEach((l, k) => { d.text(l, x0 + k * cs + cs / 2, y0 + 3 * cs + 4, { align: 'center' }); d.text(l, x0 - 2, y0 + (2 - k) * cs + cs / 2 + 1, { align: 'right' }) })
    d.setFont('helvetica', 'bold'); d.text('LIKELIHOOD', x0 + 1.5 * cs, y0 + 3 * cs + 9, { align: 'center' })
    d.text('IMPACT', M, y0 + 1.5 * cs, { angle: 90 })
    const cell = {}
    risks.forEach((r) => {
      const i = L.indexOf(r.impact), j = L.indexOf(r.likelihood), k = `${i}${j}`, n = (cell[k] = (cell[k] || 0) + 1) - 1
      const cx = x0 + j * cs + 6 + (n % 3) * 6.2, cy = y0 + (2 - i) * cs + 7 + Math.floor(n / 3) * 7
      d.setFillColor(...INK); d.circle(cx, cy, 2.6, 'F'); d.setFont('helvetica', 'bold'); d.setFontSize(5.6); d.setTextColor(255, 255, 255); d.text(r.id, cx, cy + 1, { align: 'center' })
    })
    // legend to the right of the grid
    const lx = x0 + 3 * cs + 8, lw = W - M - lx
    let ly = y0 + 2
    for (const r of risks) {
      d.setFillColor(...INK); d.circle(lx + 2.4, ly - 1, 2.3, 'F'); d.setFont('helvetica', 'bold'); d.setFontSize(5.4); d.setTextColor(255, 255, 255); d.text(r.id, lx + 2.4, ly, { align: 'center' })
      d.setFontSize(7.6); d.setTextColor(...INK); d.text(clean(r.name), lx + 7, ly)
      ly += 3.8
      d.setFont('helvetica', 'bold'); d.setFontSize(6.4); d.setTextColor(...this.accent); d.text(`${r.likelihood} likelihood, ${r.impact.toLowerCase()} impact`, lx + 7, ly)
      ly += 3.2
      d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(...MUTED); const ls = d.splitTextToSize(clean(r.why), lw - 7).slice(0, 2); d.text(ls, lx + 7, ly); ly += ls.length * 3 + 2.6
    }
    this.y = Math.max(y0 + 3 * cs + 14, ly + 2)
  }
  cover({ kicker, title, sub, stats, img, foot }) {
    const d = this.d
    d.setFillColor(...DARK); d.rect(0, 0, W, H, 'F')
    // fiery glow
    d.saveGraphicsState()
    for (let i = 0; i < 12; i++) { d.setGState(new d.GState({ opacity: 0.035 })); d.setFillColor(...this.accent); d.circle(W * 0.82, H * 0.2, 30 + i * 9, 'F') }
    d.restoreGraphicsState()
    if (this.logo) { try { d.addImage(this.logo, 'PNG', M, 16, 12, 12) } catch { /* */ } }
    d.setTextColor(255, 255, 255); d.setFont('helvetica', 'bold'); d.setFontSize(15); d.text('NusaCarbon', M + 15, 23.3)
    d.setFont('helvetica', 'normal'); d.setFontSize(7.5); d.setTextColor(...MINT); d.text('PRIVATE TECHNOLOGIES', M + 15, 27.6)
    d.setFillColor(...RED); d.roundedRect(W - M - 62, 15, 62, 12, 2, 2, 'F')
    d.setTextColor(255, 255, 255); d.setFont('helvetica', 'bold'); d.setFontSize(11); d.text('STRICTLY CONFIDENTIAL', W - M - 31, 22.6, { align: 'center' })
    d.setFont('helvetica', 'bold'); d.setFontSize(9.5); d.setTextColor(...this.accent); d.text(clean(kicker).toUpperCase(), M, 58)
    d.setFontSize(30); d.setTextColor(255, 255, 255)
    const tl = d.splitTextToSize(clean(title), W - 2 * M); d.text(tl, M, 71)
    let y = 71 + tl.length * 11
    d.setFont('helvetica', 'normal'); d.setFontSize(10.5); d.setTextColor(190, 210, 200)
    const sl = d.splitTextToSize(clean(sub), W - 2 * M); d.text(sl, M, y); y += sl.length * 5 + 8
    // stats
    const w = (W - 2 * M - 9) / 4
    stats.forEach((s, i) => {
      const x = M + i * (w + 3)
      d.setFillColor(20, 36, 29); d.roundedRect(x, y, w, 26, 2, 2, 'F')
      d.setFillColor(...(s.c || this.accent)); d.rect(x, y, w, 1, 'F')
      d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(150, 180, 165); d.text(clean(s.label).toUpperCase(), x + 3.5, y + 7)
      d.setFont('helvetica', 'bold'); d.setFontSize(14); d.setTextColor(255, 255, 255); d.text(clean(s.value), x + 3.5, y + 16)
      d.setFont('helvetica', 'normal'); d.setFontSize(6.4); d.setTextColor(150, 180, 165); d.text(clean(s.note || ''), x + 3.5, y + 21.5)
    })
    y += 34
    if (img) {
      const ih = Math.min(96, H - y - 52)
      try { d.addImage(img, img.startsWith('data:image/jpeg') ? 'JPEG' : 'PNG', M, y, W - 2 * M, ih) } catch { /* */ }
      d.setDrawColor(...this.accent); d.setLineWidth(0.5); d.rect(M, y, W - 2 * M, ih)
      y += ih + 6
    }
    // confidentiality band
    d.setFillColor(...RED); d.rect(0, H - 40, W, 14, 'F')
    d.setTextColor(255, 255, 255); d.setFont('helvetica', 'bold'); d.setFontSize(12.5); d.text('STRICTLY CONFIDENTIAL  ·  FOR THE NAMED RECIPIENT ONLY', W / 2, H - 31.4, { align: 'center' })
    d.setFont('helvetica', 'normal'); d.setFontSize(7.4); d.setTextColor(170, 190, 180)
    d.text(clean(foot), M, H - 18); d.text(`Report ${this.id}  ·  issued ${dateT(new Date().toISOString())}`, M, H - 13.5)
    d.text('NusaCarbon Private Technologies  ·  Satellite carbon intelligence for Indonesia', W - M, H - 13.5, { align: 'right' })
  }
  out(name) {
    const total = this.d.getNumberOfPages()
    for (let i = 2; i <= total; i++) { this.d.setPage(i); this.d.setFont('helvetica', 'normal'); this.d.setFontSize(6.8); this.d.setTextColor(...MUTED); this.d.text(`Page ${i} of ${total}`, W - M, H - 6, { align: 'right' }) }
    const blob = this.d.output('blob')
    return { url: URL.createObjectURL(blob), name, pages: total }
  }
}

const rid = (p) => `NC-${p}-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`
const slug = (s) => clean(s).replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').slice(0, 40) || 'area'

/* ---------------------------------------------------------------- what a tonne of CO2 is worth: three reference prices */
const FX = 18100   // Rp per US$, JISDOR early November 2026
const PRICES = [
  { label: 'Indonesia carbon tax (floor)', idr: 30000, src: 'Rp 30 per kg CO2e, UU 7/2021 (HPP)' },
  { label: 'IDXCarbon market price', idr: 58800, src: 'Rp 58,800 per unit (1 t CO2e), OJK, Aug 2024' },
  { label: 'Social cost of carbon', idr: 190 * FX, src: 'US$ 190 per t CO2e, US EPA 2023 (2020 US$, 2 % discount)' },
]
const rp = (v) => (v == null || !isFinite(v) ? '-' : v >= 1e12 ? `Rp ${(v / 1e12).toFixed(2)} trillion` : v >= 1e9 ? `Rp ${n1(v / 1e9)} billion` : v >= 1e6 ? `Rp ${n1(v / 1e6)} million` : `Rp ${n0(v)}`)
const usd = (v) => (v == null || !isFinite(v) ? '-' : v >= 1e9 ? `US$ ${n2(v / 1e9)} bn` : v >= 1e6 ? `US$ ${n1(v / 1e6)} m` : `US$ ${n0(v)}`)
const LV = ['Low', 'Medium', 'High']
const lvl = (v, a, b) => LV[v >= b ? 2 : v >= a ? 1 : 0]
const ECON_REFS = [
  'UU No. 7/2021 on Harmonisation of Tax Regulations (HPP): carbon tax of at least Rp 30 per kg CO2e.',
  'OJK / IDXCarbon (12 Aug 2024): Rp 58,800 per carbon unit, 23.6 % below the Rp 77,000 close of 26 Sep 2023.',
  'US EPA (2023), Report on the Social Cost of Greenhouse Gases: US$ 190 per t CO2 (2020 US$, 2 % discount rate).',
  'World Bank (2016), The Cost of Fire: the 2015 fires cost Indonesia an estimated US$ 16.1 billion, 1.9 % of GDP.',
  'Regulation (EU) 2023/1115 (EUDR): no products from land deforested after 31 Dec 2020; large operators comply from 31 Dec 2026 (as amended).',
  'Bank Indonesia JISDOR, early November 2026: about Rp 18,100 per US$.',
]

/* ---------------------------------------------------------------- the CO2 drift drawn as a small map */
function plumeMap(r, pl, coast, x, y, w, h, origin) {
  const d = r.d
  const pts = [[origin[0], origin[1]], ...pl.track.map((p) => [p[0], p[1]]), ...pl.frames.flatMap((f) => (f.points || []).slice(0, 120).map((p) => [p[0], p[1]]))]
  let lw = Math.min(...pts.map((p) => p[0])), le = Math.max(...pts.map((p) => p[0])), ls = Math.min(...pts.map((p) => p[1])), ln = Math.max(...pts.map((p) => p[1]))
  const pad = Math.max(0.3, (le - lw) * 0.1, (ln - ls) * 0.1); lw -= pad; le += pad; ls -= pad; ln += pad
  const sc = Math.min(w / (le - lw), h / (ln - ls)), ox = x + (w - sc * (le - lw)) / 2, oy = y + (h - sc * (ln - ls)) / 2
  const X = (v) => ox + (v - lw) * sc, Y = (v) => oy + (ln - v) * sc
  d.setFillColor(10, 22, 17); d.rect(x, y, w, h, 'F')
  d.saveGraphicsState(); d.rect(x, y, w, h, null); d.clip(); d.discardPath()     // style null: a path for the clip, not a drawn box
  d.setDrawColor(40, 70, 58); d.setLineWidth(0.15)
  const step = (le - lw) > 8 ? 2 : (le - lw) > 3 ? 1 : 0.5
  d.setFont('helvetica', 'normal'); d.setFontSize(5.5); d.setTextColor(110, 140, 128)
  for (let gx = Math.ceil(lw / step) * step; gx < le; gx += step) { d.line(X(gx), y, X(gx), y + h); d.text(`${n1(gx)}E`, X(gx) + 0.8, y + h - 1.5) }
  for (let gy = Math.ceil(ls / step) * step; gy < ln; gy += step) { d.line(x, Y(gy), x + w, Y(gy)); d.text(`${n1(Math.abs(gy))}${gy < 0 ? 'S' : 'N'}`, x + 1, Y(gy) - 0.8) }
  d.setDrawColor(120, 200, 170); d.setLineWidth(0.25); d.setFillColor(18, 44, 34)
  for (const poly of coast) {
    const ring = poly[0]
    if (!ring.some(([px, py]) => px > lw - 2 && px < le + 2 && py > ls - 2 && py < ln + 2)) continue
    const lines = ring.slice(1).map((p, i) => [X(p[0]) - X(ring[i][0]), Y(p[1]) - Y(ring[i][1])])
    d.lines(lines, X(ring[0][0]), Y(ring[0][1]), [1, 1], 'FD', true)
  }
  // parcels of the last frame and the 24 h frame
  const f24 = pl.frames.find((f) => f.h === 24) || pl.frames[pl.frames.length - 1]
  const fl = pl.frames[pl.frames.length - 1]
  d.setGState(new d.GState({ opacity: 0.5 }))
  d.setFillColor(214, 196, 255); for (const p of (fl.points || []).slice(0, 260)) d.circle(X(p[0]), Y(p[1]), 0.35, 'F')
  d.setFillColor(255, 150, 90); for (const p of (f24.points || []).slice(0, 260)) d.circle(X(p[0]), Y(p[1]), 0.35, 'F')
  d.setGState(new d.GState({ opacity: 1 }))
  // path of the centre
  d.setDrawColor(255, 255, 255); d.setLineWidth(0.5); d.setLineDashPattern([1.2, 1], 0)
  for (let i = 1; i < pl.track.length; i++) d.line(X(pl.track[i - 1][0]), Y(pl.track[i - 1][1]), X(pl.track[i][0]), Y(pl.track[i][1]))
  d.setLineDashPattern([], 0)
  for (const f of pl.frames) {
    if (!f.centre) continue
    d.setFillColor(255, 209, 102); d.circle(X(f.centre[0]), Y(f.centre[1]), 0.9, 'F')
    d.setFont('helvetica', 'bold'); d.setFontSize(5.6); d.setTextColor(255, 230, 190); d.text(`${f.h}h`, X(f.centre[0]) + 1.3, Y(f.centre[1]) - 1)
  }
  d.setFillColor(...FIRE); d.circle(X(origin[0]), Y(origin[1]), 1.6, 'F'); d.setDrawColor(255, 255, 255); d.setLineWidth(0.3); d.circle(X(origin[0]), Y(origin[1]), 2.6, 'S')
  d.restoreGraphicsState()
  d.setDrawColor(...LINE); d.rect(x, y, w, h)
  d.setFont('helvetica', 'normal'); d.setFontSize(6.3); d.setTextColor(...MUTED)
  d.text('Orange dots: CO2 parcels after 24 h  ·  violet: after 72 h  ·  dashed: path of the plume centre  ·  red: the fire', x, y + h + 3.8)
}

/* ---------------------------------------------------------------- fire report (about 10 pages) */
export async function fireReport(fire, a, ml, mapImg) {
  const { jsPDF } = await import('jspdf')
  const id = rid('FIRE')
  const r = await new Doc(jsPDF, 'Fire carbon intelligence report', id, FIRE).init()
  const coast = await coastline()
  const c = ml?.carbon
  const when = fire.first === fire.last ? dateT(fire.first) : `${dateT(fire.first)} to ${dateT(fire.last)}`
  const pl = a.plume?.frames ? a.plume : null
  const f24 = pl ? (pl.frames.find((f) => f.h === 24) || pl.frames[0]) : null
  const fl = pl ? pl.frames[pl.frames.length - 1] : null
  const cities = pl ? [...new Map(pl.frames.flatMap((f) => f.cities || []).map((x) => [x.name, x])).values()] : []

  // 1 cover
  r.cover({
    kicker: 'Fire carbon intelligence report', title: fire.place || 'Fire in Indonesia',
    sub: `${when}  ·  ${fire.days} day${fire.days === 1 ? '' : 's'} burning  ·  ${fire.lat.toFixed(4)}, ${fire.lon.toFixed(4)}`,
    stats: [
      { label: 'Burned area', value: haT(ml?.burned_ha ?? a.burned_ha), note: ml ? 'machine-learning map' : 'burn severity map' },
      { label: 'Carbon before', value: tC(c?.before_tc ?? a.burned_stock_tc), note: 'in the vegetation that burned' },
      { label: 'Carbon lost', value: tC(c?.lost_tc ?? a.killed_tc), note: tCO2(c?.lost_co2e ?? a.killed_co2e), c: RED },
      { label: 'CO2 drift, 24 h', value: f24 ? `${n0(f24.dist_km)} km ${f24.toward}` : '-', note: 'plume centre from the fire', c: [122, 92, 255] },
    ],
    img: mapImg || a.pictures?.severity || a.pictures?.after,
    foot: `Sources: Sentinel-1/2 (ESA Copernicus), NASA FIRMS, GEDI L4B, Hansen GFC, RADD, Open-Meteo wind  ·  scan of ${dateT(new Date().toISOString())}`,
  })

  // the storyline: what this report does, step by step, with this fire's numbers
  const co2Lost = (c?.lost_co2e ?? a.killed_co2e) || 0
  const valLo = co2Lost * PRICES[0].idr, valMid = co2Lost * PRICES[1].idr, valHi = co2Lost * PRICES[2].idr
  r.page('How this report flows')
  r.head('', 'How this report flows', 'Six steps take the fire from a satellite detection to a cost and a plan. Each step answers one question and feeds the next; the box on the right is what it found for this fire.')
  r.flow([
    { title: 'Detect the fire', where: 'Sections 2-3', ask: 'Where and when did it burn?', how: 'NASA FIRMS hotspots are merged into one fire; cloud-free Sentinel-2 pictures from before and after are fetched.', kLabel: 'Hotspots, days burning', kValue: `${n0(fire.hotspots)} hotspots, ${fire.days} days`, c: FIRE },
    { title: 'Measure the damage', where: 'Sections 4-5', ask: 'How much land burned, and how badly?', how: 'Burn severity (dNBR) per 30 m pixel, checked by a random forest trained on this fire.', kLabel: 'Burned area', kValue: haT(ml?.burned_ha ?? a.burned_ha), c: [255, 159, 67] },
    { title: 'Count the carbon', where: 'Section 6', ask: 'How much carbon was there, and how much is lost?', how: 'GEDI biomass x 0.47 gives carbon; the share of plants killed in each severity class gives the loss.', kLabel: 'Carbon lost', kValue: `${tC(c?.lost_tc ?? a.killed_tc)} (${tCO2(co2Lost)})`, c: RED },
    { title: 'Follow the CO2', where: 'Section 7', ask: 'Where does it go, and who is under the smoke?', how: 'Air parcels carried by the hourly wind for 72 hours; then ocean, land and atmosphere shares.', kLabel: 'Drift after 24 h', kValue: f24 ? `${n0(f24.dist_km)} km ${f24.toward}` : 'not modelled', c: [122, 92, 255] },
    { title: 'Price the economic risk', where: 'Section 8', ask: 'What could the loss cost, and who carries the risk?', how: 'The CO2 lost is priced at three reference prices; six risks are rated by likelihood and impact.', kLabel: 'Value of the CO2 lost', kValue: `${rp(valLo)} - ${rp(valHi)}`, c: AMBER },
    { title: 'Mitigate and monitor', where: 'Section 8', ask: 'What do we do now, and how do we know it worked?', how: 'An action for every risk, with timing and cost level; the area is re-scanned with NusaCarbon each quarter.', kLabel: 'First action', kValue: 'Patrols and firebreaks now', c: BRAND },
  ])
  r.callout('So what', `This fire turned ${tC(c?.lost_tc ?? a.killed_tc)} of living vegetation into ${tCO2(co2Lost)} of future emissions. At today's Indonesian carbon prices that is ${rp(valLo)} to ${rp(valMid)}; counted as damage to society it is ${rp(valHi)}. Section 8 lists who carries that risk and what reduces it.`, AMBER)

  // 2 executive summary
  r.page('Executive summary')
  r.head('1', 'Executive summary', `A ${String(a.severity_source).startsWith('sentinel-2') ? 'satellite' : 'hotspot-based'} assessment of the fire at ${fire.place}, ${when}.`)
  r.kpis([
    { label: 'Hotspot detections', value: n0(fire.hotspots), note: 'NASA FIRMS, 1 km' },
    { label: 'Burned area', value: haT(a.burned_ha), note: String(a.severity_source).startsWith('sentinel-2') ? 'Sentinel-2 dNBR >= 0.10' : 'hotspot footprint' },
    { label: 'Forest burned', value: haT(a.burned_forest_ha), note: 'Hansen tree cover >= 30 %' },
    { label: 'Carbon before (vegetation)', value: tC(c?.before_tc ?? a.burned_stock_tc), note: tCO2((c?.before_tc ?? a.burned_stock_tc) * 44 / 12) },
    { label: 'Carbon burned in the fire', value: tC(c?.burned_now_tc ?? a.released_now_tc), note: tCO2(c?.burned_now_co2e ?? a.released_now_co2e), accent: FIRE },
    { label: 'Carbon lost (killed)', value: tC(c?.lost_tc ?? a.killed_tc), note: tCO2(c?.lost_co2e ?? a.killed_co2e), accent: RED },
    { label: 'Trees lost (radar)', value: haT(a.trees_lost_ha), note: `~${n0(a.trees_lost)} trees` },
    { label: 'Trees killed (estimate)', value: n0(a.trees_killed_est), note: `${a.trees_per_ha} trees per ha` },
    { label: 'ML accuracy', value: ml ? pct(ml.accuracy) : 'not run', note: ml ? `kappa ${n2(ml.kappa)}` : 'run it on the page' },
  ])
  r.h2('Key findings')
  r.bullets([
    `The fire burned for ${fire.days} day${fire.days === 1 ? '' : 's'} (${when}) with ${n0(fire.hotspots)} NASA FIRMS hotspot detections over a ${haT(fire.size_ha)} footprint.`,
    `${String(a.severity_source).startsWith('sentinel-2') ? 'Sentinel-2 burn severity' : 'The hotspot footprint'} gives ${haT(a.burned_ha)} burned, of which ${haT(a.burned_forest_ha)} was forest. ${a.severity?.length ? `High and moderate-high severity cover ${haT((a.severity[2]?.area_ha || 0) + (a.severity[3]?.area_ha || 0))}.` : ''}`,
    `Before the fire the burned vegetation held ${tC(c?.before_tc ?? a.burned_stock_tc)}. About ${tC(c?.lost_tc ?? a.killed_tc)} of it is lost in plants the fire killed, ${pct(c?.lost_share ?? ((a.killed_tc || 0) / (a.burned_stock_tc || 1)))} of what was there.`,
    `${tCO2(c?.burned_now_co2e ?? a.released_now_co2e)} went into the air in the fire itself; the dead wood releases the rest as it rots: 98 % of the killed carbon (${tCO2(c?.lost_co2e ?? a.killed_co2e)}) by year 30.`,
    f24 ? `The smoke and CO2 drift ${f24.toward}: ${n0(f24.dist_km)} km from the fire after 24 hours and ${n0(fl.dist_km)} km after 72 hours, ${fl.sea_pct}% of it over the sea by then.` : 'The CO2 drift could not be modelled (wind service unreachable).',
    cities.length ? `Places under the smoke in the first three days: ${cities.slice(0, 6).map((x) => x.name).join(', ')}.` : 'No large city lies under the plume in the first three days.',
    ml ? `A random forest trained on this fire classified ${haT(ml.burned_ha)} as burned with ${pct(ml.accuracy)} accuracy on test pixels it never saw (kappa ${n2(ml.kappa)}).` : 'The machine-learning analysis was not run for this report.',
  ])
  r.h2('The three carbon questions')
  r.table(['Question', 'Answer (carbon)', 'As CO2'], [
    ['How much carbon was there before the fire?', tC(c?.before_tc ?? a.burned_stock_tc), tCO2((c?.before_tc ?? a.burned_stock_tc) * 44 / 12)],
    ['How much carbon burned in the fire?', tC(c?.burned_now_tc ?? a.released_now_tc), tCO2(c?.burned_now_co2e ?? a.released_now_co2e)],
    ['How much carbon is lost?', tC(c?.lost_tc ?? a.killed_tc), tCO2(c?.lost_co2e ?? a.killed_co2e)],
  ], [96, 44, 42])

  // 3 the fire
  r.page('The fire')
  r.head('2', 'The fire', 'Where and when it burned, from NASA FIRMS active-fire detections.')
  const bb = fire.bbox || [fire.lon, fire.lat, fire.lon, fire.lat]
  r.kv([
    ['Place', fire.place || '-'], ['Centre (lat, lon)', `${fire.lat.toFixed(5)}, ${fire.lon.toFixed(5)}`],
    ['Bounding box (W, S, E, N)', bb.map((v) => v.toFixed(4)).join(', ')], ['First hotspot', dateT(fire.first)], ['Last hotspot', dateT(fire.last)],
    ['Days burning', String(fire.days)], ['Hotspot detections', n0(fire.hotspots)], ['Hotspot footprint (1 km pixels)', haT(fire.size_ha)],
    ['Forest inside the footprint', haT(fire.forest_ha)], ['Trees lost (RADD radar, +30 days)', `${haT(fire.trees_lost_ha)}  (~${n0(fire.trees_lost)} trees)`],
    ['Carbon in the forest that burned', tC(fire.stock_tc)], ['Scanned area (fire + 1 km)', haT(a.area_ha)],
  ])
  if (a.series?.length) { r.h2('Hotspots per day at this fire'); r.bars(a.series.map((s) => ({ l: s.date.slice(5), v: s.hotspots })), FIRE, 34) }
  r.h2('Fire size classes used on the map')
  r.table(['Class', 'Hotspot detections', 'Colour'], [['Small', '< 10', 'light orange'], ['Medium', '10 - 30', 'orange'], ['Large', '30 - 100', 'dark orange'], ['Very large', '100 - 300', 'red'], ['Extreme', '300 +', 'deep red']], [60, 60, 62])

  // 4 satellite evidence
  r.page('Satellite evidence')
  r.head('3', 'Satellite evidence', 'Cloud-free Sentinel-2 composites from before and after the fire, and the burn severity map.')
  const iw = (W - 2 * M - 5) / 2
  r.image(a.pictures?.before, M, r.y, iw, iw, 'Before the fire', `${dateT(a.pre_window?.[0])} - ${dateT(a.pre_window?.[1])}  ·  ${a.images?.pre} pictures`)
  r.image(a.pictures?.after, M + iw + 5, r.y, iw, iw, 'After the fire', `${dateT(a.post_window?.[0])} - ${dateT(a.post_window?.[1])}  ·  ${a.images?.post} pictures`)
  r.y += iw + 12
  r.image(a.pictures?.severity, M, r.y, iw, iw, 'Burn severity (dNBR classes)', 'yellow low  ·  orange moderate  ·  red high  ·  white line: scanned area')
  const sx = M + iw + 5, sy = r.y
  r.y = sy + 2
  const save = r.y
  r.d.setFont('helvetica', 'bold'); r.d.setFontSize(8.4); r.d.setTextColor(...INK); r.d.text('Reading the pictures', sx, r.y + 2)
  r.y += 7
  r.p('Burned ground looks dark brown or black in the true-colour picture and loses the near-infrared glow of healthy leaves. The Normalised Burn Ratio, NBR = (NIR - SWIR2) / (NIR + SWIR2), drops sharply where vegetation burns. The difference dNBR = NBR before - NBR after measures how much changed in each 30 m pixel.', 7.8, INK, sx, iw)
  r.p(String(a.severity_source).startsWith('sentinel-2') ? `Mean dNBR over the scanned area: ${n2(a.dnbr_mean)}. Pictures: ${a.images?.pre} before, ${a.images?.post} after, ${a.images?.radar} Sentinel-1 radar passes.` : 'No cloud-free picture after the fire yet: the burned area comes from the hotspot footprint at moderate-low severity and will sharpen once Sentinel-2 sees the ground.', 7.8, MUTED, sx, iw)
  r.y = Math.max(r.y, save + iw + 12)

  // 5 burn severity
  r.page('Burn severity')
  r.head('4', 'Burn severity', 'Area, forest and vegetation carbon in each USGS severity class, and the share of plants assumed killed.')
  const sev = a.severity || []
  r.table(['Severity', 'dNBR', 'Area', 'Forest', 'Plants killed', 'Carbon before', 'Carbon killed'],
    sev.map((s) => [s.name, `${s.min.toFixed(2)}${s.max ? ' - ' + s.max.toFixed(2) : ' +'}`, haT(s.area_ha), haT(s.forest_ha), `${Math.round(s.mortality * 100)}%`, tC(s.stock_tc), tC(s.killed_tc)])
      .concat([Object.assign(['Total', '', haT(a.burned_ha), haT(a.burned_forest_ha), '', tC(a.burned_stock_tc), tC(a.killed_tc)], { _bold: true, _bg: [255, 241, 234] })]),
    [30, 22, 26, 26, 22, 28, 28])
  r.h2('Burned area by class')
  r.hbars(sev.map((s, i) => ({ l: s.name, v: s.area_ha, c: SEV_RGB[i] })), FIRE, 40, n0, ' ha')
  r.h2('Carbon killed by class')
  r.hbars(sev.map((s, i) => ({ l: s.name, v: s.killed_tc, c: SEV_RGB[i] })), FIRE, 40, n0, ' t C')
  r.callout('What "plants killed" means', 'Not every burned tree dies. Our fire study found that most burned Indonesian forest survives a ground fire, so a low-severity class kills about 10 % of the plants and a high-severity class about 95 %. These shares are assumptions, applied to the vegetation carbon in each class.')
  r.kv([['Unburned inside the scanned area', haT(a.unburned_ha)], ['Mean biomass where it burned (GEDI)', a.agb_mg_ha != null ? `${n1(a.agb_mg_ha)} Mg/ha` : '-'], ['Severity source', String(a.severity_source).startsWith('sentinel-2') ? 'Sentinel-2 dNBR' : 'NASA FIRMS hotspot footprint']])

  // 6 machine learning
  r.page('Machine-learning analysis')
  r.head('5', 'Machine-learning analysis', ml ? `${ml.model}, trained on this fire.` : 'Not run for this report.')
  if (ml) {
    r.kpis([
      { label: 'Burned area (ML)', value: haT(ml.burned_ha), note: `${haT(ml.burned_forest_ha)} forest` },
      { label: 'Accuracy (test pixels)', value: pct(ml.accuracy), note: `${n0(ml.n_test)} pixels never seen in training` , accent: MINT },
      { label: 'Kappa', value: n2(ml.kappa), note: 'agreement beyond chance (1 = perfect)', accent: MINT },
    ])
    const y0 = r.y, cw = 74
    r.image(ml.picture, M, y0, cw, cw, 'Machine-learning burned map', 'red = burned according to the model')
    const x2 = M + cw + 6
    const d = r.d
    d.setFont('helvetica', 'bold'); d.setFontSize(8.4); d.setTextColor(...INK); d.text('Confusion matrix (test pixels)', x2, y0 + 3)
    const cm = ml.confusion || [[0, 0], [0, 0]], cx = x2 + 30, cy = y0 + 8, cs = 22
    d.setFont('helvetica', 'normal'); d.setFontSize(6.6); d.setTextColor(...MUTED)
    d.text('model: not burned', cx + cs / 2, cy - 1, { align: 'center' }); d.text('model: burned', cx + cs * 1.5, cy - 1, { align: 'center' })
    d.text('truth: not burned', cx - 2, cy + cs / 2 + 1, { align: 'right' }); d.text('truth: burned', cx - 2, cy + cs * 1.5 + 1, { align: 'right' })
    const mx = Math.max(1, ...cm.flat())
    for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
      const v = cm[i]?.[j] || 0, k = v / mx
      d.setFillColor(...(i === j ? [Math.round(240 - 180 * k), Math.round(250 - 60 * k), Math.round(245 - 120 * k)] : [Math.round(255 - 30 * k), Math.round(245 - 120 * k), Math.round(240 - 140 * k)]))
      d.rect(cx + j * cs, cy + i * cs, cs, cs, 'F'); d.setDrawColor(255, 255, 255); d.rect(cx + j * cs, cy + i * cs, cs, cs)
      d.setFont('helvetica', 'bold'); d.setFontSize(11); d.setTextColor(...INK); d.text(String(v), cx + j * cs + cs / 2, cy + i * cs + cs / 2 + 1.5, { align: 'center' })
    }
    r.y = cy + 2 * cs + 8
    const sxx = x2, save2 = r.y
    d.setFont('helvetica', 'bold'); d.setFontSize(8.4); d.text('Training labels', sxx, r.y); r.y += 4.5
    r.p(ml.labels, 7.6, MUTED, sxx, W - M - sxx)
    r.y = Math.max(r.y, y0 + cw + 12, save2)
    r.h2('What the model looked at (feature importance)')
    r.hbars(ml.importance.slice(0, 9).map((x) => ({ l: x.feature, v: x.share * 100 })), [122, 92, 255], 48, n1, ' %')
    r.h2('Three ways to measure the burned area')
    r.table(['Method', 'Burned area', 'Note'], [
      ['Machine-learning map', haT(ml.compare.ml_ha), 'random forest on Sentinel-2 + Sentinel-1'],
      ['Burn ratio (dNBR >= 0.10)', String(a.severity_source).startsWith('sentinel-2') ? haT(ml.compare.dnbr_ha) : '-', 'Sentinel-2 before / after'],
      ['Hotspot pixels', haT(ml.compare.hotspot_ha), 'NASA FIRMS 1 km pixels (upper bound)'],
      ['ML and hotspots agree', haT(ml.compare.agree_ha), 'burned in both'],
    ], [60, 40, W - 2 * M - 100])
  } else {
    r.callout('Not run', 'Press "Run machine-learning analysis" under the fire on the Fire carbon page, then open the report again to include the model, its accuracy and the burned-area map.')
  }

  // 7 carbon accounting
  r.page('Carbon accounting')
  r.head('6', 'Carbon accounting', 'Before, burned and lost: the carbon in the vegetation of the burned area.')
  const before = c?.before_tc ?? a.burned_stock_tc, lost = c?.lost_tc ?? a.killed_tc, now = c?.burned_now_tc ?? a.released_now_tc
  r.kpis([
    { label: 'Q1  Carbon before', value: tC(before), note: tCO2(before * 44 / 12), accent: MINT },
    { label: 'Q2  Carbon burned in the fire', value: tC(now), note: tCO2(now * 44 / 12), accent: FIRE },
    { label: 'Q3  Carbon lost', value: tC(lost), note: `${pct(lost / (before || 1))} of what was there`, accent: RED },
  ], 3, 22)
  r.h2('From carbon before to carbon lost')
  r.hbars([{ l: 'Before', v: before, c: MINT }, { l: 'Lost (plants killed)', v: lost, c: RED }, { l: 'Burned in the fire', v: now, c: FIRE }, { l: 'Rots later', v: Math.max(0, lost - now), c: AMBER }, { l: 'Still alive', v: Math.max(0, before - lost), c: BRAND }], FIRE, 44, n0, ' t C')
  r.h2('Per hectare')
  const bh = ml?.burned_ha || a.burned_ha || 1
  r.table(['Measure', 'Total', 'Per hectare burned'], [
    ['Carbon before', tC(before), `${n1(before / bh)} t C/ha`], ['Carbon lost', tC(lost), `${n1(lost / bh)} t C/ha`],
    ['Carbon burned in the fire', tC(now), `${n1(now / bh)} t C/ha`], ['CO2 in time (lost x 44/12)', tCO2(lost * 44 / 12), `${n1((lost * 44 / 12) / bh)} t CO2e/ha`],
  ], [80, 50, W - 2 * M - 130])
  r.h2('When the lost carbon reaches the air')
  r.table(['After', 'Share in the air', 'Carbon', 'CO2'], (a.emissions || []).map((e) => [e.years === 0 ? 'The fire itself' : `${e.years} year${e.years === 1 ? '' : 's'}`, `${Math.round(e.share * 100)}%`, tC(e.tc), tCO2(e.co2e)]), [60, 40, 40, 42])
  r.bars((a.emissions || []).map((e) => ({ l: e.years === 0 ? 'fire' : `${e.years} yr`, v: e.co2e })), RED, 28, ' t CO2e')
  r.callout('In everyday terms', `The lost carbon equals the yearly CO2 of about ${n0((lost * 44 / 12) / 4.6)} passenger cars (4.6 t CO2 per car per year, US EPA).`, AMBER)

  // 8 where the CO2 goes
  r.page('Where the CO2 goes')
  r.head('7', 'Where the CO2 goes', pl ? `600 air parcels released at the fire and carried by the hourly wind (${pl.source}) for 72 hours, with turbulent spreading.` : 'The wind service could not be reached, so the drift was not modelled.')
  if (pl) {
    plumeMap(r, pl, coast, M, r.y, W - 2 * M, 92, [a.lon, a.lat])
    r.y += 98
    r.table(['After', 'Distance', 'Toward', 'Spread', 'Area', 'Over sea', 'Peak extra CO2', 'Places under the smoke'],
      pl.frames.map((f) => [`${f.h} h`, `${n0(f.dist_km)} km`, f.toward || '-', `${n0(f.spread_km)} km`, `${n0(f.area_km2)} km2`, `${f.sea_pct}%`, `${n2(f.peak_ppm)} ppm`, (f.cities || []).slice(0, 2).map((x) => x.name).join(', ') || '-']),
      [14, 20, 16, 18, 22, 16, 24, W - 2 * M - 130], { size: 7.1 })
    r.h2('After the first weeks: where every tonne ends up')
    const sk = pl.sinks || { atmosphere: 0.46, ocean: 0.25, land: 0.29 }
    r.hbars([{ l: 'Stays in the atmosphere', v: sk.atmosphere * 100, c: FIRE }, { l: 'Dissolves into the ocean', v: sk.ocean * 100, c: [90, 169, 255] }, { l: 'Taken up by plants on land', v: sk.land * 100, c: MINT }], FIRE, 52, n0, ' %')
    r.p(`Of the ${tCO2(lost * 44 / 12)} this fire releases in time, about ${tCO2(lost * 44 / 12 * sk.atmosphere)} stays in the air, ${tCO2(lost * 44 / 12 * sk.ocean)} goes into the ocean and ${tCO2(lost * 44 / 12 * sk.land)} is taken up on land (Global Carbon Budget 2023, 2013-2022 averages).`, 8.2, MUTED)
  }

  // 9 economic risk and mitigation
  r.page('Economic risk and mitigation')
  r.head('8', 'Economic risk and mitigation', 'What the carbon lost could cost, who carries the risk, and the actions that reduce it. Values are indicative ranges, not a valuation of credits.')
  r.h2('What the CO2 lost is worth')
  const bha = ml?.burned_ha || a.burned_ha || 1
  r.table(['Reference price', 'Per t CO2e', 'Value of the CO2 lost', 'Per hectare burned'],
    PRICES.map((p) => [p.label, rp(p.idr), `${rp(co2Lost * p.idr)}  (${usd(co2Lost * p.idr / FX)})`, rp(co2Lost * p.idr / bha)]), [58, 30, 62, W - 2 * M - 150])
  r.hbars(PRICES.map((p, i) => ({ l: p.label, v: co2Lost * p.idr, c: [AMBER, [255, 140, 60], RED][i] })), AMBER, 52, rp, '')
  r.p(`The two Indonesian prices show what the lost carbon would cost or earn in today's market; the social cost of carbon shows the damage to society. For comparison, the 2015 fire season cost Indonesia about US$ 16.1 billion (1.9 % of GDP) in lost crops, timber, health and transport (World Bank 2016).`, 8, MUTED)
  const sevHi = ((a.severity?.[2]?.area_ha || 0) + (a.severity?.[3]?.area_ha || 0)) / (a.burned_ha || 1)
  const nCities = cities.length
  const risks = [
    { id: 'R1', name: 'Carbon credit reversal', likelihood: (a.burned_forest_ha || 0) > 0 ? 'Medium' : 'Low', impact: lvl(co2Lost, 1e4, 1e5), why: `If the area sits in a carbon project, ${tCO2(co2Lost)} of credits must be cancelled or covered by the buffer pool.` },
    { id: 'R2', name: 'The area burns again', likelihood: fire.days >= 7 || sevHi >= 0.25 ? 'High' : 'Medium', impact: lvl(a.burned_ha || 0, 100, 1000), why: `Burned land dries out and carries fuel; ${pct(sevHi)} burned at moderate-high or high severity over ${fire.days} days.` },
    { id: 'R3', name: 'Haze, health and disruption', likelihood: nCities >= 2 ? 'High' : nCities === 1 ? 'Medium' : 'Low', impact: lvl(fire.hotspots || 0, 30, 100), why: nCities ? `Smoke reaches ${cities.slice(0, 3).map((x) => x.name).join(', ')} in the first three days.` : 'No large city under the plume in the first three days.' },
    { id: 'R4', name: 'Legal and liability', likelihood: 'Medium', impact: lvl(a.burned_ha || 0, 100, 1000), why: 'Land holders can be held liable for fires on their land (UU 32/2009), with fines and restoration orders.' },
    { id: 'R5', name: 'Buyers and market access', likelihood: (a.trees_lost_ha || 0) > 0 ? 'Medium' : 'Low', impact: 'Medium', why: `Tree loss after 2020 counts as deforestation for EUDR buyers; radar shows ${haT(a.trees_lost_ha)} of trees lost.` },
    { id: 'R6', name: 'Lost timber, crops and land value', likelihood: 'High', impact: lvl(a.burned_forest_ha || 0, 100, 1000), why: `${haT(a.burned_forest_ha)} of forest burned; replanting and lost harvests fall on the land holder.` },
  ]
  r.h2('Risk register')
  r.riskMatrix(risks)
  r.h2('Mitigation plan')
  r.table(['Risk', 'Action', 'When', 'Cost'], [
    ['R2, R6', 'Patrols, firebreaks and water points around the burned edge; a village fire brigade (Masyarakat Peduli Api)', 'Now, and before each dry season (Jun-Oct)', 'Low'],
    ['R2, R3', 'Daily hotspot alerts from NusaCarbon for this area; respond to a new hotspot within 24 hours', 'From today', 'Low'],
    ['R2', 'Rewet drained peat by blocking canals, if the area is on peat', 'Before the next dry season', 'Medium'],
    ['R1', 'Keep a buffer of credits (non-permanence buffer pool) and consider parametric fire insurance', 'Before credits are sold', 'Medium'],
    ['R4, R5', 'Keep this report and dated scans as evidence; map land boundaries and share them with buyers', 'Now', 'Low'],
    ['R6, R1', 'Replant the high-severity area with native species; re-scan regrowth and carbon each quarter', 'After the first rains', 'High'],
    ['R3', 'Warn health offices in the towns under the plume; masks and clean-air rooms during smoke', 'While it burns', 'Low'],
  ], [16, 92, 50, W - 2 * M - 158], { left: true, size: 7.2, wrap: true, rh: 6.6 })
  r.callout('Reading the risk register', 'Likelihood and impact come from this fire: impact grows with the CO2 lost (10 kt and 100 kt CO2e are the steps), the burned area (100 and 1,000 ha) and the hotspot count; likelihood from how long it burned, how severe it was, and whether towns and tree loss were found. They rank the risks for a decision; they are not a probability.', AMBER)

  // 10-11 method, sources
  r.closingPages(a, {
    methodNo: '9', srcNo: '10', refs: ECON_REFS,
    steps: [
      'Find the fire: NASA FIRMS hotspots in the chosen window, merged when closer than about 3 km, give the fire, its dates and its footprint.',
      'Scan the area: the fire footprint plus 1 km (at most 30 km around the fire) is analysed on a 30 m grid.',
      'Pictures: Sentinel-2 surface reflectance, clouds removed with Cloud Score+, median of 120 days before and up to 60 days after the fire.',
      'Burn severity: dNBR from bands B8 and B12, in the USGS classes low, moderate-low, moderate-high and high.',
      'Biomass: GEDI L4B above-ground biomass (Mg/ha) for all vegetation; carbon = biomass x 0.47.',
      'Plants killed: an assumed share per class (10 / 35 / 70 / 95 %); 26 % of the killed carbon goes up in the fire, the rest as the wood rots.',
      'Trees lost: RADD radar alerts (Sentinel-1) up to 30 days after the fire; ' + `${a.trees_per_ha} trees of >= 10 cm per hectare.`,
      'CO2 drift: 600 parcels released at the fire, moved hour by hour by the 10 m and 850 hPa wind, with turbulent spreading, for 72 hours.',
      'Machine learning: a random forest of 80 trees, trained on hotspot-labelled pixels with Sentinel-2 and Sentinel-1 features, tested on 30 % held out.',
    ],
    params: [
      ['Carbon fraction of dry biomass', '0.47', 'IPCC 2006'], ['CO2 per tonne of carbon', '3.667', '44 / 12'],
      ['Plants killed, low / mod-low / mod-high / high', '10 / 35 / 70 / 95 %', 'assumption (fire study)'],
      ['Killed carbon in the air: fire, 1, 5, 10, 30 yr', '26 / 36 / 62 / 82 / 98 %', 'fire study fate curve'],
      ['Trees per hectare (>= 10 cm)', String(a.trees_per_ha), 'Indonesian lowland plots'], ['Forest', 'tree cover >= 30 %', 'Hansen GFC'],
      ['dNBR class limits', '0.10 / 0.27 / 0.44 / 0.66', 'USGS (Key & Benson 2006)'], ['Air parcels / hours', '600 / 72', 'carbon-flow model'],
      ['Random forest', '80 trees, 70 / 30 split', 'Earth Engine smileRandomForest'], ['Car equivalent', '4.6 t CO2 per year', 'US EPA'],
      ['Carbon prices (Rp per t CO2e)', '30,000 / 58,800 / 3,439,000', 'carbon tax / IDXCarbon / EPA'], ['Exchange rate', `Rp ${n0(FX)} per US$`, 'JISDOR, Nov 2026'],
    ],
    limits: [
      'Biomass maps (GEDI L4B, 1 km) smooth out local variation; the carbon totals carry roughly +-30 % uncertainty.',
      'The share of plants killed per severity class is assumed, not measured on the ground; field plots would narrow it.',
      'Peat soil carbon is not included. Peat fires can release far more CO2 than the vegetation itself.',
      'Hotspot pixels (1 km) overstate the burned area; the Sentinel-2 and machine-learning maps are sharper.',
      'Recent fires may lack a cloud-free picture after the fire; the scan then uses the hotspot footprint at moderate-low severity.',
      'The CO2 drift uses near-surface and 850 hPa winds; real smoke may rise higher and travel further.',
      'Carbon prices change; the economic values are indicative ranges at the stated prices, not a valuation of carbon credits or of damages in court.',
    ],
    glossary: [
      ['dNBR', 'Change in the Normalised Burn Ratio between before and after the fire; larger = more severely burned.'],
      ['GEDI', 'A NASA laser on the International Space Station that measures forest height and biomass.'],
      ['RADD', 'Radar alerts for forest disturbance from Sentinel-1, by Wageningen University.'],
      ['FIRMS', 'NASA Fire Information for Resource Management System: active-fire hotspots from satellites.'],
      ['t C / t CO2e', 'Tonnes of carbon; tonnes of carbon dioxide equivalent (x 3.667).'],
      ['Kappa', 'How much better the model agrees with the truth than chance alone (0 to 1).'],
      ['ppm', 'Parts per million: extra CO2 in the air column above a place.'],
    ],
  })
  return r.out(`NusaCarbon-fire-report-${slug(fire.place)}-${fire.first}.pdf`)
}

/* ---------------------------------------------------------------- palm report */
export async function palmReport(a) {
  const { jsPDF } = await import('jspdf')
  const id = rid('PALM')
  const r = await new Doc(jsPDF, 'Palm tree carbon report', id, [205, 176, 124]).init()
  r.cover({
    kicker: 'Palm tree carbon report', title: a.place || `Palm trees near ${a.lat.toFixed(3)}, ${a.lon.toFixed(3)}`,
    sub: `Circle of ${a.radius_km} km around ${a.lat.toFixed(4)}, ${a.lon.toFixed(4)}  ·  palm map ${a.year}`,
    stats: [
      { label: 'Palm trees now', value: haT(a.palm_ha), note: `${Math.round((a.palm_share || 0) * 100)}% of the land` },
      { label: 'New since 2019', value: haT(a.new_ha), note: 'on land cleared since 2019' },
      { label: 'Carbon in the palms', value: tC(a.carbon_now_tc), note: tCO2(a.carbon_now_co2e) },
      { label: 'Carbon debt', value: tC(a.carbon_debt_tc), note: 'forest cleared for them', c: [155, 77, 255] },
    ],
    img: a.pictures?.palms || a.pictures?.satellite,
    foot: 'Sources: Forest Data Partnership palm model, global oil palm map 2019, GEDI L4B, ETH canopy height, Hansen GFC, Sentinel-2',
  })
  const debtCO2 = (a.carbon_debt_tc || 0) * 44 / 12
  const newShare = (a.new_ha || 0) / Math.max(1, a.palm_ha || 0)
  const smShare = (a.smallholder_ha || 0) / Math.max(1, (a.smallholder_ha || 0) + (a.industrial_ha || 0))
  r.page('How this report flows')
  r.head('', 'How this report flows', 'Six steps take the palms from a satellite detection to a cost and a plan. Each step answers one question and feeds the next; the box on the right is what it found here.')
  r.flow([
    { title: 'Detect the palms', where: 'Sections 1-2', ask: 'Where are the oil palms in this circle?', how: 'Palm probability >= 0.6 from the Forest Data Partnership model; type from the 2019 global oil palm map.', kLabel: 'Palm area', kValue: `${haT(a.palm_ha)} (${Math.round((a.palm_share || 0) * 100)}% of land)` },
    { title: 'Find what is new', where: 'Section 2', ask: 'Which palms were planted on recently cleared forest?', how: 'Palm now that was not palm in 2019 and stands on land whose trees were lost in 2019 or later (Hansen).', kLabel: 'New since 2019', kValue: haT(a.new_ha), c: [200, 99, 156] },
    { title: 'Count the carbon', where: 'Sections 1-2', ask: 'How much carbon do the palms hold, and how much forest carbon was lost?', how: 'GEDI biomass and ETH canopy height for the palms; forest biomass on the cleared land gives the carbon debt.', kLabel: 'Carbon debt', kValue: `${tC(a.carbon_debt_tc)} (${tCO2(debtCO2)})`, c: [155, 77, 255] },
    { title: 'Price the economic risk', where: 'Section 3', ask: 'What is the carbon debt worth, and what could it cost?', how: 'The carbon debt is priced at three reference prices; five risks are rated by likelihood and impact.', kLabel: 'Value of the carbon debt', kValue: `${rp(debtCO2 * PRICES[0].idr)} - ${rp(debtCO2 * PRICES[2].idr)}`, c: AMBER },
    { title: 'Mitigate', where: 'Section 3', ask: 'What keeps the plantation sellable and the risk down?', how: 'Traceability, no-deforestation commitments, certification and restoration, each matched to a risk.', kLabel: 'First action', kValue: 'Map and trace every plot', c: BRAND },
    { title: 'Monitor', where: 'Section 3', ask: 'How do we know it worked?', how: 'Re-scan the circle with NusaCarbon each quarter: new clearing, new palms and carbon.', kLabel: 'Next scan', kValue: 'In 3 months', c: [62, 160, 120] },
  ])
  r.callout('So what', `${haT(a.new_ha)} of these palms (${pct(newShare)}) stand on forest cleared since 2019, a carbon debt of ${tCO2(debtCO2)} worth ${rp(debtCO2 * PRICES[0].idr)} to ${rp(debtCO2 * PRICES[1].idr)} at Indonesian carbon prices. Palm from land cleared after 2020 cannot be sold into the EU under the EUDR, so the new plots are the main economic risk.`, AMBER)
  r.page('Summary')
  r.head('1', 'Summary')
  r.kpis([
    { label: 'Palm trees now', value: haT(a.palm_ha), note: `${Math.round((a.palm_share || 0) * 100)}% of the land in the circle` },
    { label: 'New since 2019', value: haT(a.new_ha), note: 'where plantations are growing' },
    { label: 'Carbon in the palms now', value: tC(a.carbon_now_tc), note: tCO2(a.carbon_now_co2e), accent: BRAND },
    { label: 'Average over a rotation', value: `${tC(a.carbon_avg_tc?.satellite)} - ${tC(a.carbon_avg_tc?.field)}`, note: '21-40 t C/ha (palm study)' },
    { label: 'Young palms absorb', value: `${tC(a.young_uptake_tc_yr)} / yr`, note: `${a.palm_uptake} t C/ha/yr at peak` },
    { label: 'Carbon debt (forest cleared)', value: tC(a.carbon_debt_tc), note: `${haT(a.cleared_ha)} forest cleared`, accent: [155, 77, 255] },
  ])
  if (a.pictures && Object.values(a.pictures).some(Boolean)) {
    const iw = (W - 2 * M - 5) / 2
    r.image(a.pictures.satellite, M, r.y, iw, iw, 'Satellite, last 12 months', 'Sentinel-2')
    r.image(a.pictures.palms, M + iw + 5, r.y, iw, iw, 'Palm trees highlighted', 'sand = palms, pink = new since 2019')
    r.y += iw + 12
  }
  r.page('The palms in numbers')
  r.head('2', 'The palms in numbers')
  r.kv([
    ['Industrial plantations (2019 map)', haT(a.industrial_ha)], ['Smallholder plantations (2019 map)', haT(a.smallholder_ha)],
    ['Palms already there in 2019', haT(a.established_ha)], ['New palms since 2019', haT(a.new_ha)],
    ['Forest still standing in the circle', haT(a.forest_ha)], ['Palm biomass (GEDI)', a.palm_agb_mg_ha != null ? `${n1(a.palm_agb_mg_ha)} Mg/ha` : '-'],
    ['Palm canopy height (ETH)', a.palm_height_m != null ? `${n1(a.palm_height_m)} m` : '-'], ['Forest biomass nearby (GEDI)', a.forest_agb_mg_ha != null ? `${n1(a.forest_agb_mg_ha)} Mg/ha` : '-'],
  ], 90)
  if (a.cleared_by_year?.length) { r.h2('Forest cleared that became palm, per year'); r.bars(a.cleared_by_year.map((x) => ({ l: String(x.year).slice(2), v: x.ha })), [155, 77, 255], 34, ' ha') }
  r.page('Economic risk and mitigation')
  r.head('3', 'Economic risk and mitigation', 'What the carbon debt is worth, the risks for the plantation and its buyers, and the actions that reduce them. Values are indicative ranges.')
  r.h2('What the carbon debt is worth')
  r.table(['Reference price', 'Per t CO2e', 'Value of the carbon debt', 'Per new hectare'],
    PRICES.map((p) => [p.label, rp(p.idr), `${rp(debtCO2 * p.idr)}  (${usd(debtCO2 * p.idr / FX)})`, rp(debtCO2 * p.idr / Math.max(1, a.new_ha || 0))]), [58, 30, 62, W - 2 * M - 150])
  const prisks = [
    { id: 'R1', name: 'Losing EU and premium buyers', likelihood: newShare > 0.02 ? 'High' : (a.new_ha || 0) > 0 ? 'Medium' : 'Low', impact: lvl(newShare, 0.02, 0.1), why: `${haT(a.new_ha)} of palm on forest cleared since 2019; EUDR bars products from land deforested after 31 Dec 2020.` },
    { id: 'R2', name: 'Carbon debt and reputation', likelihood: 'Medium', impact: lvl(debtCO2, 1e4, 1e5), why: `${tCO2(debtCO2)} from forest cleared for these palms appears in buyer and investor climate disclosures.` },
    { id: 'R3', name: 'Smallholder traceability', likelihood: smShare > 0.3 ? 'High' : 'Medium', impact: 'Medium', why: `${pct(smShare)} of the typed palm is smallholder; their plots are hardest to map and certify.` },
    { id: 'R4', name: 'Fire and peat', likelihood: 'Medium', impact: 'Medium', why: 'Young plantations on cleared land burn more easily; peat under them is not measured in this report.' },
    { id: 'R5', name: 'Carbon pricing on land use', likelihood: 'Low', impact: lvl(debtCO2 * PRICES[0].idr, 1e9, 1e10), why: 'The carbon tax covers coal power today; if it reaches land use, the carbon debt becomes a cost.' },
  ]
  r.h2('Risk register')
  r.riskMatrix(prisks)
  r.h2('Mitigation plan')
  r.table(['Risk', 'Action', 'When', 'Cost'], [
    ['R1, R3', 'Map every plot with GPS polygons and keep the clearing date; buy only from mapped plots', 'Now', 'Low'],
    ['R1, R2', 'A no-deforestation, no-peat commitment (NDPE) for all new plantings', 'Now', 'Low'],
    ['R1, R3', 'ISPO / RSPO certification, with smallholder groups certified together', '6-18 months', 'Medium'],
    ['R2, R5', 'Restore or protect forest elsewhere to offset the carbon debt', '1-3 years', 'High'],
    ['R4', 'Fire patrols and canal blocking on peat; daily hotspot alerts from NusaCarbon', 'Before each dry season', 'Low'],
    ['All', 'Re-scan with NusaCarbon each quarter and keep the reports as evidence', 'Every 3 months', 'Low'],
  ], [16, 96, 46, W - 2 * M - 158], { left: true, size: 7.2, wrap: true, rh: 6.6 })

  r.closingPages(a, {
    methodNo: '4', srcNo: '5', refs: ECON_REFS,
    params: [['Carbon fraction', '0.47', 'IPCC 2006'], ['Palm probability threshold', '0.6', 'Forest Data Partnership'], ['Time-averaged stock', '21-40 t C/ha', 'palm study'], ['Peak uptake of young palms', `${a.palm_uptake} t C/ha/yr`, 'palm study'],
      ['Carbon prices (Rp per t CO2e)', '30,000 / 58,800 / 3,439,000', 'carbon tax / IDXCarbon / EPA'], ['Exchange rate', `Rp ${n0(FX)} per US$`, 'JISDOR, Nov 2026']],
    limits: ['The palm model and the 2019 map can disagree at plantation edges.', 'GEDI biomass is calibrated on forests and tends to underestimate palms.', 'Peat soil carbon under the plantations is not included.', 'Carbon prices change; the economic values are indicative ranges at the stated prices, not a valuation of carbon credits.'],
  })
  return r.out(`NusaCarbon-palm-report-${slug(a.place || 'area')}.pdf`)
}
