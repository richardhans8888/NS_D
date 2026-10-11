const nf = (d = 0) => new Intl.NumberFormat('en-US', { maximumFractionDigits: d, minimumFractionDigits: d })

export const num = (v, d = 0) => (v == null || Number.isNaN(v) ? '—' : nf(d).format(v))
export const ha = (v) => (v == null ? '—' : v >= 100 ? num(v, 0) : v >= 10 ? num(v, 1) : num(v, 2))
export function tonnes(v) {
  if (v == null) return '—'
  if (Math.abs(v) >= 1e6) return num(v / 1e6, 2) + 'M'
  if (Math.abs(v) >= 1e4) return num(v / 1e3, 1) + 'k'
  return num(v, v >= 100 ? 0 : 1)
}
export function parseDate(s) {
  if (!s) return null
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : s + 'Z')
}
export function ago(s) {
  const d = parseDate(s); if (!d) return ''
  const sec = (Date.now() - d.getTime()) / 1000
  if (sec < 60) return 'just now'
  if (sec < 3600) return `${Math.floor(sec / 60)} min ago`
  if (sec < 86400) return `${Math.floor(sec / 3600)} h ago`
  if (sec < 86400 * 7) return `${Math.floor(sec / 86400)} d ago`
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}
export const dateLong = (s) => parseDate(s)?.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
export const coord = (c) => (c ? `${c[1].toFixed(3)}, ${c[0].toFixed(3)}` : '')
export function greeting(name) {
  const h = new Date().getHours()
  const first = (name || '').split(' ')[0]
  return `${h < 11 ? 'Good morning' : h < 15 ? 'Good afternoon' : h < 19 ? 'Good evening' : 'Good evening'}, ${first}.`
}
export const initials = (n) => (n || '?').split(' ').filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join('')

export const TIER_CLASS = { High: 'ok', Medium: 'warn', Low: 'bad' }
export const VERDICT = {
  apparent: { cls: 'blue', label: 'Apparent loss · no change' },
  possible_loss: { cls: 'bad', label: 'Possible real loss' },
  radar_only: { cls: 'warn', label: 'Radar change' },
  stable: { cls: 'ok', label: 'Stable' },
  insufficient: { cls: 'warn', label: 'Not enough imagery' },
}
