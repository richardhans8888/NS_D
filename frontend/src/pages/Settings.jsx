import { useState } from 'react'
import { RefreshCw, Cloud, HardDrive, Globe2 } from 'lucide-react'
import { get } from '../api'
import { useAuth } from '../auth'
import { dateLong } from '../format'
import { StatusPill } from '../components/ui'

export default function SettingsPage() {
  const { user, system, refreshSystem } = useAuth()
  const [busy, setBusy] = useState(false)
  const ee = system?.earth_engine
  const dbi = system?.database
  const retry = async () => { setBusy(true); await get('/api/health?retry=1').catch(() => {}); await refreshSystem(); setBusy(false) }
  return (
    <div className="page" style={{ maxWidth: 860 }}>
      <div className="page-head"><div><h1>Settings</h1><p>Your account and the services behind the platform.</p></div></div>

      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <h3 style={{ fontSize: 17 }}>Account</h3>
        <div className="kv" style={{ marginTop: 14 }}>
          <span>Name</span><b>{user?.name}</b><span>Email</span><b>{user?.email}</b>
          <span>Organisation</span><b>{user?.organization || '—'}</b><span>Role</span><b style={{ textTransform: 'capitalize' }}>{user?.role}</b>
          <span>Member since</span><b>{dateLong(user?.created_at)}</b>
          <span>Sign-in</span><b style={{ textTransform: 'capitalize' }}>{(user?.sign_in || []).join(' + ') || '—'}</b>
        </div>
      </div>

      <div className="card card-pad" style={{ marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ fontSize: 17 }}>Google sign-in</h3>
          <span className={'pill ' + (system?.google_sign_in ? 'ok' : '')}><span className="dot" />{system?.google_sign_in ? 'Enabled' : 'Not set up'}</span>
        </div>
        {system?.google_sign_in
          ? <p className="muted" style={{ fontSize: 13, lineHeight: 1.55 }}>People can sign in with their Google account. Redirect URI in use: <code>{system.google_redirect_uri}</code></p>
          : <p className="muted" style={{ fontSize: 13, lineHeight: 1.55 }}>Create an OAuth client in Google Cloud (Web application, redirect URI <code>{system?.google_redirect_uri}</code>), then run <code>make google-signin ID="CLIENT_ID" SECRET="CLIENT_SECRET"</code> and restart.</p>}
      </div>

      <div className="card card-pad" style={{ marginBottom: 16 }} id="status">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ fontSize: 17, display: 'flex', gap: 8, alignItems: 'center' }}><Globe2 size={18} /> Google Earth Engine</h3>
          <StatusPill ok={ee?.ok} label={ee?.ok ? 'Connected' : ee?.error ? 'Not connected' : 'Connecting…'} warn={!ee?.error} />
        </div>
        <div className="kv" style={{ marginTop: 14 }}>
          <span>Cloud project</span><b>{ee?.project}</b><span>Signed in as</span><b>{ee?.mode || '—'}</b>
        </div>
        {ee?.error && <div className="error-text" style={{ marginTop: 14 }}><b>{ee.hint || 'Earth Engine error'}</b><br /><span style={{ opacity: .8 }}>{ee.error.slice(0, 300)}</span></div>}
        <button className="btn btn-ghost btn-sm" style={{ marginTop: 14 }} onClick={retry} disabled={busy}><RefreshCw size={14} /> {busy ? 'Checking…' : 'Check connection'}</button>
      </div>

      <div className="card card-pad">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ fontSize: 17, display: 'flex', gap: 8, alignItems: 'center' }}>{dbi?.cloud ? <Cloud size={18} /> : <HardDrive size={18} />} Database</h3>
          <span className={'pill ' + (dbi?.cloud ? 'ok' : '')}><span className="dot" />{dbi?.cloud ? 'Cloud' : 'Local'}</span>
        </div>
        <div className="kv" style={{ marginTop: 14 }}><span>Type</span><b>{dbi?.label}</b><span>Host</span><b>{dbi?.host}</b></div>
        {!dbi?.cloud && (
          <div style={{ marginTop: 16, fontSize: 13, lineHeight: 1.55 }} className="muted">
            Projects are stored on this computer. To move them to the cloud, create a free Supabase project (region: Singapore), copy its
            <b> Session pooler</b> connection string, then run in Terminal:
            <pre style={{ background: 'var(--elev-2)', padding: 12, borderRadius: 10, fontSize: 12, overflow: 'auto', color: 'var(--ink)' }}>make cloud-db URL="postgresql://postgres.xxxx:PASSWORD@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"</pre>
            Existing users, projects and runs are copied across automatically.
          </div>
        )}
      </div>
      <p className="faint" style={{ fontSize: 12, marginTop: 20 }}>NusaCarbon Digital MRV Platform · version {system?.version}</p>
    </div>
  )
}
