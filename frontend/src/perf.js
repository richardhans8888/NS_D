// Keeps the laptop cool.
//  1. One frame clock for every animation: at most 30 frames a second (20 in eco mode) instead of the screen's
//     60-120 Hz, and nothing at all while the tab is hidden. Maps keep their own smooth clock.
//  2. Canvases and maps draw at most 1.5x the CSS pixels (1x in eco mode) instead of a Retina screen's 2x.
//  3. Eco mode: on by default when the laptop runs on battery or the system asks for reduced motion; the
//     user can switch it with the leaf button (remembered). Decorative effects stop in eco mode.
const KEY = 'nc-eco'
const read = () => { try { const v = localStorage.getItem(KEY); return v == null ? null : v === '1' } catch { return null } }
let eco = read() ?? !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
const subs = new Set()
export const isEco = () => eco
export function setEco(v, remember = true) {
  eco = !!v
  if (remember) { try { localStorage.setItem(KEY, eco ? '1' : '0') } catch { /* private window */ } }
  subs.forEach((f) => f(eco))
}
export function onEco(f) { subs.add(f); return () => subs.delete(f) }
// on battery and the user never chose: eco
try {
  navigator.getBattery?.().then((b) => {
    const auto = () => { if (read() == null) setEco(!b.charging, false) }
    auto(); b.addEventListener('chargingchange', auto)
  }).catch(() => {})
} catch { /* not supported */ }

export const maxDpr = () => Math.min(window.devicePixelRatio || 1, eco ? 1 : 1.5)

// ---------------------------------------------------------------- shared, capped frame clock
const raw = window.requestAnimationFrame.bind(window)
const queue = new Map()            // id -> { cb, el }
const seen = new WeakMap()         // element -> on screen?
const io = window.IntersectionObserver ? new IntersectionObserver((es) => es.forEach((e) => seen.set(e.target, e.isIntersecting)), { rootMargin: '120px' }) : null
const onScreen = (el) => {
  if (!el || !io) return true
  if (!seen.has(el)) { seen.set(el, true); io.observe(el) }
  return seen.get(el) && el.isConnected
}
let nextId = 0, pending = 0, last = 0
function schedule(slow) { if (pending) return; pending = slow ? setTimeout(() => { pending = 0; schedule(false) }, 300) : raw(pump) }
function pump(t) {
  pending = 0
  if (!queue.size) return
  if (t - last < 1000 / (eco ? 20 : 30) - 3) { schedule(false); return }
  last = t
  const due = [...queue.entries()].filter(([, q]) => onScreen(q.el))
  if (!due.length) { schedule(true); return }          // everything animated is scrolled away: check again in 0.3 s
  due.forEach(([id]) => queue.delete(id))
  for (const [, q] of due) { try { q.cb(t) } catch (e) { console.error(e) } }
  if (queue.size) schedule(false)
}
/** Use instead of requestAnimationFrame for the page's own animations. With an element, the callback waits
 *  (keeping its id) while that element is scrolled off screen. */
export function frame(cb, el) { const id = ++nextId; queue.set(id, { cb, el }); schedule(false); return id }
export function cancelFrame(id) { queue.delete(id) }
