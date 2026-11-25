import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Home, Compass, FolderOpen, FileText, FlaskConical, Code2, Settings, LogOut, DatabaseZap, TreeDeciduous, Flame, TreePalm } from 'lucide-react'
import { useAuth } from '../auth'
import { initials } from '../format'
import { Brand } from './ui'

const ITEMS = [
  { to: '/', label: 'Live', icon: Home, end: true },
  { fan: true, label: 'Analyze', icon: Compass },
  { to: '/analyze/mining', label: 'Data mining', icon: DatabaseZap },
  { to: '/projects', label: 'Projects', icon: FolderOpen },
  { to: '/reports', label: 'Reports', icon: FileText },
  { to: '/stress-tests', label: 'Stress tests', icon: FlaskConical },
  { to: '/trees', label: 'Tree lab', icon: TreeDeciduous },
  { href: '/docs', label: 'API', icon: Code2 },
  { to: '/settings', label: 'Settings', icon: Settings },
]
const GAP = 54, R = 520, BTN = 46

/* Analyze opens a fan of three round buttons beside it: the normal analysis and the two specialties. */
const FAN = [
  { to: '/analyze', label: 'Analyze', sub: 'Any area, any hazard', icon: Compass, color: '#3ee0a1', ang: -52 },
  { to: '/analyze/fire', label: 'Fire carbon', sub: 'Fires by date', icon: Flame, color: '#ff6a3d', ang: 0 },
  { to: '/analyze/palm', label: 'Palm trees', sub: 'Where palms grow', icon: TreePalm, color: '#d9bc85', ang: 52 },
]
const FAN_R = 84, FAN_BTN = 42
const SPECIAL = ['/analyze/fire', '/analyze/palm']
const fanActive = (p, to) => (to === '/analyze'
  ? p.startsWith('/analyze') && !p.startsWith('/analyze/mining') && !SPECIAL.some((s) => p.startsWith(s))
  : p.startsWith(to))

/** Navigation on an arc, centred on the left edge. */
function Rail() {
  const loc = useLocation()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const railRef = useRef(null)
  useEffect(() => { setOpen(false) }, [loc.pathname])
  useEffect(() => {
    if (!open) return
    const out = (e) => railRef.current && !railRef.current.contains(e.target) && setOpen(false)
    const esc = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', out)
    window.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', out); window.removeEventListener('keydown', esc) }
  }, [open])
  const n = ITEMS.length
  const ys = ITEMS.map((_, i) => (i - (n - 1) / 2) * GAP)
  const ymax = Math.abs(ys[0])
  const bulge = R - Math.sqrt(R * R - ymax * ymax)
  const xs = ys.map((y) => Math.sqrt(R * R - y * y) - R + bulge)
  const H = (n - 1) * GAP + BTN + 40
  const cy = H / 2, cx0 = BTN / 2 + bulge - R
  const yA = -cy + 6, yB = cy - 6
  const arc = `M ${cx0 + Math.sqrt(R * R - yA * yA)} ${cy + yA} A ${R} ${R} 0 0 1 ${cx0 + Math.sqrt(R * R - yB * yB)} ${cy + yB}`
  return (
    <nav ref={railRef} className={'rail' + (open ? ' fan-on' : '')} style={{ height: H, width: BTN + bulge + 8 }} aria-label="Main">
      <svg className="rail-arc" width={BTN + bulge + 8} height={H}>
        <defs>
          <linearGradient id="arcg" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#3ee0a1" stopOpacity="0" />
            <stop offset=".5" stopColor="#3ee0a1" stopOpacity=".35" />
            <stop offset="1" stopColor="#3ee0a1" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d={arc} stroke="url(#arcg)" strokeWidth="1.2" fill="none" />
      </svg>
      {ITEMS.map((it, i) => {
        const Ic = it.icon
        const style = { left: xs[i], top: cy + ys[i] - BTN / 2 }
        if (it.fan) {
          const act = loc.pathname.startsWith('/analyze') && !loc.pathname.startsWith('/analyze/mining')
          const ox = xs[i] + BTN / 2, oy = cy + ys[i]
          const arcPts = FAN.map((f) => [ox + FAN_R * Math.cos((f.ang * Math.PI) / 180), oy + FAN_R * Math.sin((f.ang * Math.PI) / 180)])
          return (
            <div key="fan" className="fan-wrap">
              <span className="fan-scrim" style={{ left: ox - 230, top: oy - 260 }} />
              <svg className="fan-arc" width={ox + FAN_R + 30} height={H} aria-hidden="true">
                <path d={`M ${arcPts[0][0]} ${arcPts[0][1]} A ${FAN_R} ${FAN_R} 0 0 1 ${arcPts[2][0]} ${arcPts[2][1]}`} pathLength="1" />
              </svg>
              <button className={'rail-btn fan-root' + (act ? ' active' : '') + (open ? ' open' : '')} style={style} data-label={open ? '' : it.label}
                aria-label={it.label} aria-expanded={open} onClick={() => setOpen(!open)}><Ic size={19} /></button>
              {FAN.map((f, k) => {
                const Fi = f.icon
                const [x, y] = arcPts[k]
                const on = fanActive(loc.pathname, f.to)
                return (
                  <button key={f.to} className={'fan-btn' + (on ? ' on' : '')} tabIndex={open ? 0 : -1} aria-hidden={!open}
                    style={{ left: x - FAN_BTN / 2, top: y - FAN_BTN / 2, '--fx': `${ox - x}px`, '--fy': `${oy - y}px`, '--c': f.color, '--d': `${k * 70}ms`, '--dc': `${(FAN.length - 1 - k) * 50}ms` }}
                    onClick={() => { setOpen(false); nav(f.to) }} aria-label={f.label}>
                    <Fi size={18} />
                    <span className="fan-lab"><b>{f.label}</b><small>{f.sub}</small></span>
                  </button>
                )
              })}
            </div>
          )
        }
        return it.href
          ? <a key={it.label} href={it.href} target="_blank" rel="noreferrer" className="rail-btn" style={style} data-label={it.label} aria-label={it.label}><Ic size={19} /></a>
          : <NavLink key={it.label} to={it.to} end={it.end} onClick={() => it.to === '/' && loc.pathname === '/' && window.dispatchEvent(new Event('nc:home'))} className={({ isActive }) => 'rail-btn' + (isActive && !(it.to === '/analyze' && loc.pathname.startsWith('/analyze/mining')) ? ' active' : '')} style={style} data-label={it.label} aria-label={it.label}><Ic size={19} /></NavLink>
      })}
    </nav>
  )
}

