import React, { useEffect, useState } from 'react';
import { teamRequest } from './team-api';

interface Settings { enabled: boolean; hour: number; timezone_name: string; query: string; focus: string; max_results: number }
interface Run { date: string; state: string; savedCount: number; message: string }
interface ScheduleData { settings: Settings; configured: boolean; runs: Run[] }

export function OpportunitySchedule({ keyValue, onRefresh }: { keyValue: string; onRefresh: () => void }) {
  const [data, setData] = useState<ScheduleData | null>(null);
  const [form, setForm] = useState<Settings | null>(null);
  const [error, setError] = useState(''); const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    const result = await teamRequest<ScheduleData>(keyValue, '/opportunity-schedule');
    setData(result); setForm(result.settings);
  }
  useEffect(() => {
    let active = true;
    teamRequest<ScheduleData>(keyValue, '/opportunity-schedule').then(result => {
      if (active) { setData(result); setForm(result.settings); }
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [keyValue]);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    if (form.enabled && !window.confirm('Enable daily AI discovery? The server will send this query and focus to OpenAI once per day and may incur API charges.')) return;
    setBusy(true); setError(''); setNotice('');
    try {
      const settings = await teamRequest<Settings>(keyValue, '/opportunity-schedule', 'PUT', form);
      setForm(settings); setData(d => d ? { ...d, settings } : d); setNotice('Schedule saved.');
    } catch (err) { setError(err instanceof Error ? err.message : 'Could not save schedule.'); }
    finally { setBusy(false); }
  }
  async function refresh() {
    if (form && JSON.stringify(form) !== JSON.stringify(data?.settings) &&
        !window.confirm('Discard unsaved schedule changes and refresh?')) return;
    setBusy(true); setError(''); setNotice('');
    try { await load(); onRefresh(); }
    catch (err) { setError(err instanceof Error ? err.message : 'Refresh failed.'); }
    finally { setBusy(false); }
  }
  return <section className="opportunity-section">
    <h3>Scheduled discovery</h3>
    <p className="muted">Run a daily search while the server is awake. New sources are saved for team review. API usage may incur charges.</p>
    {form && <form onSubmit={save}>
      <label className="check-field"><input type="checkbox" checked={form.enabled}
        onChange={e => setForm({ ...form, enabled: e.target.checked })} /> Enable daily discovery</label>
      <div className="report-toolbar">
        <label className="field">Local hour (0–23)<input type="number" min={0} max={23} required value={form.hour}
          onChange={e => setForm({ ...form, hour: Number(e.target.value) })} /></label>
        <label className="field">Time zone<input required value={form.timezone_name} maxLength={100}
          onChange={e => setForm({ ...form, timezone_name: e.target.value })} placeholder="America/Toronto" /></label>
        <label className="field">Maximum new results<input type="number" min={1} max={8} required value={form.max_results}
          onChange={e => setForm({ ...form, max_results: Number(e.target.value) })} /></label>
      </div>
      <label className="field">Search query<input required minLength={3} maxLength={300} value={form.query}
        onChange={e => setForm({ ...form, query: e.target.value })} /></label>
      <label className="field">Service focus<textarea required maxLength={1000} value={form.focus}
        onChange={e => setForm({ ...form, focus: e.target.value })} /></label>
      {!data?.configured && <p className="error">Configure OPENAI_API_KEY to enable discovery.</p>}
      <div className="actions"><button className="button primary" disabled={busy || (form.enabled && !data?.configured)}>Save schedule</button>
        <button type="button" className="button secondary" disabled={busy} onClick={() => void refresh()}>Refresh runs</button></div>
    </form>}
    {error && <p className="error" role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
    {data && <details><summary>Recent runs ({data.runs.length})</summary>
      {!data.runs.length && <p className="muted">No scheduled runs yet.</p>}
      {data.runs.map(r => <p key={r.date}>{r.date} · {r.state} · {r.savedCount} saved · {r.message}</p>)}
    </details>}
  </section>;
}
