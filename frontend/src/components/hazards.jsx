/* Custom hazard glyphs for NusaCarbon Private Technologies. 24px grid, 1.7 stroke. */
export const HAZARD = {
  volcano: { label: 'Volcano', color: '#ff7a45' },
  earthquake: { label: 'Earthquake', color: '#f7c35c' },
  fire: { label: 'Fire', color: '#ff4d5e' },
  flood: { label: 'Flood & surge', color: '#5aa9ff' },
  storm: { label: 'Severe windstorm', color: '#b28bff' },
  drought: { label: 'Drought', color: '#e0a458' },
  landslide: { label: 'Landslide', color: '#c9925e' },
  haze: { label: 'Haze', color: '#a7b3ad' },
  disturbance: { label: 'Forest disturbance', color: '#c6e05a' },
  other: { label: 'Event', color: '#a7b3ad' },
}

const P = {
  volcano: <><path d="M2.5 20.5h19l-6.2-10.2h-2.1l-1.2 1.7-1.2-1.7H8.7z" /><path d="M10.3 10.3 12 13l1.7-2.7" /><path d="M9.5 6.5c0-1.6 1.1-2.6 2.5-2.6.6-1.1 1.7-1.6 2.9-1.3 1.3.3 2 1.4 1.9 2.6" /><path d="M8.7 15.8 6 20.5M15.3 15.8l2.7 4.7" opacity=".55" /></>,
  earthquake: <><path d="M1.8 12.5h3.6l1.8-4.2 2.6 9.4 3-13.4 2.4 11 1.6-2.8h5.4" /><path d="M3 20.5h18" opacity=".45" /></>,
  fire: <><path d="M12 21.2c-3.9 0-6.6-2.6-6.6-6.2 0-3.3 2.4-5.4 3.6-7.9.5 1.5 1.3 2.6 2.3 3.1.1-3 1.6-5.6 4-7.4-.3 2.9.8 4.6 2.2 6.4 1.2 1.6 1.8 3.2 1.8 5.1 0 4-3.1 6.9-7.3 6.9z" /><path d="M12 21.2c-1.7 0-2.9-1.2-2.9-2.8 0-1.8 1.4-2.7 2-4.2.9.9 1.4 1.3 2.2 1.4.7 1.4 1.6 2 1.6 3.1 0 1.4-1.2 2.5-2.9 2.5z" opacity=".6" /></>,
  flood: <><path d="M4.5 11.5 12 5l7.5 6.5" /><path d="M6.8 9.6V13M17.2 9.6V13" /><path d="M2 16.2c1.7 0 1.7-1.3 3.4-1.3s1.7 1.3 3.3 1.3 1.7-1.3 3.3-1.3 1.7 1.3 3.3 1.3 1.7-1.3 3.4-1.3 1.6 1.3 3.3 1.3" /><path d="M2 20.2c1.7 0 1.7-1.3 3.4-1.3s1.7 1.3 3.3 1.3 1.7-1.3 3.3-1.3 1.7 1.3 3.3 1.3 1.7-1.3 3.4-1.3 1.6 1.3 3.3 1.3" opacity=".55" /></>,
  storm: <><path d="M20.5 7.2C18.9 4.6 16 3 12.8 3 7.9 3 4 6.9 4 11.8" /><path d="M3.5 16.8C5.1 19.4 8 21 11.2 21c4.9 0 8.8-3.9 8.8-8.8" /><circle cx="12" cy="12" r="2.6" /><path d="M9.4 12a2.6 2.6 0 0 1 .3-1.2M14.6 12a2.6 2.6 0 0 1-.3 1.2" opacity=".5" /></>,
  drought: <><circle cx="12" cy="8.5" r="3.4" /><path d="M12 2v1.4M5.8 4.3l1 1M18.2 4.3l-1 1M3.6 8.5H5M19 8.5h1.4" /><path d="M2.5 15.5h19M5 15.5l2 2.5-1.2 2.5M12 15.5l-1.4 2.2 1.8 2.8M18.5 15.5l-2 2.4 1.6 2.6" /></>,
  landslide: <><path d="M2.5 20.5h19L9 6.5 2.5 13.2z" /><circle cx="15.5" cy="13.5" r="1.3" /><circle cx="18.3" cy="16.6" r="1" /><path d="M11 10.5l2.5 3" opacity=".55" /></>,
  haze: <><path d="M3 8h13M6 12h15M3 16h11M8 20h9" /></>,
  disturbance: <><path d="M12 21v-6.5" /><path d="M12 14.5 8.5 3.5 4 13a5 5 0 0 0 8 1.5z" /><path d="M12 14.5l3.4-3.4" opacity=".55" /><path d="M16.5 4.5l1.4 2.4 2.6.4-1.9 1.8.5 2.6-2.6-1.3" /><path d="M3 21h18" opacity=".45" /></>,
  other: <><circle cx="12" cy="12" r="8" /><path d="M12 8v5M12 16v.01" /></>,
}

export function HazardIcon({ type, size = 20, color, stroke = 1.7 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color || HAZARD[type]?.color || 'currentColor'}
      strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {P[type] || P.other}
    </svg>
  )
}

export function Severity({ n }) {
  return (
    <span className="sev" title={['', 'Low', 'Elevated', 'High'][n]}>
      {[1, 2, 3].map((i) => <i key={i} className={i <= n ? 'on s' + n : ''} />)}
    </span>
  )
}
