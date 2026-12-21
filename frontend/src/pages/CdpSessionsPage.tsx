import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { getBase } from '../lib/api';
import './one-cockpit.css';

type CdpSession = {
  key: string;
  port: string;
  state: 'logged_in' | 'logged_out' | 'no_login' | 'unclear' | 'error';
  url?: string;
  title?: string;
  detail?: string;
  in_use?: boolean;
  self_heal?: 'auto' | 'partial' | 'manual';
  heal?: { result: 'healed' | 'failed'; detail: string; at: string };
  checked_at?: string;
  stale?: boolean;
  login_status?: string;
  api_auth_health?: { status: string; reason?: string };
};

type CdpStatus = {
  updated_at: string | null;
  sessions: CdpSession[];
  counts: Record<string, number>;
  social_health?: { status: string; checked_at_utc?: string; phone?: { status: string }; platforms?: Record<string, {status: string; blockers?: string[]}> };
};

const LABEL: Record<CdpSession['state'], string> = {
  logged_in: 'LOGGED IN',
  logged_out: 'LOGGED OUT',
  no_login: 'CAPTURE ONLY',
  unclear: 'UNCLEAR',
  error: 'ERROR',
};

const COLOR: Record<CdpSession['state'], string> = {
  logged_in: '#2ecc71',
  logged_out: '#ff4d4d',
  no_login: '#8a94a6',
  unclear: '#f5a623',
  error: '#ff4d4d',
};

const STALE_HOURS = 36;

function ageText(iso?: string | null) {
  if (!iso) return 'never';
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins} min ago`;
  if (mins < 48 * 60) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} d ago`;
}

export function CdpSessionsPage() {
  const [data, setData] = useState<CdpStatus>({ updated_at: null, sessions: [], counts: {} });
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    try {
      const r = await fetch(`${getBase()}/v1/one/cdp-sessions`, { cache: 'no-store' });
      if (!r.ok) throw new Error(String(r.status));
      setData(await r.json());
      setError('');
    } catch {
      setError('Could not reach ONE core.');
    }
  }, []);

  useEffect(() => {
    void load();
    const t = window.setInterval(load, 30000);
    return () => window.clearInterval(t);
  }, [load]);

  const bad = data.sessions.filter(s => s.state === 'logged_out' || s.state === 'error' || s.state === 'unclear' || s.stale || (s.api_auth_health && s.api_auth_health.status !== 'API_AUTH_READY')).length;
  const stale = !data.updated_at || (Date.now() - new Date(data.updated_at).getTime()) / 3600000 > STALE_HOURS;

  return (
    <main className="one-shell one-vault-page">
      <div className="one-grid" />
      <section className="one-operations one-vault-page-panel">
        <div className="one-operations-head">
          <div>
            <div className="one-panel-label">CDP SESSIONS</div>
            <strong>PERSISTENT BROWSER LOGINS</strong>
          </div>
          <span className="one-alfa-mrr" style={{ color: bad ? COLOR.logged_out : COLOR.logged_in }}>
            {bad ? `${bad} NEED ATTENTION` : 'ALL OK'} | checked {ageText(data.updated_at)}
          </span>
        </div>
        <div style={{ margin: '8px 0 14px', display: 'flex', gap: 12, alignItems: 'center' }}>
          <button onClick={() => void load()} style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
            <RefreshCw size={13} /> Refresh
          </button>
          <span style={{ opacity: 0.7, fontSize: 12 }}>
            Re-checked daily by the CDP-Session-Monitor task, which also re-signs-in AUTO sessions that are logged out. Run it manually: cdp-session-monitor\cdp_session_monitor.py
          </span>
        </div>
        {error && <p style={{ color: COLOR.logged_out }}>{error}</p>}
        {data.social_health && <p style={{ color: COLOR.unclear }}>Shloka social: {data.social_health.status} · {data.social_health.phone?.status} · {Object.entries(data.social_health.platforms || {}).map(([key, value]) => `${key}: ${value.status} (${(value.blockers || []).join(', ')})`).join(' · ')} · checked {ageText(data.social_health.checked_at_utc)}</p>}
        {stale && !error && (
          <p style={{ color: COLOR.unclear }}>Status is older than {STALE_HOURS} hours (or missing). The monitor may not be running.</p>
        )}
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead>
            <tr style={{ textAlign: 'left', opacity: 0.7 }}>
              <th style={{ padding: '6px 8px' }}>#</th>
              <th>Session</th>
              <th>Port</th>
              <th>Status</th>
              <th>Self-heal</th>
              <th>API authorization</th>
              <th>Page</th>
              <th>Checked</th>
            </tr>
          </thead>
          <tbody>
            {data.sessions.map((s, i) => {
              const alarm = s.state === 'logged_out' || s.state === 'error';
              return (
                <tr key={s.key} style={{ borderTop: '1px solid rgba(255,255,255,0.08)', background: alarm ? 'rgba(255,77,77,0.14)' : undefined }}>
                  <td style={{ padding: '7px 8px' }}>{i + 1}</td>
                  <td>{s.key}</td>
                  <td>{s.port}</td>
                  <td>
                    <span style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 9, background: COLOR[s.state], marginRight: 8 }} />
                    <strong style={{ color: COLOR[s.state] }}>{s.login_status || LABEL[s.state]}</strong>
                    {s.in_use ? <span style={{ opacity: 0.6 }}> (in use)</span> : null}
                  </td>
                  <td title={s.heal ? s.heal.detail : s.self_heal === 'auto' ? 'Monitor signs this session back in by itself' : s.self_heal === 'partial' ? 'Heals only while Google still offers the right account without a password' : 'No auto-fix yet: you must log in'}>
                    <strong style={{ color: s.self_heal === 'auto' ? '#4da3ff' : s.self_heal === 'partial' ? COLOR.unclear : '#8a94a6' }}>{(s.self_heal || 'manual').toUpperCase()}</strong>
                    {s.heal ? (
                      <span style={{ marginLeft: 8, color: s.heal.result === 'healed' ? COLOR.logged_in : COLOR.logged_out, fontSize: 12 }}>
                        {s.heal.result === 'healed' ? 'healed' : 'heal failed'} {ageText(s.heal.at)}
                      </span>
                    ) : null}
                  </td>
                  <td title={s.api_auth_health?.reason} style={{ color: s.api_auth_health?.status === 'API_AUTH_READY' ? COLOR.logged_in : COLOR.unclear }}>{s.api_auth_health?.status || 'Separate check not configured'}</td>
                  <td style={{ opacity: 0.8 }} title={s.detail || s.title}>{s.url || s.detail || '-'}</td>
                  <td style={{ opacity: 0.7 }}>{ageText(s.checked_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!data.sessions.length && !error && <p style={{ opacity: 0.7 }}>No status yet. Run the monitor once.</p>}
      </section>
    </main>
  );
}
