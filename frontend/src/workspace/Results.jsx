import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Leaf, ShieldCheck, Radar, Gauge, FileText, Download, Database, ChevronDown, Mountain, Trees, ScanSearch, Cpu } from 'lucide-react'
import { ago, ha, num, tonnes, TIER_CLASS, VERDICT } from '../format'

export default function Results({ project, run, onData, onAI, changeCard, cnnCard }) {
  const r = run.results
  const c = r.carbon, conf = r.confidence, d = r.disturbance, lc = r.landcover
  const [prov, setProv] = useState(false)
  const v = VERDICT[d?.verdict] || VERDICT.insufficient

  return (
    <>
      {run.stale && <div className="gt-card" style={{ background: 'var(--elev-2)' }}><div className="gt" style={{ background: 'var(--elev-3)', color: 'var(--ink-2)' }}>!</div><div><b style={{ color: 'var(--ink)' }}>Showing the previous run</b><p style={{ color: 'var(--muted)' }}>The area has changed since. Run the analysis again from Controls.</p></div></div>}
      <div className="kpis">
        <div><div className="k">Carbon</div><div className="v num">{tonnes(c.co2e_t)}</div><div className="u">tCO₂e · ±{c.rel_ci90_pct ?? '—'}% (90%)</div></div>
        <div><div className="k">Area</div><div className="v num">{ha(r.area_ha)}</div><div className="u">ha</div></div>
        <div><div className="k">Confidence</div><div className="v num">{conf.score}%</div><div className="u"><span className={'pill ' + TIER_CLASS[conf.tier]} style={{ padding: '1px 7px', fontSize: 10 }}>{conf.tier}</span></div></div>
      </div>
      <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap', padding: '0 4px' }}>
        <span className="pill warn">Screening estimate</span>
        <span className="faint" style={{ fontSize: 11 }}>{num(c.co2e_t)} ± {num(c.co2e_ci90_t)} tCO₂e · {num(c.co2e_per_ha, 1)} t/ha · run {ago(run.created_at)}</span>
      </div>

      <div className="gt-card">
        <div className="gt">GT</div>
        <div><b>Refine with ground-truth data</b><p>Field plots, sediment cores or measured growth rates tighten the estimate and lift the grade. Connect layer 03 · Field Validation.</p></div>
      </div>

      {changeCard}

      <div className="pcard2">
        <h4><Trees />Land cover</h4>
        <div className="stackbar">{lc.classes.filter((x) => x.area_ha > 0).map((x) => <i key={x.key} style={{ width: x.pct + '%', background: x.color }} title={x.label} />)}</div>
        {lc.classes.map((x) => (
          <div className="lc-row" key={x.key}><span className="sw" style={{ background: x.color }} /><span className="l">{x.label}</span><span className="num">{ha(x.area_ha)} ha</span><span className="p num">{x.pct}%</span></div>
        ))}
        <div className="src">{lc.source}</div>
      </div>

      {r.plantation?.types?.length > 0 && (
        <div className="pcard2">
          <div className="head"><h4><ScanSearch />Detected vegetation type</h4>{onAI && <button className="btn-plain" style={{ fontSize: 12 }} onClick={() => onAI('detect')}>How? →</button>}</div>
          <div className="detected-hero">
            <span className="sw" style={{ background: r.plantation.dominant.color }} />
            <div><span className="k">Detected</span><b>{r.plantation.dominant.label}</b><small>{r.plantation.dominant.pct}% of green land · {ha(r.plantation.dominant.area_ha)} ha{r.plantation.dominant.confidence != null ? ` · model confidence ${Math.round(r.plantation.dominant.confidence * 100)}%` : ''}</small></div>
          </div>
          <div className="stackbar" style={{ marginTop: 10 }}>{r.plantation.types.map((t) => <i key={t.key} style={{ width: t.pct + '%', background: t.color }} title={t.label} />)}</div>
          <table className="mini-table ty-mini" style={{ marginTop: 8 }}>
            <tbody>
              <tr className="faint"><td>Type</td><td className="r">Area ha</td><td className="r">AGBD</td><td className="r">Conf.</td></tr>
              {r.plantation.types.map((t) => (
                <tr key={t.key} title={t.basis}>
                  <td><span className="sw" style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: t.color, marginRight: 6 }} />{t.label}</td>
                  <td className="r">{ha(t.area_ha)}</td>
                  <td className="r" title={t.gedi_n ? `${t.gedi_n} GEDI footprints` : ''}>{t.agbd_mean != null ? `${t.agbd_mean}` : '—'}</td>
                  <td className="r">{t.confidence != null ? Math.round(t.confidence * 100) + '%' : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="src">AGBD = mean GEDI footprint biomass (Mg/ha) inside each type, where at least {c.constants?.min_footprints ?? 10} footprints fall. {r.plantation.models_used?.length ? `Models: ${r.plantation.models_used.join(', ')}.` : ''}</div>
        </div>
      )}

      {r.green_units?.length > 0 && (
        <div className="pcard2">
          <h4><Leaf />Green areas analysed</h4>
          <div className="hint">{r.landcover.green?.units} separate green areas · {ha(r.landcover.green?.area_ha)} ha of {ha(lc.total_ha)} ha. Everything else (buildings, roads, bare land, water) is excluded.</div>
          <div style={{ marginTop: 8 }}>
            {r.green_units.slice(0, 8).map((u, i) => (
              <div className="unit-row" key={u.id}>
                <span className="sw" style={{ background: lc.classes.find((x) => x.key === u.class)?.color }} />
                <span>Area {i + 1} · <span className="faint" style={{ textTransform: 'capitalize' }}>{u.class === 'vegetated' ? 'vegetation' : u.class}</span></span>
                <span className="num faint">{ha(u.area_ha)} ha</span>
                <b className="num">{u.co2e_t != null ? tonnes(u.co2e_t) : '—'}</b>
              </div>
            ))}
          </div>
          {r.green_units.length > 8 && <div className="src">+{r.green_units.length - 8} smaller areas, all outlined on the map. Full list in the JSON export.</div>}
        </div>
      )}

      <div className="pcard2">
        <h4><Leaf />Carbon by class</h4>
        <table className="mini-table">
          <tbody>
            <tr className="faint"><td>Class</td><td className="r">AGB Mg/ha</td><td className="r">GEDI n</td><td className="r">tCO₂e</td></tr>
            {c.classes.filter((x) => x.area_ha > 0).map((x) => (
              <tr key={x.key} title={x.method}>
                <td><span className="sw" style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 2, background: x.color, marginRight: 6 }} />{x.label}</td>
                <td className="r">{x.agbd_mean != null ? `${x.agbd_mean} ± ${x.agbd_ci90}` : '—'}</td>
                <td className="r">{num(x.footprints_inside)}</td>
                <td className="r"><b>{tonnes(x.co2e_t)}</b></td>
              </tr>
            ))}
          </tbody>
        </table>
        {c.classes.some((x) => x.area_ha > 0 && x.method.startsWith('GEDI footprints within')) && <div className="src">Some classes had too few footprints inside the area and use footprints within 5 km. Hover a row for the method.</div>}
        {c.classes.some((x) => x.method?.includes('L4B')) && <div className="src">Where footprints were too few, the class uses the GEDI L4B 1 km gridded mean and its standard error.</div>}
        {c.notes?.length > 0 && <div className="src" style={{ color: 'var(--warn, #f7c35c)' }}>{c.notes.join(' · ')}</div>}
        <div className="src">AGB × area × 0.47 × 44/12. Above-ground live biomass only. ±90% CI uses an effective sample size of n / 4.</div>
      </div>

      {r.trees?.ok && (
        <div className="pcard2">
          <h4><Trees />Trees · crown to carbon</h4>
          <div className="tiles">
            <div className="tile"><div className="k">Trees / ha</div><div className="v num">{r.trees.trees_per_ha}</div><div className="u">± {r.trees.trees_per_ha_ci90} · {r.trees.plots} plots</div></div>
            <div className="tile"><div className="k">Trees in area</div><div className="v num">{r.trees.trees_total != null ? (r.trees.trees_total >= 1e6 ? (r.trees.trees_total / 1e6).toFixed(2) + 'M' : num(r.trees.trees_total)) : '—'}</div><div className="u">on {ha(r.trees.tree_cover_ha)} ha tree cover</div></div>
            <div className="tile"><div className="k">Bottom-up AGB</div><div className="v num">{r.trees.agb_chave_mg_ha}</div><div className="u">Mg/ha · GEDI {c.agbd_mean}</div></div>
          </div>
          {r.trees.mean_crown_diameter_m != null && (
            <div className="tiles tree-tiles">
              <div className="tile"><div className="k">Crown Ø</div><div className="v num">{r.trees.mean_crown_diameter_m}</div><div className="u">m · measured</div></div>
              <div className="tile"><div className="k">Stem Ø</div><div className="v num">{r.trees.mean_stem_diameter_cm}</div><div className="u">cm · from crown × height</div></div>
              <div className="tile"><div className="k">Crown / clear stem</div><div className="v num">{r.trees.mean_crown_length_m}<span style={{ fontSize: 13, color: 'var(--muted)' }}> / {r.trees.mean_bole_height_m}</span></div><div className="u">m · modelled</div></div>
              <div className="tile"><div className="k">Carbon + roots</div><div className="v num">{r.trees.carbon_mg_ha}</div><div className="u">Mg C/ha ± {r.trees.carbon_ci90}</div></div>
            </div>
          )}
          <div className="th-hist">{r.trees.height_hist.map((b) => <div key={b.from} title={`${b.from}–${b.to} m: ${b.trees} trees/ha · stem ≈ ${b.dbh_cm} cm · ${b.agb_kg} kg each`}><i style={{ height: `${(100 * b.trees) / Math.max(...r.trees.height_hist.map((x) => x.trees), 1)}%` }} /><span>{b.from}</span></div>)}</div>
          {r.trees.agb_methods_mg_ha && <div className="src">Same crowns, three biomass methods: Chave 2014 {r.trees.agb_methods_mg_ha.chave2014} · FORMIND {r.trees.agb_methods_mg_ha.formind_geometric} · Jucker {r.trees.agb_methods_mg_ha.jucker2017_direct} Mg/ha · <Link to="/trees">open the tree lab →</Link></div>}
          <div className="src">Crowns segmented on the Meta/WRI 1 m canopy height map (Tolan et al. 2024; Dalponte &amp; Coomes 2016) · stem from crown × height ({r.trees.ml_model ? r.trees.ml_model.name : 'Jucker et al. 2017'}) · crown length FORMIND · biomass Chave et al. 2014 · {r.trees.caveat}{r.trees.simulated ? ' · simulated' : ''}</div>
        </div>
      )}

      {cnnCard}

      {r.ml && (
        <div className="pcard2">
          <div className="head"><h4><Cpu />Machine-learning cross-check</h4>{onAI && <button className="btn-plain" style={{ fontSize: 12 }} onClick={() => onAI('rf')}>Open model →</button>}</div>
          {r.ml.ok ? (
            <>
              <div className="tiles" style={{ marginTop: 10 }}>
                <div className="tile"><div className="k">R² test</div><div className="v num">{r.ml.metrics.r2}</div><div className="u">{r.ml.n_test} unseen footprints</div></div>
                <div className="tile"><div className="k">RMSE</div><div className="v num">{r.ml.metrics.rmse}<span className="u"> Mg/ha</span></div><div className="u">{r.ml.metrics.rel_rmse_pct}% of mean</div></div>
                <div className="tile"><div className="k">RF total</div><div className="v num">{tonnes(r.ml.co2e_t)}</div><div className="u">{c.co2e_t ? `${r.ml.co2e_t >= c.co2e_t ? '+' : ''}${Math.round((100 * (r.ml.co2e_t - c.co2e_t)) / c.co2e_t)}% vs GEDI` : 'tCO₂e'}</div></div>
              </div>
              <div className="src">Random Forest ({r.ml.hyper.trees} trees) trained live on {r.ml.n_train} GEDI footprints with {r.ml.features.length} satellite features, then used to predict biomass on every green pixel. The reported carbon stays the GEDI estimate; the model is an independent wall-to-wall check.</div>
            </>
          ) : <div className="hint">{r.ml.reason || r.ml.error}</div>}
        </div>
      )}

      {d && (
        <div className="pcard2">
          <div className="head"><h4><Radar />Disturbance check</h4><span className={'pill ' + v.cls}>{v.label}</span></div>
          <div className={'verdict ' + d.verdict}><b>{d.title}</b><p>{d.message}</p></div>
          <table className="mini-table">
            <tbody>
              <tr className="faint"><td></td><td className="r">Baseline</td><td className="r">Recent</td><td className="r">Change</td></tr>
              <tr><td>NDVI, raw</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent_raw?.toFixed(3) ?? '—'}</td><td className="r"><b>{d.delta_ndvi_raw ?? '—'}</b></td></tr>
              <tr><td>NDVI, cloud-masked</td><td className="r">{d.ndvi_base?.toFixed(3) ?? '—'}</td><td className="r">{d.ndvi_recent?.toFixed(3) ?? '—'}</td><td className="r">{d.delta_ndvi ?? '—'}</td></tr>
              <tr><td>Radar VH (dB)</td><td className="r">{d.vh_base?.toFixed(2) ?? '—'}</td><td className="r">{d.vh_recent?.toFixed(2) ?? '—'}</td><td className="r"><b>{d.delta_vh_db ?? '—'}</b></td></tr>
              <tr><td>Forest loss, last 3 yrs</td><td className="r" colSpan={3}>{ha(d.forest_loss_recent_ha)} ha ({d.forest_loss_recent_pct}%)</td></tr>
              <tr><td>Fire detections, 12 mo</td><td className="r" colSpan={3}>{d.fire_pixel_days_12m} pixel-days</td></tr>
            </tbody>
          </table>
          <div className="src">{d.baseline?.label}: {d.baseline?.start} → {d.baseline?.end} · {d.recent?.label}: {d.recent?.start} → {d.recent?.end}<br />{d.rule}</div>
        </div>
      )}

      <div className="pcard2">
        <h4><Gauge />Confidence {conf.score}% · {conf.tier}</h4>
        {conf.parts.map((p) => (
          <div key={p.label} style={{ marginTop: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12 }}><span>{p.label} <span className="faint">· {p.weight}%</span></span><b className="num">{p.value}</b></div>
            <div className="meter"><i style={{ width: p.value + '%' }} /></div>
            <div className="faint" style={{ fontSize: 11, marginTop: 3 }}>{p.detail}</div>
          </div>
        ))}
      </div>

      <div className="pcard2">
        <h4><Mountain />Structure, soil and terrain</h4>
        <div className="tiles">
          <div className="tile"><div className="k">Canopy</div><div className="v num">{r.canopy?.mean_m ?? '—'}<span className="u"> m</span></div><div className="u">p90 {r.canopy?.p90_m ?? '—'} m</div></div>
          <div className="tile"><div className="k">Soil C 0–30</div><div className="v num">{r.soil?.ocs_0_30_t_ha ?? '—'}<span className="u"> t/ha</span></div><div className="u">not in total</div></div>
          <div className="tile"><div className="k">Elevation</div><div className="v num">{r.terrain?.elev_mean != null ? Math.round(r.terrain.elev_mean) : '—'}<span className="u"> m</span></div><div className="u">slope {r.terrain?.slope_mean ?? '—'}°</div></div>
        </div>
        <button className="btn-plain" style={{ fontSize: 12, marginTop: 8 }} onClick={onData}>Open full data analysis →</button>
      </div>

      <div className="pcard2">
        <div className="collapse-head" onClick={() => setProv(!prov)}>
          <h4><Database />Provenance</h4><ChevronDown size={16} color="#7f988b" style={{ transform: prov ? 'rotate(180deg)' : '' }} />
        </div>
        <div className="hint">{run.provenance?.method?.status} Run in {run.provenance?.seconds}s on project {run.provenance?.ee_project}.</div>
        {prov && (
          <ul className="prov">
            {run.provenance?.datasets?.map((x) => <li key={x.name}><b>{x.name}</b> · {x.use}<br /><code>{x.id}</code></li>)}
            {Object.entries(run.provenance?.method || {}).map(([k, val]) => <li key={k}><b style={{ textTransform: 'capitalize' }}>{k}</b>: {val}</li>)}
          </ul>
        )}
      </div>

      <div className="run-row">
        <Link to={`/reports/${project.id}`} className="btn btn-primary" style={{ flex: 1, borderRadius: 14, textDecoration: 'none' }}><FileText size={15} /> Open report</Link>
        <ExportMenu id={project.id} />
      </div>
      <div className="faint" style={{ fontSize: 11, textAlign: 'center', padding: '2px 0 4px' }}><ShieldCheck size={11} style={{ verticalAlign: -1 }} /> Saved to your project database with full provenance</div>
    </>
  )
}

function ExportMenu({ id }) {
  const [open, setOpen] = useState(false)
  return (
    <div style={{ position: 'relative' }}>
      <button className="btn btn-ghost" style={{ background: 'var(--elev-2)', borderRadius: 14, height: '100%' }} onClick={() => setOpen(!open)}><Download size={15} /> Export</button>
      {open && (
        <div style={{ position: 'absolute', right: 0, bottom: '110%', background: 'var(--elev-2)', borderRadius: 14, boxShadow: 'var(--shadow-lg)', padding: 6, width: 190, zIndex: 5 }}>
          {[['csv', 'CSV · numbers'], ['geojson', 'GeoJSON · area & patches'], ['json', 'JSON · full results']].map(([f, l]) => (
            <a key={f} href={`/api/projects/${id}/export?fmt=${f}`} style={{ display: 'block', padding: '9px 10px', borderRadius: 9, fontSize: 13, color: 'var(--ink)' }} onClick={() => setOpen(false)}>{l}</a>
          ))}
        </div>
      )}
    </div>
  )
}