function UserMenu() {
  const { user, system, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const ref = useRef(null)
  useEffect(() => {
    const h = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  const ee = system?.earth_engine
  const st = system?.simulated ? 'warn' : ee?.ok ? 'ok' : ee?.error ? 'bad' : ''
  return (
    <div className="user-chip" ref={ref}>
      <button className={'avatar-btn ' + st} onClick={() => setOpen(!open)} aria-label="Account">
        <span className="avatar">{user?.avatar_url ? <img src={user.avatar_url} alt="" referrerPolicy="no-referrer" /> : initials(user?.name)}</span>
      </button>
      {open && (
        <div className="user-pop">
          <div className="who"><b>{user?.name}</b><span>{user?.email}</span></div>
          <div className="row"><span className={'pill ' + st}><span className="dot" />{system?.simulated ? 'Simulated data' : ee?.ok ? 'Earth Engine live' : 'Earth Engine offline'}</span></div>
          <Link to="/settings" onClick={() => setOpen(false)}><Settings size={15} /> Settings</Link>
          <button onClick={async () => { await logout(); nav('/login') }}><LogOut size={15} /> Sign out</button>
        </div>
      )}
    </div>
  )
}

export default function AppShell() {
  const { system } = useAuth()
  const loc = useLocation()
  const special = SPECIAL.some((p) => loc.pathname.startsWith(p))
  const full = loc.pathname === '/' || special
  const ws = loc.pathname.startsWith('/analyze/') && !special
  return (
    <>
      {system?.simulated && <div className="sim-banner">Simulated data · development mode. Numbers are generated, not measured. Do not show to clients.</div>}
      <div className="shell" style={{ height: system?.simulated ? 'calc(100% - 28px)' : '100%' }}>
        <Link to="/" onClick={() => loc.pathname === '/' && window.dispatchEvent(new Event('nc:home'))} className={'brand-fixed' + (ws ? ' in-ws' : '')}><Brand size={22} /></Link>
        <Rail />
        {!ws && <UserMenu />}
        <main className={'main' + (full ? ' full' : '') + (ws ? ' in-ws' : '')}><Outlet /></main>
      </div>
    </>
  )
}
